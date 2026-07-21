from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from deep_liquidity_ranking import (
    RankingComputation,
    RankingPeriod,
    RankingRules,
    aggregate_ranking,
)

from ..models import RankingAuditEvent, RankingAuditEventType, RankingEntry, RankingSnapshot
from .cache import CachedLeaderboardProjection, LeaderboardCache
from .source import PostgresVerifiedScoreSource, VerifiedScoreSource


class RankingPersistenceError(ValueError):
    """Raised when a persisted ranking projection cannot be safely handled."""


@dataclass(frozen=True)
class PersistedRanking:
    snapshot: RankingSnapshot
    entries: tuple[RankingEntry, ...]
    created: bool


def compute_and_persist(
    session: Session,
    *,
    period: RankingPeriod,
    score_engine_version: str,
    operator: str,
    rules: RankingRules | None = None,
    source: VerifiedScoreSource | None = None,
    computed_at: datetime | None = None,
    provenance: dict[str, Any] | None = None,
) -> PersistedRanking:
    """Persist the deterministic DLQ-050 computation and its audit event.

    All source reads, snapshot rows, entry rows, and `RANKING_COMPUTED` audit
    creation execute in one PostgreSQL transaction. Redis is intentionally not
    involved in this authoritative operation.
    """

    _validate_operator(operator)
    active_source = source or PostgresVerifiedScoreSource(session)
    active_rules = rules or RankingRules()
    timestamp = _utc_timestamp(computed_at or datetime.now(UTC))

    with session.begin():
        computation = aggregate_ranking(
            active_source.load(period=period, score_engine_version=score_engine_version),
            period=period,
            score_engine_version=score_engine_version,
            rules=active_rules,
        )
        persisted = _persist_computation(
            session,
            computation=computation,
            computed_at=timestamp,
            operator=operator,
            provenance=provenance,
        )
    _detach_persisted_ranking(session, persisted)
    return persisted


def publish_snapshot(
    session: Session,
    cache: LeaderboardCache,
    *,
    snapshot_id: UUID,
    operator: str,
    provenance: dict[str, Any] | None = None,
) -> CachedLeaderboardProjection:
    """Derive and publish cache data from an authoritative persisted snapshot."""

    _validate_operator(operator)
    with session.begin():
        projection = _load_persisted_projection(session, snapshot_id=snapshot_id)
    cache.replace(projection)
    _record_cache_audit(
        session,
        snapshot_id=snapshot_id,
        event_type=RankingAuditEventType.RANKING_PUBLISHED,
        operator=operator,
        provenance=provenance,
    )
    return projection


def rebuild_cache(
    session: Session,
    cache: LeaderboardCache,
    *,
    snapshot_id: UUID,
    operator: str,
    provenance: dict[str, Any] | None = None,
) -> CachedLeaderboardProjection:
    """Recover cache contents solely from PostgreSQL snapshot truth."""

    _validate_operator(operator)
    with session.begin():
        projection = _load_persisted_projection(session, snapshot_id=snapshot_id)
    cache.replace(projection)
    _record_cache_audit(
        session,
        snapshot_id=snapshot_id,
        event_type=RankingAuditEventType.RANKING_REBUILT,
        operator=operator,
        provenance=provenance,
    )
    return projection


def load_persisted_projection(
    session: Session,
    *,
    snapshot_id: UUID,
) -> CachedLeaderboardProjection:
    """Load the authoritative ordered projection without consulting Redis."""

    if session.in_transaction():
        return _load_persisted_projection(session, snapshot_id=snapshot_id)
    with session.begin():
        return _load_persisted_projection(session, snapshot_id=snapshot_id)


def _load_persisted_projection(
    session: Session,
    *,
    snapshot_id: UUID,
) -> CachedLeaderboardProjection:
    snapshot = session.scalar(select(RankingSnapshot).where(RankingSnapshot.id == snapshot_id))
    if snapshot is None:
        raise RankingPersistenceError("Ranking snapshot does not exist.")
    entries = tuple(
        session.scalars(
            select(RankingEntry)
            .where(RankingEntry.snapshot_id == snapshot_id)
            .order_by(RankingEntry.rank)
        )
    )
    return CachedLeaderboardProjection.from_persisted(snapshot, entries)


def _persist_computation(
    session: Session,
    *,
    computation: RankingComputation,
    computed_at: datetime,
    operator: str,
    provenance: dict[str, Any] | None,
) -> PersistedRanking:
    existing = session.scalar(
        select(RankingSnapshot).where(
            RankingSnapshot.period_type == computation.period.kind.value,
            RankingSnapshot.period_key == computation.period.key,
            RankingSnapshot.ranking_rule_version == computation.rule_version,
            RankingSnapshot.score_engine_version == computation.score_engine_version,
            RankingSnapshot.source_digest == computation.source_digest,
        )
    )
    if existing is not None:
        existing_entries = _entries_for_snapshot(session, snapshot_id=existing.id)
        session.add(
            RankingAuditEvent(
                event_id=uuid4(),
                snapshot_id=existing.id,
                event_type=RankingAuditEventType.RANKING_COMPUTED.value,
                source_digest=existing.source_digest,
                rule_version=existing.ranking_rule_version,
                operator=operator,
                event_provenance={
                    "operation": "compute",
                    "input_session_count": existing.input_session_count,
                    "reused_snapshot": True,
                    **(provenance or {}),
                },
            )
        )
        session.flush()
        return PersistedRanking(
            snapshot=existing,
            entries=existing_entries,
            created=False,
        )

    snapshot = RankingSnapshot(
        id=uuid4(),
        period_type=computation.period.kind.value,
        period_key=computation.period.key,
        period_start_time=computation.period.start_time,
        period_end_time=computation.period.end_time,
        ranking_rule_version=computation.rule_version,
        score_engine_version=computation.score_engine_version,
        source_digest=computation.source_digest,
        input_session_count=computation.input_session_count,
        computed_at=computed_at,
    )
    entries = tuple(
        RankingEntry(
            id=uuid4(),
            snapshot_id=snapshot.id,
            user_id=entry.user_id,
            rank=entry.rank,
            total_score=entry.total_score,
            games_played=entry.games_played,
            best_score=entry.best_score,
        )
        for entry in computation.entries
    )
    session.add(snapshot)
    # Models intentionally do not cross service boundaries through ORM
    # relationships, so flush the snapshot before dependent immutable records.
    session.flush()
    session.add_all(entries)
    session.add(
        RankingAuditEvent(
            event_id=uuid4(),
            snapshot_id=snapshot.id,
            event_type=RankingAuditEventType.RANKING_COMPUTED.value,
            source_digest=snapshot.source_digest,
            rule_version=snapshot.ranking_rule_version,
            operator=operator,
            event_provenance={
                "operation": "compute",
                "input_session_count": snapshot.input_session_count,
                **(provenance or {}),
            },
        )
    )
    session.flush()
    return PersistedRanking(snapshot=snapshot, entries=entries, created=True)


def _record_cache_audit(
    session: Session,
    *,
    snapshot_id: UUID,
    event_type: RankingAuditEventType,
    operator: str,
    provenance: dict[str, Any] | None,
) -> None:
    with session.begin():
        snapshot = session.scalar(select(RankingSnapshot).where(RankingSnapshot.id == snapshot_id))
        if snapshot is None:
            raise RankingPersistenceError("Ranking snapshot does not exist.")
        session.add(
            RankingAuditEvent(
                event_id=uuid4(),
                snapshot_id=snapshot.id,
                event_type=event_type.value,
                source_digest=snapshot.source_digest,
                rule_version=snapshot.ranking_rule_version,
                operator=operator,
                event_provenance={"operation": event_type.value.lower(), **(provenance or {})},
            )
        )
        session.flush()


def _entries_for_snapshot(session: Session, *, snapshot_id: UUID) -> tuple[RankingEntry, ...]:
    return tuple(
        session.scalars(
            select(RankingEntry)
            .where(RankingEntry.snapshot_id == snapshot_id)
            .order_by(RankingEntry.rank)
        )
    )


def _detach_persisted_ranking(session: Session, persisted: PersistedRanking) -> None:
    """Return immutable records that remain readable after a default session closes."""

    session.refresh(persisted.snapshot)
    for entry in persisted.entries:
        session.refresh(entry)
    session.expunge(persisted.snapshot)
    for entry in persisted.entries:
        session.expunge(entry)
    session.rollback()


def _validate_operator(operator: str) -> None:
    if not operator.strip():
        raise RankingPersistenceError("Ranking operator must be non-empty.")


def _utc_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise RankingPersistenceError("Ranking computation timestamp must include a UTC offset.")
    return value.astimezone(UTC)
