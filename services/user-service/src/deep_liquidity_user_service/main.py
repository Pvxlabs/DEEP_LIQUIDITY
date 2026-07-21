from fastapi import FastAPI

from deep_liquidity_backend.application import create_application

from .config import get_settings

SERVICE_NAME = "user-service"


def create_app() -> FastAPI:
    return create_application(service_name=SERVICE_NAME, settings=get_settings())


app = create_app()

