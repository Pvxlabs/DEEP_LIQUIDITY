from __future__ import annotations

import base64
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .contracts import (
    DeliveryReceipt,
    MatchSessionBinding,
    NakamaIdentityBinding,
    NakamaMatchBindingError,
    NakamaRevisionOrderError,
    NakamaSessionGrant,
    NakamaSessionRevokedError,
    NakamaTransportError,
    PresenceSnapshot,
    PresenceState,
    RealtimeEnvelope,
    TickScheduleSignal,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _decode_jwt_claims(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload_segment = parts[1]
    padding = "=" * (-len(payload_segment) % 4)
    try:
        decoded = base64.urlsafe_b64decode(f"{payload_segment}{padding}".encode())
        claims = json.loads(decoded.decode("utf-8"))
        return claims if isinstance(claims, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


class NakamaRuntimeConfig(BaseModel):
    """Configuration for Nakama's v2 HTTP / gRPC-Gateway runtime API."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str = Field(min_length=1)
    server_key: str = Field(min_length=1)
    http_key: str = Field(min_length=1)
    timeout_seconds: float = Field(default=5.0, gt=0, le=60.0)
    session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    rpc_bind_match: str = Field(default="deep_bind_match", min_length=1)
    rpc_unbind_match: str = Field(default="deep_unbind_match", min_length=1)
    rpc_publish_projection: str = Field(default="deep_publish_projection", min_length=1)
    rpc_emit_tick: str = Field(default="deep_emit_tick", min_length=1)
    rpc_record_presence: str = Field(default="deep_record_presence", min_length=1)
    rpc_list_presence: str = Field(default="deep_list_presence", min_length=1)
    rpc_revoke_session: str = Field(default="deep_revoke_session", min_length=1)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> NakamaRuntimeConfig:
        source = env if env is not None else os.environ
        base_url = source.get("NAKAMA_BASE_URL", "").strip()
        server_key = source.get("NAKAMA_SERVER_KEY", "").strip()
        http_key = source.get("NAKAMA_HTTP_KEY", "").strip()
        timeout_raw = source.get("NAKAMA_TIMEOUT_SECONDS", "5.0").strip()
        return cls(
            base_url=base_url,
            server_key=server_key,
            http_key=http_key,
            timeout_seconds=float(timeout_raw),
        )


class NakamaRuntimeAdapter:
    """Real Nakama v2 HTTP / gRPC-Gateway runtime adapter implementing all ADR-0005 protocols.

    - Uses Nakama's native `/v2/account/authenticate/custom` (Basic server_key auth) and
      `/v2/session/logout` (Bearer token auth) for scoped session brokering and revocation.
    - Uses Nakama S2S RPC endpoints (`/v2/rpc/{rpc_id}?http_key=...&unwrap`) for match binding,
      transport-only projection fanout, non-authoritative tick signals, and presence tracking.
    - Enforces all ADR-0005 invariants locally before touching transport so Nakama never becomes
      a source of gameplay or identity authority.
    """

    def __init__(
        self,
        config: NakamaRuntimeConfig,
        *,
        http_client: httpx.Client | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._config = config
        self._base_url = config.base_url.rstrip("/")
        self._clock = clock
        self._owns_client = http_client is None
        self._client = (
            http_client
            if http_client is not None
            else httpx.Client(base_url=self._base_url, timeout=config.timeout_seconds)
        )
        basic_raw = f"{config.server_key}:".encode()
        self._server_basic_header = f"Basic {base64.b64encode(basic_raw).decode('ascii')}"

        # Operational state only (never business truth)
        self._identity_bindings: dict[UUID, NakamaIdentityBinding] = {}
        self._active_grants: dict[tuple[UUID, UUID], list[tuple[NakamaSessionGrant, str | None]]] = {}
        self._revoked_deep_sessions: set[UUID] = set()
        self._match_by_session: dict[UUID, MatchSessionBinding] = {}
        self._session_by_match: dict[str, UUID] = {}
        self._last_revision_by_match: dict[str, int] = {}
        self._last_tick_by_match: dict[str, int] = {}

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self._base_url}{path}"
        try:
            response = self._client.request(
                method,
                url,
                headers=headers,
                params=params,
                json=payload,
            )
        except httpx.HTTPError as error:
            raise NakamaTransportError(
                f"Nakama transport error on {path}: {error}",
                endpoint=path,
                status_code=None,
            ) from error

        if response.status_code >= 400:
            raise NakamaTransportError(
                f"Nakama returned HTTP {response.status_code} on {path}.",
                endpoint=path,
                status_code=response.status_code,
            )

        if not response.content:
            return {}
        try:
            parsed = response.json()
        except ValueError as error:
            raise NakamaTransportError(
                f"Nakama returned non-JSON body on {path}.",
                endpoint=path,
                status_code=response.status_code,
            ) from error
        return parsed if isinstance(parsed, dict) else {"data": parsed}

    def _call_s2s_rpc(self, rpc_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        path = f"/v2/rpc/{rpc_id}"
        return self._request_json(
            "POST",
            path,
            headers={"Content-Type": "application/json"},
            params={"http_key": self._config.http_key, "unwrap": ""},
            payload=payload,
        )

    # --- NakamaSessionBroker ---

    def exchange_session(
        self,
        deep_user_id: UUID,
        *,
        deep_session_id: UUID,
        request_id: UUID,
    ) -> NakamaSessionGrant:
        if deep_session_id in self._revoked_deep_sessions:
            raise NakamaSessionRevokedError(
                f"DEEP session {deep_session_id} has been revoked and cannot broker Nakama access."
            )

        now = self._clock()
        data = self._request_json(
            "POST",
            "/v2/account/authenticate/custom",
            headers={
                "Authorization": self._server_basic_header,
                "Content-Type": "application/json",
            },
            params={"create": "true"},
            payload={
                "id": f"deep:{deep_user_id}",
                "vars": {
                    "deep_user_id": str(deep_user_id),
                    "deep_session_id": str(deep_session_id),
                    "request_id": str(request_id),
                },
            },
        )
        token = str(data.get("token", "")).strip()
        if len(token) < 16:
            raise NakamaTransportError(
                "Nakama authenticate response omitted a valid scoped session token.",
                endpoint="/v2/account/authenticate/custom",
            )
        refresh_token_raw = data.get("refresh_token")
        refresh_token = str(refresh_token_raw) if isinstance(refresh_token_raw, str) else None

        claims = _decode_jwt_claims(token)
        uid_claim = claims.get("uid")
        try:
            nakama_user_id = (
                UUID(str(uid_claim))
                if uid_claim is not None
                else uuid5(NAMESPACE_URL, f"nakama-user:{deep_user_id}")
            )
        except ValueError:
            nakama_user_id = uuid5(NAMESPACE_URL, f"nakama-user:{deep_user_id}")

        exp_claim = claims.get("exp")
        if isinstance(exp_claim, (int, float)) and exp_claim > 0:
            expires_at = datetime.fromtimestamp(float(exp_claim), tz=UTC)
        else:
            expires_at = now + timedelta(seconds=self._config.session_ttl_seconds)

        binding = self._identity_bindings.get(deep_user_id)
        if binding is None or binding.nakama_user_id != nakama_user_id:
            binding = NakamaIdentityBinding(
                deep_user_id=deep_user_id,
                nakama_user_id=nakama_user_id,
                bound_at=now,
            )
            self._identity_bindings[deep_user_id] = binding

        nakama_session_id = uuid5(
            NAMESPACE_URL,
            f"nakama-session:{nakama_user_id}:{deep_session_id}:{request_id}",
        )
        grant = NakamaSessionGrant(
            deep_user_id=deep_user_id,
            deep_session_id=deep_session_id,
            nakama_user_id=nakama_user_id,
            nakama_session_id=nakama_session_id,
            scoped_token=token,
            issued_at=now,
            expires_at=expires_at,
            replaces_deep_auth=False,
        )
        self._active_grants.setdefault((deep_user_id, deep_session_id), []).append(
            (grant, refresh_token)
        )
        return grant

    def resolve_binding(self, deep_user_id: UUID) -> NakamaIdentityBinding | None:
        return self._identity_bindings.get(deep_user_id)

    def revoke_deep_session(self, deep_user_id: UUID, *, deep_session_id: UUID) -> int:
        self._revoked_deep_sessions.add(deep_session_id)
        grants = self._active_grants.pop((deep_user_id, deep_session_id), [])
        for grant, refresh_token in grants:
            logout_payload: dict[str, Any] = {"token": grant.scoped_token}
            if refresh_token is not None:
                logout_payload["refresh_token"] = refresh_token
            self._request_json(
                "POST",
                "/v2/session/logout",
                headers={
                    "Authorization": f"Bearer {grant.scoped_token}",
                    "Content-Type": "application/json",
                },
                payload=logout_payload,
            )
        if not grants:
            self._call_s2s_rpc(
                self._config.rpc_revoke_session,
                {
                    "deep_user_id": str(deep_user_id),
                    "deep_session_id": str(deep_session_id),
                },
            )
        return len(grants)

    # --- NakamaMatchAdapter ---

    def bind_match(self, deep_session_id: UUID, *, room_label: str) -> MatchSessionBinding:
        if deep_session_id in self._match_by_session:
            raise NakamaMatchBindingError(
                f"DEEP session {deep_session_id} is already bound to a Nakama match."
            )
        now = self._clock()
        response = self._call_s2s_rpc(
            self._config.rpc_bind_match,
            {
                "deep_session_id": str(deep_session_id),
                "room_label": room_label,
            },
        )
        match_id = str(response.get("match_id", "")).strip()
        if not match_id:
            raise NakamaTransportError(
                "Nakama bind_match RPC response omitted match_id.",
                endpoint=f"/v2/rpc/{self._config.rpc_bind_match}",
            )
        binding = MatchSessionBinding(
            deep_session_id=deep_session_id,
            match_id=match_id,
            room_label=room_label,
            bound_at=now,
        )
        self._match_by_session[deep_session_id] = binding
        self._session_by_match[match_id] = deep_session_id
        self._last_revision_by_match[match_id] = 0
        self._last_tick_by_match[match_id] = 0
        return binding

    def get_binding(self, deep_session_id: UUID) -> MatchSessionBinding | None:
        return self._match_by_session.get(deep_session_id)

    def emit_tick_signal(
        self,
        match_id: str,
        *,
        signal_sequence: int,
        emitted_at: datetime | None = None,
    ) -> TickScheduleSignal:
        deep_session_id = self._session_by_match.get(match_id)
        if deep_session_id is None:
            raise NakamaMatchBindingError(f"Nakama match {match_id} is not bound to a DEEP session.")

        timestamp = emitted_at if emitted_at is not None else self._clock()
        last_sequence = self._last_tick_by_match.get(match_id, 0)
        if signal_sequence <= last_sequence:
            return TickScheduleSignal(
                match_id=match_id,
                deep_session_id=deep_session_id,
                signal_sequence=signal_sequence,
                emitted_at=timestamp,
                accepted=False,
                duplicate_or_stale=True,
                authoritative=False,
            )

        self._call_s2s_rpc(
            self._config.rpc_emit_tick,
            {
                "match_id": match_id,
                "deep_session_id": str(deep_session_id),
                "signal_sequence": signal_sequence,
                "emitted_at": timestamp.isoformat(),
                "authoritative": False,
            },
        )
        self._last_tick_by_match[match_id] = signal_sequence
        return TickScheduleSignal(
            match_id=match_id,
            deep_session_id=deep_session_id,
            signal_sequence=signal_sequence,
            emitted_at=timestamp,
            accepted=True,
            duplicate_or_stale=False,
            authoritative=False,
        )

    def unbind_match(self, deep_session_id: UUID) -> None:
        binding = self._match_by_session.pop(deep_session_id, None)
        if binding is None:
            return
        self._call_s2s_rpc(
            self._config.rpc_unbind_match,
            {
                "deep_session_id": str(deep_session_id),
                "match_id": binding.match_id,
            },
        )
        self._session_by_match.pop(binding.match_id, None)
        self._last_revision_by_match.pop(binding.match_id, None)
        self._last_tick_by_match.pop(binding.match_id, None)

    # --- NakamaRealtimeAdapter ---

    def publish_projection(
        self,
        binding: MatchSessionBinding,
        envelope: RealtimeEnvelope,
    ) -> DeliveryReceipt:
        if binding.match_id not in self._session_by_match:
            raise NakamaMatchBindingError(
                f"Cannot publish projection to unbound match {binding.match_id}."
            )
        if envelope.deep_session_id != binding.deep_session_id:
            raise NakamaMatchBindingError(
                "RealtimeEnvelope.deep_session_id does not match the bound MatchSessionBinding."
            )

        last_revision = self._last_revision_by_match.get(binding.match_id, 0)
        if envelope.state_revision <= last_revision:
            raise NakamaRevisionOrderError(
                f"Projection revision {envelope.state_revision} is not greater than "
                f"last delivered revision {last_revision} for match {binding.match_id}."
            )

        self._call_s2s_rpc(
            self._config.rpc_publish_projection,
            {
                "match_id": binding.match_id,
                "event_id": str(envelope.event_id),
                "deep_session_id": str(envelope.deep_session_id),
                "message_type": envelope.message_type,
                "state_revision": envelope.state_revision,
                "timestamp": envelope.timestamp.isoformat(),
                "payload": envelope.payload,
            },
        )
        self._last_revision_by_match[binding.match_id] = envelope.state_revision
        return DeliveryReceipt(
            event_id=envelope.event_id,
            match_id=binding.match_id,
            state_revision=envelope.state_revision,
            delivered_at=self._clock(),
            committed_gameplay_result=False,
        )

    # --- NakamaPresenceAdapter ---

    def record_presence(
        self,
        binding: MatchSessionBinding,
        *,
        deep_user_id: UUID,
        state: PresenceState,
    ) -> PresenceSnapshot:
        if binding.match_id not in self._session_by_match:
            raise NakamaMatchBindingError(
                f"Cannot record presence for unbound match {binding.match_id}."
            )
        now = self._clock()
        identity = self._identity_bindings.get(deep_user_id)
        if identity is None:
            identity = NakamaIdentityBinding(
                deep_user_id=deep_user_id,
                nakama_user_id=uuid5(NAMESPACE_URL, f"nakama-user:{deep_user_id}"),
                bound_at=now,
            )
            self._identity_bindings[deep_user_id] = identity

        self._call_s2s_rpc(
            self._config.rpc_record_presence,
            {
                "match_id": binding.match_id,
                "deep_user_id": str(deep_user_id),
                "nakama_user_id": str(identity.nakama_user_id),
                "state": state.value,
                "observed_at": now.isoformat(),
            },
        )
        return PresenceSnapshot(
            match_id=binding.match_id,
            deep_user_id=deep_user_id,
            nakama_user_id=identity.nakama_user_id,
            state=state,
            observed_at=now,
        )

    def list_room_presence(self, match_id: str) -> tuple[PresenceSnapshot, ...]:
        response = self._call_s2s_rpc(
            self._config.rpc_list_presence,
            {"match_id": match_id},
        )
        raw_items = response.get("presences", [])
        if not isinstance(raw_items, list):
            return ()
        snapshots: list[PresenceSnapshot] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            snapshots.append(
                PresenceSnapshot(
                    match_id=str(item.get("match_id", match_id)),
                    deep_user_id=UUID(str(item["deep_user_id"])),
                    nakama_user_id=UUID(str(item["nakama_user_id"])),
                    state=PresenceState(str(item["state"])),
                    observed_at=datetime.fromisoformat(str(item["observed_at"])),
                )
            )
        return tuple(snapshots)
