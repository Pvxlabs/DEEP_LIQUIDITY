"""Create server-owned tournament lifecycle and immutable audit persistence.

Revision ID: 20260721_0013
Revises: 20260721_0012
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0013"
down_revision: str | None = "20260721_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tournaments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=1024), nullable=False),
        sa.Column("rule_version", sa.String(length=64), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'DRAFT'"), nullable=False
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
        sa.CheckConstraint("start_time < end_time", name="ck_tournaments_time_window"),
        sa.CheckConstraint("char_length(name) > 0", name="ck_tournaments_name_nonempty"),
        sa.CheckConstraint(
            "char_length(rule_version) > 0", name="ck_tournaments_rule_version_nonempty"
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'OPEN', 'RUNNING', 'COMPLETED', 'CLOSED')",
            name="ck_tournaments_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tournaments_start_time", "tournaments", ["start_time"], unique=False)
    op.create_index("ix_tournaments_status", "tournaments", ["status"], unique=False)

    op.create_table(
        "tournament_instances",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tournament_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ranking_snapshot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'OPEN', 'RUNNING', 'COMPLETED', 'CLOSED')",
            name="ck_tournament_instances_status",
        ),
        sa.CheckConstraint(
            "(status IN ('COMPLETED', 'CLOSED')) = (end_time IS NOT NULL)",
            name="ck_tournament_instances_terminal_end_time",
        ),
        sa.CheckConstraint(
            "(status IN ('COMPLETED', 'CLOSED')) = (ranking_snapshot_id IS NOT NULL)",
            name="ck_tournament_instances_terminal_ranking_snapshot",
        ),
        sa.CheckConstraint(
            "end_time IS NULL OR start_time <= end_time",
            name="ck_tournament_instances_time_window",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_id"], ["ranking_snapshots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournaments.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tournament_instances_tournament_id",
        "tournament_instances",
        ["tournament_id"],
        unique=False,
    )
    op.create_index(
        "uq_tournament_instances_running_tournament",
        "tournament_instances",
        ["tournament_id"],
        unique=True,
        postgresql_where=sa.text("status = 'RUNNING'"),
    )

    op.create_table(
        "tournament_participants",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tournament_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournaments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tournament_id",
            "user_id",
            name="uq_tournament_participants_tournament_user",
        ),
    )
    op.create_index(
        "ix_tournament_participants_tournament_id",
        "tournament_participants",
        ["tournament_id"],
        unique=False,
    )
    op.create_index(
        "ix_tournament_participants_user_id", "tournament_participants", ["user_id"], unique=False
    )

    op.create_table(
        "tournament_audit_events",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tournament_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tournament_instance_id", sa.Uuid(as_uuid=True), nullable=True),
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
            "event_type IN "
            "('TOURNAMENT_CREATED', 'TOURNAMENT_OPENED', 'TOURNAMENT_STARTED', "
            "'TOURNAMENT_COMPLETED', 'TOURNAMENT_CLOSED')",
            name="ck_tournament_audit_events_type",
        ),
        sa.CheckConstraint(
            "char_length(operator) > 0", name="ck_tournament_audit_events_operator_nonempty"
        ),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournaments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["tournament_instance_id"], ["tournament_instances.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_tournament_audit_events_tournament_id",
        "tournament_audit_events",
        ["tournament_id"],
        unique=False,
    )
    op.create_index(
        "ix_tournament_audit_events_instance_id",
        "tournament_audit_events",
        ["tournament_instance_id"],
        unique=False,
    )
    _create_immutability_trigger("tournament_audit_events")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_tournament_audit_events_immutable ON tournament_audit_events"
    )
    op.execute("DROP FUNCTION IF EXISTS deep_liquidity_reject_tournament_audit_events_mutation()")
    op.drop_index("ix_tournament_audit_events_instance_id", table_name="tournament_audit_events")
    op.drop_index("ix_tournament_audit_events_tournament_id", table_name="tournament_audit_events")
    op.drop_table("tournament_audit_events")
    op.drop_index("ix_tournament_participants_user_id", table_name="tournament_participants")
    op.drop_index("ix_tournament_participants_tournament_id", table_name="tournament_participants")
    op.drop_table("tournament_participants")
    op.drop_index("uq_tournament_instances_running_tournament", table_name="tournament_instances")
    op.drop_index("ix_tournament_instances_tournament_id", table_name="tournament_instances")
    op.drop_table("tournament_instances")
    op.drop_index("ix_tournaments_status", table_name="tournaments")
    op.drop_index("ix_tournaments_start_time", table_name="tournaments")
    op.drop_table("tournaments")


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
