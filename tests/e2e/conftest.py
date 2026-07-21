from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from deep_liquidity_auth_service.config import get_settings as get_auth_settings
from deep_liquidity_api_gateway.config import get_settings as get_gateway_settings


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
JWT_SECRET = "e2e-regression-signing-secret-for-local-tests-only"
TRUSTED_CONTEXT_SIGNING_KEY = "e2e-trusted-context-signing-key-for-local-tests-only"


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", JWT_SECRET)
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", TRUSTED_CONTEXT_SIGNING_KEY)
    get_auth_settings.cache_clear()
    get_gateway_settings.cache_clear()


@pytest.fixture
def e2e_database_url(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    base_value = os.getenv("TEST_DATABASE_URL")
    if base_value is None:
        pytest.fail("TEST_DATABASE_URL is required for end-to-end regression verification.")

    base_url = make_url(base_value)
    database_name = f"dlq_e2e_{uuid4().hex}"
    admin_engine = create_engine(base_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    database_url = base_url.set(database=database_name).render_as_string(hide_password=False)

    with admin_engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{database_name}"'))

    try:
        _configure_environment(monkeypatch, database_url)
        command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
        yield database_url
    finally:
        get_auth_settings.cache_clear()
        get_gateway_settings.cache_clear()
        with admin_engine.connect() as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity "
                    "WHERE datname = :database_name AND pid <> pg_backend_pid()"
                ),
                {"database_name": database_name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
        admin_engine.dispose()


@pytest.fixture
def e2e_engine(e2e_database_url: str) -> Generator[Engine, None, None]:
    engine = create_engine(e2e_database_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def auth_client(e2e_database_url: str) -> Generator[TestClient, None, None]:
    from deep_liquidity_auth_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.state.database.dispose()


@pytest.fixture
def gateway_client(e2e_database_url: str) -> Generator[TestClient, None, None]:
    from deep_liquidity_api_gateway.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.state.database.dispose()
