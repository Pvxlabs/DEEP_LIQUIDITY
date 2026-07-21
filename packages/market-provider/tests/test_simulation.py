import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from deep_liquidity_market import (
    InvalidSimulationStateError,
    MarketDataStatus,
    MarketEventKind,
    MarketProvider,
    SimulationConfig,
    SimulationMarketProvider,
    SimulationScenario,
    SimulationScenarioEventType,
)


REFERENCE_TIME = datetime(2026, 7, 21, 12, tzinfo=UTC)


def test_simulation_provider_implements_market_contract_and_exposes_market_state() -> None:
    provider = SimulationMarketProvider(seed=12_345, reference_time=REFERENCE_TIME)

    assert isinstance(provider, MarketProvider)
    ticker = provider.get_ticker("BTC-USDT")
    assert ticker.status is MarketDataStatus.FRESH
    assert ticker.data is not None
    assert ticker.data.scenario is SimulationScenario.RANGE
    assert provider.get_price("BTC-USDT").data is not None
    assert provider.get_flow("BTC-USDT").data is not None
    assert provider.get_orderbook("BTC-USDT").data is not None

    state = provider.get_market_state("BTC-USDT", sequence=3)
    assert state.symbol == "BTC-USDT"
    assert state.scenario is SimulationScenario.RANGE
    assert state.provider_timestamp > state.timestamp
    assert state.configuration_digest == provider.replay_inputs.digest


def test_same_configuration_and_seed_reproduce_the_same_sequence() -> None:
    config = SimulationConfig(
        seed=99,
        scenario=SimulationScenario.BREAKOUT,
        start_time=REFERENCE_TIME,
        subscription_event_count=8,
    )
    left = SimulationMarketProvider(config=config)
    right = SimulationMarketProvider(config=config)

    assert [left.get_market_state("BTC-USDT", sequence=index) for index in range(9)] == [
        right.get_market_state("BTC-USDT", sequence=index) for index in range(9)
    ]
    assert collect(left.subscribe_trades("BTC-USDT")) == collect(right.subscribe_trades("BTC-USDT"))
    assert collect(left.subscribe_orderbook("BTC-USDT")) == collect(right.subscribe_orderbook("BTC-USDT"))


@pytest.mark.parametrize(
    ("scenario", "expected_direction"),
    [
        (SimulationScenario.TREND_UP, "up"),
        (SimulationScenario.TREND_DOWN, "down"),
        (SimulationScenario.BREAKOUT, "breakout"),
        (SimulationScenario.SHOCK, "shock"),
    ],
)
def test_scenarios_follow_deterministic_v1_direction(scenario: SimulationScenario, expected_direction: str) -> None:
    provider = SimulationMarketProvider(
        seed=7,
        scenario=scenario,
        reference_time=REFERENCE_TIME,
        subscription_event_count=8,
        volatility_bps=Decimal("0"),
    )
    prices = [provider.get_market_state("BTC-USDT", sequence=index).price for index in range(9)]

    if expected_direction == "up":
        assert prices[-1] > prices[0]
    elif expected_direction == "down":
        assert prices[-1] < prices[0]
    elif expected_direction == "breakout":
        assert prices[provider.replay_inputs.breakout_tick] > prices[provider.replay_inputs.breakout_tick - 1]
    else:
        assert prices[provider.replay_inputs.shock_tick] < prices[provider.replay_inputs.shock_tick - 1]


def test_range_scenario_stays_bounded_and_reproducible() -> None:
    provider = SimulationMarketProvider(
        seed=1,
        scenario=SimulationScenario.RANGE,
        reference_time=REFERENCE_TIME,
        range_bps=Decimal("100"),
        volatility_bps=Decimal("0"),
    )
    states = [provider.get_market_state("BTC-USDT", sequence=index) for index in range(12)]
    prices = [state.price for state in states]

    assert min(prices) >= Decimal("65000") * Decimal("0.99")
    assert max(prices) <= Decimal("65000") * Decimal("1.01")
    assert len({state.flow for state in states}) > 1


def test_simulation_events_are_ordered_and_include_timestamp_provenance() -> None:
    provider = SimulationMarketProvider(
        seed=23,
        scenario=SimulationScenario.BREAKOUT,
        reference_time=REFERENCE_TIME,
        subscription_event_count=6,
        breakout_tick=4,
    )

    trade_events = collect(provider.subscribe_trades("BTC-USDT"))
    scenario_events = collect(provider.subscribe_scenario_events("BTC-USDT"))

    assert [event.sequence for event in trade_events] == [1, 2, 3, 4, 5, 6]
    assert all(event.kind is MarketEventKind.TRADE for event in trade_events)
    assert all(event.provider_timestamp > event.timestamp for event in trade_events)
    assert all(event.scenario is SimulationScenario.BREAKOUT for event in trade_events)
    assert [event.payload.event_type for event in scenario_events] == [
        SimulationScenarioEventType.STARTED,
        SimulationScenarioEventType.BREAKOUT_TRIGGERED,
    ]
    assert [event.sequence for event in scenario_events] == [1, 4]


def test_invalid_configuration_or_state_is_rejected() -> None:
    with pytest.raises(ValidationError, match="start_price"):
        SimulationConfig(start_price=Decimal("0"))

    provider = SimulationMarketProvider(reference_time=REFERENCE_TIME)
    with pytest.raises(InvalidSimulationStateError, match="non-negative"):
        provider.get_market_state("BTC-USDT", sequence=-1)
    with pytest.raises(ValueError, match="uppercase normalized"):
        provider.get_market_state("btc-usdt")


def collect(stream):
    async def collect_events():
        return [event async for event in stream]

    return asyncio.run(collect_events())
