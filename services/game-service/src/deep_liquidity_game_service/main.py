from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from deep_liquidity_backend.application import create_application
from deep_liquidity_market import BitgetWebSocketMarketProvider

from .api import battle_router, realtime_router, replay_router, session_router
from .api.session import internal_router
from .config import get_settings
from .services.scheduler import GameTickScheduler

SERVICE_NAME = "game-service"


def _build_market_provider(source: str) -> object | None:
    if source.strip().lower() == "bitget":
        return BitgetWebSocketMarketProvider()
    return None


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_application(service_name=SERVICE_NAME, settings=settings)
    app.state.market_provider = _build_market_provider(settings.game_service_market_source)

    scheduler: GameTickScheduler | None = None
    if settings.game_service_tick_scheduler_enabled:
        scheduler = GameTickScheduler(
            app.state.database,
            interval_ms=settings.game_service_tick_interval_ms,
            market_provider=app.state.market_provider,
        )
        app.state.tick_scheduler = scheduler

    market_provider = app.state.market_provider
    if scheduler is not None or callable(getattr(market_provider, "start", None)):
        original_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application: FastAPI):
            async with original_lifespan(application):
                start_provider = getattr(market_provider, "start", None)
                stop_provider = getattr(market_provider, "stop", None)
                if callable(start_provider):
                    start_provider()
                if scheduler is not None:
                    scheduler.start()
                try:
                    yield
                finally:
                    if scheduler is not None:
                        await scheduler.stop()
                    if callable(stop_provider):
                        await stop_provider()

        app.router.lifespan_context = lifespan

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(
        _request: Request, error: RequestValidationError
    ) -> JSONResponse:
        details = [
            {key: item[key] for key in ("type", "loc", "msg")}
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": details})

    app.include_router(session_router)
    app.include_router(battle_router)
    app.include_router(replay_router)
    app.include_router(realtime_router)
    app.include_router(internal_router)
    return app


app = create_app()
