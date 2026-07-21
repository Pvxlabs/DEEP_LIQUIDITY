from fastapi import FastAPI

from deep_liquidity_backend.application import create_application

from .config import get_settings

SERVICE_NAME = "paper-trading-service"


def create_app() -> FastAPI:
    """Create the Paper Trading Service foundation without account HTTP routes."""

    return create_application(service_name=SERVICE_NAME, settings=get_settings())


app = create_app()
