from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status

from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    TrustedContextError,
    verify_trusted_request_context,
)

PAPER_TRADING_SERVICE_CONTEXT = "paper-trading-service"


@dataclass(frozen=True)
class TrustedUserContext:
    """Gateway-authenticated identity scoped to the Paper Trading Service."""

    user_id: UUID
    request_id: UUID
    service_context: str


def require_trusted_user_context(request: Request) -> TrustedUserContext:
    """Require a signed, target-bound gateway identity without parsing client JWTs."""

    settings = request.app.state.settings
    development_user_id = getattr(settings, "paper_trading_development_user_id", None)
    if settings.environment.value in {"development", "test"} and development_user_id is not None:
        return TrustedUserContext(
            user_id=development_user_id,
            request_id=uuid4(),
            service_context=PAPER_TRADING_SERVICE_CONTEXT,
        )
    signing_key = getattr(settings, "trusted_context_signing_key", None)
    try:
        context = verify_trusted_request_context(
            request.headers.get(TRUSTED_CONTEXT_HEADER),
            signing_key=signing_key.get_secret_value() if signing_key is not None else None,
            expected_service_context=PAPER_TRADING_SERVICE_CONTEXT,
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
