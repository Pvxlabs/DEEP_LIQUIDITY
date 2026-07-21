import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid5, NAMESPACE_URL

import pytest
from pydantic import ValidationError

from deep_liquidity_market import (
    MarketCondition,
    MarketEvent,
    MarketPressure,
    MarketRegime,
    MarketStateClassifierConfig,
    MarketStateEngine,
    MarketStateEventType,
    MarketStateInputError,
    MarketTrend,
    MarketVolatility,
    OrderBook,
    OrderBookLevel,
    SimulationMarketProvider,
    SimulationMarketEvent,
    SimulationScenario,
    Ticker,
    Trade,
    TradeSide,
)


BASE_TIME = datetime(2026, 7, 21, 12, tzinfo=UTC)


def test_state_generation_produces_versioned_market_state_event() -> None:
    engine = MarketStateEngine()
    events = (
        ticker_event(1, "100"),
        trade_event(2, "101", TradeSide.BUY),
        orderbook_event(3, "102", bid_quantity="12", ask_quantity="1"),
    )

    state_event = engine.classify(events)[-1]
    state = state_event.state

    assert state_event.event_type is MarketStateEventType.MARKET_STATE_UPDATED
    assert state_event.schema_version == "market-state-event-v1"
    assert state.symbol == "BTC-USDT"
    assert state.trend is MarketTrend.UP
    assert state.volatility is MarketVolatility.HIGH
    assert state.condition is MarketCondition.NORMAL
    assert state.regime is MarketRegime.EXPANSION
    assert state.pressure is MarketPressure.HIGH
    assert state.source_sequence == 3
    assert state.source_timestamp == BASE_TIME + timedelta(seconds=3)
    assert state_event.timestamp == state.received_timestamp
    assert state.classifier_version == "market-state-v1"


def test_same_market_input_sequence_has_identical_market_state_events() -> None:
    provider = SimulationMarketProvider(
        seed=55,
        scenario=SimulationScenario.BREAKOUT,
        reference_time=BASE_TIME,
        subscription_event_count=6,
    )
    inputs = collect(provider.subscribe_trades("BTC-USDT"))

    left = MarketStateEngine().classify(inputs)
    right = MarketStateEngine().classify(inputs)

    assert left == right
    assert [event.state.source_sequence for event in left] == [1, 2, 3, 4, 5, 6]


def test_classifier_supports_range_compression_expansion_and_contamination() -> None:
    config = MarketStateClassifierConfig(
        window_size=2,
        low_volatility_bps=Decimal("10"),
        high_volatility_bps=Decimal("50"),
        contamination_freshness_ms=100,
    )
    engine = MarketStateEngine(config)

    compression = engine.classify((ticker_event(1, "100"), ticker_event(2, "100.05")))[-1].state
    market_range = engine.classify((ticker_event(1, "100"), ticker_event(2, "100.30")))[-1].state
    expansion = engine.classify((ticker_event(1, "100"), ticker_event(2, "102")))[-1].state
    contamination = engine.classify((ticker_event(1, "100", provider_delay_ms=101),))[-1].state

    assert compression.regime is MarketRegime.COMPRESSION
    assert market_range.regime is MarketRegime.RANGE
    assert expansion.regime is MarketRegime.EXPANSION
    assert contamination.regime is MarketRegime.CONTAMINATION


def test_breakout_and_shock_conditions_are_deterministic() -> None:
    engine = MarketStateEngine()

    breakout = engine.classify((ticker_event(1, "100"), ticker_event(2, "101.6")))[-1].state
    shock = engine.classify((ticker_event(1, "100"), ticker_event(2, "92")))[-1].state

    assert breakout.condition is MarketCondition.BREAKOUT
    assert shock.condition is MarketCondition.SHOCK
    assert shock.trend is MarketTrend.DOWN


def test_invalid_input_and_out_of_order_sequences_are_rejected() -> None:
    engine = MarketStateEngine()

    with pytest.raises(MarketStateInputError, match="at least one"):
        engine.classify(())
    with pytest.raises(MarketStateInputError, match="ordered"):
        engine.classify((ticker_event(2, "100"), ticker_event(1, "101")))
    with pytest.raises(MarketStateInputError, match="one symbol"):
        engine.classify((ticker_event(1, "100", symbol="BTC-USDT"), ticker_event(1, "100", symbol="ETH-USDT")))
    with pytest.raises(ValidationError, match="low_volatility_bps"):
        MarketStateClassifierConfig(low_volatility_bps=Decimal("100"), high_volatility_bps=Decimal("10"))


def ticker_event(
    sequence: int,
    price: str,
    *,
    symbol: str = "BTC-USDT",
    provider_delay_ms: int = 0,
) -> MarketEvent[Ticker]:
    timestamp = BASE_TIME + timedelta(seconds=sequence)
    payload = Ticker(symbol=symbol, price=price, volume="1000", timestamp=timestamp)
    event_id = uuid5(NAMESPACE_URL, f"ticker:{symbol}:{sequence}:{price}:{provider_delay_ms}")
    if provider_delay_ms:
        return SimulationMarketEvent(
            event_id=event_id,
            kind="TICKER",
            sequence=sequence,
            payload=payload,
            timestamp=timestamp,
            scenario=SimulationScenario.RANGE,
            provider_timestamp=timestamp + timedelta(milliseconds=provider_delay_ms),
            configuration_digest="0" * 64,
        )
    return MarketEvent(
        event_id=event_id,
        kind="TICKER",
        sequence=sequence,
        payload=payload,
        timestamp=timestamp,
    )


def trade_event(sequence: int, price: str, side: TradeSide) -> MarketEvent[Trade]:
    timestamp = BASE_TIME + timedelta(seconds=sequence)
    return MarketEvent(
        event_id=uuid5(NAMESPACE_URL, f"trade:{sequence}:{price}:{side}"),
        kind="TRADE",
        sequence=sequence,
        payload=Trade(symbol="BTC-USDT", price=price, quantity="10", side=side, timestamp=timestamp),
        timestamp=timestamp,
    )


def orderbook_event(
    sequence: int,
    midpoint: str,
    *,
    bid_quantity: str,
    ask_quantity: str,
) -> MarketEvent[OrderBook]:
    timestamp = BASE_TIME + timedelta(seconds=sequence)
    midpoint_decimal = Decimal(midpoint)
    return MarketEvent(
        event_id=uuid5(NAMESPACE_URL, f"orderbook:{sequence}:{midpoint}:{bid_quantity}:{ask_quantity}"),
        kind="ORDERBOOK",
        sequence=sequence,
        payload=OrderBook(
            symbol="BTC-USDT",
            bids=[OrderBookLevel(price=midpoint_decimal - Decimal("0.1"), quantity=bid_quantity)],
            asks=[OrderBookLevel(price=midpoint_decimal + Decimal("0.1"), quantity=ask_quantity)],
            timestamp=timestamp,
        ),
        timestamp=timestamp,
    )


def collect(stream):
    async def collect_events():
        return [event async for event in stream]

    return asyncio.run(collect_events())
