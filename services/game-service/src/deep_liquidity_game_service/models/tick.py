from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


@Base.registry.mapped
class GameTick:
    """Immutable server clock event for one game-session revision."""

    __tablename__ = "game_ticks"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_game_ticks_event_id"),
        UniqueConstraint("session_id", "tick_number", name="uq_game_ticks_session_tick_number"),
        UniqueConstraint("session_id", "state_revision", name="uq_game_ticks_session_state_revision"),
        CheckConstraint("tick_number >= 1", name="ck_game_ticks_number_positive"),
        CheckConstraint("state_revision >= 1", name="ck_game_ticks_revision_positive"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tick_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
