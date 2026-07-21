from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class GatewaySettings(BackendSettings):
    jwt_secret_key: SecretStr = Field(min_length=32)
    trusted_context_signing_key: SecretStr = Field(min_length=32)
    trusted_context_ttl_seconds: int = Field(default=60, ge=10, le=300)

@lru_cache
def get_settings() -> GatewaySettings:
    try:
        return GatewaySettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid API Gateway configuration. Set JWT_SECRET_KEY, "
            "TRUSTED_CONTEXT_SIGNING_KEY, and backend configuration values."
        ) from None
