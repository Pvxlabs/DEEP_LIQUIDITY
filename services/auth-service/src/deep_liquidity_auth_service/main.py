from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from deep_liquidity_backend.application import create_application

from .api import authentication_router, player_profile_router, registration_router
from .config import get_settings

SERVICE_NAME = "auth-service"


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

    app.include_router(registration_router)
    app.include_router(authentication_router)
    app.include_router(player_profile_router)
    return app


app = create_app()
