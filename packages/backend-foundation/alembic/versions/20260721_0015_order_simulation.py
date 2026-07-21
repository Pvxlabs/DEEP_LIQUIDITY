"""Create deterministic paper-trading order, execution, position, and audit persistence.

Revision ID: 20260721_0015
Revises: 20260721_0014
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0015"
down_revision: str | None = "20260721_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("order_type", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("price", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "filled_quantity",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "reserved_balance",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "reserved_quantity",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("execution_policy_version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("side IN ('BUY', 'SELL')", name="ck_orders_side"),
        sa.CheckConstraint("order_type IN ('MARKET', 'LIMIT')", name="ck_orders_order_type"),
        sa.CheckConstraint(
            "status IN ('CREATED', 'SUBMITTED', 'FILLED', 'PARTIALLY_FILLED', "
            "'CANCELLED', 'REJECTED')",
            name="ck_orders_status",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
        sa.CheckConstraint(
            "filled_quantity >= 0 AND filled_quantity <= quantity",
            name="ck_orders_filled_quantity_bounds",
        ),
        sa.CheckConstraint("reserved_balance >= 0", name="ck_orders_reserved_balance_nonnegative"),
        sa.CheckConstraint("reserved_quantity >= 0", name="ck_orders_reserved_quantity_nonnegative"),
        sa.CheckConstraint(
            "(order_type = 'MARKET' AND price IS NULL) OR "
            "(order_type = 'LIMIT' AND price IS NOT NULL AND price > 0)",
            name="ck_orders_price_by_type",
        ),
        sa.CheckConstraint(
            "char_length(execution_policy_version) > 0",
            name="ck_orders_policy_version_nonempty",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_orders_account_status", "orders", ["account_id", "status"], unique=False)

    op.create_table(
        "positions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("available_quantity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("entry_price", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column(
            "realized_pnl",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "unrealized_pnl",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("side = 'LONG'", name="ck_positions_side"),
        sa.CheckConstraint("quantity >= 0", name="ck_positions_quantity_nonnegative"),
        sa.CheckConstraint(
            "available_quantity >= 0 AND available_quantity <= quantity",
            name="ck_positions_available_quantity_bounds",
        ),
        sa.CheckConstraint("entry_price > 0", name="ck_positions_entry_price_positive"),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "symbol", name="uq_positions_account_symbol"),
    )
    op.create_index("ix_positions_account_id", "positions", ["account_id"], unique=False)

    op.create_table(
        "executions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("price", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("fee", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("market_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("market_sequence", sa.Integer(), nullable=False),
        sa.Column("execution_policy_version", sa.String(length=64), nullable=False),
        sa.Column("market_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("price > 0", name="ck_executions_price_positive"),
        sa.CheckConstraint("quantity > 0", name="ck_executions_quantity_positive"),
        sa.CheckConstraint("fee >= 0", name="ck_executions_fee_nonnegative"),
        sa.CheckConstraint("market_sequence >= 1", name="ck_executions_market_sequence_positive"),
        sa.CheckConstraint(
            "char_length(execution_policy_version) > 0",
            name="ck_executions_policy_version_nonempty",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_executions_order_id", "executions", ["order_id"], unique=False)

    op.create_table(
        "paper_trading_audit_events",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("position_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("operator", sa.String(length=128), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('ORDER_CREATED', 'ORDER_FILLED', 'ORDER_CANCELLED', "
            "'ORDER_REJECTED', 'POSITION_UPDATED')",
            name="ck_paper_trading_audit_events_type",
        ),
        sa.CheckConstraint(
            "char_length(operator) > 0",
            name="ck_paper_trading_audit_events_operator_nonempty",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["position_id"], ["positions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_paper_trading_audit_events_account_id",
        "paper_trading_audit_events",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        "ix_paper_trading_audit_events_order_id",
        "paper_trading_audit_events",
        ["order_id"],
        unique=False,
    )

    for table_name in ("executions", "paper_trading_audit_events"):
        _create_immutability_trigger(table_name)


def downgrade() -> None:
    for table_name in ("paper_trading_audit_events", "executions"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_immutable ON {table_name}")
        op.execute(f"DROP FUNCTION IF EXISTS deep_liquidity_reject_{table_name}_mutation()")

    op.drop_index("ix_paper_trading_audit_events_order_id", table_name="paper_trading_audit_events")
    op.drop_index("ix_paper_trading_audit_events_account_id", table_name="paper_trading_audit_events")
    op.drop_table("paper_trading_audit_events")
    op.drop_index("ix_executions_order_id", table_name="executions")
    op.drop_table("executions")
    op.drop_index("ix_positions_account_id", table_name="positions")
    op.drop_table("positions")
    op.drop_index("ix_orders_account_status", table_name="orders")
    op.drop_table("orders")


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
