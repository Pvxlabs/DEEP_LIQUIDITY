from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class TournamentStatus(str, Enum):
    DRAFT = "DRAFT"
    OPEN = "OPEN"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CLOSED = "CLOSED"


class TournamentAuditEventType(str, Enum):
    TOURNAMENT_CREATED = "TOURNAMENT_CREATED"
    TOURNAMENT_OPENED = "TOURNAMENT_OPENED"
    TOURNAMENT_STARTED = "TOURNAMENT_STARTED"
    TOURNAMENT_COMPLETED = "TOURNAMENT_COMPLETED"
    TOURNAMENT_CLOSED = "TOURNAMENT_CLOSED"


@Base.registry.mapped
class Tournament:
    """Scheduled tournament definition and its authoritative lifecycle state."""

    __tablename__ = "tournaments"
    __table_args__ = (
        Index("ix_tournaments_status", "status"),
        Index("ix_tournaments_start_time", "start_time"),
        CheckConstraint(
            "status IN ('DRAFT', 'OPEN', 'RUNNING', 'COMPLETED', 'CLOSED')",
            name="ck_tournaments_status",
        ),
        CheckConstraint("start_time < end_time", name="ck_tournaments_time_window"),
        CheckConstraint("char_length(name) > 0", name="ck_tournaments_name_nonempty"),
        CheckConstraint(
            "char_length(rule_version) > 0", name="ck_tournaments_rule_version_nonempty"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(1024), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(64), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=TournamentStatus.DRAFT.value
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


@Base.registry.mapped
class TournamentInstance:
    """One server-run tournament lifecycle bound to an immutable ranking snapshot."""

    __tablename__ = "tournament_instances"
    __table_args__ = (
        Index("ix_tournament_instances_tournament_id", "tournament_id"),
        Index(
            "uq_tournament_instances_running_tournament",
            "tournament_id",
            unique=True,
            postgresql_where=text("status = 'RUNNING'"),
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'OPEN', 'RUNNING', 'COMPLETED', 'CLOSED')",
            name="ck_tournament_instances_status",
        ),
        CheckConstraint(
            "(status IN ('COMPLETED', 'CLOSED')) = (end_time IS NOT NULL)",
            name="ck_tournament_instances_terminal_end_time",
        ),
        CheckConstraint(
            "(status IN ('COMPLETED', 'CLOSED')) = (ranking_snapshot_id IS NOT NULL)",
            name="ck_tournament_instances_terminal_ranking_snapshot",
        ),
        CheckConstraint(
            "end_time IS NULL OR start_time <= end_time",
            name="ck_tournament_instances_time_window",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tournament_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tournaments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ranking_snapshot_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ranking_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class TournamentParticipant:
    """One user's immutable enrollment in a tournament definition."""

    __tablename__ = "tournament_participants"
    __table_args__ = (
        Index("ix_tournament_participants_tournament_id", "tournament_id"),
        Index("ix_tournament_participants_user_id", "user_id"),
        UniqueConstraint(
            "tournament_id",
            "user_id",
            name="uq_tournament_participants_tournament_user",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tournament_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tournaments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@Base.registry.mapped
class TournamentAuditEvent:
    """Immutable attributable event for tournament lifecycle changes."""

    __tablename__ = "tournament_audit_events"
    __table_args__ = (
        Index("ix_tournament_audit_events_tournament_id", "tournament_id"),
        Index("ix_tournament_audit_events_instance_id", "tournament_instance_id"),
        CheckConstraint(
            "event_type IN "
            "('TOURNAMENT_CREATED', 'TOURNAMENT_OPENED', 'TOURNAMENT_STARTED', "
            "'TOURNAMENT_COMPLETED', 'TOURNAMENT_CLOSED')",
            name="ck_tournament_audit_events_type",
        ),
        CheckConstraint(
            "char_length(operator) > 0", name="ck_tournament_audit_events_operator_nonempty"
        ),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tournament_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tournaments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    tournament_instance_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tournament_instances.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    operator: Mapped[str] = mapped_column(String(128), nullable=False)
    event_provenance: Mapped[dict[str, Any]] = mapped_column(
        "provenance", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
