from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class BossStateType(str, Enum):
    IDLE = "IDLE"
    WARNING = "WARNING"
    ATTACKING = "ATTACKING"
    RECOVERY = "RECOVERY"


class BossEventType(str, Enum):
    LIQUIDITY_SPIKE = "LIQUIDITY_SPIKE"
    SIGNAL_CONTAMINATION = "SIGNAL_CONTAMINATION"
    PRESSURE_WAVE = "PRESSURE_WAVE"


class BossEventSeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class BossState(Base):
    __tablename__ = "boss_states"
    __table_args__ = (
        UniqueConstraint("session_id", name="uq_boss_states_session_id"),
        CheckConstraint(
            "state IN ('IDLE', 'WARNING', 'ATTACKING', 'RECOVERY')",
            name="ck_boss_states_state",
        ),
        CheckConstraint(
            "last_event_tick IS NULL OR last_event_tick >= 1",
            name="ck_boss_states_last_event_tick_positive",
        ),
    )

    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    last_event_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)


@Base.registry.mapped
class BossEvent:
    """Immutable deterministic boss decision associated with one game tick."""

    __tablename__ = "boss_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_boss_events_event_id"),
        UniqueConstraint("session_id", "tick_number", name="uq_boss_events_session_tick_number"),
        CheckConstraint(
            "type IN ('LIQUIDITY_SPIKE', 'SIGNAL_CONTAMINATION', 'PRESSURE_WAVE')",
            name="ck_boss_events_type",
        ),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH')",
            name="ck_boss_events_severity",
        ),
        CheckConstraint("tick_number >= 1", name="ck_boss_events_tick_number_positive"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column("type", String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    tick_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
