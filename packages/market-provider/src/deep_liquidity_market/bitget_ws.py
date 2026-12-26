from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid5

import websockets

from .bitget import (
    DEFAULT_BITGET_BASE_URL,
    BitgetPublicMarketProvider,
    HttpGetFn,
    _normalize_symbol,
    _parse_decimal,
    _parse_ms_timestamp,
    to_bitget_symbol,
)
from .contracts import (
    MarketEvent,
    MarketEventKind,
    MarketFlow,
    MarketRead,
    Ticker,
)
from .market_state import MarketState, MarketStateEngine

logger = logging.getLogger(__name__)

_DEFAULT_WS_HOST = "ws.bitget.com"
_DEFAULT_WS_PATH = "/v2/ws/public"
_ZERO = Decimal("0")
_ONE = Decimal("1")
_NEG_ONE = Decimal("-1")
_MAX_OBSERVATIONS = 64
_MAX_CANDLE_SECONDS = 600
_HIST_1M_CACHE_TTL_SECONDS = 15.0
_HIST_1M_COOLDOWN_SECONDS = 15.0
_MAX_HIST_1M_LIMIT = 300

# Full default SNIPED perpetual universe:
# Group A (BTC/ETH/SOL), Group B (SUI/HYPE), Group C RWA (NVDA/TSLA/MSTR/MU).
DEFAULT_BITGET_SYMBOLS: tuple[str, ...] = (
    "BTC-USDT",
    "ETH-USDT",
    "SOL-USDT",
    "SUI-USDT",
    "HYPE-USDT",
    "NVDA-USDT",
    "TSLA-USDT",
    "MSTR-USDT",
    "MU-USDT",
)


def default_bitget_ws_url() -> str:
    env_url = os.getenv("BITGET_PUBLIC_WS_URL", "").strip()
    if env_url:
        return env_url
    return f"wss://{_DEFAULT_WS_HOST}{_DEFAULT_WS_PATH}"


class BitgetWebSocketMarketProvider(BitgetPublicMarketProvider):
    """Bitget V2 public WebSocket + public REST history market provider.

    Public market data only (instType=USDT-FUTURES perpetual, channels=ticker,books1,trade).
    Produces continuous 1s OHLCV+flow+BBO candles from live pushes and can backfill 1m
    historical candles through Bitget's public REST API without credentials.
    """

    def __init__(
        self,
        *,
        ws_url: str | None = None,
        base_url: str = DEFAULT_BITGET_BASE_URL,
        timeout_seconds: float = 3.0,
        stale_after_seconds: float = 10.0,
        cache_ttl_seconds: float = 0.5,
        poll_interval_seconds: float = 1.0,
        ping_interval_seconds: float = 25.0,
        initial_symbols: tuple[str, ...] = DEFAULT_BITGET_SYMBOLS,
        http_get: HttpGetFn | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            stale_after_seconds=stale_after_seconds,
            cache_ttl_seconds=cache_ttl_seconds,
            poll_interval_seconds=poll_interval_seconds,
            http_get=http_get,
            clock=clock,
        )
        self._ws_url = ws_url or default_bitget_ws_url()
        self._ping_interval_seconds = ping_interval_seconds
        self._lock = threading.Lock()
        self._subscribed_map: dict[str, str] = {}
        self._ws_rows: dict[str, tuple[float, dict[str, Any]]] = {}
        self._event_history: dict[str, deque[MarketEvent[Ticker]]] = {}
        self._sequence_by_symbol: dict[str, int] = {}
        self._state_engine = MarketStateEngine()
        self._latest_market_state: dict[str, MarketState] = {}
        self._latest_market_state_seq: dict[str, int] = {}
        # Per-symbol 1-second candle buckets: sec_epoch -> [open, high, low, close, buy_vol, sell_vol]
        self._candle_buckets: dict[str, dict[int, list[float]]] = {}
        # Real BBO state from books1/ticker: normalized -> (mono, bid, ask, bid_qty, ask_qty)
        self._bbo_by_symbol: dict[str, tuple[float, float, float, float, float]] = {}
        # Per-second BBO snapshots: normalized -> sec_epoch -> (bid, ask, bid_qty, ask_qty)
        self._bbo_buckets: dict[str, dict[int, tuple[float, float, float, float]]] = {}
        # Public REST 1m history cache/cooldown: normalized -> (mono, rows, fetched_limit)
        self._hist_1m_cache: dict[str, tuple[float, tuple[dict[str, Any], ...], int]] = {}
        self._hist_1m_cooldown_until: dict[str, float] = {}
        self._seed_attempted_at: dict[str, float] = {}
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._pending_subscribes: asyncio.Queue[str] | None = None

        for symbol in initial_symbols:
            self.ensure_subscribed(symbol)

    def ensure_subscribed(self, symbol: str) -> None:
        normalized = _normalize_symbol(symbol)
        bitget_symbol = to_bitget_symbol(normalized)
        with self._lock:
            already = bitget_symbol in self._subscribed_map
            self._subscribed_map[bitget_symbol] = normalized
        if not already and self._pending_subscribes is not None:
            try:
                self._pending_subscribes.put_nowait(bitget_symbol)
            except asyncio.QueueFull:
                pass

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._pending_subscribes = asyncio.Queue(maxsize=128)
        self._task = asyncio.create_task(self._run_ws_loop(), name="deep-liquidity-bitget-ws")

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def ingest_ws_message(self, raw_message: str | dict[str, Any], *, classify_state: bool = True) -> MarketState | None:
        """Parse one Bitget V2 public ticker or trade push frame and update live caches."""

        if isinstance(raw_message, str):
            if raw_message.strip().lower() == "pong":
                return None
            try:
                payload = json.loads(raw_message)
            except json.JSONDecodeError:
                return None
        else:
            payload = raw_message

        if not isinstance(payload, dict):
            return None
        arg = payload.get("arg")
        rows = payload.get("data")
        if not isinstance(arg, dict) or not isinstance(rows, list) or not rows:
            return None

        channel = arg.get("channel")
        if channel == "trade":
            inst_id = str(arg.get("instId") or "").strip().upper()
            if inst_id:
                self._record_trade_rows(inst_id, rows)
            return None

        if channel in {"books1", "books"}:
            inst_id = str(arg.get("instId") or "").strip().upper()
            if inst_id:
                action = str(payload.get("action") or "snapshot").strip().lower()
                self._record_books_rows(inst_id, action, rows)
            return None

        if channel != "ticker":
            return None

        last_state: MarketState | None = None
        for row in rows:
            if not isinstance(row, dict):
                continue
            inst_id = str(row.get("instId") or arg.get("instId") or "").strip().upper()
            if not inst_id:
                continue
            state = self._record_ticker_row(inst_id, row, classify_state=classify_state)
            if state is not None:
                last_state = state
        return last_state

    def _upsert_candle_locked(
        self,
        normalized: str,
        sec_epoch: int,
        price: float,
        buy_vol: float,
        sell_vol: float,
    ) -> None:
        if price <= 0.0:
            return
        buckets = self._candle_buckets.setdefault(normalized, {})
        bucket = buckets.get(sec_epoch)
        if bucket is None:
            buckets[sec_epoch] = [price, price, price, price, buy_vol, sell_vol]
            if len(buckets) > _MAX_CANDLE_SECONDS + 30:
                cutoff = sec_epoch - _MAX_CANDLE_SECONDS
                for old_sec in [k for k in buckets if k < cutoff]:
                    del buckets[old_sec]
        else:
            if price > bucket[1]:
                bucket[1] = price
            if price < bucket[2]:
                bucket[2] = price
            bucket[3] = price
            bucket[4] += buy_vol
            bucket[5] += sell_vol

    def _record_trade_rows(self, bitget_symbol: str, rows: list[Any]) -> None:
        with self._lock:
            normalized = self._subscribed_map.get(bitget_symbol, _normalize_symbol(bitget_symbol))
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    price = float(row.get("price") or row.get("px") or 0.0)
                    size = abs(float(row.get("size") or row.get("sz") or 0.0))
                    ts_ms = int(float(row.get("ts") or 0))
                except (TypeError, ValueError):
                    continue
                if price <= 0.0 or ts_ms <= 0:
                    continue
                side_str = str(row.get("side") or "").strip().lower()
                is_buy = side_str != "sell"
                sec_epoch = ts_ms // 1000
                self._upsert_candle_locked(
                    normalized,
                    sec_epoch,
                    price,
                    size if is_buy else 0.0,
                    0.0 if is_buy else size,
                )

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed == parsed and parsed not in (float("inf"), float("-inf")) else None

    @classmethod
    def _first_level(cls, levels: Any) -> tuple[float | None, float | None]:
        if not isinstance(levels, (list, tuple)) or not levels:
            return None, None
        top = levels[0]
        if not isinstance(top, (list, tuple)) or len(top) < 2:
            return None, None
        return cls._float_or_none(top[0]), cls._float_or_none(top[1])

    @classmethod
    def _extract_bbo(cls, row: dict[str, Any]) -> tuple[float | None, float | None, float | None, float | None]:
        def pick(*keys: str) -> Any:
            for key in keys:
                value = row.get(key)
                if value is not None and value != "":
                    return value
            return None

        bid = cls._float_or_none(pick("bidPr", "bid", "bidPrice", "bestBid"))
        ask = cls._float_or_none(pick("askPr", "ask", "askPrice", "bestAsk"))
        bid_qty = cls._float_or_none(pick("bidSz", "bidQty", "bidSize", "bid_qty"))
        ask_qty = cls._float_or_none(pick("askSz", "askQty", "askSize", "ask_qty"))
        return bid, ask, bid_qty, ask_qty

    def _upsert_bbo_locked(
        self,
        normalized: str,
        sec_epoch: int,
        *,
        bid: float | None,
        ask: float | None,
        bid_qty: float | None,
        ask_qty: float | None,
    ) -> None:
        if bid is None or ask is None or bid <= 0.0 or ask <= 0.0 or ask < bid:
            return
        bbo = (float(bid), float(ask), max(0.0, float(bid_qty or 0.0)), max(0.0, float(ask_qty or 0.0)))
        self._bbo_by_symbol[normalized] = (time.monotonic(), bbo[0], bbo[1], bbo[2], bbo[3])
        buckets = self._bbo_buckets.setdefault(normalized, {})
        buckets[sec_epoch] = bbo
        if len(buckets) > _MAX_CANDLE_SECONDS + 120:
            cutoff = sec_epoch - _MAX_CANDLE_SECONDS - 60
            for old_sec in [key for key in buckets if key < cutoff]:
                del buckets[old_sec]

    def _record_books_rows(self, bitget_symbol: str, action: str, rows: list[Any]) -> None:
        subscribed = self._subscribed_map.get(bitget_symbol)
        normalized = subscribed or _normalize_symbol(bitget_symbol)
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                ts_ms = int(float(row.get("ts") or 0))
            except (TypeError, ValueError):
                ts_ms = 0
            if ts_ms <= 0:
                ts_ms = int(self._clock().timestamp() * 1000)
            sec_epoch = ts_ms // 1000
            bid, bid_qty = self._first_level(row.get("bids") or row.get("b"))
            ask, ask_qty = self._first_level(row.get("asks") or row.get("a"))
            with self._lock:
                prev = self._bbo_by_symbol.get(normalized)
                if action == "snapshot":
                    if bid is None:
                        bid = prev[1] if prev and row.get("bids") is None else None
                    if ask is None:
                        ask = prev[2] if prev and row.get("asks") is None else None
                if bid is None and prev is not None:
                    bid, bid_qty = prev[1], prev[3]
                if ask is None and prev is not None:
                    ask, ask_qty = prev[2], prev[4]
                if bid_qty is None and prev is not None and bid == prev[1]:
                    bid_qty = prev[3]
                if ask_qty is None and prev is not None and ask == prev[2]:
                    ask_qty = prev[4]
                self._upsert_bbo_locked(
                    normalized,
                    sec_epoch,
                    bid=bid,
                    ask=ask,
                    bid_qty=bid_qty,
                    ask_qty=ask_qty,
                )

    def get_bbo(self, symbol: str) -> dict[str, float] | None:
        normalized = _normalize_symbol(symbol)
        with self._lock:
            entry = self._bbo_by_symbol.get(normalized)
        if entry is None or (time.monotonic() - entry[0]) > self._stale_after_seconds:
            return None
        return {
            "bid": float(entry[1]),
            "ask": float(entry[2]),
            "bid_qty": float(entry[3]),
            "ask_qty": float(entry[4]),
        }

    def _seed_recent_candles_if_needed(self, normalized: str) -> None:
        now_mono = time.monotonic()
        with self._lock:
            existing = len(self._candle_buckets.get(normalized, {}))
            last_try = self._seed_attempted_at.get(normalized, 0.0)
            if existing >= 30 or (now_mono - last_try) < 20.0:
                return
            self._seed_attempted_at[normalized] = now_mono

        bitget_symbol = to_bitget_symbol(normalized)
        query = urlencode(
            {
                "symbol": bitget_symbol,
                "productType": "USDT-FUTURES",
                "limit": "500",
            }
        )
        try:
            payload = self._http_get(
                f"{self._base_url}/api/v2/mix/market/fills?{query}",
                self._timeout_seconds,
            )
        except Exception:
            logger.debug("Bitget fills seed skipped for %s", normalized, exc_info=True)
            return

        if not isinstance(payload, dict) or str(payload.get("code", "")) != "00000":
            return
        rows = payload.get("data")
        if not isinstance(rows, list) or not rows:
            return
        # Fills come newest-first; sort ascending by ts so open/close are chronological.
        sorted_rows = sorted(
            (r for r in rows if isinstance(r, dict)),
            key=lambda r: int(float(r.get("ts") or 0)),
        )
        self._record_trade_rows(bitget_symbol, sorted_rows)

    def get_historical_1m_candles(self, symbol: str, limit: int = 120) -> list[dict[str, Any]]:
        """Backfill recent 1m perpetual candles from Bitget public REST with cache/cooldown."""

        normalized = _normalize_symbol(symbol)
        self.ensure_subscribed(normalized)
        safe_limit = max(1, min(int(limit), _MAX_HIST_1M_LIMIT))
        fetched_limit = max(120, safe_limit)
        now_mono = time.monotonic()

        with self._lock:
            cached = self._hist_1m_cache.get(normalized)
            if (
                cached is not None
                and (now_mono - cached[0]) < _HIST_1M_CACHE_TTL_SECONDS
                and cached[2] >= safe_limit
            ):
                return [dict(row) for row in cached[1][-safe_limit:]]
            if now_mono < self._hist_1m_cooldown_until.get(normalized, 0.0):
                return []

        bitget_symbol = to_bitget_symbol(normalized)
        query = urlencode(
            {
                "symbol": bitget_symbol,
                "productType": "USDT-FUTURES",
                "granularity": "1m",
                "limit": str(fetched_limit),
            }
        )
        url = f"{self._base_url}/api/v2/mix/market/candles?{query}"
        try:
            payload = self._http_get(url, self._timeout_seconds)
        except Exception:
            logger.debug("Bitget 1m history fetch failed for %s", normalized, exc_info=True)
            with self._lock:
                self._hist_1m_cooldown_until[normalized] = (
                    time.monotonic() + _HIST_1M_COOLDOWN_SECONDS
                )
            return []

        if not isinstance(payload, dict) or str(payload.get("code", "")) != "00000":
            with self._lock:
                self._hist_1m_cooldown_until[normalized] = (
                    time.monotonic() + _HIST_1M_COOLDOWN_SECONDS
                )
            return []
        rows = payload.get("data")
        if not isinstance(rows, list):
            with self._lock:
                self._hist_1m_cooldown_until[normalized] = (
                    time.monotonic() + _HIST_1M_COOLDOWN_SECONDS
                )
            return []

        dedup: dict[int, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                continue
            try:
                ts_ms = int(float(row[0]))
                open_p = float(row[1])
                high_p = float(row[2])
                low_p = float(row[3])
                close_p = float(row[4])
                volume = abs(float(row[5]))
            except (TypeError, ValueError):
                continue
            if ts_ms <= 0 or min(open_p, high_p, low_p, close_p) <= 0.0:
                continue
            ts_ns = ts_ms * 1_000_000
            bucket_sec = ts_ns // 1_000_000_000
            dedup[bucket_sec] = {
                "open": open_p,
                "high": max(high_p, open_p, close_p),
                "low": min(low_p, open_p, close_p),
                "close": close_p,
                "flow": 0.0,
                "volume": max(0.0, volume),
                "ts_ns": ts_ns,
                "timestamp": datetime.fromtimestamp(ts_ns / 1_000_000_000, tz=UTC).isoformat(),
            }
        parsed = [dedup[key] for key in sorted(dedup.keys())][-fetched_limit:]
        with self._lock:
            self._hist_1m_cache[normalized] = (
                time.monotonic(),
                tuple(dict(row) for row in parsed),
                fetched_limit,
            )
            self._hist_1m_cooldown_until.pop(normalized, None)
        return [dict(row) for row in parsed[-safe_limit:]]

    def _build_continuous_candles(self, normalized: str, count: int) -> list[dict[str, float | int | str]]:
        with self._lock:
            buckets = dict(self._candle_buckets.get(normalized, {}))
            bbo_buckets = dict(self._bbo_buckets.get(normalized, {}))
        if not buckets:
            return []

        keys = sorted(buckets.keys())
        end_sec = max(keys[-1], int(self._clock().timestamp()))
        start_sec = max(keys[0], end_sec - max(1, count) + 1)
        # Ensure we have a baseline close and BBO right before start_sec if available
        prev_close: float | None = None
        for k in keys:
            if k < start_sec:
                prev_close = buckets[k][3]
            else:
                break
        last_bbo: tuple[float, float, float, float] | None = None
        for k in sorted(bbo_buckets.keys()):
            if k <= start_sec:
                last_bbo = bbo_buckets[k]
            else:
                break

        out: list[dict[str, float | int | str]] = []
        for sec in range(start_sec, end_sec + 1):
            raw = buckets.get(sec)
            if raw is not None:
                open_raw, high_raw, low_raw, close_raw, buy_raw, sell_raw = raw
                open_p = prev_close if prev_close is not None else open_raw
                high_p = max(open_p, high_raw)
                low_p = min(open_p, low_raw)
                close_p = close_raw
                total_v = buy_raw + sell_raw
                flow = ((buy_raw - sell_raw) / total_v) if total_v > 0.0 else 0.0
                prev_close = close_p
            elif prev_close is not None:
                open_p = high_p = low_p = close_p = prev_close
                total_v = 0.0
                flow = 0.0
            else:
                continue

            bbo_at_sec = bbo_buckets.get(sec)
            if bbo_at_sec is not None:
                last_bbo = bbo_at_sec
            ts_ns = sec * 1_000_000_000
            ts_iso = datetime.fromtimestamp(sec, tz=UTC).isoformat()
            candle: dict[str, Any] = {
                "open": float(open_p),
                "high": float(high_p),
                "low": float(low_p),
                "close": float(close_p),
                "flow": max(-1.0, min(1.0, float(flow))),
                "volume": float(total_v),
                "ts_ns": ts_ns,
                "timestamp": ts_iso,
            }
            if last_bbo is not None:
                candle["bid"] = float(last_bbo[0])
                candle["ask"] = float(last_bbo[1])
                candle["bid_qty"] = float(last_bbo[2])
                candle["ask_qty"] = float(last_bbo[3])
            out.append(candle)
        return out[-count:]

    def get_recent_candles(self, symbol: str, count: int = 48) -> list[dict[str, float | int | str]]:
        normalized = _normalize_symbol(symbol)
        self.ensure_subscribed(normalized)
        self._seed_recent_candles_if_needed(normalized)
        candles = self._build_continuous_candles(normalized, max(1, count))
        if not candles:
            # Last-resort single bar from live ticker so chart never stalls empty
            read = self.get_ticker(normalized)
            if read.data is not None:
                p = float(read.data.price)
                sec = int(read.data.timestamp.timestamp())
                with self._lock:
                    self._upsert_candle_locked(normalized, sec, p, 0.0, 0.0)
                candles = self._build_continuous_candles(normalized, max(1, count))
        return candles

    def get_latest_candle(self, symbol: str) -> dict[str, float | int | str] | None:
        candles = self.get_recent_candles(symbol, count=2)
        if not candles:
            return None
        return candles[-1]

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        self.ensure_subscribed(symbol)
        normalized = _normalize_symbol(symbol)
        bitget_symbol = to_bitget_symbol(normalized)
        row = self._get_fresh_ws_row(bitget_symbol)
        if row is not None:
            try:
                timestamp = _parse_ms_timestamp(row["ts"])
                ticker = Ticker(
                    symbol=normalized,
                    price=_parse_decimal(row["lastPr"]),
                    volume=_parse_decimal(row.get("baseVolume", "0")),
                    timestamp=timestamp,
                )
                return self._read_with_freshness(ticker, source_timestamp=timestamp)
            except (KeyError, TypeError, ValueError):
                pass
        read = super().get_ticker(symbol)
        if read.data is not None:
            self._record_ticker_from_model(read.data)
        return read

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        self.ensure_subscribed(symbol)
        normalized = _normalize_symbol(symbol)
        now = self._clock()
        now_sec = int(now.timestamp())
        # Prefer rolling 8-second live trade orderflow imbalance when trades are present
        with self._lock:
            buckets = self._candle_buckets.get(normalized)
            if buckets:
                buy_sum = 0.0
                sell_sum = 0.0
                for sec in range(now_sec - 7, now_sec + 1):
                    b = buckets.get(sec)
                    if b is not None:
                        buy_sum += b[4]
                        sell_sum += b[5]
                total = buy_sum + sell_sum
                if total > 0.0:
                    imbalance = max(-1.0, min(1.0, (buy_sum - sell_sum) / total))
                    flow = MarketFlow(
                        symbol=normalized,
                        flow=Decimal(f"{imbalance:.4f}"),
                        timestamp=now,
                    )
                    return self._read_with_freshness(flow, source_timestamp=now)

        bitget_symbol = to_bitget_symbol(normalized)
        row = self._get_fresh_ws_row(bitget_symbol)
        if row is not None:
            try:
                timestamp = _parse_ms_timestamp(row["ts"])
                bid_size = _parse_decimal(row.get("bidSz", "0"))
                ask_size = _parse_decimal(row.get("askSz", "0"))
                total = bid_size + ask_size
                if total > _ZERO:
                    imbalance = (bid_size - ask_size) / total
                    flow_value = max(_NEG_ONE, min(_ONE, imbalance)).quantize(Decimal("0.0001"))
                else:
                    flow_value = _ZERO
                flow = MarketFlow(symbol=normalized, flow=flow_value, timestamp=timestamp)
                return self._read_with_freshness(flow, source_timestamp=timestamp)
            except (KeyError, TypeError, ValueError):
                pass
        return super().get_flow(symbol)

    def _classify_latest_state(self, normalized: str) -> MarketState | None:
        tail_len = max(self._state_engine.config.window_size + 2, 12)
        with self._lock:
            seq = self._sequence_by_symbol.get(normalized, 0)
            cached = self._latest_market_state.get(normalized)
            cached_seq = self._latest_market_state_seq.get(normalized, 0)
            if cached is not None and cached_seq == seq:
                return cached
            history = self._event_history.get(normalized)
            if not history:
                return cached
            snapshot = tuple(history)[-tail_len:]
        try:
            state_events = self._state_engine.classify(snapshot)
        except Exception:
            logger.debug("MarketStateEngine evaluation skipped for %s", normalized, exc_info=True)
            return cached
        if not state_events:
            return cached
        classified = state_events[-1].state
        with self._lock:
            self._latest_market_state[normalized] = classified
            self._latest_market_state_seq[normalized] = seq
        return classified

    def get_market_state(self, symbol: str) -> MarketState | None:
        """Return the latest classified MarketState for symbol (triggering REST seed if cold)."""

        normalized = _normalize_symbol(symbol)
        self.ensure_subscribed(normalized)
        state = self._classify_latest_state(normalized)
        if state is not None:
            return state
        self.get_ticker(normalized)
        return self._classify_latest_state(normalized)

    def _get_fresh_ws_row(self, bitget_symbol: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._ws_rows.get(bitget_symbol)
        if entry is None:
            return None
        if (time.monotonic() - entry[0]) > self._stale_after_seconds:
            return None
        return entry[1]

    def _record_ticker_row(self, bitget_symbol: str, row: dict[str, Any], *, classify_state: bool = True) -> MarketState | None:
        with self._lock:
            normalized = self._subscribed_map.get(bitget_symbol, bitget_symbol)
            self._ws_rows[bitget_symbol] = (time.monotonic(), row)
        try:
            timestamp = _parse_ms_timestamp(row["ts"])
            price_dec = _parse_decimal(row["lastPr"])
            ticker = Ticker(
                symbol=normalized,
                price=price_dec,
                volume=_parse_decimal(row.get("baseVolume", "0")),
                timestamp=timestamp,
            )
            bid, ask, bid_qty, ask_qty = self._extract_bbo(row)
            with self._lock:
                self._upsert_candle_locked(
                    normalized,
                    int(timestamp.timestamp()),
                    float(price_dec),
                    0.0,
                    0.0,
                )
                self._upsert_bbo_locked(
                    normalized,
                    int(timestamp.timestamp()),
                    bid=bid,
                    ask=ask,
                    bid_qty=bid_qty,
                    ask_qty=ask_qty,
                )
        except (KeyError, TypeError, ValueError):
            return None
        return self._record_ticker_from_model(ticker, classify_state=classify_state)

    def _record_ticker_from_model(
        self,
        ticker: Ticker,
        *,
        classify_state: bool = True,
    ) -> MarketState | None:
        normalized = ticker.symbol
        with self._lock:
            seq = self._sequence_by_symbol.get(normalized, 0) + 1
            self._sequence_by_symbol[normalized] = seq
            event = MarketEvent[Ticker](
                event_id=uuid5(
                    NAMESPACE_URL,
                    f"bitget:ws-ticker:{normalized}:{seq}:{ticker.timestamp.isoformat()}",
                ),
                kind=MarketEventKind.TICKER,
                sequence=seq,
                timestamp=ticker.timestamp,
                payload=ticker,
            )
            history = self._event_history.setdefault(normalized, deque(maxlen=_MAX_OBSERVATIONS))
            if history and event.timestamp < history[-1].timestamp:
                event = event.model_copy(update={"timestamp": history[-1].timestamp})
            history.append(event)
        if not classify_state:
            return None
        return self._classify_latest_state(normalized)

    async def _run_ws_loop(self) -> None:
        assert self._stop_event is not None
        backoff = 0.5
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    self._ws_url,
                    open_timeout=self._timeout_seconds,
                    ping_interval=None,
                ) as ws:
                    backoff = 0.5
                    with self._lock:
                        symbols = list(self._subscribed_map.keys())
                    if symbols:
                        await self._send_subscribe(ws, symbols)
                    last_ping = time.monotonic()
                    frames_since_yield = 0

                    while not self._stop_event.is_set():
                        if self._pending_subscribes is not None:
                            new_symbols: list[str] = []
                            while not self._pending_subscribes.empty():
                                new_symbols.append(self._pending_subscribes.get_nowait())
                            if new_symbols:
                                await self._send_subscribe(ws, new_symbols)

                        if (time.monotonic() - last_ping) >= self._ping_interval_seconds:
                            await ws.send("ping")
                            last_ping = time.monotonic()

                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except TimeoutError:
                            continue
                        if isinstance(raw, str):
                            self.ingest_ws_message(raw, classify_state=False)
                        frames_since_yield += 1
                        if frames_since_yield >= 16:
                            frames_since_yield = 0
                            await asyncio.sleep(0)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Bitget WS feed disconnected; reconnecting in %.1fs", backoff)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except TimeoutError:
                    pass
                backoff = min(backoff * 2, 10.0)

    async def _send_subscribe(self, ws: Any, bitget_symbols: list[str]) -> None:
        args: list[dict[str, str]] = []
        for sym in bitget_symbols:
            for channel in ("ticker", "books1", "trade"):
                args.append(
                    {"instType": "USDT-FUTURES", "channel": channel, "instId": sym}
                )
        await ws.send(json.dumps({"op": "subscribe", "args": args}))
