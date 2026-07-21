from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request, status

from .config.settings import RankingSettings

GATEWAY_USER_ID_HEADER = "X-Deep-Liquidity-User-Id"


@dataclass(frozen=True)
class TrustedUserContext:
    """Identity resolved by API Gateway before invoking Ranking Service."""

    user_id: UUID


def require_trusted_user_context(request: Request) -> TrustedUserContext:
    """Require gateway identity without parsing JWTs in Ranking Service."""

    settings: RankingSettings = request.app.state.settings
    if settings.environment.value in {"development", "test"}:
        if settings.ranking_service_development_user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Development user context is not configured.",
            )
        return TrustedUserContext(user_id=settings.ranking_service_development_user_id)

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
