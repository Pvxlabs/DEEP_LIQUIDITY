from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from uuid import UUID, uuid4

from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    TRUSTED_INTERNAL_CONTEXT_HEADER,
    issue_trusted_internal_context,
    issue_trusted_request_context,
)
from deep_liquidity_nakama_adapter import (
    NakamaRuntimeAdapter,
    NakamaRuntimeConfig,
    NakamaSessionRevokedError,
    PresenceState,
    RealtimeEnvelope,
)
from fastapi.testclient import TestClient
from deep_liquidity_backend.database import Base
from sqlalchemy import Column, Table, Uuid, create_engine, text

from deep_liquidity_game_service.config import get_settings

SIGNING_KEY = "live-nakama-smoke-test-signing-key-32chars"


def _build_base_url() -> str:
    host = os.environ.get("NAKAMA_HOST", "127.0.0.1")
    port = os.environ.get("NAKAMA_PORT", "7350")
    scheme = "http"
    return f"{scheme}://{host}:{port}"


def _build_pg_url() -> str:
    scheme = "postgresql+psycopg"
    host = os.environ.get("DEEP_PG_HOST", "127.0.0.1")
    port = os.environ.get("DEEP_PG_PORT", "54329")
    user = os.environ.get("DEEP_PG_USER", "deep_liquidity")
    password = os.environ.get("DEEP_PG_PASSWORD", "change-this-local-password")
    db = os.environ.get("DEEP_PG_DB", "deep_liquidity")
    return f"{scheme}://{user}:{password}@{host}:{port}/{db}"


def verify_direct_runtime_adapter(base_url: str) -> None:
    print("[Phase 1] Direct NakamaRuntimeAdapter live room smoke test")
    cfg = NakamaRuntimeConfig(
        base_url=base_url,
        server_key=os.environ.get("NAKAMA_SERVER_KEY", "defaultkey"),
        http_key=os.environ.get("NAKAMA_HTTP_KEY", "defaulthttpkey"),
        timeout_seconds=10.0,
    )
    adapter = NakamaRuntimeAdapter(cfg)
    try:
        user_id = uuid4()
        deep_session_id = uuid4()
        game_session_id = uuid4()

        # 1. Exchange DEEP session -> real Nakama JWT
        grant = adapter.exchange_session(
            user_id,
            deep_session_id=deep_session_id,
            request_id=uuid4(),
        )
        assert grant.replaces_deep_auth is False
        assert grant.scoped_token and "." in grant.scoped_token
        assert grant.nakama_user_id
        print(
            f"  1. exchange_session OK: nakama_user_id={grant.nakama_user_id} "
            f"replaces_deep_auth={grant.replaces_deep_auth}"
        )

        # 2. Bind match -> real <uuid>.nakama-p620 match
        binding = adapter.bind_match(game_session_id, room_label="BTC-USDT:BREACH")
        assert binding.deep_session_id == game_session_id
        assert ".nakama-p620" in binding.match_id
        print(f"  2. bind_match OK: match_id={binding.match_id} room_label={binding.room_label}")

        # 3. Publish projection (non-authoritative)
        receipt = adapter.publish_projection(
            binding,
            RealtimeEnvelope(
                event_id=uuid4(),
                deep_session_id=game_session_id,
                message_type="STATE_UPDATE",
                state_revision=1,
                timestamp=datetime.now(timezone.utc),
                payload={"boss_hp": 9250, "market_regime": "IMPULSE_UP"},
            ),
        )
        assert receipt.committed_gameplay_result is False
        assert receipt.match_id == binding.match_id
        assert receipt.state_revision == 1
        print(
            f"  3. publish_projection OK: rev={receipt.state_revision} "
            f"committed_gameplay_result={receipt.committed_gameplay_result}"
        )

        # 4. Emit tick signal (fresh + idempotent duplicate)
        r1 = adapter.emit_tick_signal(binding.match_id, signal_sequence=42)
        r2 = adapter.emit_tick_signal(binding.match_id, signal_sequence=42)
        assert r1.authoritative is False and r1.accepted is True and r1.duplicate_or_stale is False
        assert r2.authoritative is False and r2.accepted is False and r2.duplicate_or_stale is True
        print(
            f"  4. emit_tick_signal OK: seq={r1.signal_sequence} "
            f"first_accepted={r1.accepted} second_dup={r2.duplicate_or_stale} "
            f"authoritative={r1.authoritative}"
        )

        # 5. Presence lifecycle (CONNECTED -> RECONNECTING -> DISCONNECTED)
        p_on = adapter.record_presence(binding, deep_user_id=user_id, state=PresenceState.CONNECTED)
        assert p_on.state is PresenceState.CONNECTED
        listed = adapter.list_room_presence(binding.match_id)
        assert len(listed) == 1 and listed[0].state is PresenceState.CONNECTED
        adapter.record_presence(binding, deep_user_id=user_id, state=PresenceState.DISCONNECTED)
        listed_after = adapter.list_room_presence(binding.match_id)
        assert len(listed_after) == 1 and listed_after[0].state is PresenceState.DISCONNECTED
        print(
            f"  5. presence lifecycle OK: match_id={binding.match_id} "
            f"final_state={listed_after[0].state.value}"
        )

        # 6. Unbind match
        adapter.unbind_match(game_session_id)
        assert adapter.get_binding(game_session_id) is None
        print(f"  6. unbind_match OK: session_id={game_session_id}")

        # 7. Revoke session + post-revocation rejection
        revoked_count = adapter.revoke_deep_session(user_id, deep_session_id=deep_session_id)
        assert revoked_count >= 1
        try:
            adapter.exchange_session(user_id, deep_session_id=deep_session_id, request_id=uuid4())
            raise AssertionError("Expected NakamaSessionRevokedError after revocation")
        except NakamaSessionRevokedError:
            pass
        print(
            f"  7. revoke_deep_session OK: revoked_count={revoked_count} "
            f"and re-exchange rejected"
        )
    finally:
        adapter.close()


def verify_game_service_with_live_nakama(base_url: str, admin_pg_url: str) -> None:
    print("[Phase 2] services/game-service end-to-end with live NakamaRuntimeAdapter")
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.engine import make_url

    repo_root = Path(__file__).resolve().parents[1]
    migrations_cfg = repo_root / "packages/backend-foundation/alembic.ini"
    temp_db = f"deep_nakama_smoke_{uuid4().hex[:10]}"
    admin_url = make_url(admin_pg_url)
    test_url = admin_url.set(database=temp_db).render_as_string(hide_password=False)

    admin_engine = create_engine(admin_pg_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{temp_db}"'))
    finally:
        admin_engine.dispose()

    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = test_url
    os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/15"
    os.environ["TRUSTED_CONTEXT_SIGNING_KEY"] = SIGNING_KEY
    os.environ["GAME_SERVICE_NAKAMA_ENABLED"] = "true"
    os.environ["GAME_SERVICE_NAKAMA_MODE"] = "runtime"
    os.environ["NAKAMA_BASE_URL"] = base_url
    os.environ["NAKAMA_SERVER_KEY"] = os.environ.get("NAKAMA_SERVER_KEY", "defaultkey")
    os.environ["NAKAMA_HTTP_KEY"] = os.environ.get("NAKAMA_HTTP_KEY", "defaulthttpkey")
    os.environ["NAKAMA_TIMEOUT_SECONDS"] = "10.0"
    get_settings.cache_clear()

    try:
        command.upgrade(Config(str(migrations_cfg)), "head")
        user_id = uuid4()
        engine = create_engine(test_url)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO users (id, email, username, password_hash, status)
                        VALUES (:id, :email, :username, :password_hash, 'active')
                        """
                    ),
                    {
                        "id": user_id,
                        "email": f"nakama_live_{user_id.hex[:12]}@example.com",
                        "username": f"nk_live_{user_id.hex[:16]}",
                        "password_hash": "live-smoke-hash",
                    },
                )
        finally:
            engine.dispose()

        if "users" not in Base.metadata.tables:
            Table("users", Base.metadata, Column("id", Uuid(as_uuid=True), primary_key=True))
        from deep_liquidity_game_service.main import create_app

        app = create_app()
        assert isinstance(app.state.nakama_adapter, NakamaRuntimeAdapter)
        adapter: NakamaRuntimeAdapter = app.state.nakama_adapter

        user_token = issue_trusted_request_context(
            signing_key=SIGNING_KEY,
            user_id=user_id,
            request_id=uuid4(),
            service_context="game-service",
            ttl_seconds=60,
        )
        internal_token = issue_trusted_internal_context(
            signing_key=SIGNING_KEY,
            caller="nakama-live-smoke",
            request_id=uuid4(),
            service_context="game-service",
            ttl_seconds=60,
        )

        with TestClient(app) as client:
            created = client.post(
                "/api/v1/game/session",
                json={"symbol": "BTC-USDT", "mode": "BREACH"},
                headers={TRUSTED_CONTEXT_HEADER: user_token},
            )
            assert created.status_code == 201, created.text
            session_id = UUID(created.json()["session_id"])

            binding = adapter.get_binding(session_id)
            assert binding is not None
            assert binding.room_label == "BTC-USDT:BREACH"
            assert ".nakama-p620" in binding.match_id
            print(
                f"  1. POST /api/v1/game/session OK: session_id={session_id} -> "
                f"real Nakama match_id={binding.match_id}"
            )

            with client.websocket_connect(
                f"/api/v1/game/{session_id}/stream",
                headers={TRUSTED_CONTEXT_HEADER: user_token},
            ) as ws:
                ws.send_json({"type": "AUTHENTICATE"})
                assert ws.receive_json() == {"type": "AUTHENTICATED"}
                ws.send_json({"type": "SUBSCRIBE_SESSION", "session_id": str(session_id)})
                state_msg = ws.receive_json()
                assert state_msg["type"] == "STATE_UPDATE"

                presences = adapter.list_room_presence(binding.match_id)
                assert len(presences) == 1
                assert presences[0].state is PresenceState.CONNECTED
                print(
                    f"  2. WS /stream CONNECTED & STATE_UPDATE projection OK: "
                    f"presence={presences[0].state.value} deep_user_id={presences[0].deep_user_id}"
                )

            presences_after = adapter.list_room_presence(binding.match_id)
            assert len(presences_after) == 1
            assert presences_after[0].state is PresenceState.DISCONNECTED
            print(
                f"  3. WS disconnect presence update OK: presence={presences_after[0].state.value}"
            )

            completed = client.post(
                f"/internal/game/session/{session_id}/complete",
                json={"result": {"outcome": "victory"}},
                headers={TRUSTED_INTERNAL_CONTEXT_HEADER: internal_token},
            )
            assert completed.status_code == 200, completed.text
            assert adapter.get_binding(session_id) is None
            print(f"  4. POST /internal/game/session/{session_id}/complete -> Nakama match unbound OK")
    finally:
        get_settings.cache_clear()
        admin_engine = create_engine(admin_pg_url, isolation_level="AUTOCOMMIT")
        try:
            with admin_engine.connect() as conn:
                conn.execute(
                    text(
                        """
                        SELECT pg_terminate_backend(pid)
                        FROM pg_stat_activity
                        WHERE datname = :db AND pid <> pg_backend_pid()
                        """
                    ),
                    {"db": temp_db},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
        finally:
            admin_engine.dispose()



def verify_api_gateway_with_live_nakama(base_url: str, admin_pg_url: str) -> None:
    print("[Phase 3] services/api-gateway live Nakama proxy (exchange -> bind -> query -> revoke)")
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.engine import make_url

    from deep_liquidity_api_gateway.config import get_settings as get_gateway_settings
    from deep_liquidity_auth_service.config import get_settings as get_auth_settings
    from deep_liquidity_paper_trading_service.config import get_settings as get_paper_settings
    from deep_liquidity_ranking_service.config import get_settings as get_ranking_settings

    repo_root = Path(__file__).resolve().parents[1]
    migrations_cfg = repo_root / "packages/backend-foundation/alembic.ini"
    temp_db = f"deep_gw_live_{uuid4().hex[:10]}"
    admin_url = make_url(admin_pg_url)
    test_url = admin_url.set(database=temp_db).render_as_string(hide_password=False)

    admin_engine = create_engine(admin_pg_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{temp_db}"'))
    finally:
        admin_engine.dispose()

    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = test_url
    os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/15"
    os.environ["JWT_SECRET_KEY"] = "live-gateway-nakama-jwt-secret-32chars"
    os.environ["TRUSTED_CONTEXT_SIGNING_KEY"] = SIGNING_KEY
    os.environ["API_GATEWAY_NAKAMA_ENABLED"] = "true"
    os.environ["API_GATEWAY_NAKAMA_MODE"] = "runtime"
    os.environ["NAKAMA_BASE_URL"] = base_url
    os.environ["NAKAMA_SERVER_KEY"] = os.environ.get("NAKAMA_SERVER_KEY", "defaultkey")
    os.environ["NAKAMA_HTTP_KEY"] = os.environ.get("NAKAMA_HTTP_KEY", "defaulthttpkey")
    os.environ["NAKAMA_TIMEOUT_SECONDS"] = "10.0"

    def _clear_all() -> None:
        get_settings.cache_clear()
        get_gateway_settings.cache_clear()
        get_auth_settings.cache_clear()
        get_paper_settings.cache_clear()
        get_ranking_settings.cache_clear()

    _clear_all()
    try:
        command.upgrade(Config(str(migrations_cfg)), "head")
        from deep_liquidity_api_gateway.main import create_app as create_gateway_app

        app = create_gateway_app()
        assert isinstance(app.state.nakama_adapter, NakamaRuntimeAdapter)

        with TestClient(app) as client:
            suffix = uuid4().hex[:8]
            email = f"gw_live_{suffix}@example.com"
            username = f"gwlive_{suffix}"
            password = "StrongPassword123!"
            reg = client.post(
                "/auth/register",
                json={"email": email, "username": username, "password": password},
            )
            assert reg.status_code == 201, reg.text
            login = client.post(
                "/auth/login",
                json={"email": email, "password": password},
            )
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            exchanged = client.post("/api/v1/realtime/nakama/session", headers=headers)
            assert exchanged.status_code == 200, exchanged.text
            grant = exchanged.json()
            assert grant["replaces_deep_auth"] is False
            assert "." in grant["scoped_token"]
            assert grant["transport_base_url"] == base_url
            print(
                f"  1. POST /api/v1/realtime/nakama/session OK: "
                f"nakama_user_id={grant['nakama_user_id']} replaces_deep_auth=False"
            )

            created = client.post(
                "/api/v1/game/session",
                json={"symbol": "BTC-USDT", "mode": "BREACH"},
                headers=headers,
            )
            assert created.status_code == 201, created.text
            game_session_id = created.json()["session_id"]

            binding_resp = client.get(
                f"/api/v1/realtime/nakama/sessions/{game_session_id}/binding",
                headers=headers,
            )
            assert binding_resp.status_code == 200, binding_resp.text
            binding = binding_resp.json()
            assert ".nakama-p620" in binding["match_id"]
            print(
                f"  2. GET /api/v1/realtime/nakama/sessions/{game_session_id}/binding OK: "
                f"match_id={binding['match_id']} room_label={binding['room_label']}"
            )

            revoked = client.delete("/api/v1/realtime/nakama/session", headers=headers)
            assert revoked.status_code == 200, revoked.text
            assert revoked.json()["revoked"] is True
            assert revoked.json()["revoked_count"] >= 1

            re_exch = client.post("/api/v1/realtime/nakama/session", headers=headers)
            assert re_exch.status_code == 401
            print(
                f"  3. DELETE /api/v1/realtime/nakama/session OK: "
                f"revoked_count={revoked.json()['revoked_count']} and re-exchange rejected (401)"
            )
    finally:
        _clear_all()
        admin_engine = create_engine(admin_pg_url, isolation_level="AUTOCOMMIT")
        try:
            with admin_engine.connect() as conn:
                conn.execute(
                    text(
                        """
                        SELECT pg_terminate_backend(pid)
                        FROM pg_stat_activity
                        WHERE datname = :db AND pid <> pg_backend_pid()
                        """
                    ),
                    {"db": temp_db},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
        finally:
            admin_engine.dispose()


def main() -> int:
    base_url = _build_base_url()
    pg_url = _build_pg_url()
    verify_direct_runtime_adapter(base_url)
    verify_game_service_with_live_nakama(base_url, pg_url)
    verify_api_gateway_with_live_nakama(base_url, pg_url)
    print("ALL LIVE NAKAMA ROOM INTEGRATION CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
