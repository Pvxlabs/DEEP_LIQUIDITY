"""Add server-authoritative battle state and immutable action events.

Revision ID: 20260721_0006
Revises: 20260721_0005
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0006"
down_revision: str | None = "20260721_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "battle_states",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_hp", sa.Integer(), nullable=False),
        sa.Column("boss_hp", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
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
            "state IN ('INITIALIZING', 'ACTIVE', 'FINISHED')",
            name="ck_battle_states_state",
        ),
        sa.CheckConstraint("player_hp >= 0", name="ck_battle_states_player_hp_nonnegative"),
        sa.CheckConstraint("boss_hp >= 0", name="ck_battle_states_boss_hp_nonnegative"),
        sa.CheckConstraint("revision >= 1", name="ck_battle_states_revision_positive"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", name="uq_battle_states_session_id"),
    )
    op.create_index("ix_battle_states_state", "battle_states", ["state"], unique=False)

    op.create_table(
        "player_actions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action_type", sa.String(length=16), nullable=False),
        sa.Column("price", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "action_type IN ('ASCEND', 'DESCEND', 'EXFIL', 'PROTOCOL')",
            name="ck_player_actions_action_type",
        ),
        sa.CheckConstraint("state_revision >= 1", name="ck_player_actions_revision_positive"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_player_actions_event_id"),
        sa.UniqueConstraint(
            "session_id",
            "state_revision",
            name="uq_player_actions_session_state_revision",
        ),
    )
    op.create_index("ix_player_actions_session_id", "player_actions", ["session_id"], unique=False)
    op.create_index("ix_player_actions_timestamp", "player_actions", ["timestamp"], unique=False)
    op.execute(
        """
        CREATE FUNCTION deep_liquidity_reject_player_action_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'player_actions are immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_player_actions_immutable
        BEFORE UPDATE OR DELETE ON player_actions
        FOR EACH ROW EXECUTE FUNCTION deep_liquidity_reject_player_action_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_player_actions_immutable ON player_actions")
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_player_action_mutation()")
    op.drop_index("ix_player_actions_timestamp", table_name="player_actions")
    op.drop_index("ix_player_actions_session_id", table_name="player_actions")
    op.drop_table("player_actions")
    op.drop_index("ix_battle_states_state", table_name="battle_states")
    op.drop_table("battle_states")
