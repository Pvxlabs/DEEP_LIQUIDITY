from __future__ import annotations

from functools import lru_cache

from pydantic import ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class PaperTradingSettings(BackendSettings):
    """Runtime settings for server-owned simulated account persistence."""


@lru_cache
def get_settings() -> PaperTradingSettings:
    try:
        return PaperTradingSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid paper trading service configuration. Set backend configuration values."
        ) from None
