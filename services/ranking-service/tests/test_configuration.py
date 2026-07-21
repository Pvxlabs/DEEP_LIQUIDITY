import pytest

from deep_liquidity_ranking_service.config import get_settings


def test_service_configuration_reads_shared_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/ranking")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.environment.value == "test"
    assert settings.database_url.endswith("/ranking")
    assert settings.redis_url.endswith("/15")
    get_settings.cache_clear()
