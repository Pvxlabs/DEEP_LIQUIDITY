"""Add immutable server-side game clock events.

Revision ID: 20260721_0007
Revises: 20260721_0006
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260721_0007"
down_revision: str | None = "20260721_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "game_ticks",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tick_number", sa.Integer(), nullable=False),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("tick_number >= 1", name="ck_game_ticks_number_positive"),
        sa.CheckConstraint("state_revision >= 1", name="ck_game_ticks_revision_positive"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_game_ticks_event_id"),
        sa.UniqueConstraint("session_id", "tick_number", name="uq_game_ticks_session_tick_number"),
        sa.UniqueConstraint(
            "session_id",
            "state_revision",
            name="uq_game_ticks_session_state_revision",
        ),
    )
    op.create_index("ix_game_ticks_session_id", "game_ticks", ["session_id"], unique=False)
    op.create_index("ix_game_ticks_timestamp", "game_ticks", ["timestamp"], unique=False)
    op.execute(
        """
        CREATE FUNCTION deep_liquidity_reject_game_tick_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'game_ticks are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_game_ticks_immutable
        BEFORE UPDATE OR DELETE ON game_ticks
        FOR EACH ROW EXECUTE FUNCTION deep_liquidity_reject_game_tick_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_game_ticks_immutable ON game_ticks")
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_game_tick_mutation()")
    op.drop_index("ix_game_ticks_timestamp", table_name="game_ticks")
    op.drop_index("ix_game_ticks_session_id", table_name="game_ticks")
    op.drop_table("game_ticks")
