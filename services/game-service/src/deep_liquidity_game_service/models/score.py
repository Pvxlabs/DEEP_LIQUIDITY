from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class GameResultType(str, Enum):
    BATTLE_WIN = "BATTLE_WIN"
    BATTLE_LOSS = "BATTLE_LOSS"


class PositionDirection(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class RiskSeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ScoreType(str, Enum):
    PERFORMANCE = "PERFORMANCE"
    DECISION = "DECISION"
    RISK = "RISK"
    DISCIPLINE = "DISCIPLINE"


@Base.registry.mapped
class GameResultEvent:
    """Immutable terminal battle outcome emitted by the private lifecycle owner."""

    __tablename__ = "game_result_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_game_result_events_event_id"),
        UniqueConstraint("session_id", name="uq_game_result_events_session_id"),
        CheckConstraint(
            "result_type IN ('BATTLE_WIN', 'BATTLE_LOSS')",
            name="ck_game_result_events_result_type",
        ),
        CheckConstraint(
            "state_revision >= 1", name="ck_game_result_events_state_revision_positive"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    result_type: Mapped[str] = mapped_column(String(32), nullable=False)
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class BattlePositionSnapshot:
    """Immutable server-produced simulated position input for game scoring."""

    __tablename__ = "battle_position_snapshots"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_battle_position_snapshots_event_id"),
        UniqueConstraint(
            "session_id",
            "state_revision",
            name="uq_battle_position_snapshots_session_state_revision",
        ),
        CheckConstraint(
            "direction IN ('LONG', 'SHORT')",
            name="ck_battle_position_snapshots_direction",
        ),
        CheckConstraint("size > 0", name="ck_battle_position_snapshots_size_positive"),
        CheckConstraint(
            "entry_value >= 0", name="ck_battle_position_snapshots_entry_value_nonnegative"
        ),
        CheckConstraint(
            "exit_value >= 0", name="ck_battle_position_snapshots_exit_value_nonnegative"
        ),
        CheckConstraint("leverage > 0", name="ck_battle_position_snapshots_leverage_positive"),
        CheckConstraint(
            "state_revision >= 1",
            name="ck_battle_position_snapshots_state_revision_positive",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    size: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    entry_value: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    exit_value: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    leverage: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


@Base.registry.mapped
class RiskEvent:
    """Immutable normalized game-risk observation consumed by Score Engine v1."""

    __tablename__ = "risk_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_risk_events_event_id"),
        CheckConstraint("char_length(risk_type) > 0", name="ck_risk_events_type_nonempty"),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH')", name="ck_risk_events_severity"
        ),
        CheckConstraint(
            "value >= 0 AND value <= 100", name="ck_risk_events_value_normalized"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    risk_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )


@Base.registry.mapped
class ScoreEvent:
    """Immutable component score and provenance for one Score Engine version."""

    __tablename__ = "score_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_score_events_event_id"),
        UniqueConstraint(
            "session_id", "score_type", "version", name="uq_score_events_session_type_version"
        ),
        CheckConstraint(
            "score_type IN ('PERFORMANCE', 'DECISION', 'RISK', 'DISCIPLINE')",
            name="ck_score_events_score_type",
        ),
        CheckConstraint("points >= 0 AND points <= 100", name="ck_score_events_points_range"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score_type: Mapped[str] = mapped_column(String(16), nullable=False)
    points: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    reason: Mapped[str] = mapped_column(String(256), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    input_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class SessionScore:
    """Immutable final score snapshot for ranking and replay consumers."""

    __tablename__ = "session_scores"
    __table_args__ = (
        UniqueConstraint("session_id", "version", name="uq_session_scores_session_version"),
        CheckConstraint(
            "performance_score >= 0 AND performance_score <= 100",
            name="ck_session_scores_performance_range",
        ),
        CheckConstraint(
            "decision_score >= 0 AND decision_score <= 100",
            name="ck_session_scores_decision_range",
        ),
        CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_session_scores_risk_range",
        ),
        CheckConstraint(
            "discipline_score >= 0 AND discipline_score <= 100",
            name="ck_session_scores_discipline_range",
        ),
        CheckConstraint(
            "total_score = performance_score + decision_score + risk_score + discipline_score",
            name="ck_session_scores_total_matches_components",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    performance_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    decision_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    risk_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    discipline_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    total_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    input_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
