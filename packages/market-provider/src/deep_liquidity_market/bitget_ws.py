from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime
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


def default_bitget_ws_url() -> str:
    env_url = os.getenv("BITGET_PUBLIC_WS_URL", "").strip()
    if env_url:
        return env_url
    return f"wss://{_DEFAULT_WS_HOST}{_DEFAULT_WS_PATH}"


class BitgetWebSocketMarketProvider(BitgetPublicMarketProvider):
    """Bitget V2 public WebSocket ticker push provider with REST fallback and MarketStateEngine.

    Strictly public market data only (instType=USDT-FUTURES perpetual, channel=ticker). Never uses credentials.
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
        """Parse one Bitget V2 public ticker push frame and update live caches & MarketState."""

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
        if not isinstance(arg, dict) or arg.get("channel") != "ticker":
            return None
        if not isinstance(rows, list) or not rows:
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
        # Cold-start fallback: seed one ticker observation via REST.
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
            ticker = Ticker(
                symbol=normalized,
                price=_parse_decimal(row["lastPr"]),
                volume=_parse_decimal(row.get("baseVolume", "0")),
                timestamp=timestamp,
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
        payload = {
            "op": "subscribe",
            "args": [
                {"instType": "USDT-FUTURES", "channel": "ticker", "instId": sym}
                for sym in bitget_symbols
            ],
        }
        await ws.send(json.dumps(payload))
