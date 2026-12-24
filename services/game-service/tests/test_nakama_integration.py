from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    TRUSTED_INTERNAL_CONTEXT_HEADER,
    issue_trusted_internal_context,
    issue_trusted_request_context,
)
from deep_liquidity_nakama_adapter import InMemoryNakamaAdapter, PresenceState
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from deep_liquidity_game_service.config import get_settings

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
SIGNING_KEY = "game-service-nakama-test-signing-key-32chars"


def _insert_user(database_url: str) -> UUID:
    user_id = uuid4()
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (id, email, username, password_hash, status)
                    VALUES (:id, :email, :username, :password_hash, 'active')
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id.hex}@example.com",
                    "username": f"nk_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                },
            )
    finally:
        engine.dispose()
    return user_id


@pytest.mark.integration
def test_game_service_optional_nakama_toggle_binds_streams_and_unbinds(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", SIGNING_KEY)
    monkeypatch.setenv("GAME_SERVICE_NAKAMA_ENABLED", "true")
    monkeypatch.setenv("GAME_SERVICE_NAKAMA_MODE", "memory")
    get_settings.cache_clear()

    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    user_id = _insert_user(database_url)

    try:
        _run_nakama_toggle_check(database_url, user_id)
    finally:
        get_settings.cache_clear()


def _run_nakama_toggle_check(database_url: str, user_id: UUID) -> None:
    from deep_liquidity_game_service.main import create_app

    app = create_app()
    assert isinstance(app.state.nakama_adapter, InMemoryNakamaAdapter)
    adapter: InMemoryNakamaAdapter = app.state.nakama_adapter

    user_token = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=user_id,
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
    )
    internal_token = issue_trusted_internal_context(
        signing_key=SIGNING_KEY,
        caller="test-orchestrator",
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
            assert len(adapter.delivered_envelopes(session_id)) == 1

        # After disconnect, presence transitions to DISCONNECTED
        presences_after = adapter.list_room_presence(binding.match_id)
        assert presences_after[0].state is PresenceState.DISCONNECTED

        completed = client.post(
            f"/internal/game/session/{session_id}/complete",
            json={"result": {"outcome": "victory"}},
            headers={TRUSTED_INTERNAL_CONTEXT_HEADER: internal_token},
        )
        assert completed.status_code == 200, completed.text
        assert adapter.get_binding(session_id) is None

    get_settings.cache_clear()
