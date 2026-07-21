from __future__ import annotations

from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.config import get_settings
from deep_liquidity_auth_service.models import AuditLog, User, UserProfile
from deep_liquidity_auth_service.services import hash_password, verify_password

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
BASELINE_REVISION = "20260721_0001"
AUTHENTICATION_REVISION = "20260721_0003"
HEAD_REVISION = "20260721_0017"


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-secret-for-auth-service-registration")
    get_settings.cache_clear()


def _alembic_config() -> Config:
    return Config(str(MIGRATIONS_CONFIG))


@pytest.fixture
def registration_client(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> Generator[tuple[TestClient, str], None, None]:
    _configure_environment(monkeypatch, database_url)
    command.upgrade(_alembic_config(), "head")

    from deep_liquidity_auth_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, database_url

    app.state.database.dispose()
    get_settings.cache_clear()


def _registration_payload(**overrides: Any) -> dict[str, str]:
    payload = {
        "email": "pilot@example.com",
        "username": "Pilot_User",
        "password": "SecurePilot123",
    }
    payload.update(overrides)
    return payload


@pytest.mark.integration
def test_registration_migration_round_trip(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = _alembic_config()
    engine = create_engine(database_url)
    legacy_user_id = uuid4()

    try:
        command.upgrade(config, AUTHENTICATION_REVISION)
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (id, email, username, password_hash, status)
                    VALUES (:id, :email, :username, :password_hash, :status)
                    """
                ),
                {
                    "id": legacy_user_id,
                    "email": "legacy@example.com",
                    "username": "legacy_player",
                    "password_hash": "legacy-password-hash",
                    "status": "active",
                },
            )
            connection.execute(
                text("INSERT INTO user_profiles (user_id) VALUES (:user_id)"),
                {"user_id": legacy_user_id},
            )

        command.upgrade(config, "head")
        assert {"users", "user_profiles", "audit_logs", "user_sessions"} <= set(
            inspect(engine).get_table_names()
        )
        profile_columns = {column["name"] for column in inspect(engine).get_columns("user_profiles")}
        assert {"display_name", "avatar_url", "level", "xp"} <= profile_columns
        with engine.connect() as connection:
            profile = connection.execute(
                text(
                    """
                    SELECT display_name, avatar_url, level, xp
                    FROM user_profiles
                    WHERE user_id = :user_id
                    """
                ),
                {"user_id": legacy_user_id},
            ).mappings().one()
        assert dict(profile) == {
            "display_name": "legacy_player",
            "avatar_url": None,
            "level": 1,
            "xp": 0,
        }
        command.check(config)

        command.downgrade(config, BASELINE_REVISION)
        assert not {"users", "user_profiles", "audit_logs", "user_sessions"} & set(
            inspect(engine).get_table_names()
        )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
        assert revision == HEAD_REVISION
    finally:
        engine.dispose()


@pytest.mark.integration
def test_successful_registration_creates_identity_profile_and_audit(
    registration_client: tuple[TestClient, str],
) -> None:
    client, database_url = registration_client

    response = client.post("/auth/register", json=_registration_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "pilot_user"
    assert datetime.fromisoformat(body["created_at"])

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            user = session.scalar(select(User).where(User.email == "pilot@example.com"))
            assert user is not None
            assert str(user.id) == body["user_id"]
            assert user.status == "active"
            assert user.password_hash != "SecurePilot123"

            profile = session.get(UserProfile, user.id)
            audit_events = list(
                session.scalars(
                    select(AuditLog.event_type)
                    .where(AuditLog.user_id == user.id)
                    .order_by(AuditLog.created_at)
                )
            )

            assert profile is not None
            assert profile.display_name == "pilot_user"
            assert profile.avatar_url is None
            assert profile.level == 1
            assert profile.xp == 0
            assert audit_events == ["USER_REGISTERED", "PLAYER_PROFILE_CREATED"]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_duplicate_email_is_rejected(registration_client: tuple[TestClient, str]) -> None:
    client, _ = registration_client

    assert client.post("/auth/register", json=_registration_payload()).status_code == 201
    response = client.post(
        "/auth/register",
        json=_registration_payload(username="different_user"),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Email or username is already registered."}


@pytest.mark.integration
def test_duplicate_username_is_rejected(registration_client: tuple[TestClient, str]) -> None:
    client, _ = registration_client

    assert client.post("/auth/register", json=_registration_payload()).status_code == 201
    response = client.post(
        "/auth/register",
        json=_registration_payload(email="different@example.com"),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Email or username is already registered."}


def test_password_hash_verification_never_accepts_the_plaintext_hash() -> None:
    password = "SecurePilot123"
    password_hash = hash_password(password)

    assert password_hash != password
    assert verify_password(password, password_hash) is True
    assert verify_password("IncorrectPilot123", password_hash) is False


@pytest.mark.anyio
async def test_invalid_password_is_not_reflected_in_the_validation_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    password = "TooShort1"
    _configure_environment(
        monkeypatch,
        "postgresql+psycopg://user:password@localhost:5432/auth_validation",
    )

    from deep_liquidity_auth_service.main import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/auth/register",
            json=_registration_payload(password=password),
        )

    assert response.status_code == 422
    assert password not in response.text


@pytest.mark.integration
def test_registration_rolls_back_when_audit_persistence_fails(
    monkeypatch: pytest.MonkeyPatch,
    registration_client: tuple[TestClient, str],
) -> None:
    client, database_url = registration_client
    from deep_liquidity_auth_service.services import registration as registration_service

    class FailingAuditLog:
        def __init__(self, **_kwargs: object) -> None:
            raise RuntimeError("audit persistence failed")

    monkeypatch.setattr(registration_service, "AuditLog", FailingAuditLog)

    response = client.post("/auth/register", json=_registration_payload())

    assert response.status_code == 500
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            assert session.query(User).count() == 0
            assert session.query(UserProfile).count() == 0
            assert session.query(AuditLog).count() == 0
    finally:
        engine.dispose()
