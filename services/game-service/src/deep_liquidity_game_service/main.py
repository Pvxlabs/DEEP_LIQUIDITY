from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from deep_liquidity_backend.application import create_application

from .api import battle_router, realtime_router, replay_router, session_router
from .api.session import internal_router
from .config import get_settings

SERVICE_NAME = "game-service"


def create_app() -> FastAPI:
    app = create_application(service_name=SERVICE_NAME, settings=get_settings())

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
