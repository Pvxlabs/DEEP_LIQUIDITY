"""Add deterministic boss state and immutable boss events.

Revision ID: 20260721_0008
Revises: 20260721_0007
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0008"
down_revision: str | None = "20260721_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "boss_states",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("last_event_tick", sa.Integer(), nullable=True),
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
        sa.CheckConstraint(
            "state IN ('IDLE', 'WARNING', 'ATTACKING', 'RECOVERY')",
            name="ck_boss_states_state",
        ),
        sa.CheckConstraint(
            "last_event_tick IS NULL OR last_event_tick >= 1",
            name="ck_boss_states_last_event_tick_positive",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", name="uq_boss_states_session_id"),
    )
    op.create_index("ix_boss_states_state", "boss_states", ["state"], unique=False)
    op.execute(
        """
        INSERT INTO boss_states (id, session_id, state, last_event_tick)
        SELECT id, id, 'IDLE', NULL
        FROM game_sessions
        WHERE status = 'RUNNING'
        ON CONFLICT (session_id) DO NOTHING
        """
    )

    op.create_table(
        "boss_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("tick_number", sa.Integer(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('LIQUIDITY_SPIKE', 'SIGNAL_CONTAMINATION', 'PRESSURE_WAVE')",
            name="ck_boss_events_type",
        ),
        sa.CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH')",
            name="ck_boss_events_severity",
        ),
        sa.CheckConstraint("tick_number >= 1", name="ck_boss_events_tick_number_positive"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_boss_events_event_id"),
        sa.UniqueConstraint("session_id", "tick_number", name="uq_boss_events_session_tick_number"),
    )
    op.create_index("ix_boss_events_session_id", "boss_events", ["session_id"], unique=False)
    op.execute(
        """
        CREATE FUNCTION deep_liquidity_reject_boss_event_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'boss_events are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_boss_events_immutable
        BEFORE UPDATE OR DELETE ON boss_events
        FOR EACH ROW EXECUTE FUNCTION deep_liquidity_reject_boss_event_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_boss_events_immutable ON boss_events")
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_boss_event_mutation()")
    op.drop_index("ix_boss_events_session_id", table_name="boss_events")
    op.drop_table("boss_events")
    op.drop_index("ix_boss_states_state", table_name="boss_states")
    op.drop_table("boss_states")
