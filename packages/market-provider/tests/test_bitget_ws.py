from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from deep_liquidity_market import (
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
