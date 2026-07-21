from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
import json
from typing import Generic, TypeVar
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, field_validator

from .contracts import (
    MarketContract,
    MarketDataStatus,
    MarketEvent,
    MarketEventKind,
    MarketFlow,
    MarketPrice,
    MarketRead,
    OrderBook,
    OrderBookLevel,
    Ticker,
    TimestampedMarketContract,
    Trade,
    TradeSide,
)


DEFAULT_SIMULATION_TIME = datetime(2026, 1, 1, tzinfo=UTC)
DEFAULT_SIMULATION_SEED = 12_345
_BPS_DENOMINATOR = Decimal("10000")
_ONE = Decimal("1")
PayloadT = TypeVar("PayloadT")


class SimulationScenario(StrEnum):
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    RANGE = "RANGE"
    BREAKOUT = "BREAKOUT"
    SHOCK = "SHOCK"


class SimulationScenarioEventType(StrEnum):
    STARTED = "STARTED"
    BREAKOUT_TRIGGERED = "BREAKOUT_TRIGGERED"
    SHOCK_TRIGGERED = "SHOCK_TRIGGERED"


class SimulationConfig(MarketContract):
    """All deterministic inputs needed to reproduce a simulated market sequence."""

    seed: int = DEFAULT_SIMULATION_SEED
    scenario: SimulationScenario = SimulationScenario.RANGE
    start_price: Decimal = Field(default=Decimal("65000"), gt=0)
    start_time: datetime = DEFAULT_SIMULATION_TIME
    tick_interval_ms: int = Field(default=1_000, gt=0)
    freshness_window_ms: int = Field(default=1_000, gt=0)
    provider_latency_ms: int = Field(default=25, ge=0)
    subscription_event_count: int = Field(default=12, gt=0, le=10_000)
    base_volume: Decimal = Field(default=Decimal("1000"), gt=0)
    volatility_bps: Decimal = Field(default=Decimal("30"), ge=0, le=2_000)
    trend_bps_per_tick: Decimal = Field(default=Decimal("18"), ge=0, le=1_000)
    range_bps: Decimal = Field(default=Decimal("60"), gt=0, le=2_000)
    breakout_tick: int = Field(default=5, ge=2)
    breakout_bps: Decimal = Field(default=Decimal("220"), gt=0, le=5_000)
    shock_tick: int = Field(default=5, ge=2)
    shock_bps: Decimal = Field(default=Decimal("1100"), gt=0, lt=Decimal("9000"))
    recovery_bps_per_tick: Decimal = Field(default=Decimal("85"), ge=0, le=2_000)
    orderbook_depth: int = Field(default=3, ge=1, le=20)
    orderbook_spread_bps: Decimal = Field(default=Decimal("8"), gt=0, le=1_000)

    @field_validator("start_time")
    @classmethod
    def start_time_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start_time must include a UTC offset")
        return value.astimezone(UTC)

    @property
    def digest(self) -> str:
        serialized = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return sha256(serialized.encode()).hexdigest()


class SimulationMarketState(TimestampedMarketContract):
    """A replayable simulated market projection; it is not Game Service state."""

    symbol: str
    price: Decimal = Field(gt=0)
    volume: Decimal = Field(gt=0)
    flow: Decimal = Field(ge=Decimal("-1"), le=Decimal("1"))
    volatility_bps: Decimal = Field(ge=0)
    scenario: SimulationScenario
    sequence: int = Field(ge=0)
    provider_timestamp: datetime
    configuration_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    _normalize_symbol = field_validator("symbol")(lambda value: _normalized_symbol(value))

    @field_validator("provider_timestamp")
    @classmethod
    def provider_timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        return _utc_timestamp(value, "provider_timestamp")


class SimulationTicker(Ticker):
    """Ticker projection enriched with simulation-only scenario provenance."""

    scenario: SimulationScenario


class SimulationScenarioEvent(TimestampedMarketContract):
    symbol: str
    scenario: SimulationScenario
    event_type: SimulationScenarioEventType
    sequence: int = Field(ge=1)
    provider_timestamp: datetime
    configuration_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    _normalize_symbol = field_validator("symbol")(lambda value: _normalized_symbol(value))

    @field_validator("provider_timestamp")
    @classmethod
    def provider_timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        return _utc_timestamp(value, "provider_timestamp")


class SimulationMarketEvent(MarketEvent[PayloadT], Generic[PayloadT]):
    """Immutable event enriched with deterministic scenario and provider-time provenance."""

    scenario: SimulationScenario
    provider_timestamp: datetime
    configuration_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("provider_timestamp")
    @classmethod
    def provider_timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        return _utc_timestamp(value, "provider_timestamp")


class InvalidSimulationStateError(ValueError):
    """Raised when a caller requests an invalid deterministic simulation sequence."""


class SimulationMarketProvider:
    """Seeded market projection provider with no live feed or gameplay dependency."""

    def __init__(
        self,
        *,
        config: SimulationConfig | None = None,
        seed: int = DEFAULT_SIMULATION_SEED,
        scenario: SimulationScenario | str = SimulationScenario.RANGE,
        reference_time: datetime = DEFAULT_SIMULATION_TIME,
        start_price: Decimal = Decimal("65000"),
        freshness_window_ms: int = 1_000,
        provider_latency_ms: int = 25,
        subscription_event_count: int = 12,
        base_volume: Decimal = Decimal("1000"),
        volatility_bps: Decimal = Decimal("30"),
        trend_bps_per_tick: Decimal = Decimal("18"),
        range_bps: Decimal = Decimal("60"),
        breakout_tick: int = 5,
        breakout_bps: Decimal = Decimal("220"),
        shock_tick: int = 5,
        shock_bps: Decimal = Decimal("1100"),
        recovery_bps_per_tick: Decimal = Decimal("85"),
        orderbook_depth: int = 3,
        orderbook_spread_bps: Decimal = Decimal("8"),
    ) -> None:
        self._config = config or SimulationConfig(
            seed=seed,
            scenario=scenario,
            start_time=reference_time,
            start_price=start_price,
            freshness_window_ms=freshness_window_ms,
            provider_latency_ms=provider_latency_ms,
            subscription_event_count=subscription_event_count,
            base_volume=base_volume,
            volatility_bps=volatility_bps,
            trend_bps_per_tick=trend_bps_per_tick,
            range_bps=range_bps,
            breakout_tick=breakout_tick,
            breakout_bps=breakout_bps,
            shock_tick=shock_tick,
            shock_bps=shock_bps,
            recovery_bps_per_tick=recovery_bps_per_tick,
            orderbook_depth=orderbook_depth,
            orderbook_spread_bps=orderbook_spread_bps,
        )
        self._configuration_digest = self._config.digest

    @property
    def replay_inputs(self) -> SimulationConfig:
        """Immutable configuration needed to recreate every emitted projection and event."""

        return self._config

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        state = self.get_market_state(symbol)
        return self._fresh_read(
            SimulationTicker(
                symbol=state.symbol,
                price=state.price,
                volume=state.volume,
                timestamp=state.timestamp,
                scenario=state.scenario,
            ),
            state,
        )

    def get_price(self, symbol: str) -> MarketRead[MarketPrice]:
        state = self.get_market_state(symbol)
        return self._fresh_read(
            MarketPrice(symbol=state.symbol, price=state.price, timestamp=state.timestamp), state
        )

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        state = self.get_market_state(symbol)
        return self._fresh_read(
            MarketFlow(symbol=state.symbol, flow=state.flow, timestamp=state.timestamp), state
        )

    def get_orderbook(self, symbol: str) -> MarketRead[OrderBook]:
        state = self.get_market_state(symbol)
        return self._fresh_read(self._orderbook(state), state)

    def get_market_state(self, symbol: str, *, sequence: int = 0) -> SimulationMarketState:
        """Return one deterministic market projection without mutating application state."""

        if sequence < 0:
            raise InvalidSimulationStateError("sequence must be non-negative")
        normalized_symbol = _normalized_symbol(symbol)
        timestamp = self._config.start_time + timedelta(
            milliseconds=self._config.tick_interval_ms * sequence
        )
        provider_timestamp = timestamp + timedelta(milliseconds=self._config.provider_latency_ms)
        offset_bps = self._price_offset_bps(normalized_symbol, sequence)
        price = self._config.start_price * (_ONE + offset_bps / _BPS_DENOMINATOR)
        if price <= 0:
            raise InvalidSimulationStateError("scenario produced a non-positive price")
        flow = self._flow(normalized_symbol, sequence)
        volatility = self._volatility(sequence)
        volume = self._volume(normalized_symbol, sequence, flow, volatility)
        return SimulationMarketState(
            symbol=normalized_symbol,
            price=price,
            volume=volume,
            flow=flow,
            volatility_bps=volatility,
            scenario=self._config.scenario,
            sequence=sequence,
            timestamp=timestamp,
            provider_timestamp=provider_timestamp,
            configuration_digest=self._configuration_digest,
        )

    async def subscribe_trades(self, symbol: str) -> AsyncIterator[MarketEvent[Trade]]:
        for sequence in self._event_sequences():
            state = self.get_market_state(symbol, sequence=sequence)
            payload = Trade(
                symbol=state.symbol,
                price=state.price,
                quantity=self._trade_quantity(state),
                side=TradeSide.BUY if state.flow >= 0 else TradeSide.SELL,
                timestamp=state.timestamp,
            )
            yield self._event(MarketEventKind.TRADE, state, payload)

    async def subscribe_orderbook(self, symbol: str) -> AsyncIterator[MarketEvent[OrderBook]]:
        for sequence in self._event_sequences():
            state = self.get_market_state(symbol, sequence=sequence)
            yield self._event(MarketEventKind.ORDERBOOK, state, self._orderbook(state))

    async def subscribe_scenario_events(
        self,
        symbol: str,
    ) -> AsyncIterator[SimulationMarketEvent[SimulationScenarioEvent]]:
        for sequence, event_type in self._scenario_event_points():
            state = self.get_market_state(symbol, sequence=sequence)
            payload = SimulationScenarioEvent(
                symbol=state.symbol,
                scenario=state.scenario,
                event_type=event_type,
                sequence=sequence,
                timestamp=state.timestamp,
                provider_timestamp=state.provider_timestamp,
                configuration_digest=state.configuration_digest,
            )
            yield self._event(MarketEventKind.SCENARIO, state, payload)

    def _fresh_read(self, data: PayloadT, state: SimulationMarketState) -> MarketRead[PayloadT]:
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=data,
            observed_at=state.provider_timestamp,
            max_age_ms=self._config.freshness_window_ms,
        )

    def _orderbook(self, state: SimulationMarketState) -> OrderBook:
        spread_bps = self._config.orderbook_spread_bps + state.volatility_bps / Decimal("10")
        spread = state.price * spread_bps / _BPS_DENOMINATOR
        increment = spread / Decimal(self._config.orderbook_depth)
        volume_per_level = state.volume / Decimal(self._config.orderbook_depth * 50)
        bids = tuple(
            OrderBookLevel(
                price=state.price - spread - increment * level,
                quantity=volume_per_level * Decimal(self._config.orderbook_depth - level),
            )
            for level in range(self._config.orderbook_depth)
        )
        asks = tuple(
            OrderBookLevel(
                price=state.price + spread + increment * level,
                quantity=volume_per_level * Decimal(self._config.orderbook_depth - level),
            )
            for level in range(self._config.orderbook_depth)
        )
        return OrderBook(symbol=state.symbol, bids=bids, asks=asks, timestamp=state.timestamp)

    def _event(
        self,
        kind: MarketEventKind,
        state: SimulationMarketState,
        payload: PayloadT,
    ) -> SimulationMarketEvent[PayloadT]:
        event_id = uuid5(
            NAMESPACE_URL,
            f"{state.configuration_digest}:{kind}:{state.symbol}:{state.sequence}",
        )
        return SimulationMarketEvent(
            event_id=event_id,
            kind=kind,
            sequence=state.sequence,
            payload=payload,
            timestamp=state.timestamp,
            scenario=state.scenario,
            provider_timestamp=state.provider_timestamp,
            configuration_digest=state.configuration_digest,
        )

    def _event_sequences(self) -> range:
        return range(1, self._config.subscription_event_count + 1)

    def _scenario_event_points(self) -> tuple[tuple[int, SimulationScenarioEventType], ...]:
        points: list[tuple[int, SimulationScenarioEventType]] = [(1, SimulationScenarioEventType.STARTED)]
        if self._config.scenario is SimulationScenario.BREAKOUT:
            points.append((self._config.breakout_tick, SimulationScenarioEventType.BREAKOUT_TRIGGERED))
        if self._config.scenario is SimulationScenario.SHOCK:
            points.append((self._config.shock_tick, SimulationScenarioEventType.SHOCK_TRIGGERED))
        return tuple(point for point in points if point[0] <= self._config.subscription_event_count)

    def _price_offset_bps(self, symbol: str, sequence: int) -> Decimal:
        scenario = self._config.scenario
        if scenario is SimulationScenario.TREND_UP:
            return self._config.trend_bps_per_tick * sequence + self._noise_bps(symbol, sequence)
        if scenario is SimulationScenario.TREND_DOWN:
            return -self._config.trend_bps_per_tick * sequence + self._noise_bps(symbol, sequence)
        if scenario is SimulationScenario.BREAKOUT and sequence >= self._config.breakout_tick:
            elapsed = sequence - self._config.breakout_tick + 1
            return (
                self._config.breakout_bps
                + self._config.trend_bps_per_tick * elapsed
                + self._noise_bps(symbol, sequence)
            )
        if scenario is SimulationScenario.SHOCK and sequence >= self._config.shock_tick:
            elapsed = sequence - self._config.shock_tick
            return -self._config.shock_bps + self._config.recovery_bps_per_tick * elapsed + self._noise_bps(
                symbol,
                sequence,
            )
        return self._range_offset_bps(symbol, sequence)

    def _flow(self, symbol: str, sequence: int) -> Decimal:
        noise = self._noise_bps(symbol, sequence, channel="flow") / Decimal("300")
        scenario = self._config.scenario
        if scenario is SimulationScenario.TREND_UP:
            value = Decimal("0.55") + noise
        elif scenario is SimulationScenario.TREND_DOWN:
            value = Decimal("-0.55") + noise
        elif scenario is SimulationScenario.BREAKOUT and sequence >= self._config.breakout_tick:
            value = Decimal("0.85") + noise
        elif scenario is SimulationScenario.SHOCK and sequence >= self._config.shock_tick:
            value = Decimal("-0.95") + Decimal(sequence - self._config.shock_tick) / Decimal("20") + noise
        else:
            value = self._range_offset_bps(symbol, sequence) / self._config.range_bps / Decimal("2") + noise
        return max(Decimal("-1"), min(Decimal("1"), value))

    def _volatility(self, sequence: int) -> Decimal:
        if self._config.scenario is SimulationScenario.SHOCK and sequence >= self._config.shock_tick:
            return self._config.volatility_bps * Decimal("4")
        if self._config.scenario is SimulationScenario.BREAKOUT and sequence >= self._config.breakout_tick:
            return self._config.volatility_bps * Decimal("2")
        return self._config.volatility_bps

    def _volume(
        self,
        symbol: str,
        sequence: int,
        flow: Decimal,
        volatility_bps: Decimal,
    ) -> Decimal:
        activity = _ONE + abs(flow) + volatility_bps / Decimal("1000")
        noise = _ONE + self._noise_bps(symbol, sequence, channel="volume") / Decimal("10_000")
        return self._config.base_volume * activity * noise

    def _trade_quantity(self, state: SimulationMarketState) -> Decimal:
        return state.volume / Decimal("100")

    def _range_offset_bps(self, symbol: str, sequence: int) -> Decimal:
        wave = (Decimal("-1"), Decimal("-0.4"), Decimal("0.35"), Decimal("1"), Decimal("0.3"), Decimal("-0.5"))
        return self._config.range_bps * wave[sequence % len(wave)] + self._noise_bps(symbol, sequence)

    def _noise_bps(self, symbol: str, sequence: int, *, channel: str = "price") -> Decimal:
        raw = self._integer(symbol, sequence, channel) % 20_001 - 10_000
        return self._config.volatility_bps * Decimal(raw) / Decimal("10_000")

    def _integer(self, symbol: str, sequence: int, channel: str) -> int:
        material = f"{self._config.seed}:{self._configuration_digest}:{symbol}:{sequence}:{channel}"
        return int.from_bytes(sha256(material.encode()).digest()[:8], "big")


def _normalized_symbol(value: str) -> str:
    normalized = value.strip()
    if not normalized or normalized != normalized.upper() or any(character.isspace() for character in normalized):
        raise ValueError("symbol must be a non-empty uppercase normalized identifier")
    return normalized


def _utc_timestamp(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a UTC offset")
    return value.astimezone(UTC)
