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


def default_bitget_ws_url() -> str:
    env_url = os.getenv("BITGET_PUBLIC_WS_URL", "").strip()
    if env_url:
        return env_url
    return f"wss://{_DEFAULT_WS_HOST}{_DEFAULT_WS_PATH}"


class BitgetWebSocketMarketProvider(BitgetPublicMarketProvider):
    """Bitget V2 public WebSocket ticker + trade provider with 1s OHLCV+flow candle aggregation.

    Strictly public market data only (instType=USDT-FUTURES perpetual, channels=ticker,trade).
    Never uses credentials.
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
        initial_symbols: tuple[str, ...] = ("BTC-USDT", "ETH-USDT", "SOL-USDT"),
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
        # Per-symbol 1-second candle buckets: sec_epoch -> [open, high, low, close, buy_vol, sell_vol]
        self._candle_buckets: dict[str, dict[int, list[float]]] = {}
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

    def ingest_ws_message(self, raw_message: str | dict[str, Any]) -> MarketState | None:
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

        if channel != "ticker":
            return None

        last_state: MarketState | None = None
        for row in rows:
            if not isinstance(row, dict):
                continue
            inst_id = str(row.get("instId") or arg.get("instId") or "").strip().upper()
            if not inst_id:
                continue
            state = self._record_ticker_row(inst_id, row)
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

    def _seed_recent_candles_if_needed(self, normalized: str) -> None:
        now_mono = time.monotonic()
        with self._lock:
            existing = len(self._candle_buckets.get(normalized, {}))
            last_try = self._seed_attempted_at.get(normalized, 0.0)
            if existing >= 30 or (now_mono - last_try) < 20.0:
                return
            self._seed_attempted_at[normalized] = now_mono

        bitget_symbol = to_bitget_symbol(normalized)
        try:
            payload = self._http_get(
                f"{self._base_url}/api/v2/mix/market/fills",
                {
                    "symbol": bitget_symbol,
                    "productType": "USDT-FUTURES",
                    "limit": "500",
                },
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

    def _build_continuous_candles(self, normalized: str, count: int) -> list[dict[str, float | int | str]]:
        with self._lock:
            buckets = dict(self._candle_buckets.get(normalized, {}))
        if not buckets:
            return []

        keys = sorted(buckets.keys())
        end_sec = max(keys[-1], int(self._clock().timestamp()))
        start_sec = max(keys[0], end_sec - max(1, count) + 1)
        # Ensure we have a baseline close right before start_sec if available
        prev_close: float | None = None
        for k in keys:
            if k < start_sec:
                prev_close = buckets[k][3]
            else:
                break

        out: list[dict[str, float | int | str]] = []
        for sec in range(start_sec, end_sec + 1):
            raw = buckets.get(sec)
            if raw is not None:
                o, h, l, c, bv, sv = raw
                open_p = prev_close if prev_close is not None else o
                high_p = max(open_p, h)
                low_p = min(open_p, l)
                close_p = c
                total_v = bv + sv
                flow = ((bv - sv) / total_v) if total_v > 0.0 else 0.0
                prev_close = close_p
            elif prev_close is not None:
                open_p = high_p = low_p = close_p = prev_close
                total_v = 0.0
                flow = 0.0
            else:
                continue

            ts_ns = sec * 1_000_000_000
            ts_iso = datetime.fromtimestamp(sec, tz=UTC).isoformat()
            out.append(
                {
                    "open": float(open_p),
                    "high": float(high_p),
                    "low": float(low_p),
                    "close": float(close_p),
                    "flow": max(-1.0, min(1.0, float(flow))),
                    "volume": float(total_v),
                    "ts_ns": ts_ns,
                    "timestamp": ts_iso,
                }
            )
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

    def get_market_state(self, symbol: str) -> MarketState | None:
        """Return the latest classified MarketState for symbol (triggering REST seed if cold)."""

        normalized = _normalize_symbol(symbol)
        self.ensure_subscribed(normalized)
        with self._lock:
            state = self._latest_market_state.get(normalized)
        if state is not None:
            return state
        self.get_ticker(normalized)
        with self._lock:
            return self._latest_market_state.get(normalized)

    def _get_fresh_ws_row(self, bitget_symbol: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._ws_rows.get(bitget_symbol)
        if entry is None:
            return None
        if (time.monotonic() - entry[0]) > self._stale_after_seconds:
            return None
        return entry[1]

    def _record_ticker_row(self, bitget_symbol: str, row: dict[str, Any]) -> MarketState | None:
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
            with self._lock:
                self._upsert_candle_locked(
                    normalized,
                    int(timestamp.timestamp()),
                    float(price_dec),
                    0.0,
                    0.0,
                )
        except (KeyError, TypeError, ValueError):
            return None
        return self._record_ticker_from_model(ticker)

    def _record_ticker_from_model(self, ticker: Ticker) -> MarketState | None:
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
            snapshot = tuple(history)
        try:
            state_events = self._state_engine.classify(snapshot)
        except Exception:
            logger.debug("MarketStateEngine evaluation skipped for %s", normalized, exc_info=True)
            return None
        if not state_events:
            return None
        classified = state_events[-1].state
        with self._lock:
            self._latest_market_state[normalized] = classified
        return classified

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
                            self.ingest_ws_message(raw)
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
            args.append({"instType": "USDT-FUTURES", "channel": "ticker", "instId": sym})
            args.append({"instType": "USDT-FUTURES", "channel": "trade", "instId": sym})
        await ws.send(json.dumps({"op": "subscribe", "args": args}))
