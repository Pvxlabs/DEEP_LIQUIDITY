from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from deep_liquidity_api_gateway.config import get_settings as get_gateway_settings
from deep_liquidity_auth_service.config import get_settings as get_auth_settings
from deep_liquidity_game_service.config import get_settings as get_game_settings
from deep_liquidity_paper_trading_service.config import get_settings as get_paper_settings
from deep_liquidity_ranking_service.config import get_settings as get_ranking_settings

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
JWT_SECRET = "gateway-nakama-proxy-jwt-secret-32chars"
SIGNING_KEY = "gateway-nakama-proxy-signing-key-32chars"


def _clear_all_settings_caches() -> None:
    get_gateway_settings.cache_clear()
    get_auth_settings.cache_clear()
    get_game_settings.cache_clear()
    get_paper_settings.cache_clear()
    get_ranking_settings.cache_clear()


@pytest.fixture
def isolated_database_url() -> str:
    base_url = os.environ.get("TEST_DATABASE_URL")
    if not base_url:
        host = os.environ.get("DEEP_PG_HOST", "127.0.0.1")
        port = os.environ.get("DEEP_PG_PORT", "54329")
        user = os.environ.get("DEEP_PG_USER", "deep_liquidity")
        password = os.environ.get("DEEP_PG_PASSWORD", "change-this-local-password")
        db = os.environ.get("DEEP_PG_DB", "deep_liquidity")
        base_url = f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"

    temp_db = f"deep_gw_nakama_{uuid4().hex[:10]}"
    admin_url = make_url(base_url)
    test_url = admin_url.set(database=temp_db).render_as_string(hide_password=False)

    admin_engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{temp_db}"'))
    finally:
        admin_engine.dispose()

    try:
        yield test_url
    finally:
        admin_engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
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


def _configure_gateway_env(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
    *,
    nakama_enabled: bool,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", JWT_SECRET)
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", SIGNING_KEY)
    monkeypatch.setenv("API_GATEWAY_NAKAMA_ENABLED", "true" if nakama_enabled else "false")
    monkeypatch.setenv("API_GATEWAY_NAKAMA_MODE", "memory")
    _clear_all_settings_caches()


def _register_and_login(client: TestClient, suffix: str) -> str:
    email = f"nakama_gw_{suffix}@example.com"
    username = f"nkgw_{suffix}"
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
    return str(login.json()["access_token"])


def test_nakama_proxy_requires_auth_and_respects_disabled_toggle(
    monkeypatch: pytest.MonkeyPatch,
    isolated_database_url: str,
) -> None:
    _configure_gateway_env(monkeypatch, isolated_database_url, nakama_enabled=False)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    try:
        from deep_liquidity_api_gateway.main import create_app

        with TestClient(create_app()) as client:
            assert client.post("/api/v1/realtime/nakama/session").status_code == 401
            assert client.delete("/api/v1/realtime/nakama/session").status_code == 401
            assert (
                client.get(f"/api/v1/realtime/nakama/sessions/{uuid4()}/binding").status_code == 401
            )

            token = _register_and_login(client, uuid4().hex[:8])
            headers = {"Authorization": f"Bearer {token}"}
            resp = client.post("/api/v1/realtime/nakama/session", headers=headers)
            assert resp.status_code == 503
    finally:
        _clear_all_settings_caches()


def test_nakama_proxy_exchange_binding_and_revocation_flow(
    monkeypatch: pytest.MonkeyPatch,
    isolated_database_url: str,
) -> None:
    _configure_gateway_env(monkeypatch, isolated_database_url, nakama_enabled=True)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    try:
        from deep_liquidity_api_gateway.main import create_app

        with TestClient(create_app()) as client:
            token_a = _register_and_login(client, f"a_{uuid4().hex[:8]}")
            token_b = _register_and_login(client, f"b_{uuid4().hex[:8]}")
            headers_a = {"Authorization": f"Bearer {token_a}"}
            headers_b = {"Authorization": f"Bearer {token_b}"}

            # 1. Exchange DEEP JWT -> scoped Nakama session grant
            exchanged = client.post("/api/v1/realtime/nakama/session", headers=headers_a)
            assert exchanged.status_code == 200, exchanged.text
            grant = exchanged.json()
            assert grant["replaces_deep_auth"] is False
            assert len(grant["scoped_token"]) >= 16
            assert grant["transport_base_url"] is None

            # 2. Create game session through gateway -> shared Nakama adapter binds match
            created = client.post(
                "/api/v1/game/session",
                json={"symbol": "BTC-USDT", "mode": "BREACH"},
                headers=headers_a,
            )
            assert created.status_code == 201, created.text
            game_session_id = created.json()["session_id"]

            # 3. Owner can query Nakama match binding; another user gets 404
            binding_resp = client.get(
                f"/api/v1/realtime/nakama/sessions/{game_session_id}/binding",
                headers=headers_a,
            )
            assert binding_resp.status_code == 200, binding_resp.text
            binding = binding_resp.json()
            assert binding["deep_session_id"] == game_session_id
            assert binding["room_label"] == "BTC-USDT:BREACH"
            assert binding["match_id"]

            other_resp = client.get(
                f"/api/v1/realtime/nakama/sessions/{game_session_id}/binding",
                headers=headers_b,
            )
            assert other_resp.status_code == 404

            # 4. Revoke Nakama session -> re-exchange rejected with 401
            revoked = client.delete("/api/v1/realtime/nakama/session", headers=headers_a)
            assert revoked.status_code == 200, revoked.text
            assert revoked.json()["revoked"] is True
            assert revoked.json()["revoked_count"] >= 1

            re_exchange = client.post("/api/v1/realtime/nakama/session", headers=headers_a)
            assert re_exchange.status_code == 401
    finally:
        _clear_all_settings_caches()
