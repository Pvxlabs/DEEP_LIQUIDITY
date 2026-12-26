from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from deep_liquidity_market import (
    DEFAULT_BITGET_SYMBOLS,
    BitgetWebSocketMarketProvider,
    MarketCondition,
    MarketDataStatus,
    MarketProvider,
    MarketTrend,
)

BASE_TIME = datetime(2026, 12, 24, 11, 0, 0, tzinfo=timezone.utc)


def _ticker_frame(price: str, *, offset_s: int, bid_sz: str = "4.0", ask_sz: str = "1.0") -> dict:
    ts = int((BASE_TIME + timedelta(seconds=offset_s)).timestamp() * 1000)
    return {
        "action": "update",
        "arg": {"instType": "SPOT", "channel": "ticker", "instId": "BTCUSDT"},
        "data": [
            {
                "instId": "BTCUSDT",
                "lastPr": price,
                "baseVolume": "1200.0",
                "bidSz": bid_sz,
                "askSz": ask_sz,
                "ts": str(ts),
            }
        ],
    }


def test_bitget_ws_ingests_frames_serves_cache_and_classifies_shock() -> None:
    now = BASE_TIME + timedelta(seconds=3)
    provider = BitgetWebSocketMarketProvider(clock=lambda: now)
    assert isinstance(provider, MarketProvider)

    # First frame establishes baseline price
    s1 = provider.ingest_ws_message(_ticker_frame("50000.00", offset_s=1))
    assert s1 is not None
    assert s1.symbol == "BTC-USDT"

    # +2% jump (+200 bps >= 150 bps) triggers BREAKOUT + UP trend
    s2 = provider.ingest_ws_message(_ticker_frame("51000.00", offset_s=2))
    assert s2 is not None
    assert s2.trend is MarketTrend.UP
    assert s2.condition is MarketCondition.BREAKOUT

    # Sharp +7% jump from baseline (+700 bps >= 600 bps) triggers SHOCK
    s3 = provider.ingest_ws_message(_ticker_frame("54600.00", offset_s=3))
    assert s3 is not None
    assert s3.trend is MarketTrend.UP
    assert s3.condition is MarketCondition.SHOCK

    ticker = provider.get_ticker("BTC-USDT")
    flow = provider.get_flow("BTC-USDT")
    assert ticker.status is MarketDataStatus.FRESH
    assert ticker.data is not None and ticker.data.price == Decimal("54600.00")
    assert flow.data is not None and flow.data.flow == Decimal("0.6000")
    assert provider.get_market_state("BTC-USDT") == s3


def test_bitget_ws_trade_builds_continuous_1s_candles() -> None:
    from datetime import UTC, datetime

    base_sec = 1798231300
    provider = BitgetWebSocketMarketProvider(
        initial_symbols=("ETH-USDT",),
        http_get=lambda _u, _p, _t: {"code": "00000", "data": []},
        clock=lambda: datetime.fromtimestamp(base_sec + 3, tz=UTC),
    )
    provider.ingest_ws_message(
        {
            "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": "ETHUSDT"},
            "data": [
                {"ts": str(base_sec * 1000 + 100), "price": "1575.0", "size": "2.0", "side": "buy"},
                {"ts": str(base_sec * 1000 + 500), "price": "1576.0", "size": "1.0", "side": "sell"},
                {"ts": str((base_sec + 2) * 1000 + 200), "price": "1577.5", "size": "3.0", "side": "buy"},
            ],
        }
    )
    candles = provider.get_recent_candles("ETH-USDT", count=10)
    assert len(candles) == 4
    # Continuous 1s timestamps with zero jumps
    ts_list = [int(c["ts_ns"]) // 1_000_000_000 for c in candles]
    assert ts_list == [base_sec, base_sec + 1, base_sec + 2, base_sec + 3]
    assert candles[0]["open"] == 1575.0
    assert candles[0]["close"] == 1576.0
    assert candles[0]["volume"] == 3.0
    assert candles[1]["volume"] == 0.0  # quiet carry-forward second
    assert candles[1]["close"] == 1576.0
    assert candles[2]["open"] == 1576.0
    assert candles[2]["close"] == 1577.5
    assert candles[2]["flow"] == 1.0
    latest = provider.get_latest_candle("ETH-USDT")
    assert latest is not None and latest["close"] == 1577.5


def test_bitget_ws_default_universe_and_subscription_channels_include_books1() -> None:
    provider = BitgetWebSocketMarketProvider(
        http_get=lambda _url, _timeout: {"code": "00000", "data": []},
    )
    assert set(provider._subscribed_map.values()) == set(DEFAULT_BITGET_SYMBOLS)
    assert set(DEFAULT_BITGET_SYMBOLS) == {
        "BTC-USDT",
        "ETH-USDT",
        "SOL-USDT",
        "SUI-USDT",
        "HYPE-USDT",
        "NVDA-USDT",
        "TSLA-USDT",
        "MSTR-USDT",
        "MU-USDT",
    }

    sent_payloads: list[dict] = []

    class _FakeWs:
        async def send(self, payload: str) -> None:
            sent_payloads.append(json.loads(payload))

    asyncio.run(provider._send_subscribe(_FakeWs(), list(provider._subscribed_map.keys())))
    assert len(sent_payloads) == 1
    args = sent_payloads[0]["args"]
    channels = {(item["channel"], item["instId"]) for item in args}
    for bitget_symbol in provider._subscribed_map:
        for channel in ("ticker", "books1", "trade"):
            assert (channel, bitget_symbol) in channels


def test_bitget_ws_books1_bbo_enriches_live_1s_candles() -> None:
    base_sec = 1_798_231_300
    now = datetime.fromtimestamp(base_sec + 1, tz=UTC)
    provider = BitgetWebSocketMarketProvider(
        initial_symbols=("BTC-USDT",),
        http_get=lambda _url, _timeout: {"code": "00000", "data": []},
        clock=lambda: now,
    )
    provider.ingest_ws_message(
        {
            "action": "snapshot",
            "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": "BTCUSDT"},
            "data": [
                {
                    "ts": str(base_sec * 1000 + 100),
                    "price": "50000.0",
                    "size": "1.0",
                    "side": "buy",
                },
                {
                    "ts": str(base_sec * 1000 + 500),
                    "price": "50010.0",
                    "size": "2.0",
                    "side": "sell",
                },
            ],
        }
    )
    provider.ingest_ws_message(
        {
            "action": "snapshot",
            "arg": {"instType": "USDT-FUTURES", "channel": "books1", "instId": "BTCUSDT"},
            "data": [
                {
                    "bids": [["50008.0", "2.5"]],
                    "asks": [["50012.0", "1.25"]],
                    "ts": str(base_sec * 1000 + 700),
                }
            ],
        }
    )

    candles = provider.get_recent_candles("BTC-USDT", count=5)
    assert len(candles) == 2
    assert candles[0]["bid"] == 50008.0
    assert candles[0]["ask"] == 50012.0
    assert candles[0]["bid_qty"] == 2.5
    assert candles[0]["ask_qty"] == 1.25
    assert candles[-1]["close"] == 50010.0
    assert provider.get_bbo("BTC-USDT") == {
        "bid": 50008.0,
        "ask": 50012.0,
        "bid_qty": 2.5,
        "ask_qty": 1.25,
    }


def test_bitget_ws_historical_1m_candles_rest_parse_and_cache() -> None:
    base_sec = 1_798_231_320  # minute aligned
    calls: list[tuple[str, float]] = []

    def fake_http_get(url: str, timeout: float) -> dict:
        calls.append((url, timeout))
        return {
            "code": "00000",
            "data": [
                [str((base_sec + 60) * 1000), "50010", "50030", "50005", "50020", "12.5", "625000"],
                [str(base_sec * 1000), "50000", "50020", "49990", "50010", "10.0", "500000"],
            ],
        }

    provider = BitgetWebSocketMarketProvider(
        initial_symbols=("ETH-USDT",),
        http_get=fake_http_get,
        clock=lambda: datetime.fromtimestamp(base_sec + 120, tz=UTC),
    )
    candles = provider.get_historical_1m_candles("ETH-USDT", limit=120)
    assert len(calls) == 1
    parsed = urlparse(calls[0][0])
    assert parsed.path == "/api/v2/mix/market/candles"
    query = parse_qs(parsed.query)
    assert query["symbol"] == ["ETHUSDT"]
    assert query["productType"] == ["USDT-FUTURES"]
    assert query["granularity"] == ["1m"]
    assert query["limit"] == ["120"]
    assert [c["ts_ns"] for c in candles] == [base_sec * 10**9, (base_sec + 60) * 10**9]
    assert candles[0]["open"] == 50000.0
    assert candles[0]["close"] == 50010.0
    assert candles[0]["high"] == 50020.0
    assert candles[0]["low"] == 49990.0
    assert candles[0]["volume"] == 10.0
    assert candles[1]["close"] == 50020.0
    assert candles[1]["volume"] == 12.5

    cached = provider.get_historical_1m_candles("ETH-USDT", limit=120)
    assert len(calls) == 1
    assert cached == candles


def test_bitget_ws_historical_1m_cooldown_after_failure() -> None:
    calls: list[str] = []

    def failing_http_get(url: str, _timeout: float) -> dict:
        calls.append(url)
        raise TimeoutError("bitget timeout")

    provider = BitgetWebSocketMarketProvider(
        initial_symbols=("BTC-USDT",),
        http_get=failing_http_get,
    )
    assert provider.get_historical_1m_candles("BTC-USDT", limit=120) == []
    assert provider.get_historical_1m_candles("BTC-USDT", limit=120) == []
    assert len(calls) == 1
