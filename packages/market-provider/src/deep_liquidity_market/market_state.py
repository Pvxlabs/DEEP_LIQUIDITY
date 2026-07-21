from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import TypeAlias
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field, field_validator, model_validator

from .contracts import (
    MarketContract,
    MarketEvent,
    OrderBook,
    Ticker,
    TimestampedMarketContract,
    Trade,
    TradeSide,
)
from .simulation import SimulationScenarioEvent


_BPS_DENOMINATOR = Decimal("10000")
_ZERO = Decimal("0")
_ONE = Decimal("1")
MarketInputEvent: TypeAlias = MarketEvent[object]


class MarketTrend(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class MarketVolatility(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class MarketCondition(StrEnum):
    NORMAL = "NORMAL"
    BREAKOUT = "BREAKOUT"
    SHOCK = "SHOCK"


class MarketRegime(StrEnum):
    RANGE = "RANGE"
    COMPRESSION = "COMPRESSION"
    EXPANSION = "EXPANSION"
    CONTAMINATION = "CONTAMINATION"


class MarketPressure(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class MarketStateEventType(StrEnum):
    MARKET_STATE_UPDATED = "MARKET_STATE_UPDATED"


class MarketStateClassifierConfig(MarketContract):
    """Frozen deterministic rule thresholds for the market-state v1 projection."""

    classifier_version: str = Field(default="market-state-v1", pattern=r"^market-state-v[1-9][0-9]*$")
    window_size: int = Field(default=3, ge=2, le=64)
    trend_threshold_bps: Decimal = Field(default=Decimal("25"), gt=0)
    low_volatility_bps: Decimal = Field(default=Decimal("15"), gt=0)
    high_volatility_bps: Decimal = Field(default=Decimal("100"), gt=0)
    breakout_threshold_bps: Decimal = Field(default=Decimal("150"), gt=0)
    shock_threshold_bps: Decimal = Field(default=Decimal("600"), gt=0)
    low_pressure_threshold: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    high_pressure_threshold: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)
    contamination_freshness_ms: int = Field(default=1_000, gt=0)

    @model_validator(mode="after")
    def thresholds_must_be_ordered(self) -> MarketStateClassifierConfig:
        if self.low_volatility_bps >= self.high_volatility_bps:
            raise ValueError("low_volatility_bps must be lower than high_volatility_bps")
        if self.breakout_threshold_bps >= self.shock_threshold_bps:
            raise ValueError("breakout_threshold_bps must be lower than shock_threshold_bps")
        if self.low_pressure_threshold >= self.high_pressure_threshold:
            raise ValueError("low_pressure_threshold must be lower than high_pressure_threshold")
        return self


class MarketState(MarketContract):
    """Immutable realtime market projection; not a persistence model or game state."""

    id: UUID
    symbol: str
    trend: MarketTrend
    volatility: MarketVolatility
    condition: MarketCondition
    regime: MarketRegime
    pressure: MarketPressure
    confidence: Decimal = Field(ge=0, le=1)
    source_sequence: int = Field(ge=1)
    source_timestamp: datetime
    received_timestamp: datetime
    freshness_ms: int = Field(ge=0)
    classifier_version: str = Field(pattern=r"^market-state-v[1-9][0-9]*$")

    _normalize_symbol = field_validator("symbol")(lambda value: _normalized_symbol(value))

    @field_validator("source_timestamp", "received_timestamp")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value: datetime) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def freshness_must_match_timestamps(self) -> MarketState:
        if self.received_timestamp < self.source_timestamp:
            raise ValueError("received_timestamp must not precede source_timestamp")
        expected_freshness = _milliseconds_between(self.source_timestamp, self.received_timestamp)
        if self.freshness_ms != expected_freshness:
            raise ValueError("freshness_ms must equal received_timestamp minus source_timestamp")
        return self


class MarketStateEvent(TimestampedMarketContract):
    """Immutable event carrying an authoritative MarketState projection."""

    schema_version: str = Field(
        default="market-state-event-v1",
        pattern=r"^market-state-event-v[1-9][0-9]*$",
    )
    event_id: UUID
    event_type: MarketStateEventType = MarketStateEventType.MARKET_STATE_UPDATED
    state: MarketState

    @model_validator(mode="after")
    def timestamp_must_match_state_receipt(self) -> MarketStateEvent:
        if self.timestamp != self.state.received_timestamp:
            raise ValueError("event timestamp must match the state received_timestamp")
        return self


class MarketStateInputError(ValueError):
    """Raised when market-state classification input is incomplete or non-causal."""


@dataclass(frozen=True)
class _Observation:
    symbol: str
    sequence: int
    source_timestamp: datetime
    received_timestamp: datetime
    event_ids: tuple[UUID, ...]
    price: Decimal
    volume: Decimal
    pressure_signal: Decimal
    confidence: Decimal


class MarketStateEngine:
    """Pure v1 classifier from normalized immutable market input events."""

    def __init__(self, config: MarketStateClassifierConfig | None = None) -> None:
        self._config = config or MarketStateClassifierConfig()

    @property
    def config(self) -> MarketStateClassifierConfig:
        return self._config

    def classify(self, events: Iterable[MarketInputEvent]) -> tuple[MarketStateEvent, ...]:
        """Classify one ordered market-input stream into immutable state events."""

        event_groups = _group_events(tuple(events))
        observations: list[_Observation] = []
        results: list[MarketStateEvent] = []
        previous: _Observation | None = None
        for group in event_groups:
            observation = self._observation_from_group(group, previous)
            if previous is not None:
                if observation.symbol != previous.symbol:
                    raise MarketStateInputError("one classification stream must contain one symbol")
                if observation.source_timestamp < previous.source_timestamp:
                    raise MarketStateInputError("source timestamps must not move backward")
            observations.append(observation)
            state = self._classify_observation(observations)
            results.append(
                MarketStateEvent(
                    event_id=uuid5(NAMESPACE_URL, f"market-state-event:{state.id}"),
                    state=state,
                    timestamp=state.received_timestamp,
                )
            )
            previous = observation
        return tuple(results)

    def _observation_from_group(
        self,
        events: tuple[MarketInputEvent, ...],
        previous: _Observation | None,
    ) -> _Observation:
        sequence = events[0].sequence
        source_timestamp = max(event.timestamp for event in events)
        received_timestamp = max(_received_timestamp(event) for event in events)
        if received_timestamp < source_timestamp:
            raise MarketStateInputError("provider timestamp must not precede source timestamp")

        symbols: set[str] = set()
        prices: list[Decimal] = []
        volumes: list[Decimal] = []
        signed_trade_quantity = _ZERO
        total_trade_quantity = _ZERO
        orderbook_signals: list[Decimal] = []
        has_ticker = False
        has_trade = False
        has_orderbook = False
        has_scenario_event = False

        for event in events:
            payload = event.payload
            if isinstance(payload, Ticker):
                symbols.add(payload.symbol)
                prices.append(payload.price)
                volumes.append(payload.volume)
                has_ticker = True
            elif isinstance(payload, Trade):
                symbols.add(payload.symbol)
                prices.append(payload.price)
                volumes.append(payload.quantity)
                total_trade_quantity += payload.quantity
                signed_trade_quantity += payload.quantity if payload.side is TradeSide.BUY else -payload.quantity
                has_trade = True
            elif isinstance(payload, OrderBook):
                symbols.add(payload.symbol)
                prices.append((payload.bids[0].price + payload.asks[0].price) / Decimal("2"))
                bid_quantity = sum((level.quantity for level in payload.bids), _ZERO)
                ask_quantity = sum((level.quantity for level in payload.asks), _ZERO)
                volumes.append(bid_quantity + ask_quantity)
                orderbook_signals.append((bid_quantity - ask_quantity) / (bid_quantity + ask_quantity))
                has_orderbook = True
            elif isinstance(payload, SimulationScenarioEvent):
                symbols.add(payload.symbol)
                has_scenario_event = True
            else:
                raise MarketStateInputError("unsupported market event payload")

        if len(symbols) != 1:
            raise MarketStateInputError("each source sequence must contain one symbol")
        symbol = _normalized_symbol(symbols.pop())
        if prices:
            price = sum(prices, _ZERO) / Decimal(len(prices))
            volume = sum(volumes, _ZERO)
        elif previous is not None:
            price = previous.price
            volume = previous.volume
        else:
            raise MarketStateInputError("the first source sequence must contain ticker, trade, or order-book data")

        trade_signal = signed_trade_quantity / total_trade_quantity if total_trade_quantity else None
        signals = [signal for signal in [trade_signal, *orderbook_signals] if signal is not None]
        pressure_signal = sum(signals, _ZERO) / Decimal(len(signals)) if signals else _ZERO
        confidence = Decimal("0.35")
        confidence += Decimal("0.20") if prices else _ZERO
        confidence += Decimal("0.15") if has_ticker else _ZERO
        confidence += Decimal("0.15") if has_trade else _ZERO
        confidence += Decimal("0.15") if has_orderbook else _ZERO
        confidence += Decimal("0.05") if has_scenario_event else _ZERO
        freshness_ms = _milliseconds_between(source_timestamp, received_timestamp)
        if freshness_ms > self._config.contamination_freshness_ms // 2:
            confidence -= Decimal("0.20")
        if not prices:
            confidence -= Decimal("0.15")

        return _Observation(
            symbol=symbol,
            sequence=sequence,
            source_timestamp=source_timestamp,
            received_timestamp=received_timestamp,
            event_ids=tuple(sorted((event.event_id for event in events), key=str)),
            price=price,
            volume=volume,
            pressure_signal=pressure_signal,
            confidence=max(_ZERO, min(_ONE, confidence)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        )

    def _classify_observation(self, observations: list[_Observation]) -> MarketState:
        current = observations[-1]
        window = observations[-self._config.window_size :]
        price_change_bps = _price_change_bps(window[0].price, current.price) if len(window) > 1 else _ZERO
        step_change_bps = _price_change_bps(observations[-2].price, current.price) if len(observations) > 1 else _ZERO
        volatility_bps = _window_volatility_bps(window)
        freshness_ms = _milliseconds_between(current.source_timestamp, current.received_timestamp)

        trend = _trend(price_change_bps, self._config.trend_threshold_bps)
        volatility = _volatility(
            volatility_bps,
            self._config.low_volatility_bps,
            self._config.high_volatility_bps,
        )
        condition = _condition(
            step_change_bps,
            self._config.breakout_threshold_bps,
            self._config.shock_threshold_bps,
        )
        pressure = _pressure(
            current.pressure_signal,
            self._config.low_pressure_threshold,
            self._config.high_pressure_threshold,
        )
        regime = _regime(
            freshness_ms,
            self._config.contamination_freshness_ms,
            volatility,
            condition,
            pressure,
        )
        state_id_material = ":".join(
            [
                self._config.classifier_version,
                current.symbol,
                str(current.sequence),
                *(str(event_id) for event_id in current.event_ids),
            ]
        )
        return MarketState(
            id=uuid5(NAMESPACE_URL, f"market-state:{state_id_material}"),
            symbol=current.symbol,
            trend=trend,
            volatility=volatility,
            condition=condition,
            regime=regime,
            pressure=pressure,
            confidence=current.confidence,
            source_sequence=current.sequence,
            source_timestamp=current.source_timestamp,
            received_timestamp=current.received_timestamp,
            freshness_ms=freshness_ms,
            classifier_version=self._config.classifier_version,
        )


def _group_events(events: tuple[MarketInputEvent, ...]) -> tuple[tuple[MarketInputEvent, ...], ...]:
    if not events:
        raise MarketStateInputError("at least one market event is required")

    groups: list[list[MarketInputEvent]] = []
    seen_ids: set[UUID] = set()
    previous_sequence = 0
    for event in events:
        if not isinstance(event, MarketEvent):
            raise MarketStateInputError("input must contain MarketEvent values")
        if event.event_id in seen_ids:
            raise MarketStateInputError("duplicate market event identity")
        if event.sequence < previous_sequence:
            raise MarketStateInputError("market event sequences must be ordered")
        if not groups or event.sequence != previous_sequence:
            groups.append([])
        groups[-1].append(event)
        seen_ids.add(event.event_id)
        previous_sequence = event.sequence
    return tuple(tuple(group) for group in groups)


def _received_timestamp(event: MarketInputEvent) -> datetime:
    value = getattr(event, "provider_timestamp", event.timestamp)
    if not isinstance(value, datetime):
        raise MarketStateInputError("provider timestamp must be a datetime")
    return _utc_timestamp(value)


def _price_change_bps(base_price: Decimal, price: Decimal) -> Decimal:
    return (price - base_price) / base_price * _BPS_DENOMINATOR


def _window_volatility_bps(observations: list[_Observation]) -> Decimal:
    prices = [observation.price for observation in observations]
    return _price_change_bps(min(prices), max(prices)) if len(prices) > 1 else _ZERO


def _trend(change_bps: Decimal, threshold: Decimal) -> MarketTrend:
    if change_bps >= threshold:
        return MarketTrend.UP
    if change_bps <= -threshold:
        return MarketTrend.DOWN
    return MarketTrend.FLAT


def _volatility(
    value_bps: Decimal,
    low_threshold: Decimal,
    high_threshold: Decimal,
) -> MarketVolatility:
    if value_bps <= low_threshold:
        return MarketVolatility.LOW
    if value_bps <= high_threshold:
        return MarketVolatility.MEDIUM
    return MarketVolatility.HIGH


def _condition(
    step_change_bps: Decimal,
    breakout_threshold: Decimal,
    shock_threshold: Decimal,
) -> MarketCondition:
    magnitude = abs(step_change_bps)
    if magnitude >= shock_threshold:
        return MarketCondition.SHOCK
    if magnitude >= breakout_threshold:
        return MarketCondition.BREAKOUT
    return MarketCondition.NORMAL


def _pressure(
    signal: Decimal,
    low_threshold: Decimal,
    high_threshold: Decimal,
) -> MarketPressure:
    magnitude = abs(signal)
    if magnitude <= low_threshold:
        return MarketPressure.LOW
    if magnitude < high_threshold:
        return MarketPressure.MEDIUM
    return MarketPressure.HIGH


def _regime(
    freshness_ms: int,
    contamination_freshness_ms: int,
    volatility: MarketVolatility,
    condition: MarketCondition,
    pressure: MarketPressure,
) -> MarketRegime:
    if freshness_ms > contamination_freshness_ms:
        return MarketRegime.CONTAMINATION
    if condition is not MarketCondition.NORMAL or volatility is MarketVolatility.HIGH:
        return MarketRegime.EXPANSION
    if volatility is MarketVolatility.LOW and pressure is MarketPressure.LOW:
        return MarketRegime.COMPRESSION
    return MarketRegime.RANGE


def _normalized_symbol(value: str) -> str:
    normalized = value.strip()
    if not normalized or normalized != normalized.upper() or any(character.isspace() for character in normalized):
        raise ValueError("symbol must be a non-empty uppercase normalized identifier")
    return normalized


def _utc_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return value.astimezone(UTC)


def _milliseconds_between(source_timestamp: datetime, received_timestamp: datetime) -> int:
    return int((received_timestamp - source_timestamp).total_seconds() * 1_000)
