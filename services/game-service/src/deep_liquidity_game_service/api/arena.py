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
    bid: float | None = None
    ask: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None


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


def _optional_float(value: object, *, positive: bool = False) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    if positive and parsed <= 0:
        return None
    if not positive and parsed < 0:
        return None
    return parsed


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

    buckets: dict[int, dict[str, float | int | None]] = {}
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
        bid = _optional_float(candle.get("bid"), positive=True)
        ask = _optional_float(candle.get("ask"), positive=True)
        if bid is not None and ask is not None and ask < bid:
            bid = None
            ask = None
        bid_qty = _optional_float(candle.get("bid_qty"))
        ask_qty = _optional_float(candle.get("ask_qty"))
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
                "bid": bid,
                "ask": ask,
                "bid_qty": bid_qty,
                "ask_qty": ask_qty,
            }
            continue
        existing["high"] = max(float(existing["high"]), high)
        existing["low"] = min(float(existing["low"]), low)
        existing["close"] = close
        existing["volume"] = float(existing["volume"]) + volume
        existing["flow_weighted"] = float(existing["flow_weighted"]) + flow * volume
        existing["flow_sum"] = float(existing["flow_sum"]) + flow
        existing["count"] = int(existing["count"]) + 1
        if bid is not None and ask is not None:
            existing["bid"] = bid
            existing["ask"] = ask
            existing["bid_qty"] = bid_qty
            existing["ask_qty"] = ask_qty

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
                bid=round(float(item["bid"]), 6) if item["bid"] is not None else None,
                ask=round(float(item["ask"]), 6) if item["ask"] is not None else None,
                bid_qty=round(float(item["bid_qty"]), 6) if item["bid_qty"] is not None else None,
                ask_qty=round(float(item["ask_qty"]), 6) if item["ask_qty"] is not None else None,
            )
        )
    return out


def _merge_historical_1m(
    historical: list[dict[str, object]],
    live_raw_1s: list[dict[str, object]],
    *,
    limit: int,
    max_epoch: float | None = None,
) -> list[ArenaCandleItem]:
    """Merge REST 1m history with live 1s/tick tail without double counting volume."""

    historical_items = _aggregate_candles(
        historical,
        bucket_seconds=60,
        limit=limit,
        max_epoch=max_epoch,
    )
    if not live_raw_1s:
        return historical_items
    live_items = _aggregate_candles(
        live_raw_1s,
        bucket_seconds=60,
        limit=min(limit, 10),
        max_epoch=max_epoch,
    )
    if not live_items:
        return historical_items

    by_ts: dict[int, ArenaCandleItem] = {
        int(item.ts_ns or 0): item for item in historical_items
    }
    first_hist = int(historical_items[0].ts_ns or 0) if historical_items else None
    for live in live_items:
        ts = int(live.ts_ns or 0)
        if first_hist is not None and ts < first_hist:
            continue
        existing = by_ts.get(ts)
        if existing is None:
            by_ts[ts] = live
            continue
        use_live_flow = live.volume > 0 or existing.volume <= 0
        by_ts[ts] = ArenaCandleItem(
            open=existing.open,
            high=round(max(existing.high, live.high), 6),
            low=round(min(existing.low, live.low), 6),
            close=live.close,
            volume=round(max(existing.volume, live.volume), 6),
            flow=live.flow if use_live_flow else existing.flow,
            timestamp=existing.timestamp,
            ts_ns=ts,
            bid=live.bid if live.bid is not None else existing.bid,
            ask=live.ask if live.ask is not None else existing.ask,
            bid_qty=live.bid_qty if live.bid_qty is not None else existing.bid_qty,
            ask_qty=live.ask_qty if live.ask_qty is not None else existing.ask_qty,
        )
    return [by_ts[key] for key in sorted(by_ts.keys())][-limit:]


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

    # Pin aggregated candles to the current live tick: never emit a bucket past the
    # live tick timestamp, and make the latest candle close match the live tick price.
    live_tick_epoch: float | None = None
    live_tick_price: float | None = None
    live_bbo: dict[str, float] | None = None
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
    get_bbo = getattr(market_provider, "get_bbo", None)
    if callable(get_bbo):
        try:
            raw_bbo = get_bbo(normalized_symbol)
            if isinstance(raw_bbo, dict):
                live_bbo = raw_bbo
        except Exception:
            live_bbo = None

    historical_1m: list[dict[str, object]] = []
    if bucket_seconds == 60:
        get_historical_1m = getattr(market_provider, "get_historical_1m_candles", None)
        if callable(get_historical_1m):
            try:
                historical_1m = list(get_historical_1m(normalized_symbol, limit=limit))
            except Exception:
                historical_1m = []

    get_recent_candles = getattr(market_provider, "get_recent_candles", None)
    raw_candles: list[dict[str, object]] = []
    if callable(get_recent_candles):
        try:
            # When REST 1m history is available, only pull the live 1s window for tail merge.
            recent_count = min(limit * bucket_seconds, 600) if historical_1m else limit * bucket_seconds
            raw_candles = list(get_recent_candles(normalized_symbol, count=recent_count))
        except Exception:
            raw_candles = []

    if historical_1m:
        candles = _merge_historical_1m(
            historical_1m,
            raw_candles if bucket_seconds == 60 else [],
            limit=limit,
            max_epoch=live_tick_epoch,
        )
    else:
        candles = _aggregate_candles(
            raw_candles,
            bucket_seconds=bucket_seconds,
            limit=limit,
            max_epoch=live_tick_epoch,
        )
    if candles and live_tick_price is not None:
        last = candles[-1]
        rounded_live = round(float(live_tick_price), 6)
        live_bid = _optional_float((live_bbo or {}).get("bid"), positive=True)
        live_ask = _optional_float((live_bbo or {}).get("ask"), positive=True)
        used_bid = live_bid if live_bid is not None and live_ask is not None and live_ask >= live_bid else last.bid
        used_ask = live_ask if live_bid is not None and live_ask is not None and live_ask >= live_bid else last.ask
        used_bid_qty = (
            _optional_float((live_bbo or {}).get("bid_qty"))
            if used_bid is not None and used_bid == live_bid
            else last.bid_qty
        )
        used_ask_qty = (
            _optional_float((live_bbo or {}).get("ask_qty"))
            if used_ask is not None and used_ask == live_ask
            else last.ask_qty
        )
        candles[-1] = ArenaCandleItem(
            open=last.open,
            high=round(max(last.high, rounded_live), 6),
            low=round(min(last.low, rounded_live), 6),
            close=rounded_live,
            volume=last.volume,
            flow=last.flow,
            timestamp=last.timestamp,
            ts_ns=last.ts_ns,
            bid=used_bid,
            ask=used_ask,
            bid_qty=used_bid_qty,
            ask_qty=used_ask_qty,
        )
    return ArenaCandlesResponse(symbol=normalized_symbol, tf="1m" if bucket_seconds == 60 else "1s", candles=candles)
