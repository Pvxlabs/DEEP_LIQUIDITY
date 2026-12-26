from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from deep_liquidity_backend.application import create_application
from deep_liquidity_market import BitgetWebSocketMarketProvider, HotParquetPerpMarketProvider
from deep_liquidity_nakama_adapter import (
    InMemoryNakamaAdapter,
    NakamaRuntimeAdapter,
    NakamaRuntimeConfig,
)

from .api import arena_router, battle_router, realtime_router, replay_router, session_router
from .api.session import internal_router
from .config import get_settings
from .services.scheduler import GameTickScheduler

SERVICE_NAME = "game-service"


def _build_market_provider(source: str) -> object | None:
    normalized = source.strip().lower()
    if normalized in {"hot_perp", "hot-perp", "hot"}:
        return HotParquetPerpMarketProvider()
    if normalized in {"bitget", "bitget_ws", "bitget-ws", "bitgetws"}:
        return BitgetWebSocketMarketProvider()
    return None


def _build_nakama_adapter(settings: object) -> object | None:
    if not getattr(settings, "game_service_nakama_enabled", False):
        return None
    mode = str(getattr(settings, "game_service_nakama_mode", "runtime")).strip().lower()
    if mode == "memory":
        return InMemoryNakamaAdapter()
    return NakamaRuntimeAdapter(
        NakamaRuntimeConfig(
            base_url=str(getattr(settings, "nakama_base_url")),
            server_key=str(getattr(settings, "nakama_server_key")),
            http_key=str(getattr(settings, "nakama_http_key")),
            timeout_seconds=float(getattr(settings, "nakama_timeout_seconds", 5.0)),
        )
    )


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_application(service_name=SERVICE_NAME, settings=settings)
    app.state.market_provider = _build_market_provider(settings.game_service_market_source)
    app.state.nakama_adapter = _build_nakama_adapter(settings)

    scheduler: GameTickScheduler | None = None
    if settings.game_service_tick_scheduler_enabled:
        scheduler = GameTickScheduler(
            app.state.database,
            interval_ms=settings.game_service_tick_interval_ms,
            market_provider=app.state.market_provider,
        )
        app.state.tick_scheduler = scheduler

    market_provider = app.state.market_provider
    nakama_adapter = app.state.nakama_adapter
    if scheduler is not None or callable(getattr(market_provider, "start", None)) or callable(getattr(nakama_adapter, "close", None)):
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
                    close_nakama = getattr(nakama_adapter, "close", None)
                    if callable(close_nakama):
                        close_nakama()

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
    app.include_router(arena_router)
    app.include_router(battle_router)
    app.include_router(replay_router)
    app.include_router(realtime_router)
    app.include_router(internal_router)
    return app


app = create_app()
