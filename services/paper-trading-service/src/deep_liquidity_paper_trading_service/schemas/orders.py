from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..models import OrderSide, OrderType


class OrderIntent(BaseModel):
    """Validated order intent; never contains a client-authoritative fill or PNL."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal = Field(gt=0)
    price: Decimal | None = Field(default=None, gt=0)

    @field_validator("symbol")
    @classmethod
    def symbol_must_be_normalized(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or normalized != normalized.upper()
            or any(char.isspace() for char in normalized)
        ):
            raise ValueError("symbol must be a non-empty uppercase normalized identifier")
        return normalized

    @model_validator(mode="after")
    def price_must_match_order_type(self) -> OrderIntent:
        if self.order_type is OrderType.MARKET and self.price is not None:
            raise ValueError("market orders cannot include a limit price")
        if self.order_type is OrderType.LIMIT and self.price is None:
            raise ValueError("limit orders require a positive limit price")
        return self
