from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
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

router = APIRouter(prefix="/api/v1/arena", tags=["arena"])


class StartArenaRoundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(default="ETH-USDT", min_length=3, max_length=24)
    initial_margin: Literal[1, 5, 10] = 10
    base_leverage: Literal[50, 100, 200] = 100


class ArenaActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_type: ArenaActionType


def _get_engine(request: Request) -> PerpetualArenaEngine:
    engine = getattr(request.app.state, "arena_engine", None)
    if engine is None:
        engine = PerpetualArenaEngine()
        request.app.state.arena_engine = engine
    return engine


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
