from uuid import uuid4

import pytest

from deep_liquidity_game_service.config import get_settings


def test_game_service_configuration_reads_explicit_local_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = uuid4()
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/game")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("GAME_SERVICE_DEVELOPMENT_USER_ID", str(user_id))
    monkeypatch.setenv("GAME_SERVICE_DEVELOPMENT_INTERNAL_COMMANDS_ENABLED", "true")
    monkeypatch.setenv("GAME_SERVICE_REALTIME_POLL_INTERVAL_MS", "75")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.game_service_development_user_id == user_id
    assert settings.game_service_development_internal_commands_enabled is True
    assert settings.game_service_realtime_poll_interval_ms == 75


def test_game_service_accepts_bitget_ws_market_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/game")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("GAME_SERVICE_MARKET_SOURCE", "bitget_ws")
    get_settings.cache_clear()

    from deep_liquidity_game_service.main import _build_market_provider
    from deep_liquidity_market import BitgetWebSocketMarketProvider

    provider = _build_market_provider("bitget_ws")
    assert isinstance(provider, BitgetWebSocketMarketProvider)
