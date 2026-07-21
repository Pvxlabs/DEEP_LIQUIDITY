"""Immutable paper-trading history and internal, account-scoped ledger reads."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Execution,
    Order,
    OrderSide,
    TradeLedgerEntry,
    VirtualAccount,
)

TRADE_LEDGER_PROVENANCE_VERSION = "paper-trade-ledger-v1"
MAX_TRADE_HISTORY_PAGE_SIZE = 100
_DECIMAL_SCALE = Decimal("0.00000001")


class TradeHistoryError(ValueError):
    """Base error for safe internal trade-history failures."""


class InvalidTradeHistoryQueryError(TradeHistoryError):
    """Raised when an internal consumer supplies an invalid read boundary."""


class InvalidTradeHistoryCursorError(TradeHistoryError):
    """Raised when a cursor cannot resume one deterministic trade timeline."""


class TradeHistoryIntegrityError(TradeHistoryError):
    """Raised when a ledger row cannot be derived from immutable execution evidence."""


@dataclass(frozen=True)
class InternalTradeHistoryContext:
    """Trusted service context; public callers cannot select another account scope."""

    account_id: UUID
    consumer: str

    def __post_init__(self) -> None:
        if not self.consumer.strip():
            raise InvalidTradeHistoryQueryError("Internal trade-history consumer is required.")


@dataclass(frozen=True)
class TradeHistoryCursor:
    """Opaque keyset cursor for `timestamp DESC, id DESC` ledger reads."""

    timestamp: datetime
    entry_id: UUID

    @classmethod
    def decode(cls, value: str) -> TradeHistoryCursor:
        try:
            padded = value + ("=" * (-len(value) % 4))
            payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
            raise InvalidTradeHistoryCursorError("Trade-history cursor is invalid.") from error
        if not isinstance(payload, dict) or set(payload) != {"id", "timestamp"}:
            raise InvalidTradeHistoryCursorError("Trade-history cursor is invalid.")
        if not isinstance(payload["id"], str) or not isinstance(payload["timestamp"], str):
            raise InvalidTradeHistoryCursorError("Trade-history cursor is invalid.")
        try:
            timestamp = datetime.fromisoformat(payload["timestamp"])
            entry_id = UUID(payload["id"])
        except ValueError as error:
            raise InvalidTradeHistoryCursorError("Trade-history cursor is invalid.") from error
        if timestamp.tzinfo is None:
            raise InvalidTradeHistoryCursorError("Trade-history cursor is invalid.")
        return cls(timestamp=timestamp, entry_id=entry_id)

    def encode(self) -> str:
        payload = json.dumps(
            {"id": str(self.entry_id), "timestamp": self.timestamp.isoformat()},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


@dataclass(frozen=True)
class TradeHistoryPage:
    entries: tuple[TradeLedgerEntry, ...]
    next_cursor: str | None


def record_trade_ledger_entry(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    execution: Execution,
    realized_pnl: Decimal,
) -> TradeLedgerEntry:
    """Record one immutable history row from a trusted execution in the caller transaction."""

    if execution.order_id != order.id or order.account_id != account.id:
        raise TradeHistoryIntegrityError("Trade ledger sources do not describe one account order.")
    if execution.quantity != order.quantity:
        raise TradeHistoryIntegrityError("Trade ledger supports full-fill executions only.")

    provenance = build_trade_provenance(
        account=account,
        order=order,
        execution=execution,
        realized_pnl=realized_pnl,
    )
    entry = TradeLedgerEntry(
        execution_id=execution.id,
        order_id=order.id,
        account_id=account.id,
        symbol=order.symbol,
        side=order.side,
        price=execution.price,
        quantity=execution.quantity,
        fee=execution.fee,
        fee_currency=account.currency,
        realized_pnl=realized_pnl,
        timestamp=execution.timestamp,
        provenance_hash=provenance_hash(provenance),
        provenance=provenance,
    )
    session.add(entry)
    session.flush()
    return entry


def build_trade_provenance(
    *,
    account: VirtualAccount,
    order: Order,
    execution: Execution,
    realized_pnl: Decimal,
) -> dict[str, Any]:
    """Capture every replay input from the immutable execution boundary as canonical JSON data."""

    return {
        "schema_version": TRADE_LEDGER_PROVENANCE_VERSION,
        "order": {
            "account_id": str(account.id),
            "id": str(order.id),
            "order_type": order.order_type,
            "price": _decimal_or_none(order.price),
            "quantity": _decimal_text(order.quantity),
            "side": order.side,
            "symbol": order.symbol,
        },
        "execution": {
            "execution_policy_version": execution.execution_policy_version,
            "fee": _decimal_text(execution.fee),
            "id": str(execution.id),
            "market_event_id": str(execution.market_event_id),
            "market_sequence": execution.market_sequence,
            "price": _decimal_text(execution.price),
            "quantity": _decimal_text(execution.quantity),
            "timestamp": execution.timestamp.isoformat(),
        },
        "market_input": execution.market_provenance,
        "trade": {
            "fee_currency": account.currency,
            "realized_pnl": _decimal_text(realized_pnl),
        },
    }


def provenance_hash(provenance: dict[str, Any]) -> str:
    """Return the stable SHA-256 digest used to make a ledger record independently verifiable."""

    canonical = json.dumps(
        provenance,
        default=_canonical_json_value,
        separators=(",", ":"),
        sort_keys=True,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def verify_trade_provenance(entry: TradeLedgerEntry) -> bool:
    """Verify stored provenance hashes and their binding to immutable ledger fields."""

    try:
        order = entry.provenance["order"]
        execution = entry.provenance["execution"]
        market_input = entry.provenance["market_input"]
        trade = entry.provenance["trade"]
        return (
            entry.provenance.get("schema_version") == TRADE_LEDGER_PROVENANCE_VERSION
            and order["account_id"] == str(entry.account_id)
            and order["id"] == str(entry.order_id)
            and order["side"] == entry.side
            and order["symbol"] == entry.symbol
            and execution["id"] == str(entry.execution_id)
            and execution["fee"] == _decimal_text(entry.fee)
            and execution["price"] == _decimal_text(entry.price)
            and execution["quantity"] == _decimal_text(entry.quantity)
            and execution["timestamp"] == entry.timestamp.isoformat()
            and market_input["market_event_id"] == execution["market_event_id"]
            and market_input["market_sequence"] == execution["market_sequence"]
            and market_input["market_timestamp"] == execution["timestamp"]
            and trade["fee_currency"] == entry.fee_currency
            and trade["realized_pnl"] == _decimal_text(entry.realized_pnl)
            and provenance_hash(entry.provenance) == entry.provenance_hash
        )
    except (KeyError, TypeError, AttributeError):
        return False


def list_trade_history(
    session: Session,
    *,
    context: InternalTradeHistoryContext,
    symbol: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    side: OrderSide | str | None = None,
    cursor: TradeHistoryCursor | None = None,
    limit: int = 50,
) -> TradeHistoryPage:
    """Read one account's immutable history through deterministic, keyset-based pagination."""

    _validate_query(
        symbol=symbol,
        start_time=start_time,
        end_time=end_time,
        side=side,
        limit=limit,
    )
    statement = select(TradeLedgerEntry).where(TradeLedgerEntry.account_id == context.account_id)
    if symbol is not None:
        statement = statement.where(TradeLedgerEntry.symbol == symbol)
    if start_time is not None:
        statement = statement.where(TradeLedgerEntry.timestamp >= start_time)
    if end_time is not None:
        statement = statement.where(TradeLedgerEntry.timestamp <= end_time)
    if side is not None:
        normalized_side = side.value if isinstance(side, OrderSide) else side
        statement = statement.where(TradeLedgerEntry.side == normalized_side)
    if cursor is not None:
        statement = statement.where(
            or_(
                TradeLedgerEntry.timestamp < cursor.timestamp,
                and_(
                    TradeLedgerEntry.timestamp == cursor.timestamp,
                    TradeLedgerEntry.id < cursor.entry_id,
                ),
            )
        )
    rows = tuple(
        session.scalars(
            statement.order_by(desc(TradeLedgerEntry.timestamp), desc(TradeLedgerEntry.id)).limit(
                limit + 1
            )
        )
    )
    entries = rows[:limit]
    next_cursor = None
    if len(rows) > len(entries):
        last_entry = entries[-1]
        next_cursor = TradeHistoryCursor(
            timestamp=last_entry.timestamp,
            entry_id=last_entry.id,
        ).encode()
    return TradeHistoryPage(entries=entries, next_cursor=next_cursor)


def _validate_query(
    *,
    symbol: str | None,
    start_time: datetime | None,
    end_time: datetime | None,
    side: OrderSide | str | None,
    limit: int,
) -> None:
    if not 1 <= limit <= MAX_TRADE_HISTORY_PAGE_SIZE:
        raise InvalidTradeHistoryQueryError(
            f"Trade-history limit must be from 1 to {MAX_TRADE_HISTORY_PAGE_SIZE}."
        )
    if symbol is not None and (
        not symbol.strip()
        or symbol != symbol.strip().upper()
        or any(char.isspace() for char in symbol)
    ):
        raise InvalidTradeHistoryQueryError("symbol must be a normalized uppercase identifier.")
    if start_time is not None and start_time.tzinfo is None:
        raise InvalidTradeHistoryQueryError("start_time must include a timezone.")
    if end_time is not None and end_time.tzinfo is None:
        raise InvalidTradeHistoryQueryError("end_time must include a timezone.")
    if start_time is not None and end_time is not None and start_time > end_time:
        raise InvalidTradeHistoryQueryError("start_time cannot be after end_time.")
    if side is not None:
        try:
            OrderSide(side)
        except ValueError as error:
            raise InvalidTradeHistoryQueryError("side must be BUY or SELL.") from error


def _decimal_or_none(value: Decimal | None) -> str | None:
    return _decimal_text(value) if value is not None else None


def _decimal_text(value: Decimal) -> str:
    return format(value.quantize(_DECIMAL_SCALE), "f")


def _canonical_json_value(value: object) -> str:
    if isinstance(value, (datetime, Decimal, UUID)):
        return str(value)
    raise TypeError(f"Unsupported canonical provenance value: {type(value)!r}")
