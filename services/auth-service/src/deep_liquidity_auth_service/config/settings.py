from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class AuthSettings(BackendSettings):
    jwt_secret_key: SecretStr = Field(min_length=32)
    access_token_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_token_ttl_seconds: int = Field(default=604800, ge=3600, le=2592000)


@lru_cache
def get_settings() -> AuthSettings:
    try:
        return AuthSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid auth configuration. Set JWT_SECRET_KEY and backend configuration values."
        ) from None
