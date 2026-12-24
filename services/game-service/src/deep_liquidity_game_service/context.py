from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, WebSocket, WebSocketException, status
from starlette.status import WS_1008_POLICY_VIOLATION

from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    TRUSTED_INTERNAL_CONTEXT_HEADER,
    TrustedContextError,
    verify_trusted_internal_context,
    verify_trusted_request_context,
)

from .config.settings import GameSettings

GAME_SERVICE_CONTEXT = "game-service"
INTERNAL_CALLER_HEADER = "X-Deep-Liquidity-Internal-Caller"


@dataclass(frozen=True)
class TrustedUserContext:
    """Gateway-authenticated identity scoped to the Game Service."""

    user_id: UUID
    request_id: UUID
    service_context: str


@dataclass(frozen=True)
class TrustedInternalContext:
    """Identity of a private service permitted to issue lifecycle commands."""

    caller: str
    request_id: UUID
    service_context: str


def require_trusted_user_context(request: Request) -> TrustedUserContext:
    settings = request.app.state.settings
    development_user_id = getattr(settings, "game_service_development_user_id", None)
    if settings.environment.value in {"development", "test"} and development_user_id is not None:
        return _development_context(development_user_id)
    return _context_from_envelope(
        request.headers.get(TRUSTED_CONTEXT_HEADER),
        signing_key=_signing_key(settings),
    )


def require_trusted_websocket_user_context(websocket: WebSocket) -> TrustedUserContext:
    """Resolve identity only from local development context or signed gateway context."""

    settings = websocket.app.state.settings
    development_user_id = getattr(settings, "game_service_development_user_id", None)
    if settings.environment.value in {"development", "test"} and development_user_id is not None:
        return _development_context(development_user_id)
    try:
        return _context_from_envelope(
            websocket.headers.get(TRUSTED_CONTEXT_HEADER),
            signing_key=_signing_key(settings),
        )
    except HTTPException as error:
        raise WebSocketException(code=WS_1008_POLICY_VIOLATION, reason=error.detail) from None


def require_trusted_internal_context(request: Request) -> TrustedInternalContext:
    settings: GameSettings = request.app.state.settings
    if (
        settings.environment.value in {"development", "test"}
        and settings.game_service_development_internal_commands_enabled
    ):
        return TrustedInternalContext(
            caller="local-development",
            request_id=uuid4(),
            service_context=GAME_SERVICE_CONTEXT,
        )

    try:
        context = verify_trusted_internal_context(
            request.headers.get(TRUSTED_INTERNAL_CONTEXT_HEADER),
            signing_key=_signing_key(settings),
            expected_service_context=GAME_SERVICE_CONTEXT,
        )
    except TrustedContextError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Trusted internal service context is required.",
        ) from None
    return TrustedInternalContext(
        caller=context.caller,
        request_id=context.request_id,
        service_context=context.service_context,
    )


def _development_context(user_id: UUID) -> TrustedUserContext:
    return TrustedUserContext(
        user_id=user_id,
        request_id=uuid4(),
        service_context=GAME_SERVICE_CONTEXT,
    )


def _context_from_envelope(envelope: str | None, *, signing_key: str | None) -> TrustedUserContext:
    try:
        context = verify_trusted_request_context(
            envelope,
            signing_key=signing_key,
            expected_service_context=GAME_SERVICE_CONTEXT,
        )
    except TrustedContextError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Trusted API Gateway user context is required.",
        ) from None
    return TrustedUserContext(
        user_id=context.user_id,
        request_id=context.request_id,
        service_context=context.service_context,
    )


def _signing_key(settings: object) -> str | None:
    value = getattr(settings, "trusted_context_signing_key", None)
    return value.get_secret_value() if value is not None else None
