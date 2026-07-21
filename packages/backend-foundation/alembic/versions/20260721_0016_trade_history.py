"""Add immutable paper-trading history ledger.

Revision ID: 20260721_0016
Revises: 20260721_0015
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0016"
down_revision: str | None = "20260721_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trade_ledger_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("price", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("fee", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("fee_currency", sa.String(length=16), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provenance_hash", sa.String(length=64), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("side IN ('BUY', 'SELL')", name="ck_trade_ledger_entries_side"),
        sa.CheckConstraint("price > 0", name="ck_trade_ledger_entries_price_positive"),
        sa.CheckConstraint("quantity > 0", name="ck_trade_ledger_entries_quantity_positive"),
        sa.CheckConstraint("fee >= 0", name="ck_trade_ledger_entries_fee_nonnegative"),
        sa.CheckConstraint(
            "char_length(fee_currency) > 0",
            name="ck_trade_ledger_entries_fee_currency_nonempty",
        ),
        sa.CheckConstraint(
            "char_length(provenance_hash) = 64",
            name="ck_trade_ledger_entries_provenance_hash_length",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["execution_id"], ["executions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("execution_id", name="uq_trade_ledger_entries_execution_id"),
    )
    op.create_index(
        "ix_trade_ledger_entries_account_timestamp_id",
        "trade_ledger_entries",
        ["account_id", "timestamp", "id"],
        unique=False,
    )
    op.create_index(
        "ix_trade_ledger_entries_account_symbol_timestamp_id",
        "trade_ledger_entries",
        ["account_id", "symbol", "timestamp", "id"],
        unique=False,
    )
    op.create_index(
        "ix_trade_ledger_entries_account_side_timestamp_id",
        "trade_ledger_entries",
        ["account_id", "side", "timestamp", "id"],
        unique=False,
    )
    _create_immutability_trigger("trade_ledger_entries")

    op.drop_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        "event_type IN ('ORDER_CREATED', 'ORDER_FILLED', 'ORDER_CANCELLED', "
        "'ORDER_REJECTED', 'POSITION_UPDATED', 'TRADE_EXECUTED', 'TRADE_RECORDED')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        "event_type IN ('ORDER_CREATED', 'ORDER_FILLED', 'ORDER_CANCELLED', "
        "'ORDER_REJECTED', 'POSITION_UPDATED')",
    )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_trade_ledger_entries_immutable ON trade_ledger_entries"
    )
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_trade_ledger_entries_mutation()")
    op.drop_index(
        "ix_trade_ledger_entries_account_side_timestamp_id",
        table_name="trade_ledger_entries",
    )
    op.drop_index(
        "ix_trade_ledger_entries_account_symbol_timestamp_id",
        table_name="trade_ledger_entries",
    )
    op.drop_index(
        "ix_trade_ledger_entries_account_timestamp_id",
        table_name="trade_ledger_entries",
    )
    op.drop_table("trade_ledger_entries")


def _create_immutability_trigger(table_name: str) -> None:
    function_name = f"deep_liquidity_reject_{table_name}_mutation"
    trigger_name = f"trg_{table_name}_immutable"
    op.execute(
        f"""
        CREATE FUNCTION {function_name}()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '{table_name} are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {trigger_name}
        BEFORE UPDATE OR DELETE ON {table_name}
        FOR EACH ROW EXECUTE FUNCTION {function_name}();
        """
    )
