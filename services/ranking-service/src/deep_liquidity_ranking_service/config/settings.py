from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import Field, SecretStr, ValidationError

from deep_liquidity_backend.configuration import BackendSettings, ConfigurationError


class RankingSettings(BackendSettings):
    """Runtime settings for ranking persistence, cache projection, and reads."""

    ranking_service_development_user_id: UUID | None = None
    trusted_context_signing_key: SecretStr | None = Field(default=None, min_length=32)


@lru_cache
def get_settings() -> RankingSettings:
    try:
        return RankingSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid ranking service configuration. Set backend configuration values."
        ) from None
