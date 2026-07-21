from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

import pytest

from deep_liquidity_exchange import (
    Balance,
    ExchangeAdapter,
    ExchangeCapabilities,
    ExchangeCapability,
    OrderBook,
    OrderBookLevel,
    OrderRequest,
    OrderResponse,
    Position,
    Ticker,
)
from deep_liquidity_market import MarketProvider, SimulationMarketProvider
from deep_liquidity_ranking import (
    GameResultType,
    RankingComputation,
    RankingPeriod,
    VerifiedSessionScore,
    aggregate_ranking,
)

from .contracts import (
    ContractVerificationError,
    assert_model_contract,
    assert_protocol_implementation,
)


TIMESTAMP = datetime(2026, 7, 22, tzinfo=UTC)


class _ExchangeAdapterStub:
    """Test-only structural stub; this is not a runtime exchange adapter."""

    capabilities = ExchangeCapabilities(
        venue="TEST-ONLY",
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


def test_market_provider_contract_accepts_the_deterministic_reference_provider() -> None:
    assert_protocol_implementation(
        SimulationMarketProvider(reference_time=TIMESTAMP),
        MarketProvider,
        contract_name="MarketProvider",
    )


def test_exchange_adapter_contract_accepts_only_a_test_local_structural_double() -> None:
    assert_protocol_implementation(
        _ExchangeAdapterStub(),
        ExchangeAdapter,
        contract_name="ExchangeAdapter",
    )


def test_ranking_contract_accepts_deterministic_aggregation_output() -> None:
    contributions = tuple(
        VerifiedSessionScore(
            session_id=UUID(int=index),
            user_id=UUID(int=1),
            result_event_id=UUID(int=100 + index),
            result_type=GameResultType.BATTLE_WIN,
            membership_timestamp=TIMESTAMP,
            total_score=Decimal("10"),
            score_engine_version="score_engine_v1",
            provenance_digest=sha256(f"session-{index}".encode()).hexdigest(),
        )
        for index in range(1, 11)
    )

    computation = aggregate_ranking(
        contributions,
        period=RankingPeriod.daily(TIMESTAMP),
        score_engine_version="score_engine_v1",
    )

    assert_model_contract(computation, RankingComputation, contract_name="RankingComputation")


def test_contract_verification_rejects_an_unrelated_value() -> None:
    with pytest.raises(ContractVerificationError, match="MarketProvider"):
        assert_protocol_implementation(object(), MarketProvider, contract_name="MarketProvider")
