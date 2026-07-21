from functools import lru_cache

from deep_liquidity_backend.configuration import BackendSettings, load_settings


@lru_cache
def get_settings() -> BackendSettings:
    return load_settings()

