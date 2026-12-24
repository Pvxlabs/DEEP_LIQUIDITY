from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class PaperTradingSettings(BackendSettings):
    """Runtime settings for server-owned simulated account and order APIs."""

    trusted_context_signing_key: SecretStr | None = None
    paper_trading_development_user_id: UUID | None = None
    paper_trading_market_source: str = "none"


@lru_cache
def get_settings() -> PaperTradingSettings:
    try:
        return PaperTradingSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid paper trading service configuration. Set backend configuration values."
        ) from None
