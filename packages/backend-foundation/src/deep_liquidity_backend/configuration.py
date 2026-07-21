from __future__ import annotations

from enum import Enum
from urllib.parse import urlparse

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class ConfigurationError(RuntimeError):
    """Raised without echoing sensitive configuration values."""


class BackendSettings(BaseSettings):
    environment: Environment
    database_url: str
    redis_url: str
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if not parsed.scheme.startswith("postgresql") or not parsed.hostname:
            raise ValueError("database URL must be a PostgreSQL URL")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
            raise ValueError("redis URL must be a Redis URL")
        return value


def load_settings() -> BackendSettings:
    try:
        return BackendSettings()
    except ValidationError:
        raise ConfigurationError(
            "Invalid backend configuration. Set ENVIRONMENT, DATABASE_URL, and REDIS_URL."
        ) from None
