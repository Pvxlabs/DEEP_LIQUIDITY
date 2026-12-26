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
    GROUP_C_SYMBOLS,
    PerpetualArenaEngine,
    resolve_fee_group,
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


SUPPORTED_ARENA_MARKETS: tuple[str, ...] = (
    "ETH-USDT",
    "SOL-USDT",
    "SUI-USDT",
    "HYPE-USDT",
    "NVDA-USDT",
    "TSLA-USDT",
    "MSTR-USDT",
    "MU-USDT",
)


class ArenaMarketSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str
    category: Literal["CRYPTO", "RWA"]
    fee_group: str
    taker_fee_rate: float
    taker_fee_bps: float
    round_trip_fee_bps: float
    mark_price: float | None = None
    change_60s_pct: float | None = None
    vol_60s_bps: float | None = None
    volume_60s_usdt: float | None = None
    available: bool = True


class ArenaMarketsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markets: list[ArenaMarketSummary]


@router.get("/markets", response_model=ArenaMarketsResponse)
def list_arena_markets(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaMarketsResponse:
    _ = user_context
    market_provider = getattr(request.app.state, "market_provider", None)
    get_recent_candles = getattr(market_provider, "get_recent_candles", None)
    out: list[ArenaMarketSummary] = []
    for sym in SUPPORTED_ARENA_MARKETS:
        grp, fee_rate = resolve_fee_group(sym)
        cat: Literal["CRYPTO", "RWA"] = "RWA" if sym in GROUP_C_SYMBOLS else "CRYPTO"
        mark_price: float | None = None
        change_pct: float | None = None
        vol_bps: float | None = None
        vol_usdt: float | None = None
        available = False
        if callable(get_recent_candles):
            try:
                candles = list(get_recent_candles(sym, count=60))
                if candles:
                    available = True
                    first_open = float(candles[0].get("open") or candles[0].get("close") or 0.0)
                    last_close = float(candles[-1].get("close") or 0.0)
                    if last_close > 0:
                        mark_price = round(last_close, 4)
                        if first_open > 0:
                            change_pct = round((last_close - first_open) / first_open * 100.0, 3)
                        hi = max(float(c.get("high") or last_close) for c in candles)
                        lo = min(float(c.get("low") or last_close) for c in candles)
                        vol_bps = round((hi - lo) / last_close * 10000.0, 1)
                        vol_usdt = round(
                            sum(float(c.get("volume") or 0.0) * float(c.get("close") or last_close) for c in candles),
                            2,
                        )
            except Exception:
                available = False
        out.append(
            ArenaMarketSummary(
                symbol=sym,
                category=cat,
                fee_group=grp,
                taker_fee_rate=fee_rate,
                taker_fee_bps=round(fee_rate * 10000.0, 2),
                round_trip_fee_bps=round(fee_rate * 20000.0, 2),
                mark_price=mark_price,
                change_60s_pct=change_pct,
                vol_60s_bps=vol_bps,
                volume_60s_usdt=vol_usdt,
                available=available,
            )
        )
    return ArenaMarketsResponse(markets=out)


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
