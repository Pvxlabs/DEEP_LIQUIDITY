from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from .contracts import (
    MarketDataFailure,
    MarketDataStatus,
    MarketEvent,
    MarketEventKind,
    MarketFlow,
    MarketPrice,
    MarketRead,
    OrderBook,
    OrderBookLevel,
    ProviderFailureCode,
    Ticker,
    Trade,
    TradeSide,
)

DEFAULT_BITGET_BASE_URL = "https://api.bitget.com"
_USER_AGENT = "deep-liquidity-market-provider/0.1"
_ZERO = Decimal("0")
_ONE = Decimal("1")
_NEG_ONE = Decimal("-1")

HttpGetFn = Callable[[str, float], dict[str, Any]]


def to_bitget_symbol(symbol: str) -> str:
    """Convert normalized DEEP symbol (e.g. BTC-USDT) to Bitget V2 spot symbol (BTCUSDT)."""

    normalized = symbol.strip().upper()
    if not normalized or any(ch.isspace() for ch in normalized):
        raise ValueError("symbol must be a non-empty normalized identifier")
    return normalized.replace("-", "").replace("/", "")


def _default_http_get(url: str, timeout_seconds: float) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": _USER_AGENT})
    with urlopen(request, timeout=timeout_seconds) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Bitget response payload must be a JSON object")
    return payload


class BitgetPublicMarketProvider:
    """Read-only public Bitget V2 spot market data provider implementing MarketProvider.

    Strictly public market data only: never accepts credentials or touches trading APIs.
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BITGET_BASE_URL,
        timeout_seconds: float = 3.0,
        stale_after_seconds: float = 10.0,
        cache_ttl_seconds: float = 0.5,
        poll_interval_seconds: float = 1.0,
        http_get: HttpGetFn | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._stale_after_seconds = stale_after_seconds
        self._cache_ttl_seconds = cache_ttl_seconds
        self._poll_interval_seconds = poll_interval_seconds
        self._http_get = http_get or _default_http_get
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._ticker_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        normalized, raw, failure = self._fetch_ticker_row(symbol)
        if failure is not None or raw is None:
            return self._unavailable(failure)
        try:
            timestamp = _parse_ms_timestamp(raw["ts"])
            price = _parse_decimal(raw["lastPr"])
            volume = _parse_decimal(raw.get("baseVolume", "0"))
            ticker = Ticker(symbol=normalized, price=price, volume=volume, timestamp=timestamp)
        except (KeyError, TypeError, ValueError) as error:
            return self._unavailable(
                MarketDataFailure(
                    code=ProviderFailureCode.NORMALIZATION_FAILED,
                    message=f"Failed to normalize Bitget ticker: {error}",
                    retryable=True,
                )
            )
        return self._read_with_freshness(ticker, source_timestamp=timestamp)

    def get_price(self, symbol: str) -> MarketRead[MarketPrice]:
        ticker_read = self.get_ticker(symbol)
        if ticker_read.status is MarketDataStatus.UNAVAILABLE or ticker_read.data is None:
            return self._unavailable(ticker_read.failure)
        price = MarketPrice(
            symbol=ticker_read.data.symbol,
            price=ticker_read.data.price,
            timestamp=ticker_read.data.timestamp,
        )
        return MarketRead[MarketPrice](
            status=ticker_read.status,
            data=price,
            observed_at=ticker_read.observed_at,
            max_age_ms=ticker_read.max_age_ms,
        )

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        normalized, raw, failure = self._fetch_ticker_row(symbol)
        if failure is not None or raw is None:
            return self._unavailable(failure)
        try:
            timestamp = _parse_ms_timestamp(raw["ts"])
            bid_size = _parse_decimal(raw.get("bidSz", "0"))
            ask_size = _parse_decimal(raw.get("askSz", "0"))
            total = bid_size + ask_size
            if total > _ZERO:
                imbalance = (bid_size - ask_size) / total
                flow_value = max(_NEG_ONE, min(_ONE, imbalance)).quantize(Decimal("0.0001"))
            else:
                flow_value = _ZERO
            flow = MarketFlow(symbol=normalized, flow=flow_value, timestamp=timestamp)
        except (KeyError, TypeError, ValueError) as error:
            return self._unavailable(
                MarketDataFailure(
                    code=ProviderFailureCode.NORMALIZATION_FAILED,
                    message=f"Failed to normalize Bitget flow: {error}",
                    retryable=True,
                )
            )
        return self._read_with_freshness(flow, source_timestamp=timestamp)

    def get_orderbook(self, symbol: str) -> MarketRead[OrderBook]:
        try:
            normalized = _normalize_symbol(symbol)
            bitget_symbol = to_bitget_symbol(normalized)
        except ValueError as error:
            return self._unavailable(
                MarketDataFailure(
                    code=ProviderFailureCode.INVALID_SYMBOL,
                    message=str(error),
                    retryable=False,
                )
            )

        payload, failure = self._request_json(
            "/api/v2/spot/market/orderbook",
            {"symbol": bitget_symbol, "type": "step0", "limit": "5"},
        )
        if failure is not None or payload is None:
            return self._unavailable(failure)

        try:
            data = payload["data"]
            timestamp = _parse_ms_timestamp(data["ts"])
            bids = tuple(
                OrderBookLevel(price=_parse_decimal(level[0]), quantity=_parse_decimal(level[1]))
                for level in data["bids"]
            )
            asks = tuple(
                OrderBookLevel(price=_parse_decimal(level[0]), quantity=_parse_decimal(level[1]))
                for level in data["asks"]
            )
            book = OrderBook(symbol=normalized, bids=bids, asks=asks, timestamp=timestamp)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            return self._unavailable(
                MarketDataFailure(
                    code=ProviderFailureCode.NORMALIZATION_FAILED,
                    message=f"Failed to normalize Bitget orderbook: {error}",
                    retryable=True,
                )
            )
        return self._read_with_freshness(book, source_timestamp=timestamp)

    async def subscribe_trades(self, symbol: str) -> AsyncIterator[MarketEvent[Trade]]:
        normalized = _normalize_symbol(symbol)
        bitget_symbol = to_bitget_symbol(normalized)
        seen_trade_ids: set[str] = set()
        sequence = 0

        while True:
            payload, failure = await asyncio.to_thread(
                self._request_json,
                "/api/v2/spot/market/fills",
                {"symbol": bitget_symbol, "limit": "10"},
            )
            if failure is None and payload is not None:
                rows = payload.get("data") or []
                for row in reversed(rows):
                    trade_id = str(row.get("tradeId", ""))
                    if not trade_id or trade_id in seen_trade_ids:
                        continue
                    seen_trade_ids.add(trade_id)
                    if len(seen_trade_ids) > 2000:
                        seen_trade_ids.clear()
                        seen_trade_ids.add(trade_id)
                    timestamp = _parse_ms_timestamp(row["ts"])
                    side = TradeSide.BUY if str(row.get("side", "")).lower() == "buy" else TradeSide.SELL
                    trade = Trade(
                        symbol=normalized,
                        price=_parse_decimal(row["price"]),
                        quantity=_parse_decimal(row["size"]),
                        side=side,
                        timestamp=timestamp,
                    )
                    sequence += 1
                    yield MarketEvent[Trade](
                        event_id=uuid5(NAMESPACE_URL, f"bitget:trade:{normalized}:{trade_id}"),
                        kind=MarketEventKind.TRADE,
                        sequence=sequence,
                        timestamp=timestamp,
                        payload=trade,
                    )
            await asyncio.sleep(self._poll_interval_seconds)

    async def subscribe_orderbook(self, symbol: str) -> AsyncIterator[MarketEvent[OrderBook]]:
        normalized = _normalize_symbol(symbol)
        sequence = 0
        while True:
            read = await asyncio.to_thread(self.get_orderbook, normalized)
            if read.data is not None:
                sequence += 1
                yield MarketEvent[OrderBook](
                    event_id=uuid5(
                        NAMESPACE_URL,
                        f"bitget:orderbook:{normalized}:{sequence}:{read.data.timestamp.isoformat()}",
                    ),
                    kind=MarketEventKind.ORDERBOOK,
                    sequence=sequence,
                    timestamp=read.data.timestamp,
                    payload=read.data,
                )
            await asyncio.sleep(self._poll_interval_seconds)

    def _fetch_ticker_row(
        self, symbol: str
    ) -> tuple[str, dict[str, Any] | None, MarketDataFailure | None]:
        try:
            normalized = _normalize_symbol(symbol)
            bitget_symbol = to_bitget_symbol(normalized)
        except ValueError as error:
            return (
                symbol,
                None,
                MarketDataFailure(
                    code=ProviderFailureCode.INVALID_SYMBOL,
                    message=str(error),
                    retryable=False,
                ),
            )

        now_mono = time.monotonic()
        cached = self._ticker_cache.get(bitget_symbol)
        if cached is not None and (now_mono - cached[0]) <= self._cache_ttl_seconds:
            return normalized, cached[1], None

        payload, failure = self._request_json(
            "/api/v2/spot/market/tickers",
            {"symbol": bitget_symbol},
        )
        if failure is not None or payload is None:
            return normalized, None, failure

        rows = payload.get("data")
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            return (
                normalized,
                None,
                MarketDataFailure(
                    code=ProviderFailureCode.INVALID_SYMBOL,
                    message=f"Bitget returned no ticker data for {bitget_symbol}.",
                    retryable=False,
                ),
            )
        self._ticker_cache[bitget_symbol] = (now_mono, rows[0])
        return normalized, rows[0], None

    def _request_json(
        self, path: str, params: dict[str, str]
    ) -> tuple[dict[str, Any] | None, MarketDataFailure | None]:
        query = urlencode(params)
        url = f"{self._base_url}{path}?{query}"
        try:
            payload = self._http_get(url, self._timeout_seconds)
        except TimeoutError as error:
            return (
                None,
                MarketDataFailure(
                    code=ProviderFailureCode.SOURCE_TIMEOUT,
                    message=f"Bitget request timed out: {error}",
                    retryable=True,
                ),
            )
        except (HTTPError, URLError, OSError, ValueError) as error:
            return (
                None,
                MarketDataFailure(
                    code=ProviderFailureCode.SOURCE_UNAVAILABLE,
                    message=f"Bitget public API unavailable: {error}",
                    retryable=True,
                ),
            )

        if str(payload.get("code")) != "00000":
            return (
                None,
                MarketDataFailure(
                    code=ProviderFailureCode.SOURCE_UNAVAILABLE,
                    message=f"Bitget API error ({payload.get('code')}): {payload.get('msg')}",
                    retryable=True,
                ),
            )
        return payload, None

    def _read_with_freshness(self, data: Any, *, source_timestamp: datetime) -> MarketRead[Any]:
        observed_at = self._clock().astimezone(timezone.utc)
        max_age_ms = max(1, int(self._stale_after_seconds * 1_000))
        age_ms = max(0, int((observed_at - source_timestamp).total_seconds() * 1_000))
        status = MarketDataStatus.STALE if age_ms > max_age_ms else MarketDataStatus.FRESH
        return MarketRead(
            status=status,
            data=data,
            observed_at=observed_at,
            max_age_ms=max_age_ms,
        )

    def _unavailable(self, failure: MarketDataFailure | None) -> MarketRead[Any]:
        return MarketRead(
            status=MarketDataStatus.UNAVAILABLE,
            failure=failure
            or MarketDataFailure(
                code=ProviderFailureCode.SOURCE_UNAVAILABLE,
                message="Bitget public market data is unavailable.",
                retryable=True,
            ),
            observed_at=self._clock().astimezone(timezone.utc),
            max_age_ms=max(1, int(self._stale_after_seconds * 1_000)),
        )


def _normalize_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if not normalized or any(ch.isspace() for ch in normalized):
        raise ValueError("symbol must be a non-empty uppercase normalized identifier")
    return normalized


def _parse_decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"invalid decimal value: {value}") from error


def _parse_ms_timestamp(value: Any) -> datetime:
    milliseconds = int(str(value))
    return datetime.fromtimestamp(milliseconds / 1_000, tz=timezone.utc)
