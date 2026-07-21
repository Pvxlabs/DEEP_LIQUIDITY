from fastapi import FastAPI

from .configuration import BackendSettings
from .database import Database
from .schemas import ServiceStatus


def create_application(*, service_name: str, settings: BackendSettings) -> FastAPI:
    app = FastAPI(title=f"DEEP//LIQUIDITY {service_name}", version="0.1.0")
    app.state.settings = settings
    app.state.database = Database(
        settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout_seconds=settings.database_pool_timeout_seconds,
    )

    @app.get("/health", response_model=ServiceStatus, tags=["system"])
    def health() -> ServiceStatus:
        return ServiceStatus(status="ok")

    @app.get("/ready", response_model=ServiceStatus, tags=["system"])
    def ready() -> ServiceStatus:
        return ServiceStatus(status="ok")

    return app
