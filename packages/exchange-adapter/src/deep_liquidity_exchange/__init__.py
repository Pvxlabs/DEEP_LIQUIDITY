"""Contract-only exchange adapter boundary for DEEP//LIQUIDITY."""

from deep_liquidity_market import OrderBook, OrderBookLevel, Ticker

from .contracts import (
    Balance,
    ExchangeCapabilities,
    ExchangeCapability,
    OrderRequest,
    OrderResponse,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    PositionSide,
    TimeInForce,
)
from .errors import (
    AuthenticationFailed,
    ExchangeAdapterError,
    ExchangeErrorCode,
    ExchangeUnavailable,
    InvalidRequest,
    OrderRejected,
    RateLimited,
)
from .provider import ExchangeAdapter, ExecutionProvider

__all__ = [
    "AuthenticationFailed",
    "Balance",
    "ExchangeAdapter",
    "ExchangeAdapterError",
    "ExchangeCapabilities",
    "ExchangeCapability",
    "ExchangeErrorCode",
    "ExchangeUnavailable",
    "ExecutionProvider",
    "InvalidRequest",
    "OrderBook",
    "OrderBookLevel",
    "OrderRejected",
    "OrderRequest",
    "OrderResponse",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "Position",
    "PositionSide",
    "RateLimited",
    "Ticker",
    "TimeInForce",
]
