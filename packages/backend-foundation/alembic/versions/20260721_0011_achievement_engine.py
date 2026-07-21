"""Add immutable, replay-verified Achievement Engine v1 awards.

Revision ID: 20260721_0011
Revises: 20260721_0010
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260721_0011"
down_revision: str | None = "20260721_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACHIEVEMENT_ENGINE_VERSION = "achievement_engine_v1"
ACHIEVEMENT_DEFINITIONS = (
    {
        "id": "5f72d39e-8a2c-4f0a-a018-000000000001",
        "code": "FIRST_BREACH",
        "name": "First Breach",
        "description": "Complete a replay-verified BREACH session.",
    },
    {
        "id": "5f72d39e-8a2c-4f0a-a018-000000000002",
        "code": "FIRST_WIN",
        "name": "First Win",
        "description": "Win a replay-verified battle.",
    },
    {
        "id": "5f72d39e-8a2c-4f0a-a018-000000000003",
        "code": "BOSS_HUNTER",
        "name": "Boss Hunter",
        "description": "Win a replay-verified battle after a PRESSURE_WAVE event.",
    },
    {
        "id": "5f72d39e-8a2c-4f0a-a018-000000000004",
        "code": "DISCIPLINED_TRADER",
        "name": "Disciplined Trader",
        "description": "Complete a verified session with only accepted actions and full discipline.",
    },
)


def upgrade() -> None:
    op.create_table(
        "achievements",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", "version", name="uq_achievements_code_version"),
    )
    achievement_definitions = sa.table(
        "achievements",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("version", sa.String()),
    )
    op.bulk_insert(
        achievement_definitions,
        [{**definition, "version": ACHIEVEMENT_ENGINE_VERSION} for definition in ACHIEVEMENT_DEFINITIONS],
    )

    op.create_table(
        "achievement_unlock_events",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("achievement_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["achievement_id"], ["achievements.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_achievement_unlock_events_user_id", "achievement_unlock_events", ["user_id"], unique=False
    )

    op.create_table(
        "user_achievements",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("achievement_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "unlocked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["achievement_id"], ["achievements.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["achievement_unlock_events.event_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["session_id"], ["game_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_user_achievements_event_id"),
        sa.UniqueConstraint(
            "user_id", "achievement_id", name="uq_user_achievements_user_achievement"
        ),
    )
    op.create_index("ix_user_achievements_user_id", "user_achievements", ["user_id"], unique=False)
    op.create_index(
        "ix_user_achievements_session_id", "user_achievements", ["session_id"], unique=False
    )

    _create_immutability_trigger("achievement_unlock_events")
    _create_immutability_trigger("user_achievements")


def downgrade() -> None:
    for table_name in ("user_achievements", "achievement_unlock_events"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_immutable ON {table_name}")
        op.execute(f"DROP FUNCTION IF EXISTS deep_liquidity_reject_{table_name}_mutation()")

    op.drop_index("ix_user_achievements_session_id", table_name="user_achievements")
    op.drop_index("ix_user_achievements_user_id", table_name="user_achievements")
    op.drop_table("user_achievements")
    op.drop_index("ix_achievement_unlock_events_user_id", table_name="achievement_unlock_events")
    op.drop_table("achievement_unlock_events")
    op.drop_table("achievements")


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
