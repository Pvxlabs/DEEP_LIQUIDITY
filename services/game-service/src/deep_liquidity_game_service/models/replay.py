from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


@Base.registry.mapped
class ReplaySnapshot:
    """Immutable derived replay checkpoint; never a source of gameplay truth."""

    __tablename__ = "replay_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "state_revision", name="uq_replay_snapshots_session_state_revision"
        ),
        CheckConstraint(
            "state_revision >= 1", name="ck_replay_snapshots_state_revision_positive"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
