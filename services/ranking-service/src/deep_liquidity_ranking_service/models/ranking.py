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
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class RankingPeriodType(str, Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    SEASON = "SEASON"


class RankingAuditEventType(str, Enum):
    RANKING_COMPUTED = "RANKING_COMPUTED"
    RANKING_PUBLISHED = "RANKING_PUBLISHED"
    RANKING_REBUILT = "RANKING_REBUILT"


@Base.registry.mapped
class RankingSnapshot:
    """Immutable authoritative output of one ranking-contract computation."""

    __tablename__ = "ranking_snapshots"
    __table_args__ = (
        Index("ix_ranking_snapshots_period", "period_type", "period_key"),
        UniqueConstraint(
            "period_type",
            "period_key",
            "ranking_rule_version",
            "score_engine_version",
            "source_digest",
            name="uq_ranking_snapshots_computation",
        ),
        CheckConstraint(
            "period_type IN ('DAILY', 'WEEKLY', 'SEASON')",
            name="ck_ranking_snapshots_period_type",
        ),
        CheckConstraint(
            "period_start_time < period_end_time",
            name="ck_ranking_snapshots_period_bounds",
        ),
        CheckConstraint(
            "char_length(source_digest) = 64",
            name="ck_ranking_snapshots_source_digest_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    period_type: Mapped[str] = mapped_column(String(16), nullable=False)
    period_key: Mapped[str] = mapped_column(String(128), nullable=False)
    period_start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ranking_rule_version: Mapped[str] = mapped_column(String(64), nullable=False)
    score_engine_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    input_session_count: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class RankingEntry:
    """Immutable user row whose persisted order is the ranking truth."""

    __tablename__ = "ranking_entries"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "rank", name="uq_ranking_entries_snapshot_rank"),
        UniqueConstraint("snapshot_id", "user_id", name="uq_ranking_entries_snapshot_user"),
        CheckConstraint("rank >= 1", name="ck_ranking_entries_rank_positive"),
        CheckConstraint("total_score >= 0", name="ck_ranking_entries_total_score_nonnegative"),
        CheckConstraint("best_score >= 0", name="ck_ranking_entries_best_score_nonnegative"),
        CheckConstraint("games_played >= 10", name="ck_ranking_entries_minimum_games"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    snapshot_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ranking_snapshots.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    total_score: Mapped[Decimal] = mapped_column(Numeric(24, 4), nullable=False)
    games_played: Mapped[int] = mapped_column(Integer, nullable=False)
    best_score: Mapped[Decimal] = mapped_column(Numeric(24, 4), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class RankingAuditEvent:
    """Immutable, attributable persistence and cache lifecycle event."""

    __tablename__ = "ranking_audit_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('RANKING_COMPUTED', 'RANKING_PUBLISHED', 'RANKING_REBUILT')",
            name="ck_ranking_audit_events_type",
        ),
        CheckConstraint(
            "char_length(source_digest) = 64",
            name="ck_ranking_audit_events_source_digest_length",
        ),
        CheckConstraint("char_length(operator) > 0", name="ck_ranking_audit_events_operator_nonempty"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    snapshot_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ranking_snapshots.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(128), nullable=False)
    event_provenance: Mapped[dict[str, Any]] = mapped_column(
        "provenance", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
