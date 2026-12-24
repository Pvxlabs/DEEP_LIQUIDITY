from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from deep_liquidity_market import (
    BitgetPublicMarketProvider,
    MarketDataStatus,
    MarketProvider,
    ProviderFailureCode,
    to_bitget_symbol,
)

NOW = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)
NOW_MS = str(int(NOW.timestamp() * 1000))


def test_bitget_provider_satisfies_protocol_and_symbol_mapping() -> None:
    provider = BitgetPublicMarketProvider(clock=lambda: NOW)
    assert isinstance(provider, MarketProvider)
    assert to_bitget_symbol("BTC-USDT") == "BTCUSDT"
    assert to_bitget_symbol("eth/usdt") == "ETHUSDT"


def test_bitget_ticker_price_and_flow_normalization() -> None:
    calls: list[str] = []

    def fake_get(url: str, timeout: float) -> dict[str, Any]:
        calls.append(url)
        return {
            "code": "00000",
            "msg": "success",
            "data": [
                {
                    "symbol": "BTCUSDT",
                    "lastPr": "48300.55",
                    "baseVolume": "5995.393692",
                    "bidSz": "3.0",
                    "askSz": "1.0",
                    "ts": NOW_MS,
                }
            ],
        }

    provider = BitgetPublicMarketProvider(http_get=fake_get, clock=lambda: NOW, cache_ttl_seconds=5.0)
    ticker = provider.get_ticker("BTC-USDT")
    price = provider.get_price("BTC-USDT")
    flow = provider.get_flow("BTC-USDT")

    assert len(calls) == 1
    assert ticker.status is MarketDataStatus.FRESH
    assert ticker.data is not None
    assert ticker.data.symbol == "BTC-USDT"
    assert ticker.data.price == Decimal("48300.55")
    assert price.data is not None and price.data.price == Decimal("48300.55")
    assert flow.data is not None and flow.data.flow == Decimal("0.5000")


def test_bitget_marks_stale_data_and_fails_closed_on_timeout() -> None:
    stale_ms = str(int((NOW.timestamp() - 30) * 1000))

    def stale_get(url: str, timeout: float) -> dict[str, Any]:
        return {
            "code": "00000",
            "msg": "success",
            "data": [{"symbol": "BTCUSDT", "lastPr": "48000", "baseVolume": "10", "ts": stale_ms}],
        }

    stale_provider = BitgetPublicMarketProvider(
        http_get=stale_get, clock=lambda: NOW, stale_after_seconds=10.0
    )
    read = stale_provider.get_ticker("BTC-USDT")
    assert read.status is MarketDataStatus.STALE

    def timeout_get(url: str, timeout: float) -> dict[str, Any]:
        raise TimeoutError("timed out")

    timeout_provider = BitgetPublicMarketProvider(http_get=timeout_get, clock=lambda: NOW)
    failed = timeout_provider.get_ticker("BTC-USDT")
    assert failed.status is MarketDataStatus.UNAVAILABLE
    assert failed.failure is not None
    assert failed.failure.code is ProviderFailureCode.SOURCE_TIMEOUT
    assert failed.failure.retryable is True


def test_bitget_orderbook_normalization() -> None:
    def book_get(url: str, timeout: float) -> dict[str, Any]:
        return {
            "code": "00000",
            "msg": "success",
            "data": {
                "ts": NOW_MS,
                "bids": [["48300.0", "1.5"], ["48299.5", "2.0"]],
                "asks": [["48301.0", "1.2"], ["48302.0", "0.8"]],
            },
        }

    provider = BitgetPublicMarketProvider(http_get=book_get, clock=lambda: NOW)
    book = provider.get_orderbook("BTC-USDT")
    assert book.status is MarketDataStatus.FRESH
    assert book.data is not None
    assert book.data.bids[0].price == Decimal("48300.0")
    assert book.data.asks[0].price == Decimal("48301.0")
