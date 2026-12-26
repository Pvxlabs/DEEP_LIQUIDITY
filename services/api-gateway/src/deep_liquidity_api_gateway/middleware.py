from __future__ import annotations

from uuid import uuid4

from fastapi import Request, status
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    issue_trusted_request_context,
)

from .authentication import (
    GatewayAuthenticationError,
    authenticate_bearer_token,
    verify_active_gateway_session,
)
from .config.settings import GatewaySettings

REQUEST_ID_HEADER = "X-Request-Id"
GAME_SERVICE_CONTEXT = "game-service"
PAPER_TRADING_SERVICE_CONTEXT = "paper-trading-service"
RANKING_SERVICE_CONTEXT = "ranking-service"
_UNTRUSTED_HEADERS = {
    b"x-deep-liquidity-user-id",
    b"x-deep-liquidity-trusted-context",
    b"x-deep-liquidity-internal-caller",
    b"x-deep-liquidity-internal-context",
    b"x-request-id",
}


class GatewayAuthenticationMiddleware(BaseHTTPMiddleware):
    """Authenticate protected client routes and synthesize signed service context."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        service_context = _service_context_for_path(path)
        if service_context is None:
            return await call_next(request)

        allow_agent_key = _allows_arena_agent_key(path)
        request_id = uuid4()
        settings: GatewaySettings = request.app.state.settings
        raw_authorization = request.headers.get("authorization")
        if not raw_authorization and path == "/api/v1/arena/mcp":
            qp_key = (request.query_params.get("api_key") or "").strip()
            if qp_key:
                raw_authorization = f"Bearer {qp_key}"

        try:
            identity = authenticate_bearer_token(
                raw_authorization,
                settings=settings,
                allow_agent_key=allow_agent_key,
            )
            with request.app.state.database.session() as database_session:
                verify_active_gateway_session(database_session, identity)
            envelope = issue_trusted_request_context(
                signing_key=settings.trusted_context_signing_key.get_secret_value(),
                user_id=identity.user_id,
                request_id=request_id,
                service_context=service_context,
                ttl_seconds=settings.trusted_context_ttl_seconds,
            )
        except GatewayAuthenticationError as error:
            return _authentication_required(error, request_id=str(request_id))

        request.scope["headers"] = [
            (name, value)
            for name, value in request.scope["headers"]
            if name.lower() not in _UNTRUSTED_HEADERS
        ] + [
            (TRUSTED_CONTEXT_HEADER.lower().encode("ascii"), envelope.encode("ascii")),
            (REQUEST_ID_HEADER.lower().encode("ascii"), str(request_id).encode("ascii")),
        ]
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = str(request_id)
        return response


def _allows_arena_agent_key(path: str) -> bool:
    if path == "/api/v1/arena/agent/key":
        return False
    return path == "/api/v1/arena" or path.startswith("/api/v1/arena/")


def _service_context_for_path(path: str) -> str | None:
    # Public read-only market candles feed (no identity/order data).
    if path == "/api/v1/arena/candles":
        return None
    if (
        path == "/api/v1/game"
        or path.startswith("/api/v1/game/")
        or path == "/api/v1/arena"
        or path.startswith("/api/v1/arena/")
    ):
        return GAME_SERVICE_CONTEXT
    if path == "/api/v1/paper-trading" or path.startswith("/api/v1/paper-trading/"):
        return PAPER_TRADING_SERVICE_CONTEXT
    if path == "/api/v1/ranking" or path.startswith("/api/v1/ranking/"):
        return RANKING_SERVICE_CONTEXT
    return None


def _authentication_required(error: GatewayAuthenticationError, *, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": str(error)},
        headers={"WWW-Authenticate": "Bearer", REQUEST_ID_HEADER: request_id},
    )
