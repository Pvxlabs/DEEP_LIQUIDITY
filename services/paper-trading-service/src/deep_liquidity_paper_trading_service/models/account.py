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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from deep_liquidity_backend.database import Base

VIRTUAL_ACCOUNT_CURRENCY = "USDT"
INITIAL_VIRTUAL_BALANCE = Decimal("10000.00000000")


class PaperTradingModelBase(DeclarativeBase):
    """Paper-trading mappings that participate in the shared platform metadata."""

    metadata = Base.metadata


class VirtualAccountStatus(str, Enum):
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"
    CLOSED = "CLOSED"


class VirtualAccountAuditEventType(str, Enum):
    VIRTUAL_ACCOUNT_CREATED = "VIRTUAL_ACCOUNT_CREATED"


class VirtualAccount(Base):
    """One server-owned, simulated-only balance account for a user."""

    __tablename__ = "virtual_accounts"
    __table_args__ = (
        Index("ix_virtual_accounts_status", "status"),
        UniqueConstraint("user_id", name="uq_virtual_accounts_user_id"),
        CheckConstraint(
            "status IN ('ACTIVE', 'LOCKED', 'CLOSED')",
            name="ck_virtual_accounts_status",
        ),
        CheckConstraint("balance >= 0", name="ck_virtual_accounts_balance_nonnegative"),
        CheckConstraint(
            "available_balance >= 0 AND available_balance <= balance",
            name="ck_virtual_accounts_available_balance_bounds",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=VIRTUAL_ACCOUNT_CURRENCY,
        server_default=text("'USDT'"),
    )
    balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 8),
        nullable=False,
        default=INITIAL_VIRTUAL_BALANCE,
        server_default=text("10000.00000000"),
    )
    available_balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 8),
        nullable=False,
        default=INITIAL_VIRTUAL_BALANCE,
        server_default=text("10000.00000000"),
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=VirtualAccountStatus.ACTIVE.value,
        server_default=text("'ACTIVE'"),
    )


class VirtualAccountAuditEvent(PaperTradingModelBase):
    """Immutable proof of an account lifecycle action performed by the server."""

    __tablename__ = "virtual_account_audit_events"
    __table_args__ = (
        Index("ix_virtual_account_audit_events_account_id", "account_id"),
        Index("ix_virtual_account_audit_events_user_id", "user_id"),
        CheckConstraint(
            "event_type IN ('VIRTUAL_ACCOUNT_CREATED')",
            name="ck_virtual_account_audit_events_type",
        ),
        CheckConstraint(
            "char_length(operator) > 0",
            name="ck_virtual_account_audit_events_operator_nonempty",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    operator: Mapped[str] = mapped_column(String(128), nullable=False)
    event_provenance: Mapped[dict[str, Any]] = mapped_column(
        "provenance", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
