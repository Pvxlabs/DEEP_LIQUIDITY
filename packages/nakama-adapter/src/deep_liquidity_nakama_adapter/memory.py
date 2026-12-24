from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from .contracts import (
    DeliveryReceipt,
    MatchSessionBinding,
    NakamaIdentityBinding,
    NakamaMatchBindingError,
    NakamaRevisionOrderError,
    NakamaSessionGrant,
    NakamaSessionRevokedError,
    PresenceSnapshot,
    PresenceState,
    RealtimeEnvelope,
    TickScheduleSignal,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class InMemoryNakamaAdapter:
    """Deterministic in-memory reference adapter implementing all four ADR-0005 protocols."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = _utc_now,
        session_ttl_seconds: int = 900,
    ) -> None:
        self._clock = clock
        self._session_ttl_seconds = max(60, session_ttl_seconds)
        self._identity_bindings: dict[UUID, NakamaIdentityBinding] = {}
        self._active_grants: dict[tuple[UUID, UUID], NakamaSessionGrant] = {}
        self._revoked_sessions: set[tuple[UUID, UUID]] = set()
        self._match_by_session: dict[UUID, MatchSessionBinding] = {}
        self._session_by_match: dict[str, UUID] = {}
        self._last_revision_by_session: dict[UUID, int] = {}
        self._delivered_envelopes: dict[UUID, list[RealtimeEnvelope]] = {}
        self._last_signal_seq_by_match: dict[str, int] = {}
        self._presence_by_match: dict[str, dict[UUID, PresenceSnapshot]] = {}

    # --- NakamaSessionBroker ---

    def exchange_session(
        self,
        deep_user_id: UUID,
        *,
        deep_session_id: UUID,
        request_id: UUID,
    ) -> NakamaSessionGrant:
        key = (deep_user_id, deep_session_id)
        if key in self._revoked_sessions:
            raise NakamaSessionRevokedError("DEEP session has been revoked.")

        now = self._clock()
        binding = self._identity_bindings.get(deep_user_id)
        if binding is None:
            binding = NakamaIdentityBinding(
                deep_user_id=deep_user_id,
                nakama_user_id=uuid5(NAMESPACE_URL, f"nakama:user:{deep_user_id}"),
                bound_at=now,
            )
            self._identity_bindings[deep_user_id] = binding

        nakama_session_id = uuid5(
            NAMESPACE_URL,
            f"nakama:session:{deep_user_id}:{deep_session_id}:{request_id}",
        )
        token_digest = sha256(
            f"nakama-scoped:{binding.nakama_user_id}:{nakama_session_id}".encode()
        ).hexdigest()
        grant = NakamaSessionGrant(
            deep_user_id=deep_user_id,
            deep_session_id=deep_session_id,
            nakama_user_id=binding.nakama_user_id,
            nakama_session_id=nakama_session_id,
            scoped_token=f"nk_{token_digest[:32]}",
            issued_at=now,
            expires_at=now + timedelta(seconds=self._session_ttl_seconds),
        )
        self._active_grants[key] = grant
        return grant

    def resolve_binding(self, deep_user_id: UUID) -> NakamaIdentityBinding | None:
        return self._identity_bindings.get(deep_user_id)

    def revoke_deep_session(self, deep_user_id: UUID, *, deep_session_id: UUID) -> int:
        key = (deep_user_id, deep_session_id)
        self._revoked_sessions.add(key)
        removed = self._active_grants.pop(key, None)
        return 1 if removed is not None else 0

    def is_grant_active(self, deep_user_id: UUID, *, deep_session_id: UUID) -> bool:
        key = (deep_user_id, deep_session_id)
        return key in self._active_grants and key not in self._revoked_sessions

    # --- NakamaMatchAdapter ---

    def bind_match(self, deep_session_id: UUID, *, room_label: str) -> MatchSessionBinding:
        if deep_session_id in self._match_by_session:
            raise NakamaMatchBindingError("DEEP session is already bound to a Nakama match.")
        now = self._clock()
        match_id = f"nk-match-{uuid5(NAMESPACE_URL, f'nakama:match:{deep_session_id}').hex[:16]}"
        binding = MatchSessionBinding(
            deep_session_id=deep_session_id,
            match_id=match_id,
            room_label=room_label.strip() or "solo",
            bound_at=now,
        )
        self._match_by_session[deep_session_id] = binding
        self._session_by_match[match_id] = deep_session_id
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
            raise NakamaMatchBindingError(f"Unknown Nakama match_id: {match_id}")
        last_seq = self._last_signal_seq_by_match.get(match_id, 0)
        duplicate_or_stale = signal_sequence <= last_seq
        if not duplicate_or_stale:
            self._last_signal_seq_by_match[match_id] = signal_sequence
        return TickScheduleSignal(
            match_id=match_id,
            deep_session_id=deep_session_id,
            signal_sequence=signal_sequence,
            emitted_at=emitted_at or self._clock(),
            accepted=not duplicate_or_stale,
            duplicate_or_stale=duplicate_or_stale,
        )

    def unbind_match(self, deep_session_id: UUID) -> None:
        binding = self._match_by_session.pop(deep_session_id, None)
        if binding is not None:
            self._session_by_match.pop(binding.match_id, None)
            self._presence_by_match.pop(binding.match_id, None)
            self._last_signal_seq_by_match.pop(binding.match_id, None)

    # --- NakamaRealtimeAdapter ---

    def publish_projection(
        self,
        binding: MatchSessionBinding,
        envelope: RealtimeEnvelope,
    ) -> DeliveryReceipt:
        if binding.deep_session_id != envelope.deep_session_id:
            raise NakamaMatchBindingError("Realtime envelope session does not match binding.")
        if self._match_by_session.get(binding.deep_session_id) != binding:
            raise NakamaMatchBindingError("Match binding is not active.")
        last_rev = self._last_revision_by_session.get(binding.deep_session_id, 0)
        if envelope.state_revision < last_rev:
            raise NakamaRevisionOrderError(
                f"Cannot publish stale revision {envelope.state_revision} after {last_rev}."
            )
        self._last_revision_by_session[binding.deep_session_id] = envelope.state_revision
        self._delivered_envelopes.setdefault(binding.deep_session_id, []).append(envelope)
        return DeliveryReceipt(
            event_id=envelope.event_id,
            match_id=binding.match_id,
            state_revision=envelope.state_revision,
            delivered_at=self._clock(),
        )

    def delivered_envelopes(self, deep_session_id: UUID) -> tuple[RealtimeEnvelope, ...]:
        return tuple(self._delivered_envelopes.get(deep_session_id, ()))

    # --- NakamaPresenceAdapter ---

    def record_presence(
        self,
        binding: MatchSessionBinding,
        *,
        deep_user_id: UUID,
        state: PresenceState,
    ) -> PresenceSnapshot:
        if self._match_by_session.get(binding.deep_session_id) != binding:
            raise NakamaMatchBindingError("Match binding is not active.")
        identity = self._identity_bindings.get(deep_user_id)
        nakama_user_id = (
            identity.nakama_user_id
            if identity is not None
            else uuid5(NAMESPACE_URL, f"nakama:user:{deep_user_id}")
        )
        snapshot = PresenceSnapshot(
            match_id=binding.match_id,
            deep_user_id=deep_user_id,
            nakama_user_id=nakama_user_id,
            state=state,
            observed_at=self._clock(),
        )
        self._presence_by_match.setdefault(binding.match_id, {})[deep_user_id] = snapshot
        return snapshot

    def list_room_presence(self, match_id: str) -> tuple[PresenceSnapshot, ...]:
        entries = self._presence_by_match.get(match_id, {})
        return tuple(entries.values())
