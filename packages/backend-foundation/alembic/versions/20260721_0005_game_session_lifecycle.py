"""Create server-authoritative game session lifecycle state.

Revision ID: 20260721_0005
Revises: 20260721_0004
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0005"
down_revision: str | None = "20260721_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "game_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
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
            "status IN ('CREATED', 'RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_game_sessions_status",
        ),
        sa.CheckConstraint(
            "(status IN ('COMPLETED', 'FAILED')) = (end_time IS NOT NULL)",
            name="ck_game_sessions_terminal_end_time",
        ),
        sa.CheckConstraint(
            "(status IN ('COMPLETED', 'FAILED')) = (result IS NOT NULL)",
            name="ck_game_sessions_terminal_result",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_game_sessions_status", "game_sessions", ["status"], unique=False)
    op.create_index("ix_game_sessions_symbol", "game_sessions", ["symbol"], unique=False)
    op.create_index("ix_game_sessions_user_id", "game_sessions", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_game_sessions_user_id", table_name="game_sessions")
    op.drop_index("ix_game_sessions_symbol", table_name="game_sessions")
    op.drop_index("ix_game_sessions_status", table_name="game_sessions")
    op.drop_table("game_sessions")
