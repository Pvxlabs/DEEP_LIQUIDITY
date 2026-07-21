from fastapi import FastAPI

from deep_liquidity_backend.application import create_application
from deep_liquidity_auth_service.api import (
    authentication_router,
    player_profile_router,
    registration_router,
)
from deep_liquidity_game_service.api import (
    battle_router,
    replay_router,
    session_router,
)
from deep_liquidity_ranking_service.api import router as ranking_router

from .config import get_settings
from .middleware import GatewayAuthenticationMiddleware

SERVICE_NAME = "api-gateway"


def create_app() -> FastAPI:
    app = create_application(service_name=SERVICE_NAME, settings=get_settings())
    app.add_middleware(GatewayAuthenticationMiddleware)
    app.include_router(registration_router)
    app.include_router(authentication_router)
    app.include_router(player_profile_router)
    app.include_router(session_router)
    app.include_router(battle_router)
    app.include_router(replay_router)
    app.include_router(ranking_router)
    return app


app = create_app()
