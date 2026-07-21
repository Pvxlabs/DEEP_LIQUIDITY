from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class AchievementCode(str, Enum):
    FIRST_BREACH = "FIRST_BREACH"
    FIRST_WIN = "FIRST_WIN"
    BOSS_HUNTER = "BOSS_HUNTER"
    DISCIPLINED_TRADER = "DISCIPLINED_TRADER"


@Base.registry.mapped
class AchievementDefinition:
    """Versioned, server-owned definition for an achievement badge."""

    __tablename__ = "achievements"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_achievements_code_version"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class AchievementUnlockEvent:
    """Immutable record that a verified source event unlocked an achievement."""

    __tablename__ = "achievement_unlock_events"

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    achievement_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("achievements.id", ondelete="RESTRICT"), nullable=False
    )
    source_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class UserAchievement:
    """Immutable, idempotent awarded achievement visible in the player profile."""

    __tablename__ = "user_achievements"
    __table_args__ = (
        UniqueConstraint("user_id", "achievement_id", name="uq_user_achievements_user_achievement"),
        UniqueConstraint("event_id", name="uq_user_achievements_event_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    achievement_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("achievements.id", ondelete="RESTRICT"), nullable=False
    )
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("achievement_unlock_events.event_id", ondelete="RESTRICT"),
        nullable=False,
    )
    unlocked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
