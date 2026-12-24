from __future__ import annotations

from fastapi import FastAPI

from deep_liquidity_backend.application import create_application
from deep_liquidity_market import BitgetWebSocketMarketProvider

from .api import router as paper_trading_router
from .config import get_settings

SERVICE_NAME = "paper-trading-service"


def _build_market_provider(source: str) -> object | None:
    if source.strip().lower() == "bitget":
        return BitgetWebSocketMarketProvider()
    return None


def create_app() -> FastAPI:
    """Create the Paper Trading Service application with authenticated /api/v1/paper-trading routes."""

    settings = get_settings()
    app = create_application(service_name=SERVICE_NAME, settings=settings)
    app.state.market_provider = _build_market_provider(settings.paper_trading_market_source)
    app.include_router(paper_trading_router)
    return app


app = create_app()
