"""Add immutable verified score inputs and Score Engine v1 snapshots.

Revision ID: 20260721_0009
Revises: 20260721_0008
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0009"
down_revision: str | None = "20260721_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "player_actions",
        sa.Column("accepted", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "player_actions",
        sa.Column("rejected_reason", sa.String(length=128), nullable=True),
    )
    op.create_check_constraint(
        "ck_player_actions_acceptance_reason",
        "player_actions",
        "(accepted AND rejected_reason IS NULL) OR "
        "(NOT accepted AND rejected_reason IS NOT NULL)",
    )
    op.alter_column("player_actions", "accepted", server_default=None)

    op.create_table(
        "game_result_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("result_type", sa.String(length=32), nullable=False),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "result_type IN ('BATTLE_WIN', 'BATTLE_LOSS')",
            name="ck_game_result_events_result_type",
        ),
        sa.CheckConstraint(
            "state_revision >= 1", name="ck_game_result_events_state_revision_positive"
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_game_result_events_event_id"),
        sa.UniqueConstraint("session_id", name="uq_game_result_events_session_id"),
    )
    op.create_index(
        "ix_game_result_events_session_id", "game_result_events", ["session_id"], unique=False
    )
    op.create_index(
        "ix_game_result_events_timestamp", "game_result_events", ["timestamp"], unique=False
    )

    op.create_table(
        "battle_position_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("size", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("entry_value", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("exit_value", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("leverage", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "direction IN ('LONG', 'SHORT')", name="ck_battle_position_snapshots_direction"
        ),
        sa.CheckConstraint("size > 0", name="ck_battle_position_snapshots_size_positive"),
        sa.CheckConstraint(
            "entry_value >= 0", name="ck_battle_position_snapshots_entry_value_nonnegative"
        ),
        sa.CheckConstraint(
            "exit_value >= 0", name="ck_battle_position_snapshots_exit_value_nonnegative"
        ),
        sa.CheckConstraint("leverage > 0", name="ck_battle_position_snapshots_leverage_positive"),
        sa.CheckConstraint(
            "state_revision >= 1",
            name="ck_battle_position_snapshots_state_revision_positive",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_battle_position_snapshots_event_id"),
        sa.UniqueConstraint(
            "session_id",
            "state_revision",
            name="uq_battle_position_snapshots_session_state_revision",
        ),
    )
    op.create_index(
        "ix_battle_position_snapshots_session_id",
        "battle_position_snapshots",
        ["session_id"],
        unique=False,
    )
    op.create_index(
        "ix_battle_position_snapshots_timestamp",
        "battle_position_snapshots",
        ["timestamp"],
        unique=False,
    )

    op.create_table(
        "risk_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("risk_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("value", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("char_length(risk_type) > 0", name="ck_risk_events_type_nonempty"),
        sa.CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH')", name="ck_risk_events_severity"
        ),
        sa.CheckConstraint(
            "value >= 0 AND value <= 100", name="ck_risk_events_value_normalized"
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_risk_events_event_id"),
    )
    op.create_index("ix_risk_events_session_id", "risk_events", ["session_id"], unique=False)
    op.create_index("ix_risk_events_timestamp", "risk_events", ["timestamp"], unique=False)

    op.create_table(
        "score_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("score_type", sa.String(length=16), nullable=False),
        sa.Column("points", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("reason", sa.String(length=256), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("input_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "score_type IN ('PERFORMANCE', 'DECISION', 'RISK', 'DISCIPLINE')",
            name="ck_score_events_score_type",
        ),
        sa.CheckConstraint("points >= 0 AND points <= 100", name="ck_score_events_points_range"),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_score_events_event_id"),
        sa.UniqueConstraint(
            "session_id", "score_type", "version", name="uq_score_events_session_type_version"
        ),
    )
    op.create_index("ix_score_events_session_id", "score_events", ["session_id"], unique=False)

    op.create_table(
        "session_scores",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("performance_score", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("decision_score", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("risk_score", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("discipline_score", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("total_score", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("input_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "performance_score >= 0 AND performance_score <= 100",
            name="ck_session_scores_performance_range",
        ),
        sa.CheckConstraint(
            "decision_score >= 0 AND decision_score <= 100",
            name="ck_session_scores_decision_range",
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_session_scores_risk_range",
        ),
        sa.CheckConstraint(
            "discipline_score >= 0 AND discipline_score <= 100",
            name="ck_session_scores_discipline_range",
        ),
        sa.CheckConstraint(
            "total_score = performance_score + decision_score + risk_score + discipline_score",
            name="ck_session_scores_total_matches_components",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "version", name="uq_session_scores_session_version"),
    )
    op.create_index("ix_session_scores_session_id", "session_scores", ["session_id"], unique=False)

    _create_immutability_trigger("game_result_events")
    _create_immutability_trigger("battle_position_snapshots")
    _create_immutability_trigger("risk_events")
    _create_immutability_trigger("score_events")
    _create_immutability_trigger("session_scores")


def downgrade() -> None:
    for table_name in (
        "session_scores",
        "score_events",
        "risk_events",
        "battle_position_snapshots",
        "game_result_events",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_immutable ON {table_name}")
        op.execute(f"DROP FUNCTION IF EXISTS deep_liquidity_reject_{table_name}_mutation()")

    op.drop_index("ix_session_scores_session_id", table_name="session_scores")
    op.drop_table("session_scores")
    op.drop_index("ix_score_events_session_id", table_name="score_events")
    op.drop_table("score_events")
    op.drop_index("ix_risk_events_timestamp", table_name="risk_events")
    op.drop_index("ix_risk_events_session_id", table_name="risk_events")
    op.drop_table("risk_events")
    op.drop_index("ix_battle_position_snapshots_timestamp", table_name="battle_position_snapshots")
    op.drop_index("ix_battle_position_snapshots_session_id", table_name="battle_position_snapshots")
    op.drop_table("battle_position_snapshots")
    op.drop_index("ix_game_result_events_timestamp", table_name="game_result_events")
    op.drop_index("ix_game_result_events_session_id", table_name="game_result_events")
    op.drop_table("game_result_events")

    op.drop_constraint("ck_player_actions_acceptance_reason", "player_actions", type_="check")
    op.drop_column("player_actions", "rejected_reason")
    op.drop_column("player_actions", "accepted")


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
