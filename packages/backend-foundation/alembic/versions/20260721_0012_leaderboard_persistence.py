"""Add immutable authoritative leaderboard projections and cache audit records.

Revision ID: 20260721_0012
Revises: 20260721_0011
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0012"
down_revision: str | None = "20260721_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ranking_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("period_type", sa.String(length=16), nullable=False),
        sa.Column("period_key", sa.String(length=128), nullable=False),
        sa.Column("period_start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ranking_rule_version", sa.String(length=64), nullable=False),
        sa.Column("score_engine_version", sa.String(length=64), nullable=False),
        sa.Column("source_digest", sa.String(length=64), nullable=False),
        sa.Column("input_session_count", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "period_type IN ('DAILY', 'WEEKLY', 'SEASON')",
            name="ck_ranking_snapshots_period_type",
        ),
        sa.CheckConstraint(
            "period_start_time < period_end_time",
            name="ck_ranking_snapshots_period_bounds",
        ),
        sa.CheckConstraint(
            "char_length(source_digest) = 64",
            name="ck_ranking_snapshots_source_digest_length",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "period_type",
            "period_key",
            "ranking_rule_version",
            "score_engine_version",
            "source_digest",
            name="uq_ranking_snapshots_computation",
        ),
    )
    op.create_index(
        "ix_ranking_snapshots_period",
        "ranking_snapshots",
        ["period_type", "period_key"],
        unique=False,
    )
    op.create_index(
        "ix_ranking_snapshots_computed_at", "ranking_snapshots", ["computed_at"], unique=False
    )

    op.create_table(
        "ranking_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("total_score", sa.Numeric(precision=24, scale=4), nullable=False),
        sa.Column("games_played", sa.Integer(), nullable=False),
        sa.Column("best_score", sa.Numeric(precision=24, scale=4), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rank >= 1", name="ck_ranking_entries_rank_positive"),
        sa.CheckConstraint("total_score >= 0", name="ck_ranking_entries_total_score_nonnegative"),
        sa.CheckConstraint("best_score >= 0", name="ck_ranking_entries_best_score_nonnegative"),
        sa.CheckConstraint("games_played >= 10", name="ck_ranking_entries_minimum_games"),
        sa.ForeignKeyConstraint(["snapshot_id"], ["ranking_snapshots.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("snapshot_id", "rank", name="uq_ranking_entries_snapshot_rank"),
        sa.UniqueConstraint("snapshot_id", "user_id", name="uq_ranking_entries_snapshot_user"),
    )
    op.create_index(
        "ix_ranking_entries_snapshot_id", "ranking_entries", ["snapshot_id"], unique=False
    )
    op.create_index("ix_ranking_entries_user_id", "ranking_entries", ["user_id"], unique=False)

    op.create_table(
        "ranking_audit_events",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("source_digest", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=128), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('RANKING_COMPUTED', 'RANKING_PUBLISHED', 'RANKING_REBUILT')",
            name="ck_ranking_audit_events_type",
        ),
        sa.CheckConstraint(
            "char_length(source_digest) = 64",
            name="ck_ranking_audit_events_source_digest_length",
        ),
        sa.CheckConstraint(
            "char_length(operator) > 0", name="ck_ranking_audit_events_operator_nonempty"
        ),
        sa.ForeignKeyConstraint(["snapshot_id"], ["ranking_snapshots.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_ranking_audit_events_snapshot_id",
        "ranking_audit_events",
        ["snapshot_id"],
        unique=False,
    )

    for table_name in ("ranking_snapshots", "ranking_entries", "ranking_audit_events"):
        _create_immutability_trigger(table_name)


def downgrade() -> None:
    for table_name in ("ranking_audit_events", "ranking_entries", "ranking_snapshots"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_immutable ON {table_name}")
        op.execute(f"DROP FUNCTION IF EXISTS deep_liquidity_reject_{table_name}_mutation()")

    op.drop_index("ix_ranking_audit_events_snapshot_id", table_name="ranking_audit_events")
    op.drop_table("ranking_audit_events")
    op.drop_index("ix_ranking_entries_user_id", table_name="ranking_entries")
    op.drop_index("ix_ranking_entries_snapshot_id", table_name="ranking_entries")
    op.drop_table("ranking_entries")
    op.drop_index("ix_ranking_snapshots_computed_at", table_name="ranking_snapshots")
    op.drop_index("ix_ranking_snapshots_period", table_name="ranking_snapshots")
    op.drop_table("ranking_snapshots")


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
