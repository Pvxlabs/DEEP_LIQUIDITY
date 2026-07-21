from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from starlette.websockets import WebSocketDisconnect

from deep_liquidity_backend.database import Database
from deep_liquidity_game_service.config import get_settings
from deep_liquidity_game_service.services.tick import process_game_tick

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"


def _configure_environment(
    monkeypatch: pytest.MonkeyPatch,
    *,
    database_url: str,
    user_id: UUID,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("GAME_SERVICE_DEVELOPMENT_USER_ID", str(user_id))
    monkeypatch.setenv("GAME_SERVICE_REALTIME_POLL_INTERVAL_MS", "50")
    get_settings.cache_clear()


def _insert_user(database_url: str, user_id: UUID) -> None:
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (id, email, username, password_hash, status)
                    VALUES (:id, :email, :username, :password_hash, :status)
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id.hex}@example.com",
                    "username": f"user_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                    "status": "active",
                },
            )
    finally:
        engine.dispose()


@pytest.fixture
def realtime_client(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> Generator[tuple[TestClient, str, UUID], None, None]:
    user_id = uuid4()
    _configure_environment(monkeypatch, database_url=database_url, user_id=user_id)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    _insert_user(database_url, user_id)

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, database_url, user_id

    app.state.database.dispose()
    get_settings.cache_clear()


def _create_session(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/game/session",
        json={"symbol": "btc-usdt", "mode": "breach"},
    )
    assert response.status_code == 201
    return response.json()


def _authenticate_and_subscribe(websocket: object, session_id: str) -> dict[str, object]:
    websocket.send_json({"type": "AUTHENTICATE"})
    assert websocket.receive_json() == {"type": "AUTHENTICATED"}
    websocket.send_json({"type": "SUBSCRIBE_SESSION", "session_id": session_id})
    return websocket.receive_json()


@pytest.mark.integration
def test_websocket_streams_authoritative_state_and_new_boss_events(
    realtime_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = realtime_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])

    with client.websocket_connect(f"/api/v1/game/{session_id}/stream") as websocket:
        initial_state = _authenticate_and_subscribe(websocket, str(session_id))
        assert initial_state == {
            "type": "STATE_UPDATE",
            "session_id": str(session_id),
            "revision": 1,
            "state": {
                "player_hp": 100,
                "boss_hp": 100,
                "battle_state": "ACTIVE",
                "status": "RUNNING",
            },
        }

        database = Database(database_url)
        try:
            with database.session() as database_session:
                state_updates = []
                for expected_revision in range(2, 6):
                    process_game_tick(database_session, session_id=session_id)
                    state_update = websocket.receive_json()
                    assert state_update["type"] == "STATE_UPDATE"
                    assert state_update["revision"] == expected_revision
                    state_updates.append(state_update)
                boss_event = websocket.receive_json()
        finally:
            database.dispose()

    assert [message["revision"] for message in state_updates] == [2, 3, 4, 5]
    assert [message["revision"] for message in state_updates] == sorted(
        {message["revision"] for message in state_updates}
    )
    state_update = next(message for message in state_updates if message["revision"] == 5)

    assert state_update["state"] == {
        "player_hp": 100,
        "boss_hp": 100,
        "battle_state": "ACTIVE",
        "status": "RUNNING",
    }
    assert boss_event["type"] == "BOSS_EVENT"
    assert boss_event["session_id"] == str(session_id)
    assert boss_event["event_type"] == "LIQUIDITY_SPIKE"
    assert boss_event["tick_number"] == 4
    assert boss_event["state_revision"] == 5


@pytest.mark.integration
def test_websocket_rejects_malformed_and_mismatched_subscription(
    realtime_client: tuple[TestClient, str, UUID],
) -> None:
    client, _, _ = realtime_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])

    with client.websocket_connect(f"/api/v1/game/{session_id}/stream") as websocket:
        websocket.send_json({"type": "AUTHENTICATE"})
        assert websocket.receive_json() == {"type": "AUTHENTICATED"}
        websocket.send_json({"type": "SUBSCRIBE_SESSION", "session_id": str(uuid4())})
        assert websocket.receive_json() == {
            "type": "ERROR",
            "code": "SESSION_MISMATCH",
            "message": "Subscribed session does not match the stream route.",
        }

    with client.websocket_connect(f"/api/v1/game/{session_id}/stream") as websocket:
        websocket.send_json({"type": "UNKNOWN"})
        assert websocket.receive_json() == {
            "type": "ERROR",
            "code": "MALFORMED_MESSAGE",
            "message": "Realtime message is not valid.",
        }


@pytest.mark.integration
def test_websocket_requires_api_gateway_context_outside_local_development(
    monkeypatch: pytest.MonkeyPatch,
    realtime_client: tuple[TestClient, str, UUID],
) -> None:
    _, database_url, _ = realtime_client
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.delenv("GAME_SERVICE_DEVELOPMENT_USER_ID", raising=False)
    get_settings.cache_clear()

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            with pytest.raises(WebSocketDisconnect) as error:
                with client.websocket_connect(f"/api/v1/game/{uuid4()}/stream"):
                    pass
        assert error.value.code == 1008
    finally:
        app.state.database.dispose()
        get_settings.cache_clear()
