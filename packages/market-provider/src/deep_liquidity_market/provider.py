from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from .contracts import MarketEvent, MarketFlow, MarketPrice, MarketRead, OrderBook, Ticker, Trade


@runtime_checkable
class MarketProvider(Protocol):
    """Normalized provider contract for game and paper-trading consumers."""

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        """Return the latest normalized ticker with freshness semantics."""

    def get_price(self, symbol: str) -> MarketRead[MarketPrice]:
        """Return the latest normalized price with freshness semantics."""

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        """Return the latest normalized flow with freshness semantics."""

    def get_orderbook(self, symbol: str) -> MarketRead[OrderBook]:
        """Return the latest normalized order book with freshness semantics."""

    def subscribe_trades(self, symbol: str) -> AsyncIterator[MarketEvent[Trade]]:
        """Yield immutable normalized trade events without transport coupling."""

    def subscribe_orderbook(self, symbol: str) -> AsyncIterator[MarketEvent[OrderBook]]:
        """Yield immutable normalized order-book events without transport coupling."""
