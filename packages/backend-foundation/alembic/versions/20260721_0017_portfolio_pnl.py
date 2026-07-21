"""Add server-owned paper-trading portfolio and PNL projections.

Revision ID: 20260721_0017
Revises: 20260721_0016
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260721_0017"
down_revision: str | None = "20260721_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_positions_entry_price_positive", "positions", type_="check")
    op.alter_column(
        "positions",
        "entry_price",
        new_column_name="average_entry_price",
        existing_type=sa.Numeric(precision=24, scale=8),
    )
    op.add_column(
        "positions",
        sa.Column("mark_price", sa.Numeric(precision=24, scale=8), nullable=True),
    )
    op.add_column(
        "positions",
        sa.Column(
            "mark_sequence",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.execute("UPDATE positions SET mark_price = average_entry_price WHERE mark_price IS NULL")
    op.alter_column(
        "positions",
        "mark_price",
        existing_type=sa.Numeric(precision=24, scale=8),
        nullable=False,
    )
    op.create_check_constraint(
        "ck_positions_average_entry_price_positive",
        "positions",
        "average_entry_price > 0",
    )
    op.create_check_constraint("ck_positions_mark_price_positive", "positions", "mark_price > 0")
    op.create_check_constraint(
        "ck_positions_mark_sequence_nonnegative",
        "positions",
        "mark_sequence >= 0",
    )

    op.create_table(
        "portfolio_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("balance", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("equity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("unrealized_pnl", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_sequence", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("balance >= 0", name="ck_portfolio_snapshots_balance_nonnegative"),
        sa.CheckConstraint("equity >= 0", name="ck_portfolio_snapshots_equity_nonnegative"),
        sa.CheckConstraint(
            "source_type IN ('TRADE_LEDGER', 'MARKET_TICKER')",
            name="ck_portfolio_snapshots_source_type",
        ),
        sa.CheckConstraint(
            "source_sequence IS NULL OR source_sequence >= 1",
            name="ck_portfolio_snapshots_source_sequence_positive",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "account_id",
            "source_event_id",
            name="uq_portfolio_snapshots_account_source_event",
        ),
    )
    op.create_index(
        "ix_portfolio_snapshots_account_timestamp_id",
        "portfolio_snapshots",
        ["account_id", "timestamp", "id"],
        unique=False,
    )
    _create_immutability_trigger("portfolio_snapshots")

    op.drop_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_paper_trading_audit_events_type",
        "paper_trading_audit_events",
        "event_type IN ('ORDER_CREATED', 'ORDER_FILLED', 'ORDER_CANCELLED', "
        "'ORDER_REJECTED', 'POSITION_UPDATED', 'TRADE_EXECUTED', 'TRADE_RECORDED', "
        "'PORTFOLIO_SNAPSHOT_CREATED', 'PNL_UPDATED')",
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
        "'ORDER_REJECTED', 'POSITION_UPDATED', 'TRADE_EXECUTED', 'TRADE_RECORDED')",
    )

    op.execute("DROP TRIGGER IF EXISTS trg_portfolio_snapshots_immutable ON portfolio_snapshots")
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_portfolio_snapshots_mutation()")
    op.drop_index(
        "ix_portfolio_snapshots_account_timestamp_id",
        table_name="portfolio_snapshots",
    )
    op.drop_table("portfolio_snapshots")

    op.drop_constraint("ck_positions_mark_sequence_nonnegative", "positions", type_="check")
    op.drop_constraint("ck_positions_mark_price_positive", "positions", type_="check")
    op.drop_constraint(
        "ck_positions_average_entry_price_positive",
        "positions",
        type_="check",
    )
    op.drop_column("positions", "mark_sequence")
    op.drop_column("positions", "mark_price")
    op.alter_column(
        "positions",
        "average_entry_price",
        new_column_name="entry_price",
        existing_type=sa.Numeric(precision=24, scale=8),
    )
    op.create_check_constraint("ck_positions_entry_price_positive", "positions", "entry_price > 0")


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
