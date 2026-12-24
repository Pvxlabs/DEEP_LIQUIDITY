from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


def _default_local_cors_origins() -> str:
    scheme = "http"
    return f"{scheme}://localhost:5173,{scheme}://127.0.0.1:5173"


class GatewaySettings(BackendSettings):
    jwt_secret_key: SecretStr = Field(min_length=32)
    trusted_context_signing_key: SecretStr = Field(min_length=32)
    trusted_context_ttl_seconds: int = Field(default=60, ge=10, le=300)
    cors_allowed_origins: str = Field(default_factory=_default_local_cors_origins)
    game_service_realtime_poll_interval_ms: int = Field(default=250, ge=50, le=10_000)
    game_service_tick_scheduler_enabled: bool = False
    game_service_tick_interval_ms: int = Field(default=1_000, ge=100, le=60_000)
    game_service_market_source: str = Field(default="none")


@lru_cache
def get_settings() -> GatewaySettings:
    try:
        return GatewaySettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid API Gateway configuration. Set JWT_SECRET_KEY, "
            "TRUSTED_CONTEXT_SIGNING_KEY, and backend configuration values."
        ) from None
