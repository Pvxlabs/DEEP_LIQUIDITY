from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.config import get_settings
from deep_liquidity_auth_service.models import AuditLog, User, UserSession
from deep_liquidity_auth_service.services.registration import verify_password
from deep_liquidity_auth_service.services.tokens import (
    ACCESS_TOKEN_TYPE,
    create_access_token,
    verify_token,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-secret-for-authentication-integration")
    get_settings.cache_clear()


@pytest.fixture
def authentication_client(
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


def _register(client: TestClient) -> None:
    response = client.post("/auth/register", json=_registration_payload())
    assert response.status_code == 201


def _login(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {
        "email": "pilot@example.com",
        "password": "SecurePilot123",
    }
    payload.update(overrides)
    response = client.post(
        "/auth/login",
        json=payload,
        headers={"user-agent": "DLQ authentication integration test"},
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.integration
def test_successful_login_creates_hashed_server_session_and_audit(
    authentication_client: tuple[TestClient, str],
) -> None:
    client, database_url = authentication_client
    _register(client)

    response = _login(client)

    assert response["expires_in"] == 900
    assert response["access_token"]
    assert response["refresh_token"]

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            user = session.scalar(select(User).where(User.email == "pilot@example.com"))
            assert user is not None
            user_session = session.scalar(select(UserSession).where(UserSession.user_id == user.id))
            audit_events = list(
                session.scalars(select(AuditLog.event_type).where(AuditLog.user_id == user.id))
            )

            assert user_session is not None
            assert user_session.refresh_token_hash != response["refresh_token"]
            assert verify_password(response["refresh_token"], user_session.refresh_token_hash)
            assert user_session.device_info == "DLQ authentication integration test"
            assert "USER_LOGIN_SUCCESS" in audit_events
    finally:
        engine.dispose()


@pytest.mark.integration
def test_wrong_password_is_rejected_and_audited(
    authentication_client: tuple[TestClient, str],
) -> None:
    client, database_url = authentication_client
    _register(client)

    response = client.post(
        "/auth/login",
        json={"email": "pilot@example.com", "password": "IncorrectPilot123"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            user = session.scalar(select(User).where(User.email == "pilot@example.com"))
            assert user is not None
            event_types = list(
                session.scalars(select(AuditLog.event_type).where(AuditLog.user_id == user.id))
            )
            assert "USER_LOGIN_FAILED" in event_types
    finally:
        engine.dispose()


@pytest.mark.integration
def test_expired_access_token_is_rejected_by_the_protected_route(
    authentication_client: tuple[TestClient, str],
) -> None:
    client, _ = authentication_client
    _register(client)
    tokens = _login(client)
    settings = get_settings()
    claims = verify_token(settings, tokens["access_token"], expected_type=ACCESS_TOKEN_TYPE)
    expired_token = create_access_token(
        settings,
        user_id=claims.user_id,
        session_id=claims.session_id,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    response = client.get("/auth/me", headers={"authorization": f"Bearer {expired_token}"})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.integration
def test_logout_revokes_the_session_and_invalidates_its_refresh_token(
    authentication_client: tuple[TestClient, str],
) -> None:
    client, database_url = authentication_client
    _register(client)
    tokens = _login(client)

    logout_response = client.post(
        "/auth/logout",
        headers={"authorization": f"Bearer {tokens['access_token']}"},
    )
    refresh_response = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    protected_response = client.get(
        "/auth/me",
        headers={"authorization": f"Bearer {tokens['access_token']}"},
    )

    assert logout_response.status_code == 204
    assert refresh_response.status_code == 401
    assert protected_response.status_code == 401

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            claims = verify_token(
                get_settings(), tokens["access_token"], expected_type=ACCESS_TOKEN_TYPE
            )
            user_session = session.get(UserSession, claims.session_id)
            audit_events = list(
                session.scalars(select(AuditLog.event_type).where(AuditLog.user_id == claims.user_id))
            )

            assert user_session is not None
            assert user_session.revoked_at is not None
            assert "USER_LOGOUT" in audit_events
            assert "SESSION_REVOKED" in audit_events
    finally:
        engine.dispose()


@pytest.mark.integration
def test_refresh_rotation_revokes_the_replaced_session(
    authentication_client: tuple[TestClient, str],
) -> None:
    client, database_url = authentication_client
    _register(client)
    initial_tokens = _login(client)
    settings = get_settings()
    initial_claims = verify_token(
        settings, initial_tokens["access_token"], expected_type=ACCESS_TOKEN_TYPE
    )

    rotated_response = client.post(
        "/auth/refresh",
        json={"refresh_token": initial_tokens["refresh_token"]},
    )
    rotated_tokens = rotated_response.json()
    old_refresh_response = client.post(
        "/auth/refresh",
        json={"refresh_token": initial_tokens["refresh_token"]},
    )
    old_access_response = client.get(
        "/auth/me",
        headers={"authorization": f"Bearer {initial_tokens['access_token']}"},
    )
    new_access_response = client.get(
        "/auth/me",
        headers={"authorization": f"Bearer {rotated_tokens['access_token']}"},
    )

    assert rotated_response.status_code == 200
    assert rotated_tokens["access_token"] != initial_tokens["access_token"]
    assert rotated_tokens["refresh_token"] != initial_tokens["refresh_token"]
    assert old_refresh_response.status_code == 401
    assert old_access_response.status_code == 401
    assert new_access_response.status_code == 200

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            initial_session = session.get(UserSession, initial_claims.session_id)
            rotated_claims = verify_token(
                settings, rotated_tokens["access_token"], expected_type=ACCESS_TOKEN_TYPE
            )
            rotated_session = session.get(UserSession, rotated_claims.session_id)

            assert initial_session is not None
            assert initial_session.revoked_at is not None
            assert rotated_session is not None
            assert rotated_session.revoked_at is None
            assert verify_password(
                rotated_tokens["refresh_token"], rotated_session.refresh_token_hash
            )
    finally:
        engine.dispose()
