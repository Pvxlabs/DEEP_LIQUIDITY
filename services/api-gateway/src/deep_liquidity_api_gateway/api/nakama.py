from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict

from deep_liquidity_game_service.models import GameSession
from deep_liquidity_nakama_adapter import (
    NakamaRuntimeAdapter,
    NakamaSessionRevokedError,
    NakamaTransportError,
)

from ..authentication import (
    AuthenticatedGatewayIdentity,
    GatewayAuthenticationError,
    authenticate_bearer_token,
    verify_active_gateway_session,
)
from ..config.settings import GatewaySettings

router = APIRouter(prefix="/api/v1/realtime/nakama", tags=["nakama-transport"])


class NakamaSessionExchangeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deep_user_id: UUID
    deep_session_id: UUID
    nakama_user_id: UUID
    nakama_session_id: UUID
    scoped_token: str
    issued_at: datetime
    expires_at: datetime
    replaces_deep_auth: Literal[False] = False
    transport_base_url: str | None = None


class NakamaSessionRevokeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deep_session_id: UUID
    revoked_count: int
    revoked: bool = True


class NakamaMatchBindingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deep_session_id: UUID
    match_id: str
    room_label: str
    bound_at: datetime


def _authenticate_request(request: Request) -> tuple[AuthenticatedGatewayIdentity, UUID]:
    settings: GatewaySettings = request.app.state.settings
    request_id = uuid4()
    try:
        identity = authenticate_bearer_token(
            request.headers.get("authorization"),
            settings=settings,
        )
        with request.app.state.database.session() as database_session:
            verify_active_gateway_session(database_session, identity)
    except GatewayAuthenticationError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return identity, request_id


def _require_nakama_adapter(request: Request) -> object:
    adapter = getattr(request.app.state, "nakama_adapter", None)
    if adapter is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Nakama transport adapter is not enabled.",
        )
    return adapter


@router.post("/session", response_model=NakamaSessionExchangeResponse)
def exchange_nakama_session(request: Request) -> NakamaSessionExchangeResponse:
    """Broker a separately scoped Nakama transport session from a verified DEEP Auth JWT."""

    identity, request_id = _authenticate_request(request)
    adapter = _require_nakama_adapter(request)
    settings: GatewaySettings = request.app.state.settings
    try:
        grant = adapter.exchange_session(  # type: ignore[attr-defined]
            identity.user_id,
            deep_session_id=identity.session_id,
            request_id=request_id,
        )
    except NakamaSessionRevokedError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except NakamaTransportError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from None

    transport_base_url = (
        settings.nakama_base_url if isinstance(adapter, NakamaRuntimeAdapter) else None
    )
    return NakamaSessionExchangeResponse(
        deep_user_id=grant.deep_user_id,
        deep_session_id=grant.deep_session_id,
        nakama_user_id=grant.nakama_user_id,
        nakama_session_id=grant.nakama_session_id,
        scoped_token=grant.scoped_token,
        issued_at=grant.issued_at,
        expires_at=grant.expires_at,
        replaces_deep_auth=grant.replaces_deep_auth,
        transport_base_url=transport_base_url,
    )


@router.delete("/session", response_model=NakamaSessionRevokeResponse)
def revoke_nakama_session(request: Request) -> NakamaSessionRevokeResponse:
    """Revoke Nakama transport credentials bound to the caller's active DEEP Auth session."""

    identity, _ = _authenticate_request(request)
    adapter = _require_nakama_adapter(request)
    try:
        revoked_count = adapter.revoke_deep_session(  # type: ignore[attr-defined]
            identity.user_id,
            deep_session_id=identity.session_id,
        )
    except NakamaTransportError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from None

    return NakamaSessionRevokeResponse(
        deep_session_id=identity.session_id,
        revoked_count=revoked_count,
        revoked=True,
    )


@router.get("/sessions/{game_session_id}/binding", response_model=NakamaMatchBindingResponse)
def get_nakama_match_binding(
    game_session_id: UUID,
    request: Request,
) -> NakamaMatchBindingResponse:
    """Return the operational Nakama match binding for a game session owned by the caller."""

    identity, _ = _authenticate_request(request)
    adapter = _require_nakama_adapter(request)

    with request.app.state.database.session() as database_session:
        game_session = database_session.get(GameSession, game_session_id)
        if game_session is None or game_session.user_id != identity.user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Game session not found.",
            )

    binding = adapter.get_binding(game_session_id)  # type: ignore[attr-defined]
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Nakama match binding exists for this game session.",
        )

    return NakamaMatchBindingResponse(
        deep_session_id=binding.deep_session_id,
        match_id=binding.match_id,
        room_label=binding.room_label,
        bound_at=binding.bound_at,
    )
