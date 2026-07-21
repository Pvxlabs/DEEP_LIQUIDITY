from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request, WebSocket, WebSocketException, status
from starlette.status import WS_1008_POLICY_VIOLATION

from .config.settings import GameSettings

GATEWAY_USER_ID_HEADER = "X-Deep-Liquidity-User-Id"
INTERNAL_CALLER_HEADER = "X-Deep-Liquidity-Internal-Caller"


@dataclass(frozen=True)
class TrustedUserContext:
    """Identity resolved by the API Gateway before invoking Game Service."""

    user_id: UUID


@dataclass(frozen=True)
class TrustedInternalContext:
    """Identity of a private service permitted to issue lifecycle commands."""

    caller: str


def require_trusted_user_context(request: Request) -> TrustedUserContext:
    settings: GameSettings = request.app.state.settings
    if settings.environment.value in {"development", "test"}:
        if settings.game_service_development_user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Development user context is not configured.",
            )
        return TrustedUserContext(user_id=settings.game_service_development_user_id)

    value = request.headers.get(GATEWAY_USER_ID_HEADER)
    if value is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Trusted API Gateway user context is required.",
        )
    try:
        return TrustedUserContext(user_id=UUID(value))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Trusted API Gateway user context is invalid.",
        ) from None


def require_trusted_websocket_user_context(websocket: WebSocket) -> TrustedUserContext:
    """Resolve identity only from the API Gateway's trusted WebSocket boundary."""

    settings: GameSettings = websocket.app.state.settings
    if settings.environment.value in {"development", "test"}:
        if settings.game_service_development_user_id is None:
            raise WebSocketException(
                code=WS_1008_POLICY_VIOLATION,
                reason="Development user context is not configured.",
            )
        return TrustedUserContext(user_id=settings.game_service_development_user_id)

    value = websocket.headers.get(GATEWAY_USER_ID_HEADER)
    if value is None:
        raise WebSocketException(
            code=WS_1008_POLICY_VIOLATION,
            reason="Trusted API Gateway user context is required.",
        )
    try:
        return TrustedUserContext(user_id=UUID(value))
    except ValueError:
        raise WebSocketException(
            code=WS_1008_POLICY_VIOLATION,
            reason="Trusted API Gateway user context is invalid.",
        ) from None


def require_trusted_internal_context(request: Request) -> TrustedInternalContext:
    settings: GameSettings = request.app.state.settings
    if (
        settings.environment.value in {"development", "test"}
        and settings.game_service_development_internal_commands_enabled
    ):
        return TrustedInternalContext(caller="local-development")

    caller = request.headers.get(INTERNAL_CALLER_HEADER)
    if caller is None or not caller.strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Trusted internal service context is required.",
        )
    return TrustedInternalContext(caller=caller.strip())
