"""Immutable, exchange-independent contracts at the execution boundary."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ExchangeContract(BaseModel):
    """Strict immutable base for values crossing the exchange boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _normalize_identifier(value: str, *, field_name: str) -> str:
    normalized = value.strip()
    if not normalized or any(character.isspace() for character in normalized):
        raise ValueError(f"{field_name} must be a non-empty normalized identifier")
    return normalized


def _normalize_symbol(value: str) -> str:
    normalized = value.strip()
    if (
        not normalized
        or normalized != normalized.upper()
        or any(character.isspace() for character in normalized)
    ):
        raise ValueError("symbol must be a non-empty uppercase normalized identifier")
    return normalized


class ExchangeCapability(StrEnum):
    SPOT = "SPOT"
    PERPETUAL = "PERPETUAL"
    ORDERBOOK = "ORDERBOOK"
    TRADING = "TRADING"


class ExchangeCapabilities(ExchangeContract):
    """Declared capabilities of one future exchange adapter."""

    venue: str = Field(min_length=1, max_length=64)
    supported: frozenset[ExchangeCapability] = Field(min_length=1)

    @field_validator("venue")
    @classmethod
    def venue_must_be_normalized(cls, value: str) -> str:
        return _normalize_identifier(value, field_name="venue").upper()

    def supports(self, capability: ExchangeCapability) -> bool:
        return capability in self.supported


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class TimeInForce(StrEnum):
    GTC = "GTC"
    IOC = "IOC"
    FOK = "FOK"


class OrderStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    OPEN = "OPEN"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class PositionSide(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class OrderRequest(ExchangeContract):
    """Validated, idempotent intent passed from an ExecutionProvider to an adapter."""

    client_order_id: UUID
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal = Field(gt=0)
    price: Decimal | None = Field(default=None, gt=0)
    time_in_force: TimeInForce = TimeInForce.GTC
    reduce_only: bool = False

    _normalize_symbol = field_validator("symbol")(_normalize_symbol)

    @model_validator(mode="after")
    def price_must_match_order_type(self) -> OrderRequest:
        if self.order_type is OrderType.MARKET and self.price is not None:
            raise ValueError("market orders cannot include a limit price")
        if self.order_type is OrderType.LIMIT and self.price is None:
            raise ValueError("limit orders require a positive limit price")
        return self


class OrderResponse(ExchangeContract):
    """Normalized server response; it never represents an authoritative client fill."""

    client_order_id: UUID
    order_id: str | None = Field(default=None, max_length=128)
    symbol: str
    side: OrderSide
    order_type: OrderType
    status: OrderStatus
    requested_quantity: Decimal = Field(gt=0)
    filled_quantity: Decimal = Field(default=Decimal("0"), ge=0)
    average_fill_price: Decimal | None = Field(default=None, gt=0)
    updated_at: datetime
    rejection_reason: str | None = Field(default=None, max_length=500)

    _normalize_symbol = field_validator("symbol")(_normalize_symbol)

    @field_validator("order_id")
    @classmethod
    def order_id_must_be_normalized(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_identifier(value, field_name="order_id")

    @field_validator("updated_at")
    @classmethod
    def updated_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must include a UTC offset")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def response_must_be_internally_consistent(self) -> OrderResponse:
        if self.filled_quantity > self.requested_quantity:
            raise ValueError("filled_quantity cannot exceed requested_quantity")

        if self.status is OrderStatus.REJECTED:
            if self.order_id is not None or self.filled_quantity != 0 or not self.rejection_reason:
                raise ValueError("rejected orders require a reason and cannot have an order id or fill")
            return self

        if self.order_id is None:
            raise ValueError("non-rejected orders require an order_id")
        if self.rejection_reason is not None:
            raise ValueError("only rejected orders can include a rejection_reason")
        if self.filled_quantity == 0 and self.average_fill_price is not None:
            raise ValueError("unfilled orders cannot include an average_fill_price")
        if self.filled_quantity > 0 and self.average_fill_price is None:
            raise ValueError("filled orders require an average_fill_price")
        if self.status is OrderStatus.FILLED and self.filled_quantity != self.requested_quantity:
            raise ValueError("filled orders require filled_quantity equal to requested_quantity")
        return self


class Balance(ExchangeContract):
    """Normalized balance for one asset in the adapter-scoped account."""

    asset: str = Field(min_length=1, max_length=32)
    total: Decimal = Field(ge=0)
    available: Decimal = Field(ge=0)
    updated_at: datetime

    @field_validator("asset")
    @classmethod
    def asset_must_be_normalized(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or normalized != normalized.upper()
            or any(character.isspace() for character in normalized)
        ):
            raise ValueError("asset must be a non-empty uppercase normalized identifier")
        return normalized

    @field_validator("updated_at")
    @classmethod
    def updated_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must include a UTC offset")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def available_cannot_exceed_total(self) -> Balance:
        if self.available > self.total:
            raise ValueError("available cannot exceed total")
        return self


class Position(ExchangeContract):
    """Normalized open position, owned by a future execution provider projection."""

    symbol: str
    side: PositionSide
    quantity: Decimal = Field(gt=0)
    average_entry_price: Decimal = Field(gt=0)
    mark_price: Decimal = Field(gt=0)
    unrealized_pnl: Decimal
    updated_at: datetime

    _normalize_symbol = field_validator("symbol")(_normalize_symbol)

    @field_validator("updated_at")
    @classmethod
    def updated_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must include a UTC offset")
        return value.astimezone(UTC)
