"""Protocol-only interfaces for future exchange and execution infrastructure."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from deep_liquidity_market import OrderBook, Ticker

from .contracts import (
    Balance,
    ExchangeCapabilities,
    OrderRequest,
    OrderResponse,
    Position,
)


@runtime_checkable
class ExchangeAdapter(Protocol):
    """Adapter-scoped contract for one future exchange account and venue.

    The adapter owns transport and external payload normalization only. It does
    not contain credentials in this contract and is never called by Game Service.
    """

    @property
    def capabilities(self) -> ExchangeCapabilities:
        """Return immutable metadata describing the configured venue's surface."""

    def get_balance(self, asset: str | None = None) -> tuple[Balance, ...]:
        """Return normalized balances for the adapter-scoped account."""

    def get_ticker(self, symbol: str) -> Ticker:
        """Return one canonical normalized ticker."""

    def get_orderbook(self, symbol: str) -> OrderBook:
        """Return one canonical normalized order book."""

    def place_order(self, request: OrderRequest) -> OrderResponse:
        """Submit a previously validated order to the external venue."""

    def cancel_order(self, order_id: str) -> OrderResponse:
        """Request cancellation of one provider-owned order."""

    def get_order(self, order_id: str) -> OrderResponse:
        """Read one provider-owned order."""

    def get_positions(self, symbol: str | None = None) -> tuple[Position, ...]:
        """Return normalized open positions for the adapter-scoped account."""


@runtime_checkable
class ExecutionProvider(Protocol):
    """Trading-domain boundary for a future provider selected after risk approval.

    A future `ExchangeExecutionProvider` may compose one or more
    `ExchangeAdapter` instances internally. Paper Trading deliberately does not
    implement this protocol in DLQ-070; it retains its own simulation authority.
    """

    @property
    def capabilities(self) -> ExchangeCapabilities:
        """Return the executable surface exposed to the Trading Domain."""

    def get_balance(self, asset: str | None = None) -> tuple[Balance, ...]:
        """Read normalized balances after provider authorization."""

    def submit_order(self, request: OrderRequest) -> OrderResponse:
        """Submit a risk-approved normalized order intent."""

    def cancel_order(self, order_id: str) -> OrderResponse:
        """Cancel one provider-owned order after authorization."""

    def get_order(self, order_id: str) -> OrderResponse:
        """Read one provider-owned order projection."""

    def get_positions(self, symbol: str | None = None) -> tuple[Position, ...]:
        """Read normalized provider positions."""
