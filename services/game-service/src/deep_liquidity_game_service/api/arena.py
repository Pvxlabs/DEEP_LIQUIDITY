from __future__ import annotations

from datetime import UTC, datetime
from math import floor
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


class ArenaCandleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open: float
    high: float
    low: float
    close: float
    volume: float
    flow: float
    timestamp: str
    ts_ns: int | None = None


class ArenaCandlesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str
    tf: str
    candles: list[ArenaCandleItem]


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return parsed if parsed == parsed and parsed not in (float("inf"), float("-inf")) else default


def _candle_epoch_seconds(candle: dict[str, object]) -> float | None:
    ts_ns = candle.get("ts_ns")
    if ts_ns is not None:
        try:
            return float(ts_ns) / 1_000_000_000.0
        except (TypeError, ValueError):
            pass
    timestamp = candle.get("timestamp")
    if isinstance(timestamp, str) and timestamp:
        try:
            return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _aggregate_candles(
    raw_candles: list[dict[str, object]],
    *,
    bucket_seconds: int,
    limit: int,
    max_epoch: float | None = None,
) -> list[ArenaCandleItem]:
    parsed: list[tuple[float, dict[str, object]]] = []
    for candle in raw_candles:
        epoch = _candle_epoch_seconds(candle)
        if epoch is None:
            continue
        if max_epoch is not None and epoch > max_epoch + 1e-6:
            continue
        parsed.append((epoch, candle))
    # Never trust raw ordering: sort chronologically before OHLC aggregation so
    # open/close are taken from the true earliest/latest tick in each bucket.
    parsed.sort(key=lambda item: item[0])

    buckets: dict[int, dict[str, float | int]] = {}
    for epoch, candle in parsed:
        close = _safe_float(candle.get("close"), _safe_float(candle.get("price")))
        open_px = _safe_float(candle.get("open"), close) or close
        if close <= 0 and open_px <= 0:
            continue
        if close <= 0:
            close = open_px
        if open_px <= 0:
            open_px = close
        high = max(_safe_float(candle.get("high"), max(open_px, close)), open_px, close)
        raw_low = _safe_float(candle.get("low"), min(open_px, close))
        low = min(raw_low if raw_low > 0 else min(open_px, close), open_px, close)
        volume = max(0.0, _safe_float(candle.get("volume")))
        flow = max(-1.0, min(1.0, _safe_float(candle.get("flow"))))
        bucket = int(floor(epoch / bucket_seconds)) * bucket_seconds
        existing = buckets.get(bucket)
        if existing is None:
            buckets[bucket] = {
                "open": open_px,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "flow_weighted": flow * volume,
                "flow_sum": flow,
                "count": 1,
            }
            continue
        existing["high"] = max(float(existing["high"]), high)
        existing["low"] = min(float(existing["low"]), low)
        existing["close"] = close
        existing["volume"] = float(existing["volume"]) + volume
        existing["flow_weighted"] = float(existing["flow_weighted"]) + flow * volume
        existing["flow_sum"] = float(existing["flow_sum"]) + flow
        existing["count"] = int(existing["count"]) + 1

    out: list[ArenaCandleItem] = []
    for bucket in sorted(buckets.keys())[-limit:]:
        item = buckets[bucket]
        volume = float(item["volume"])
        count = max(1, int(item["count"]))
        flow = float(item["flow_weighted"]) / volume if volume > 0 else float(item["flow_sum"]) / count
        ts_iso = datetime.fromtimestamp(bucket, tz=UTC).isoformat().replace("+00:00", "Z")
        out.append(
            ArenaCandleItem(
                open=round(float(item["open"]), 6),
                high=round(float(item["high"]), 6),
                low=round(float(item["low"]), 6),
                close=round(float(item["close"]), 6),
                volume=round(volume, 6),
                flow=round(max(-1.0, min(1.0, flow)), 4),
                timestamp=ts_iso,
                ts_ns=bucket * 1_000_000_000,
            )
        )
    return out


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

@router.get("/candles", response_model=ArenaCandlesResponse)
def get_arena_candles(
    request: Request,
    symbol: str = Query(default="ETH-USDT", min_length=3, max_length=24),
    tf: str = Query(default="1m"),
    limit: int = Query(default=60, ge=1, le=300),
) -> ArenaCandlesResponse:
    normalized_symbol = symbol.strip().upper()
    timeframe = tf.strip().lower()
    if timeframe in {"1m", "60s", "m1", "1min"}:
        bucket_seconds = 60
    elif timeframe in {"1s", "s1", "1sec"}:
        bucket_seconds = 1
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported timeframe: {tf}",
        )
    market_provider = getattr(request.app.state, "market_provider", None)
    get_recent_candles = getattr(market_provider, "get_recent_candles", None)
    raw_candles: list[dict[str, object]] = []
    if callable(get_recent_candles):
        try:
            raw_candles = list(get_recent_candles(normalized_symbol, count=limit * bucket_seconds))
        except Exception:
            raw_candles = []

    # Pin aggregated candles to the current live tick: never emit a bucket past the
    # live tick timestamp, and make the latest candle close match the live tick price.
    live_tick_epoch: float | None = None
    live_tick_price: float | None = None
    get_ticker = getattr(market_provider, "get_ticker", None)
    if callable(get_ticker):
        try:
            ticker_read = get_ticker(normalized_symbol)
            ticker_data = getattr(ticker_read, "data", None)
            if ticker_data is not None:
                raw_price = _safe_float(getattr(ticker_data, "price", None), 0.0)
                if raw_price > 0:
                    live_tick_price = raw_price
                ticker_ts = getattr(ticker_data, "timestamp", None)
                if isinstance(ticker_ts, datetime):
                    live_tick_epoch = ticker_ts.timestamp()
                elif isinstance(ticker_ts, str) and ticker_ts:
                    try:
                        live_tick_epoch = datetime.fromisoformat(
                            ticker_ts.replace("Z", "+00:00")
                        ).timestamp()
                    except ValueError:
                        live_tick_epoch = None
        except Exception:
            live_tick_epoch = None
            live_tick_price = None

    candles = _aggregate_candles(
        raw_candles,
        bucket_seconds=bucket_seconds,
        limit=limit,
        max_epoch=live_tick_epoch,
    )
    if candles and live_tick_price is not None:
        last = candles[-1]
        rounded_live = round(float(live_tick_price), 6)
        candles[-1] = ArenaCandleItem(
            open=last.open,
            high=round(max(last.high, rounded_live), 6),
            low=round(min(last.low, rounded_live), 6),
            close=rounded_live,
            volume=last.volume,
            flow=last.flow,
            timestamp=last.timestamp,
            ts_ns=last.ts_ns,
        )
    return ArenaCandlesResponse(symbol=normalized_symbol, tf="1m" if bucket_seconds == 60 else "1s", candles=candles)
