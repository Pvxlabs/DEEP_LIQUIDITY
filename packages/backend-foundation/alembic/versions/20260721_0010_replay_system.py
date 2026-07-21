"""Add immutable derived replay snapshots.

Revision ID: 20260721_0010
Revises: 20260721_0009
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0010"
down_revision: str | None = "20260721_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "replay_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column("snapshot_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state_revision >= 1", name="ck_replay_snapshots_state_revision_positive"
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id", "state_revision", name="uq_replay_snapshots_session_state_revision"
        ),
    )
    op.create_index(
        "ix_replay_snapshots_session_id", "replay_snapshots", ["session_id"], unique=False
    )
    op.execute(
        """
        CREATE FUNCTION deep_liquidity_reject_replay_snapshot_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'replay_snapshots are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_replay_snapshots_immutable
        BEFORE UPDATE OR DELETE ON replay_snapshots
        FOR EACH ROW EXECUTE FUNCTION deep_liquidity_reject_replay_snapshot_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_replay_snapshots_immutable ON replay_snapshots")
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_replay_snapshot_mutation()")
    op.drop_index("ix_replay_snapshots_session_id", table_name="replay_snapshots")
    op.drop_table("replay_snapshots")
