"""Create server-owned virtual account and immutable creation audit persistence.

Revision ID: 20260721_0014
Revises: 20260721_0013
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0014"
down_revision: str | None = "20260721_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "virtual_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "currency", sa.String(length=16), server_default=sa.text("'USDT'"), nullable=False
        ),
        sa.Column(
            "balance",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("10000.00000000"),
            nullable=False,
        ),
        sa.Column(
            "available_balance",
            sa.Numeric(precision=24, scale=8),
            server_default=sa.text("10000.00000000"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'ACTIVE'"), nullable=False),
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
        sa.CheckConstraint("balance >= 0", name="ck_virtual_accounts_balance_nonnegative"),
        sa.CheckConstraint(
            "available_balance >= 0 AND available_balance <= balance",
            name="ck_virtual_accounts_available_balance_bounds",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'LOCKED', 'CLOSED')",
            name="ck_virtual_accounts_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_virtual_accounts_user_id"),
    )
    op.create_index("ix_virtual_accounts_status", "virtual_accounts", ["status"], unique=False)

    op.create_table(
        "virtual_account_audit_events",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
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
            "event_type IN ('VIRTUAL_ACCOUNT_CREATED')",
            name="ck_virtual_account_audit_events_type",
        ),
        sa.CheckConstraint(
            "char_length(operator) > 0",
            name="ck_virtual_account_audit_events_operator_nonempty",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_virtual_account_audit_events_account_id",
        "virtual_account_audit_events",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        "ix_virtual_account_audit_events_user_id",
        "virtual_account_audit_events",
        ["user_id"],
        unique=False,
    )
    _create_immutability_trigger("virtual_account_audit_events")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS "
        "trg_virtual_account_audit_events_immutable ON virtual_account_audit_events"
    )
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_virtual_account_audit_events_mutation()")
    op.drop_index(
        "ix_virtual_account_audit_events_user_id",
        table_name="virtual_account_audit_events",
    )
    op.drop_index(
        "ix_virtual_account_audit_events_account_id",
        table_name="virtual_account_audit_events",
    )
    op.drop_table("virtual_account_audit_events")
    op.drop_index("ix_virtual_accounts_status", table_name="virtual_accounts")
    op.drop_table("virtual_accounts")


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
