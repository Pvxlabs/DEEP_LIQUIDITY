import pytest

from deep_liquidity_auth_service.config import get_settings


def test_service_configuration_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/auth")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-secret-for-auth-service-configuration")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.environment == "test"
    assert settings.database_url.endswith("/auth")
    assert settings.jwt_secret_key.get_secret_value().startswith("test-signing")
