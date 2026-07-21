from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .account import PaperTradingModelBase
from deep_liquidity_backend.database import Base


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    CREATED = "CREATED"
    SUBMITTED = "SUBMITTED"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class PositionSide(str, Enum):
    LONG = "LONG"


class PaperTradingAuditEventType(str, Enum):
    ORDER_CREATED = "ORDER_CREATED"
    ORDER_FILLED = "ORDER_FILLED"
    ORDER_CANCELLED = "ORDER_CANCELLED"
    ORDER_REJECTED = "ORDER_REJECTED"
    POSITION_UPDATED = "POSITION_UPDATED"
    TRADE_EXECUTED = "TRADE_EXECUTED"
    TRADE_RECORDED = "TRADE_RECORDED"
    PORTFOLIO_SNAPSHOT_CREATED = "PORTFOLIO_SNAPSHOT_CREATED"
    PNL_UPDATED = "PNL_UPDATED"


class Order(Base):
    """Server-owned simulated-order lifecycle projection."""

    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_account_status", "account_id", "status"),
        CheckConstraint("side IN ('BUY', 'SELL')", name="ck_orders_side"),
        CheckConstraint("order_type IN ('MARKET', 'LIMIT')", name="ck_orders_order_type"),
        CheckConstraint(
            "status IN ('CREATED', 'SUBMITTED', 'FILLED', 'PARTIALLY_FILLED', "
            "'CANCELLED', 'REJECTED')",
            name="ck_orders_status",
        ),
        CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
        CheckConstraint(
            "filled_quantity >= 0 AND filled_quantity <= quantity",
            name="ck_orders_filled_quantity_bounds",
        ),
        CheckConstraint("reserved_balance >= 0", name="ck_orders_reserved_balance_nonnegative"),
        CheckConstraint("reserved_quantity >= 0", name="ck_orders_reserved_quantity_nonnegative"),
        CheckConstraint(
            "(order_type = 'MARKET' AND price IS NULL) OR "
            "(order_type = 'LIMIT' AND price IS NOT NULL AND price > 0)",
            name="ck_orders_price_by_type",
        ),
        CheckConstraint(
            "char_length(execution_policy_version) > 0",
            name="ck_orders_policy_version_nonempty",
        ),
    )

    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    filled_quantity: Mapped[Decimal] = mapped_column(
        Numeric(24, 8), nullable=False, default=Decimal("0")
    )
    reserved_balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 8), nullable=False, default=Decimal("0")
    )
    reserved_quantity: Mapped[Decimal] = mapped_column(
        Numeric(24, 8), nullable=False, default=Decimal("0")
    )
    execution_policy_version: Mapped[str] = mapped_column(String(64), nullable=False)


class Execution(PaperTradingModelBase):
    """Immutable simulated fill with exact market-snapshot provenance."""

    __tablename__ = "executions"
    __table_args__ = (
        Index("ix_executions_order_id", "order_id"),
        CheckConstraint("price > 0", name="ck_executions_price_positive"),
        CheckConstraint("quantity > 0", name="ck_executions_quantity_positive"),
        CheckConstraint("fee >= 0", name="ck_executions_fee_nonnegative"),
        CheckConstraint("market_sequence >= 1", name="ck_executions_market_sequence_positive"),
        CheckConstraint(
            "char_length(execution_policy_version) > 0",
            name="ck_executions_policy_version_nonempty",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    market_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    market_sequence: Mapped[int] = mapped_column(nullable=False)
    execution_policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    market_provenance: Mapped[dict[str, Any]] = mapped_column(
        "market_snapshot", JSONB, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TradeLedgerEntry(PaperTradingModelBase):
    """Immutable, replay-ready trade history derived exactly once per execution."""

    __tablename__ = "trade_ledger_entries"
    __table_args__ = (
        UniqueConstraint("execution_id", name="uq_trade_ledger_entries_execution_id"),
        Index("ix_trade_ledger_entries_account_timestamp_id", "account_id", "timestamp", "id"),
        Index(
            "ix_trade_ledger_entries_account_symbol_timestamp_id",
            "account_id",
            "symbol",
            "timestamp",
            "id",
        ),
        Index(
            "ix_trade_ledger_entries_account_side_timestamp_id",
            "account_id",
            "side",
            "timestamp",
            "id",
        ),
        CheckConstraint("side IN ('BUY', 'SELL')", name="ck_trade_ledger_entries_side"),
        CheckConstraint("price > 0", name="ck_trade_ledger_entries_price_positive"),
        CheckConstraint("quantity > 0", name="ck_trade_ledger_entries_quantity_positive"),
        CheckConstraint("fee >= 0", name="ck_trade_ledger_entries_fee_nonnegative"),
        CheckConstraint(
            "char_length(fee_currency) > 0",
            name="ck_trade_ledger_entries_fee_currency_nonempty",
        ),
        CheckConstraint(
            "char_length(provenance_hash) = 64",
            name="ck_trade_ledger_entries_provenance_hash_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("executions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    fee_currency: Mapped[str] = mapped_column(String(16), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provenance_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Position(Base):
    """Mutable portfolio projection derived only from immutable trade ledger entries."""

    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("account_id", "symbol", name="uq_positions_account_symbol"),
        Index("ix_positions_account_id", "account_id"),
        CheckConstraint("side = 'LONG'", name="ck_positions_side"),
        CheckConstraint("quantity >= 0", name="ck_positions_quantity_nonnegative"),
        CheckConstraint(
            "available_quantity >= 0 AND available_quantity <= quantity",
            name="ck_positions_available_quantity_bounds",
        ),
        CheckConstraint(
            "average_entry_price > 0",
            name="ck_positions_average_entry_price_positive",
        ),
        CheckConstraint("mark_price > 0", name="ck_positions_mark_price_positive"),
        CheckConstraint("mark_sequence >= 0", name="ck_positions_mark_sequence_nonnegative"),
    )

    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    available_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    average_entry_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    mark_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    mark_sequence: Mapped[int] = mapped_column(nullable=False, default=0)
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(24, 8), nullable=False, default=Decimal("0")
    )
    unrealized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(24, 8), nullable=False, default=Decimal("0")
    )


class PortfolioSnapshot(PaperTradingModelBase):
    """Immutable account-level portfolio projection after one trusted source event."""

    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "source_event_id",
            name="uq_portfolio_snapshots_account_source_event",
        ),
        Index("ix_portfolio_snapshots_account_timestamp_id", "account_id", "timestamp", "id"),
        CheckConstraint("balance >= 0", name="ck_portfolio_snapshots_balance_nonnegative"),
        CheckConstraint("equity >= 0", name="ck_portfolio_snapshots_equity_nonnegative"),
        CheckConstraint(
            "source_type IN ('TRADE_LEDGER', 'MARKET_TICKER')",
            name="ck_portfolio_snapshots_source_type",
        ),
        CheckConstraint(
            "source_sequence IS NULL OR source_sequence >= 1",
            name="ck_portfolio_snapshots_source_sequence_positive",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    balance: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    equity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sequence: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PaperTradingAuditEvent(PaperTradingModelBase):
    """Immutable audit evidence for simulated order and position lifecycle effects."""

    __tablename__ = "paper_trading_audit_events"
    __table_args__ = (
        Index("ix_paper_trading_audit_events_account_id", "account_id"),
        Index("ix_paper_trading_audit_events_order_id", "order_id"),
        CheckConstraint(
            "event_type IN ('ORDER_CREATED', 'ORDER_FILLED', 'ORDER_CANCELLED', "
            "'ORDER_REJECTED', 'POSITION_UPDATED', 'TRADE_EXECUTED', 'TRADE_RECORDED', "
            "'PORTFOLIO_SNAPSHOT_CREATED', 'PNL_UPDATED')",
            name="ck_paper_trading_audit_events_type",
        ),
        CheckConstraint(
            "char_length(operator) > 0",
            name="ck_paper_trading_audit_events_operator_nonempty",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=True,
    )
    position_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("positions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    operator: Mapped[str] = mapped_column(String(128), nullable=False)
    event_provenance: Mapped[dict[str, Any]] = mapped_column("provenance", JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
