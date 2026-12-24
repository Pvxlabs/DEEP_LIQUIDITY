from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from deep_liquidity_nakama_adapter import (
    NakamaMatchAdapter,
    NakamaMatchBindingError,
    NakamaPresenceAdapter,
    NakamaRealtimeAdapter,
    NakamaRevisionOrderError,
    NakamaRuntimeAdapter,
    NakamaRuntimeConfig,
    NakamaSessionBroker,
    NakamaSessionRevokedError,
    NakamaTransportError,
    PresenceState,
    RealtimeEnvelope,
)

BASE_TIME = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)
TEST_SCHEME = "http"
TEST_BASE_URL = f"{TEST_SCHEME}://nakama.internal:7350"
LOCAL_BASE_URL = f"{TEST_SCHEME}://127.0.0.1:7350"


def _make_fake_nakama_jwt(nakama_uid: UUID, exp_ts: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(
            json.dumps({"uid": str(nakama_uid), "exp": exp_ts}).encode("utf-8")
        )
        .decode()
        .rstrip("=")
    )
    return f"{header}.{payload}.fake-signature-segment"


def _config() -> NakamaRuntimeConfig:
    return NakamaRuntimeConfig(
        base_url=TEST_BASE_URL,
        server_key="defaultkey",
        http_key="defaulthttpkey",
        timeout_seconds=3.0,
    )


def test_runtime_adapter_satisfies_all_adr0005_protocols() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={}))
    with NakamaRuntimeAdapter(
        _config(), http_client=httpx.Client(transport=transport), clock=lambda: BASE_TIME
    ) as adapter:
        assert isinstance(adapter, NakamaSessionBroker)
        assert isinstance(adapter, NakamaRealtimeAdapter)
        assert isinstance(adapter, NakamaMatchAdapter)
        assert isinstance(adapter, NakamaPresenceAdapter)


def test_runtime_session_exchange_and_revocation_wire_protocol() -> None:
    nakama_uid = uuid4()
    exp_ts = int((BASE_TIME + timedelta(hours=1)).timestamp())
    jwt_token = _make_fake_nakama_jwt(nakama_uid, exp_ts)
    recorded: list[tuple[str, str, dict[str, str], dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        recorded.append(
            (
                request.method,
                str(request.url.path),
                {k.lower(): v for k, v in request.headers.items()},
                body,
            )
        )
        if request.url.path == "/v2/account/authenticate/custom":
            assert request.url.params.get("create") == "true"
            return httpx.Response(
                200,
                json={"token": jwt_token, "refresh_token": "refresh-token-value"},
            )
        if request.url.path == "/v2/session/logout":
            return httpx.Response(200, json={})
        return httpx.Response(404)

    deep_user_id = uuid4()
    deep_session_id = uuid4()
    request_id = uuid4()

    with NakamaRuntimeAdapter(
        _config(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        clock=lambda: BASE_TIME,
    ) as adapter:
        grant = adapter.exchange_session(
            deep_user_id,
            deep_session_id=deep_session_id,
            request_id=request_id,
        )
        assert grant.deep_user_id == deep_user_id
        assert grant.nakama_user_id == nakama_uid
        assert grant.scoped_token == jwt_token
        assert grant.replaces_deep_auth is False
        assert adapter.resolve_binding(deep_user_id) is not None

        revoked = adapter.revoke_deep_session(deep_user_id, deep_session_id=deep_session_id)
        assert revoked == 1

        with pytest.raises(NakamaSessionRevokedError):
            adapter.exchange_session(
                deep_user_id,
                deep_session_id=deep_session_id,
                request_id=uuid4(),
            )

    assert len(recorded) == 2
    assert recorded[0][1] == "/v2/account/authenticate/custom"
    assert recorded[0][2]["authorization"].startswith("Basic ")
    assert recorded[0][3]["id"] == f"deep:{deep_user_id}"

    assert recorded[1][1] == "/v2/session/logout"
    assert recorded[1][2]["authorization"] == f"Bearer {jwt_token}"
    assert recorded[1][3]["refresh_token"] == "refresh-token-value"


def test_runtime_match_realtime_tick_and_presence_rpc_lifecycle() -> None:
    rpc_calls: list[tuple[str, dict[str, Any]]] = []
    presences_store: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("http_key") == "defaulthttpkey"
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        rpc_calls.append((request.url.path, body))
        if request.url.path == "/v2/rpc/deep_bind_match":
            return httpx.Response(200, json={"match_id": "nakama-match-42.node1"})
        if request.url.path == "/v2/rpc/deep_publish_projection":
            return httpx.Response(200, json={"delivered": True})
        if request.url.path == "/v2/rpc/deep_emit_tick":
            return httpx.Response(200, json={"scheduled": True})
        if request.url.path == "/v2/rpc/deep_record_presence":
            presences_store.append(body)
            return httpx.Response(200, json={"ok": True})
        if request.url.path == "/v2/rpc/deep_list_presence":
            return httpx.Response(200, json={"presences": presences_store})
        if request.url.path == "/v2/rpc/deep_unbind_match":
            return httpx.Response(200, json={"unbound": True})
        return httpx.Response(404)

    deep_session_id = uuid4()
    deep_user_id = uuid4()

    with NakamaRuntimeAdapter(
        _config(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        clock=lambda: BASE_TIME,
    ) as adapter:
        binding = adapter.bind_match(deep_session_id, room_label="BTC-USDT:BREACH")
        assert binding.match_id == "nakama-match-42.node1"
        assert adapter.get_binding(deep_session_id) == binding

        with pytest.raises(NakamaMatchBindingError):
            adapter.bind_match(deep_session_id, room_label="duplicate")

        env1 = RealtimeEnvelope(
            event_id=uuid4(),
            deep_session_id=deep_session_id,
            message_type="STATE_UPDATE",
            state_revision=1,
            timestamp=BASE_TIME,
            payload={"boss_hp": 100},
        )
        receipt = adapter.publish_projection(binding, env1)
        assert receipt.committed_gameplay_result is False
        assert receipt.state_revision == 1

        # Stale revision blocked locally before hitting Nakama
        with pytest.raises(NakamaRevisionOrderError):
            adapter.publish_projection(binding, env1)

        # Fresh tick forwarded; duplicate/stale tick absorbed idempotently without RPC
        sig1 = adapter.emit_tick_signal(binding.match_id, signal_sequence=1)
        sig_dup = adapter.emit_tick_signal(binding.match_id, signal_sequence=1)
        assert sig1.accepted is True and sig1.authoritative is False
        assert sig_dup.accepted is False and sig_dup.duplicate_or_stale is True
        assert sig_dup.authoritative is False

        # Presence roundtrip
        snap = adapter.record_presence(
            binding, deep_user_id=deep_user_id, state=PresenceState.CONNECTED
        )
        listed = adapter.list_room_presence(binding.match_id)
        assert len(listed) == 1
        assert listed[0].deep_user_id == snap.deep_user_id
        assert listed[0].state is PresenceState.CONNECTED

        adapter.unbind_match(deep_session_id)
        assert adapter.get_binding(deep_session_id) is None

    tick_rpcs = [c for c in rpc_calls if c[0] == "/v2/rpc/deep_emit_tick"]
    assert len(tick_rpcs) == 1


def test_runtime_transport_error_and_env_config() -> None:
    cfg = NakamaRuntimeConfig.from_env(
        {
            "NAKAMA_BASE_URL": LOCAL_BASE_URL,
            "NAKAMA_SERVER_KEY": "srv-key",
            "NAKAMA_HTTP_KEY": "http-key",
            "NAKAMA_TIMEOUT_SECONDS": "2.5",
        }
    )
    assert cfg.base_url == LOCAL_BASE_URL
    assert cfg.timeout_seconds == 2.5

    transport = httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable"))
    with NakamaRuntimeAdapter(cfg, http_client=httpx.Client(transport=transport)) as adapter:
        with pytest.raises(NakamaTransportError) as exc_info:
            adapter.bind_match(uuid4(), room_label="BTC-USDT:BREACH")
        assert exc_info.value.status_code == 503
        assert exc_info.value.endpoint == "/v2/rpc/deep_bind_match"
