from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from deep_liquidity_exchange import (
    AuthenticationFailed,
    Balance,
    ExchangeAdapter,
    ExchangeCapabilities,
    ExchangeCapability,
    ExchangeErrorCode,
    ExchangeUnavailable,
    ExecutionProvider,
    InvalidRequest,
    OrderBook,
    OrderBookLevel,
    OrderRejected,
    OrderRequest,
    OrderResponse,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    PositionSide,
    RateLimited,
    Ticker,
)


TIMESTAMP = datetime(2026, 7, 21, tzinfo=UTC)
CLIENT_ORDER_ID = UUID("c537661f-0a11-4351-a5ea-9e03345891dc")


class _AdapterContractStub:
    """Structural stub proving protocol shape; it is not a deliverable adapter."""

    capabilities = ExchangeCapabilities(
        venue="FUTURE-VENUE",
        supported=frozenset(
            {
                ExchangeCapability.SPOT,
                ExchangeCapability.PERPETUAL,
                ExchangeCapability.ORDERBOOK,
                ExchangeCapability.TRADING,
            }
        ),
    )

    def get_balance(self, asset: str | None = None) -> tuple[Balance, ...]:
        return ()

    def get_ticker(self, symbol: str) -> Ticker:
        return Ticker(symbol=symbol, price=Decimal("1"), volume=Decimal("1"), timestamp=TIMESTAMP)

    def get_orderbook(self, symbol: str) -> OrderBook:
        return OrderBook(
            symbol=symbol,
            bids=[OrderBookLevel(price=Decimal("99"), quantity=Decimal("1"))],
            asks=[OrderBookLevel(price=Decimal("101"), quantity=Decimal("1"))],
            timestamp=TIMESTAMP,
        )

    def place_order(self, request: OrderRequest) -> OrderResponse:
        raise NotImplementedError

    def cancel_order(self, order_id: str) -> OrderResponse:
        raise NotImplementedError

    def get_order(self, order_id: str) -> OrderResponse:
        raise NotImplementedError

    def get_positions(self, symbol: str | None = None) -> tuple[Position, ...]:
        return ()


class _ExecutionProviderContractStub:
    """Structural stub proving the trading-domain provider boundary only."""

    capabilities = _AdapterContractStub.capabilities

    def get_balance(self, asset: str | None = None) -> tuple[Balance, ...]:
        return ()

    def submit_order(self, request: OrderRequest) -> OrderResponse:
        raise NotImplementedError

    def cancel_order(self, order_id: str) -> OrderResponse:
        raise NotImplementedError

    def get_order(self, order_id: str) -> OrderResponse:
        raise NotImplementedError

    def get_positions(self, symbol: str | None = None) -> tuple[Position, ...]:
        return ()


def test_contract_stubs_comply_with_adapter_and_execution_provider_protocols() -> None:
    assert isinstance(_AdapterContractStub(), ExchangeAdapter)
    assert isinstance(_ExecutionProviderContractStub(), ExecutionProvider)


def test_market_contracts_are_reexported_without_duplicate_schema_authority() -> None:
    ticker = _AdapterContractStub().get_ticker("BTC-USDT")
    orderbook = _AdapterContractStub().get_orderbook("BTC-USDT")

    assert isinstance(ticker, Ticker)
    assert isinstance(orderbook, OrderBook)


def test_order_request_validates_normalized_and_price_appropriate_intent() -> None:
    request = OrderRequest(
        client_order_id=CLIENT_ORDER_ID,
        symbol="BTC-USDT",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("0.01"),
        price=Decimal("65000"),
    )

    assert request.symbol == "BTC-USDT"

    with pytest.raises(ValidationError, match="limit orders require"):
        OrderRequest(
            client_order_id=CLIENT_ORDER_ID,
            symbol="BTC-USDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
        )

    with pytest.raises(ValidationError, match="uppercase normalized"):
        OrderRequest(
            client_order_id=CLIENT_ORDER_ID,
            symbol="btc-usdt",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.01"),
        )


def test_response_and_balance_contracts_reject_invalid_states() -> None:
    with pytest.raises(ValidationError, match="rejected orders require"):
        OrderResponse(
            client_order_id=CLIENT_ORDER_ID,
            symbol="BTC-USDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            status=OrderStatus.REJECTED,
            requested_quantity=Decimal("1"),
            updated_at=TIMESTAMP,
        )

    with pytest.raises(ValidationError, match="available cannot exceed total"):
        Balance(asset="USDT", total=Decimal("10"), available=Decimal("11"), updated_at=TIMESTAMP)

    with pytest.raises(ValidationError, match="UTC offset"):
        Position(
            symbol="BTC-USDT",
            side=PositionSide.LONG,
            quantity=Decimal("1"),
            average_entry_price=Decimal("65000"),
            mark_price=Decimal("65100"),
            unrealized_pnl=Decimal("100"),
            updated_at=datetime(2026, 7, 21),
        )


@pytest.mark.parametrize(
    ("error_type", "code", "retryable"),
    [
        (OrderRejected, ExchangeErrorCode.ORDER_REJECTED, False),
        (ExchangeUnavailable, ExchangeErrorCode.EXCHANGE_UNAVAILABLE, True),
        (RateLimited, ExchangeErrorCode.RATE_LIMITED, True),
        (InvalidRequest, ExchangeErrorCode.INVALID_REQUEST, False),
        (AuthenticationFailed, ExchangeErrorCode.AUTHENTICATION_FAILED, False),
    ],
)
def test_typed_errors_expose_normalized_retry_mapping(
    error_type: type[Exception], code: ExchangeErrorCode, retryable: bool
) -> None:
    error = error_type("normalized failure")

    assert error.code is code
    assert error.retryable is retryable


def test_capability_metadata_is_immutable_and_queryable() -> None:
    capabilities = _AdapterContractStub.capabilities

    assert capabilities.supports(ExchangeCapability.TRADING)
    assert capabilities.supports(ExchangeCapability.SPOT)

    with pytest.raises(ValidationError, match="at least 1 item"):
        ExchangeCapabilities(venue="FUTURE-VENUE", supported=frozenset())
