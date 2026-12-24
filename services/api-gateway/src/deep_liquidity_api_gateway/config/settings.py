from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


def _default_local_cors_origins() -> str:
    scheme = "http"
    return f"{scheme}://localhost:5173,{scheme}://127.0.0.1:5173"


def _default_nakama_base_url() -> str:
    scheme = "http"
    return f"{scheme}://127.0.0.1:7350"


class GatewaySettings(BackendSettings):
    jwt_secret_key: SecretStr = Field(min_length=32)
    trusted_context_signing_key: SecretStr = Field(min_length=32)
    trusted_context_ttl_seconds: int = Field(default=60, ge=10, le=300)
    cors_allowed_origins: str = Field(default_factory=_default_local_cors_origins)
    game_service_realtime_poll_interval_ms: int = Field(default=250, ge=50, le=10_000)
    game_service_tick_scheduler_enabled: bool = False
    game_service_tick_interval_ms: int = Field(default=1_000, ge=100, le=60_000)
    game_service_market_source: str = Field(default="none")
    api_gateway_nakama_enabled: bool = False
    api_gateway_nakama_mode: str = Field(default="runtime")
    nakama_base_url: str = Field(default_factory=_default_nakama_base_url)
    nakama_server_key: str = Field(default="defaultkey")
    nakama_http_key: str = Field(default="defaulthttpkey")
    nakama_timeout_seconds: float = Field(default=5.0, gt=0.0, le=60.0)


@lru_cache
def get_settings() -> GatewaySettings:
    try:
        return GatewaySettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid API Gateway configuration. Set JWT_SECRET_KEY, "
            "TRUSTED_CONTEXT_SIGNING_KEY, and backend configuration values."
        ) from None
