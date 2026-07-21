from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MarketContract(BaseModel):
    """Strict, immutable base for normalized market-contract values."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class TimestampedMarketContract(MarketContract):
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset")
        return value.astimezone(timezone.utc)


def _validate_symbol(value: str) -> str:
    normalized = value.strip()
    if not normalized or normalized != normalized.upper() or any(character.isspace() for character in normalized):
        raise ValueError("symbol must be a non-empty uppercase normalized identifier")
    return normalized


class Ticker(TimestampedMarketContract):
    symbol: str
    price: Decimal = Field(gt=0)
    volume: Decimal = Field(ge=0)

    _normalize_symbol = field_validator("symbol")(_validate_symbol)


class MarketPrice(TimestampedMarketContract):
    symbol: str
    price: Decimal = Field(gt=0)

    _normalize_symbol = field_validator("symbol")(_validate_symbol)


class MarketFlow(TimestampedMarketContract):
    symbol: str
    flow: Decimal = Field(ge=Decimal("-1"), le=Decimal("1"))

    _normalize_symbol = field_validator("symbol")(_validate_symbol)


class TradeSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class Trade(TimestampedMarketContract):
    symbol: str
    price: Decimal = Field(gt=0)
    quantity: Decimal = Field(gt=0)
    side: TradeSide

    _normalize_symbol = field_validator("symbol")(_validate_symbol)


class OrderBookLevel(MarketContract):
    price: Decimal = Field(gt=0)
    quantity: Decimal = Field(gt=0)


class OrderBook(TimestampedMarketContract):
    symbol: str
    bids: tuple[OrderBookLevel, ...] = Field(min_length=1)
    asks: tuple[OrderBookLevel, ...] = Field(min_length=1)

    _normalize_symbol = field_validator("symbol")(_validate_symbol)

    @model_validator(mode="after")
    def sides_must_be_ordered_and_not_crossed(self) -> OrderBook:
        if any(left.price < right.price for left, right in zip(self.bids, self.bids[1:])):
            raise ValueError("bids must be ordered from highest to lowest price")
        if any(left.price > right.price for left, right in zip(self.asks, self.asks[1:])):
            raise ValueError("asks must be ordered from lowest to highest price")
        if self.bids[0].price >= self.asks[0].price:
            raise ValueError("best bid must be lower than best ask")
        return self


class MarketDataStatus(StrEnum):
    FRESH = "FRESH"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class ProviderFailureCode(StrEnum):
    INVALID_SYMBOL = "INVALID_SYMBOL"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    SOURCE_TIMEOUT = "SOURCE_TIMEOUT"
    NORMALIZATION_FAILED = "NORMALIZATION_FAILED"


class MarketDataFailure(MarketContract):
    code: ProviderFailureCode
    message: str = Field(min_length=1, max_length=500)
    retryable: bool


PayloadT = TypeVar("PayloadT")


class MarketRead(MarketContract, Generic[PayloadT]):
    """Provider response with explicit freshness and unavailable-data semantics."""

    status: MarketDataStatus
    data: PayloadT | None = None
    observed_at: datetime
    max_age_ms: int = Field(gt=0)
    failure: MarketDataFailure | None = None

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a UTC offset")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def data_and_failure_must_match_status(self) -> MarketRead[PayloadT]:
        if self.status is MarketDataStatus.UNAVAILABLE:
            if self.data is not None or self.failure is None:
                raise ValueError("UNAVAILABLE reads require failure details and no data")
            return self
        if self.data is None or self.failure is not None:
            raise ValueError("FRESH and STALE reads require data and no failure")
        return self


class MarketEventKind(StrEnum):
    TICKER = "TICKER"
    TRADE = "TRADE"
    ORDERBOOK = "ORDERBOOK"
    SCENARIO = "SCENARIO"


class MarketEvent(TimestampedMarketContract, Generic[PayloadT]):
    """Immutable normalized event for a future transport/persistence boundary."""

    schema_version: str = Field(default="market-event-v1", pattern=r"^market-event-v[1-9][0-9]*$")
    event_id: UUID
    kind: MarketEventKind
    sequence: int = Field(ge=1)
    payload: PayloadT
