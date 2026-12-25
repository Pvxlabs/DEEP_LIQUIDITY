from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from ..context import TrustedUserContext, require_trusted_user_context
from ..services.arena import (
    ArenaActionType,
    ArenaPlayerStats,
    ArenaRoundFinishedError,
    ArenaRoundNotFoundError,
    ArenaRoundSnapshot,
    PerpetualArenaEngine,
)
from .arena_agent import ArenaActiveRoundResponse, agent_router, get_or_create_arena_engine
from .arena_mcp import mcp_router

router = APIRouter(prefix="/api/v1/arena", tags=["arena"])
router.include_router(agent_router)
router.include_router(mcp_router)


class StartArenaRoundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(default="ETH-USDT", min_length=3, max_length=24)
    initial_margin: Literal[1, 5, 10] = 10
    base_leverage: Literal[50, 100, 200] = 100


class ArenaActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_type: ArenaActionType


def _get_engine(request: Request) -> PerpetualArenaEngine:
    return get_or_create_arena_engine(request.app.state)


@router.get("/stats", response_model=ArenaPlayerStats)
def get_arena_stats(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaPlayerStats:
    return _get_engine(request).get_stats(user_context.user_id)


@router.post("/rounds", response_model=ArenaRoundSnapshot, status_code=status.HTTP_201_CREATED)
def start_arena_round(
    payload: StartArenaRoundRequest,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaRoundSnapshot:
    return _get_engine(request).start_round(
        user_id=user_context.user_id,
        symbol=payload.symbol,
        initial_margin=float(payload.initial_margin),
        base_leverage=int(payload.base_leverage),
        market_provider=getattr(request.app.state, "market_provider", None),
    )


@router.get("/rounds/active", response_model=ArenaActiveRoundResponse)
def get_active_arena_round(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    auto_start: bool = Query(default=False),
) -> ArenaActiveRoundResponse:
    engine = _get_engine(request)
    snap = engine.get_active_round(
        user_id=user_context.user_id,
        market_provider=getattr(request.app.state, "market_provider", None),
        auto_create=auto_start,
    )
    return ArenaActiveRoundResponse(
        round=snap,
        policy=engine.get_policy(user_context.user_id),
        triggers=engine.get_triggers(user_context.user_id),
    )


@router.get("/rounds/{round_id}", response_model=ArenaRoundSnapshot)
def get_arena_round(
    round_id: UUID,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaRoundSnapshot:
    try:
        return _get_engine(request).get_round(
            user_id=user_context.user_id,
            round_id=round_id,
            market_provider=getattr(request.app.state, "market_provider", None),
        )
    except ArenaRoundNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arena round not found.") from None


@router.post("/rounds/{round_id}/action", response_model=ArenaRoundSnapshot)
def submit_arena_action(
    round_id: UUID,
    payload: ArenaActionRequest,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaRoundSnapshot:
    try:
        return _get_engine(request).execute_action(
            user_id=user_context.user_id,
            round_id=round_id,
            action_type=payload.action_type,
            market_provider=getattr(request.app.state, "market_provider", None),
        )
    except ArenaRoundNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arena round not found.") from None
    except ArenaRoundFinishedError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
