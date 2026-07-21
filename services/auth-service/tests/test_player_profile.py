from __future__ import annotations

from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.config import get_settings
from deep_liquidity_auth_service.models import AuditLog, User, UserProfile

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-secret-for-player-profile-integration")
    get_settings.cache_clear()


@pytest.fixture
def profile_client(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> Generator[tuple[TestClient, str], None, None]:
    _configure_environment(monkeypatch, database_url)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")

    from deep_liquidity_auth_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, database_url

    app.state.database.dispose()
    get_settings.cache_clear()


def _registration_payload(**overrides: Any) -> dict[str, str]:
    payload = {
        "email": "pilot@example.com",
        "username": "pilot_user",
        "password": "SecurePilot123",
    }
    payload.update(overrides)
    return payload


def _authenticated_headers(client: TestClient) -> dict[str, str]:
    assert client.post("/auth/register", json=_registration_payload()).status_code == 201
    login_response = client.post(
        "/auth/login",
        json={"email": "pilot@example.com", "password": "SecurePilot123"},
    )
    assert login_response.status_code == 200
    return {"authorization": f"Bearer {login_response.json()['access_token']}"}


@pytest.mark.integration
def test_profile_is_initialized_during_registration(
    profile_client: tuple[TestClient, str],
) -> None:
    client, database_url = profile_client
    registration_response = client.post("/auth/register", json=_registration_payload())

    assert registration_response.status_code == 201
    user_id = UUID(registration_response.json()["user_id"])
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            user = session.get(User, user_id)
            assert user is not None
            profile = session.get(UserProfile, user.id)
            event_types = list(
                session.scalars(select(AuditLog.event_type).where(AuditLog.user_id == user.id))
            )

            assert profile is not None
            assert profile.display_name == user.username
            assert profile.avatar_url is None
            assert (profile.level, profile.xp) == (1, 0)
            assert "PLAYER_PROFILE_CREATED" in event_types
    finally:
        engine.dispose()


@pytest.mark.integration
def test_authenticated_user_can_retrieve_player_profile(
    profile_client: tuple[TestClient, str],
) -> None:
    client, _ = profile_client
    headers = _authenticated_headers(client)

    response = client.get("/api/v1/user/profile", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "username": "pilot_user",
        "display_name": "pilot_user",
        "avatar": None,
        "level": 1,
        "xp": 0,
        "ranking": None,
        "achievements": [],
        "statistics": {},
    }


@pytest.mark.integration
def test_authenticated_user_can_update_only_editable_profile_fields(
    profile_client: tuple[TestClient, str],
) -> None:
    client, database_url = profile_client
    headers = _authenticated_headers(client)

    response = client.patch(
        "/api/v1/user/profile",
        headers=headers,
        json={
            "display_name": "Chart Pilot",
            "avatar_url": "https://cdn.example.com/avatars/pilot.png",
        },
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Chart Pilot"
    assert response.json()["avatar"] == "https://cdn.example.com/avatars/pilot.png"
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            user = session.scalar(select(User).where(User.email == "pilot@example.com"))
            assert user is not None
            profile = session.get(UserProfile, user.id)
            updated_events = list(
                session.scalars(
                    select(AuditLog)
                    .where(AuditLog.user_id == user.id)
                    .where(AuditLog.event_type == "PLAYER_PROFILE_UPDATED")
                )
            )

            assert profile is not None
            assert profile.display_name == "Chart Pilot"
            assert profile.avatar_url == "https://cdn.example.com/avatars/pilot.png"
            assert len(updated_events) == 1
            assert updated_events[0].event_metadata == {"fields": ["display_name", "avatar_url"]}
    finally:
        engine.dispose()


@pytest.mark.integration
def test_progression_fields_are_rejected_and_remain_server_owned(
    profile_client: tuple[TestClient, str],
) -> None:
    client, _ = profile_client
    headers = _authenticated_headers(client)

    response = client.patch(
        "/api/v1/user/profile",
        headers=headers,
        json={"level": 99, "xp": 12345},
    )
    profile_response = client.get("/api/v1/user/profile", headers=headers)

    assert response.status_code == 422
    assert profile_response.status_code == 200
    assert profile_response.json()["level"] == 1
    assert profile_response.json()["xp"] == 0


@pytest.mark.integration
def test_profile_returns_only_unlock_event_verified_achievements(
    profile_client: tuple[TestClient, str],
) -> None:
    client, database_url = profile_client
    headers = _authenticated_headers(client)
    engine = create_engine(database_url)
    session_id = uuid4()
    valid_unlock_event_id = uuid4()
    mismatched_unlock_event_id = uuid4()

    try:
        with engine.begin() as connection:
            user_id = connection.execute(
                text("SELECT id FROM users WHERE email = :email"), {"email": "pilot@example.com"}
            ).scalar_one()
            first_win_id = connection.execute(
                text("SELECT id FROM achievements WHERE code = 'FIRST_WIN'")
            ).scalar_one()
            boss_hunter_id = connection.execute(
                text("SELECT id FROM achievements WHERE code = 'BOSS_HUNTER'")
            ).scalar_one()
            connection.execute(
                text(
                    """
                    INSERT INTO game_sessions
                        (id, user_id, symbol, mode, status, start_time, end_time, result)
                    VALUES
                        (:id, :user_id, 'BTC-USDT', 'BREACH', 'COMPLETED', now(), now(),
                         jsonb_build_object('outcome', 'victory'))
                    """
                ),
                {"id": session_id, "user_id": user_id},
            )
            connection.execute(
                text(
                    """
                    INSERT INTO achievement_unlock_events
                        (event_id, user_id, achievement_id, source_event_id)
                    VALUES (:event_id, :user_id, :achievement_id, :source_event_id)
                    """
                ),
                {
                    "event_id": valid_unlock_event_id,
                    "user_id": user_id,
                    "achievement_id": first_win_id,
                    "source_event_id": uuid4(),
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO user_achievements
                        (id, user_id, achievement_id, session_id, event_id)
                    VALUES (:id, :user_id, :achievement_id, :session_id, :event_id)
                    """
                ),
                {
                    "id": uuid4(),
                    "user_id": user_id,
                    "achievement_id": first_win_id,
                    "session_id": session_id,
                    "event_id": valid_unlock_event_id,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO achievement_unlock_events
                        (event_id, user_id, achievement_id, source_event_id)
                    VALUES (:event_id, :user_id, :achievement_id, :source_event_id)
                    """
                ),
                {
                    "event_id": mismatched_unlock_event_id,
                    "user_id": user_id,
                    "achievement_id": first_win_id,
                    "source_event_id": uuid4(),
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO user_achievements
                        (id, user_id, achievement_id, session_id, event_id)
                    VALUES (:id, :user_id, :achievement_id, :session_id, :event_id)
                    """
                ),
                {
                    "id": uuid4(),
                    "user_id": user_id,
                    "achievement_id": boss_hunter_id,
                    "session_id": session_id,
                    "event_id": mismatched_unlock_event_id,
                },
            )

        response = client.get("/api/v1/user/profile", headers=headers)

        assert response.status_code == 200
        achievements = response.json()["achievements"]
        assert len(achievements) == 1
        assert achievements[0] == {
            "code": "FIRST_WIN",
            "name": "First Win",
            "description": "Win a replay-verified battle.",
            "version": "achievement_engine_v1",
            "session_id": str(session_id),
            "unlocked_at": achievements[0]["unlocked_at"],
        }
        assert datetime.fromisoformat(achievements[0]["unlocked_at"])
    finally:
        engine.dispose()


@pytest.mark.integration
def test_profile_route_requires_an_authenticated_session(
    profile_client: tuple[TestClient, str],
) -> None:
    client, _ = profile_client

    response = client.get("/api/v1/user/profile")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
