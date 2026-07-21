from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from deep_liquidity_market import (
    MarketDataFailure,
    MarketDataStatus,
    MarketPrice,
    MarketRead,
    OrderBook,
    OrderBookLevel,
    ProviderFailureCode,
)


TIMESTAMP = datetime(2026, 7, 21, tzinfo=UTC)


def test_market_read_requires_explicit_unavailable_failure_semantics() -> None:
    unavailable = MarketRead[MarketPrice](
        status=MarketDataStatus.UNAVAILABLE,
        observed_at=TIMESTAMP,
        max_age_ms=1_000,
        failure=MarketDataFailure(
            code=ProviderFailureCode.SOURCE_UNAVAILABLE,
            message="Market source is unavailable.",
            retryable=True,
        ),
    )

    assert unavailable.data is None
    assert unavailable.failure is not None

    with pytest.raises(ValidationError, match="UNAVAILABLE reads"):
        MarketRead[MarketPrice](
            status=MarketDataStatus.UNAVAILABLE,
            data=MarketPrice(symbol="BTC-USDT", price="65000", timestamp=TIMESTAMP),
            observed_at=TIMESTAMP,
            max_age_ms=1_000,
        )


def test_order_book_validation_rejects_crossed_or_unordered_books() -> None:
    with pytest.raises(ValidationError, match="best bid"):
        OrderBook(
            symbol="BTC-USDT",
            bids=[OrderBookLevel(price=Decimal("100"), quantity=Decimal("1"))],
            asks=[OrderBookLevel(price=Decimal("100"), quantity=Decimal("1"))],
            timestamp=TIMESTAMP,
        )

    with pytest.raises(ValidationError, match="bids must"):
        OrderBook(
            symbol="BTC-USDT",
            bids=[
                OrderBookLevel(price=Decimal("99"), quantity=Decimal("1")),
                OrderBookLevel(price=Decimal("100"), quantity=Decimal("1")),
            ],
            asks=[OrderBookLevel(price=Decimal("101"), quantity=Decimal("1"))],
            timestamp=TIMESTAMP,
        )


def test_schemas_reject_non_normalized_symbols_and_naive_timestamps() -> None:
    with pytest.raises(ValidationError, match="uppercase normalized"):
        MarketPrice(symbol="btc-usdt", price="65000", timestamp=TIMESTAMP)

    with pytest.raises(ValidationError, match="UTC offset"):
        MarketPrice(symbol="BTC-USDT", price="65000", timestamp=datetime(2026, 7, 21))
