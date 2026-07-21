"""Expand user profiles with player identity fields.

Revision ID: 20260721_0004
Revises: 20260721_0003
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260721_0004"
down_revision: str | None = "20260721_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("display_name", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "user_profiles",
        sa.Column("avatar_url", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "user_profiles",
        sa.Column("level", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "user_profiles",
        sa.Column("xp", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.execute(
        """
        UPDATE user_profiles AS profile
        SET display_name = users.username
        FROM users
        WHERE profile.user_id = users.id
        """
    )
    op.alter_column("user_profiles", "display_name", existing_type=sa.String(length=32), nullable=False)
    op.create_check_constraint(
        "ck_user_profiles_level_minimum",
        "user_profiles",
        "level >= 1",
    )
    op.create_check_constraint(
        "ck_user_profiles_xp_nonnegative",
        "user_profiles",
        "xp >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_user_profiles_xp_nonnegative", "user_profiles", type_="check")
    op.drop_constraint("ck_user_profiles_level_minimum", "user_profiles", type_="check")
    op.drop_column("user_profiles", "xp")
    op.drop_column("user_profiles", "level")
    op.drop_column("user_profiles", "avatar_url")
    op.drop_column("user_profiles", "display_name")
