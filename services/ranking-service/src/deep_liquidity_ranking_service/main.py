from fastapi import FastAPI

from deep_liquidity_backend.application import create_application

from .api import router as ranking_router
from .config import get_settings
from .services.cache import RedisLeaderboardCache

SERVICE_NAME = "ranking-service"


def create_app() -> FastAPI:
    """Create Ranking Service with authoritative leaderboard read routes."""

    app = create_application(service_name=SERVICE_NAME, settings=get_settings())
    app.state.leaderboard_cache = RedisLeaderboardCache.from_url(app.state.settings.redis_url)
    app.include_router(ranking_router)
    return app


app = create_app()
