from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class RankingSettings(BackendSettings):
    """Runtime settings for ranking persistence, cache projection, and reads."""

    ranking_service_development_user_id: UUID | None = None


@lru_cache
def get_settings() -> RankingSettings:
    try:
        return RankingSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid ranking service configuration. Set backend configuration values."
        ) from None
