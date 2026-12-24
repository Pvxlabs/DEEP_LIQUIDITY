from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class GameSettings(BackendSettings):
    game_service_development_user_id: UUID | None = None
    game_service_development_internal_commands_enabled: bool = False
    game_service_realtime_poll_interval_ms: int = Field(default=250, ge=50, le=10_000)
    game_service_tick_scheduler_enabled: bool = False
    game_service_tick_interval_ms: int = Field(default=1_000, ge=100, le=60_000)
    game_service_market_source: str = Field(default="none")
    game_service_nakama_enabled: bool = False
    game_service_nakama_mode: str = Field(default="runtime")
    nakama_base_url: str = Field(default="http://127.0.0.1:7350")
    nakama_server_key: str = Field(default="defaultkey")
    nakama_http_key: str = Field(default="defaulthttpkey")
    nakama_timeout_seconds: float = Field(default=5.0, gt=0, le=60.0)
    trusted_context_signing_key: SecretStr | None = Field(default=None, min_length=32)


@lru_cache
def get_settings() -> GameSettings:
    try:
        return GameSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid game service configuration. Set backend configuration values."
        ) from None
