import pytest

from deep_liquidity_api_gateway.config import get_settings


def test_service_configuration_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/gateway")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "gateway-test-jwt-secret-with-at-least-thirty-two-characters")
    monkeypatch.setenv(
        "TRUSTED_CONTEXT_SIGNING_KEY",
        "gateway-test-context-secret-with-at-least-thirty-two-characters",
    )
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.environment == "test"
    assert settings.database_url.endswith("/gateway")
    assert settings.trusted_context_ttl_seconds == 60
