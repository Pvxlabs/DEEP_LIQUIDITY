import pytest

from deep_liquidity_backend.configuration import ConfigurationError, load_settings


def test_load_settings_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("DATABASE_POOL_SIZE", "7")

    settings = load_settings()

    assert settings.environment == "test"
    assert settings.database_url.endswith("/test")
    assert settings.redis_url.endswith("/15")
    assert settings.database_pool_size == 7


def test_invalid_configuration_does_not_echo_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    unsafe_value = "mysql://secret:must-not-appear@localhost:3306/test"
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", unsafe_value)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")

    with pytest.raises(ConfigurationError) as error:
        load_settings()

    assert unsafe_value not in str(error.value)
