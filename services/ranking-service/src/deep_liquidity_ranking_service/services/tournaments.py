"""Server-owned tournament lifecycle bound to published leaderboard projections."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    RankingAuditEvent,
    RankingAuditEventType,
    RankingSnapshot,
    Tournament,
    TournamentAuditEvent,
    TournamentAuditEventType,
    TournamentInstance,
    TournamentParticipant,
    TournamentStatus,
)


class TournamentLifecycleError(ValueError):
    """Raised when a server-side tournament lifecycle command is invalid."""


class TournamentNotFoundError(TournamentLifecycleError):
    """Raised when a requested tournament definition does not exist."""


class TournamentParticipationError(TournamentLifecycleError):
    """Raised when a user cannot join a tournament definition."""


class TournamentRankingSnapshotError(TournamentLifecycleError):
    """Raised when completion does not reference a published ranking snapshot."""


@dataclass(frozen=True)
class TournamentStandingsSource:
    """Read-only standing source for a completed tournament instance.

    This is a reference to Ranking Service truth, not a new score or ranking
    calculation path.
    """

    tournament_id: UUID
    instance_id: UUID
    ranking_snapshot_id: UUID
    ranking_rule_version: str
    score_engine_version: str


def create_tournament(
    session: Session,
    *,
    name: str,
    description: str,
    rule_version: str,
    start_time: datetime,
    end_time: datetime,
    operator: str,
    provenance: dict[str, Any] | None = None,
) -> Tournament:
    """Create a draft tournament definition and its immutable creation audit."""

    _validate_definition(name=name, description=description, rule_version=rule_version)
    start = _utc_timestamp(start_time, "start_time")
    end = _utc_timestamp(end_time, "end_time")
    if start >= end:
        raise TournamentLifecycleError("Tournament start_time must precede end_time.")
    _validate_operator(operator)

    with session.begin():
        tournament = Tournament(
            name=name.strip(),
            description=description.strip(),
            rule_version=rule_version.strip(),
            start_time=start,
            end_time=end,
            status=TournamentStatus.DRAFT.value,
        )
        session.add(tournament)
        session.flush()
        _record_audit(
            session,
            tournament=tournament,
            instance=None,
            event_type=TournamentAuditEventType.TOURNAMENT_CREATED,
            operator=operator,
            provenance={"operation": "create", **(provenance or {})},
        )
    return tournament


def open_tournament(
    session: Session,
    *,
    tournament_id: UUID,
    operator: str,
    provenance: dict[str, Any] | None = None,
) -> Tournament:
    """Open one draft definition for server-validated participant enrollment."""

    _validate_operator(operator)
    with session.begin():
        tournament = _locked_tournament(session, tournament_id)
        _require_transition(tournament, TournamentStatus.OPEN)
        tournament.status = TournamentStatus.OPEN.value
        _record_audit(
            session,
            tournament=tournament,
            instance=None,
            event_type=TournamentAuditEventType.TOURNAMENT_OPENED,
            operator=operator,
            provenance={"operation": "open", **(provenance or {})},
        )
    return tournament


def join_tournament(
    session: Session,
    *,
    tournament_id: UUID,
    user_id: UUID,
    joined_at: datetime | None = None,
) -> TournamentParticipant:
    """Persist one enrollment while the tournament definition is open."""

    timestamp = _utc_timestamp(joined_at or datetime.now(UTC), "joined_at")
    with session.begin():
        tournament = _locked_tournament(session, tournament_id)
        if tournament.status != TournamentStatus.OPEN.value:
            raise TournamentParticipationError(
                "Tournament participation is only open while status is OPEN."
            )
        existing = session.scalar(
            select(TournamentParticipant.id).where(
                TournamentParticipant.tournament_id == tournament_id,
                TournamentParticipant.user_id == user_id,
            )
        )
        if existing is not None:
            raise TournamentParticipationError("User is already enrolled in this tournament.")
        participant = TournamentParticipant(
            tournament_id=tournament_id,
            user_id=user_id,
            joined_at=timestamp,
        )
        session.add(participant)
        session.flush()
    return participant


def start_tournament(
    session: Session,
    *,
    tournament_id: UUID,
    operator: str,
    started_at: datetime | None = None,
    provenance: dict[str, Any] | None = None,
) -> TournamentInstance:
    """Start an open tournament and create its single active v1 instance."""

    _validate_operator(operator)
    timestamp = _utc_timestamp(started_at or datetime.now(UTC), "started_at")
    with session.begin():
        tournament = _locked_tournament(session, tournament_id)
        _require_transition(tournament, TournamentStatus.RUNNING)
        if timestamp < tournament.start_time or timestamp >= tournament.end_time:
            raise TournamentLifecycleError(
                "Tournament must start inside its configured scoring window."
            )
        tournament.status = TournamentStatus.RUNNING.value
        instance = TournamentInstance(
            tournament_id=tournament.id,
            status=TournamentStatus.RUNNING.value,
            start_time=timestamp,
        )
        session.add(instance)
        session.flush()
        _record_audit(
            session,
            tournament=tournament,
            instance=instance,
            event_type=TournamentAuditEventType.TOURNAMENT_STARTED,
            operator=operator,
            provenance={"operation": "start", **(provenance or {})},
        )
    return instance


def complete_tournament(
    session: Session,
    *,
    tournament_id: UUID,
    ranking_snapshot_id: UUID,
    operator: str,
    completed_at: datetime | None = None,
    provenance: dict[str, Any] | None = None,
) -> TournamentInstance:
    """Complete a running tournament using one existing published rank snapshot."""

    _validate_operator(operator)
    timestamp = _utc_timestamp(completed_at or datetime.now(UTC), "completed_at")
    with session.begin():
        tournament = _locked_tournament(session, tournament_id)
        _require_transition(tournament, TournamentStatus.COMPLETED)
        instance = session.scalar(
            select(TournamentInstance)
            .where(
                TournamentInstance.tournament_id == tournament_id,
                TournamentInstance.status == TournamentStatus.RUNNING.value,
            )
            .with_for_update()
        )
        if instance is None:
            raise TournamentLifecycleError("Running tournament has no active instance.")
        if timestamp < instance.start_time:
            raise TournamentLifecycleError(
                "Tournament completion cannot precede instance start_time."
            )
        _require_published_ranking_snapshot(session, ranking_snapshot_id)
        tournament.status = TournamentStatus.COMPLETED.value
        instance.status = TournamentStatus.COMPLETED.value
        instance.end_time = timestamp
        instance.ranking_snapshot_id = ranking_snapshot_id
        _record_audit(
            session,
            tournament=tournament,
            instance=instance,
            event_type=TournamentAuditEventType.TOURNAMENT_COMPLETED,
            operator=operator,
            provenance={"operation": "complete", **(provenance or {})},
        )
    return instance


def close_tournament(
    session: Session,
    *,
    tournament_id: UUID,
    operator: str,
    provenance: dict[str, Any] | None = None,
) -> Tournament:
    """Close a completed tournament definition without modifying its result source."""

    _validate_operator(operator)
    with session.begin():
        tournament = _locked_tournament(session, tournament_id)
        _require_transition(tournament, TournamentStatus.CLOSED)
        tournament.status = TournamentStatus.CLOSED.value
        _record_audit(
            session,
            tournament=tournament,
            instance=None,
            event_type=TournamentAuditEventType.TOURNAMENT_CLOSED,
            operator=operator,
            provenance={"operation": "close", **(provenance or {})},
        )
    return tournament


def get_tournament_standings_source(
    session: Session,
    *,
    tournament_instance_id: UUID,
) -> TournamentStandingsSource:
    """Return the verified source snapshot for future standings presentation."""

    instance = session.scalar(
        select(TournamentInstance).where(TournamentInstance.id == tournament_instance_id)
    )
    if instance is None or instance.status not in {
        TournamentStatus.COMPLETED.value,
        TournamentStatus.CLOSED.value,
    }:
        raise TournamentRankingSnapshotError("Tournament standings source is not available.")
    if instance.ranking_snapshot_id is None:
        raise TournamentRankingSnapshotError("Tournament instance has no ranking snapshot.")
    snapshot = _require_published_ranking_snapshot(session, instance.ranking_snapshot_id)
    return TournamentStandingsSource(
        tournament_id=instance.tournament_id,
        instance_id=instance.id,
        ranking_snapshot_id=snapshot.id,
        ranking_rule_version=snapshot.ranking_rule_version,
        score_engine_version=snapshot.score_engine_version,
    )


def _locked_tournament(session: Session, tournament_id: UUID) -> Tournament:
    tournament = session.scalar(
        select(Tournament).where(Tournament.id == tournament_id).with_for_update()
    )
    if tournament is None:
        raise TournamentNotFoundError("Tournament does not exist.")
    return tournament


def _require_transition(tournament: Tournament, target: TournamentStatus) -> None:
    allowed_targets = {
        TournamentStatus.DRAFT.value: TournamentStatus.OPEN,
        TournamentStatus.OPEN.value: TournamentStatus.RUNNING,
        TournamentStatus.RUNNING.value: TournamentStatus.COMPLETED,
        TournamentStatus.COMPLETED.value: TournamentStatus.CLOSED,
    }
    if allowed_targets.get(tournament.status) is not target:
        raise TournamentLifecycleError(
            f"Tournament transition {tournament.status} -> {target.value} is not allowed."
        )


def _require_published_ranking_snapshot(
    session: Session, ranking_snapshot_id: UUID
) -> RankingSnapshot:
    snapshot = session.scalar(
        select(RankingSnapshot).where(RankingSnapshot.id == ranking_snapshot_id)
    )
    if snapshot is None:
        raise TournamentRankingSnapshotError("Ranking snapshot does not exist.")
    published_event = session.scalar(
        select(RankingAuditEvent.event_id)
        .where(
            RankingAuditEvent.snapshot_id == ranking_snapshot_id,
            RankingAuditEvent.event_type == RankingAuditEventType.RANKING_PUBLISHED.value,
        )
        .limit(1)
    )
    if published_event is None:
        raise TournamentRankingSnapshotError("Tournament requires a published ranking snapshot.")
    return snapshot


def _record_audit(
    session: Session,
    *,
    tournament: Tournament,
    instance: TournamentInstance | None,
    event_type: TournamentAuditEventType,
    operator: str,
    provenance: dict[str, Any],
) -> None:
    session.add(
        TournamentAuditEvent(
            tournament_id=tournament.id,
            tournament_instance_id=instance.id if instance is not None else None,
            event_type=event_type.value,
            operator=operator.strip(),
            event_provenance=provenance,
        )
    )


def _validate_definition(*, name: str, description: str, rule_version: str) -> None:
    if not name.strip():
        raise TournamentLifecycleError("Tournament name must be non-empty.")
    if not description.strip():
        raise TournamentLifecycleError("Tournament description must be non-empty.")
    if not rule_version.strip():
        raise TournamentLifecycleError("Tournament rule_version must be non-empty.")


def _validate_operator(operator: str) -> None:
    if not operator.strip():
        raise TournamentLifecycleError("Tournament operator must be non-empty.")


def _utc_timestamp(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise TournamentLifecycleError(f"Tournament {field_name} must include a UTC offset.")
    return value.astimezone(UTC)
