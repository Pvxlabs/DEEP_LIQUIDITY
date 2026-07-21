from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_ranking_service.models import (
    RankingAuditEvent,
    RankingSnapshot,
    Tournament,
    TournamentAuditEvent,
    TournamentInstance,
    TournamentParticipant,
)
from deep_liquidity_ranking_service.services import (
    TournamentLifecycleError,
    TournamentParticipationError,
    TournamentRankingSnapshotError,
    close_tournament,
    complete_tournament,
    create_tournament,
    get_tournament_standings_source,
    join_tournament,
    open_tournament,
    start_tournament,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0012"
HEAD_REVISION = "20260721_0013"
OPERATOR = "tournament-worker:test"
WINDOW_START = datetime(2026, 7, 22, 12, tzinfo=UTC)
WINDOW_END = WINDOW_START + timedelta(hours=2)


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")


@pytest.fixture
def migrated_database(monkeypatch: pytest.MonkeyPatch, database_url: str) -> str:
    _configure_environment(monkeypatch, database_url)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    return database_url


def _insert_user(database_url: str) -> UUID:
    user_id = uuid4()
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (id, email, username, password_hash, status)
                    VALUES (:id, :email, :username, :password_hash, 'active')
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id.hex}@example.com",
                    "username": f"user_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                },
            )
    finally:
        engine.dispose()
    return user_id


def _ranking_snapshot(session: Session, *, published: bool = True) -> UUID:
    snapshot_id = uuid4()
    source_digest = sha256(str(snapshot_id).encode("utf-8")).hexdigest()
    snapshot = RankingSnapshot(
        id=snapshot_id,
        period_type="SEASON",
        period_key="s1",
        period_start_time=WINDOW_START,
        period_end_time=WINDOW_END,
        ranking_rule_version="ranking_aggregation_v1",
        score_engine_version="score_engine_v1",
        source_digest=source_digest,
        input_session_count=0,
        computed_at=WINDOW_END,
    )
    session.add(snapshot)
    session.flush()
    if published:
        session.add(
            RankingAuditEvent(
                event_id=uuid4(),
                snapshot_id=snapshot_id,
                event_type="RANKING_PUBLISHED",
                source_digest=source_digest,
                rule_version="ranking_aggregation_v1",
                operator="ranking-worker:test",
                event_provenance={"operation": "publish"},
            )
        )
    session.commit()
    return snapshot_id


def _create_definition(database_url: str) -> UUID:
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            tournament = create_tournament(
                session,
                name="Abyssal Circuit",
                description="A server-authoritative tournament lifecycle test.",
                rule_version="tournament_rules_v1",
                start_time=WINDOW_START,
                end_time=WINDOW_END,
                operator=OPERATOR,
            )
            return tournament.id
    finally:
        engine.dispose()


@pytest.mark.integration
def test_tournament_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "tournaments" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        tables = set(inspect(engine).get_table_names())
        assert {
            "tournaments",
            "tournament_instances",
            "tournament_participants",
            "tournament_audit_events",
        } <= tables
        instance_columns = {
            item["name"] for item in inspect(engine).get_columns("tournament_instances")
        }
        assert {
            "id",
            "tournament_id",
            "status",
            "start_time",
            "end_time",
            "ranking_snapshot_id",
            "created_at",
        } <= instance_columns

        command.downgrade(config, PREVIOUS_REVISION)
        assert "tournaments" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "tournament_audit_events" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_tournament_creation_persists_draft_and_audit(migrated_database: str) -> None:
    tournament_id = _create_definition(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            tournament = session.get(Tournament, tournament_id)
            audits = tuple(
                session.scalars(
                    select(TournamentAuditEvent.event_type).where(
                        TournamentAuditEvent.tournament_id == tournament_id
                    )
                )
            )

        assert tournament is not None
        assert tournament.status == "DRAFT"
        assert tournament.start_time == WINDOW_START
        assert tournament.end_time == WINDOW_END
        assert audits == ("TOURNAMENT_CREATED",)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_open_tournament_allows_one_participant_enrollment(migrated_database: str) -> None:
    tournament_id = _create_definition(migrated_database)
    user_id = _insert_user(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            open_tournament(session, tournament_id=tournament_id, operator=OPERATOR)
        with Session(engine) as session:
            participant = join_tournament(
                session,
                tournament_id=tournament_id,
                user_id=user_id,
                joined_at=WINDOW_START - timedelta(minutes=15),
            )
            participant_id = participant.id
        with Session(engine) as session:
            with pytest.raises(TournamentParticipationError, match="already enrolled"):
                join_tournament(session, tournament_id=tournament_id, user_id=user_id)
        with Session(engine) as session:
            stored = session.get(TournamentParticipant, participant_id)

        assert stored is not None
        assert stored.tournament_id == tournament_id
        assert stored.user_id == user_id
    finally:
        engine.dispose()


@pytest.mark.integration
def test_tournament_lifecycle_binds_only_published_ranking_snapshot(migrated_database: str) -> None:
    tournament_id = _create_definition(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            ranking_snapshot_id = _ranking_snapshot(session)
        with Session(engine) as session:
            open_tournament(session, tournament_id=tournament_id, operator=OPERATOR)
        with Session(engine) as session:
            instance = start_tournament(
                session,
                tournament_id=tournament_id,
                operator=OPERATOR,
                started_at=WINDOW_START,
            )
            instance_id = instance.id
        with Session(engine) as session:
            completed = complete_tournament(
                session,
                tournament_id=tournament_id,
                ranking_snapshot_id=ranking_snapshot_id,
                operator=OPERATOR,
                completed_at=WINDOW_START + timedelta(hours=1),
            )
            assert completed.status == "COMPLETED"
        with Session(engine) as session:
            source = get_tournament_standings_source(session, tournament_instance_id=instance_id)
        with Session(engine) as session:
            close_tournament(session, tournament_id=tournament_id, operator=OPERATOR)
        with Session(engine) as session:
            tournament = session.get(Tournament, tournament_id)
            instance = session.get(TournamentInstance, instance_id)
            audits = tuple(
                session.scalars(
                    select(TournamentAuditEvent.event_type)
                    .where(TournamentAuditEvent.tournament_id == tournament_id)
                    .order_by(TournamentAuditEvent.created_at, TournamentAuditEvent.event_id)
                )
            )

        assert tournament is not None and tournament.status == "CLOSED"
        assert instance is not None and instance.ranking_snapshot_id == ranking_snapshot_id
        assert source.ranking_snapshot_id == ranking_snapshot_id
        assert source.ranking_rule_version == "ranking_aggregation_v1"
        assert audits == (
            "TOURNAMENT_CREATED",
            "TOURNAMENT_OPENED",
            "TOURNAMENT_STARTED",
            "TOURNAMENT_COMPLETED",
            "TOURNAMENT_CLOSED",
        )
        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(text("UPDATE tournament_audit_events SET operator = 'tampered'"))
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_tournament_completion_rejects_unpublished_ranking_snapshot(migrated_database: str) -> None:
    tournament_id = _create_definition(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            ranking_snapshot_id = _ranking_snapshot(session, published=False)
        with Session(engine) as session:
            open_tournament(session, tournament_id=tournament_id, operator=OPERATOR)
        with Session(engine) as session:
            start_tournament(
                session,
                tournament_id=tournament_id,
                operator=OPERATOR,
                started_at=WINDOW_START,
            )
        with Session(engine) as session:
            with pytest.raises(TournamentRankingSnapshotError, match="published ranking snapshot"):
                complete_tournament(
                    session,
                    tournament_id=tournament_id,
                    ranking_snapshot_id=ranking_snapshot_id,
                    operator=OPERATOR,
                    completed_at=WINDOW_START + timedelta(hours=1),
                )
        with Session(engine) as session:
            tournament = session.get(Tournament, tournament_id)
            instance = session.scalar(
                select(TournamentInstance).where(TournamentInstance.tournament_id == tournament_id)
            )

        assert tournament is not None and tournament.status == "RUNNING"
        assert instance is not None and instance.ranking_snapshot_id is None
    finally:
        engine.dispose()


@pytest.mark.integration
def test_invalid_tournament_transition_is_rejected_and_rolled_back(migrated_database: str) -> None:
    tournament_id = _create_definition(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            with pytest.raises(TournamentLifecycleError, match="DRAFT -> RUNNING"):
                start_tournament(
                    session,
                    tournament_id=tournament_id,
                    operator=OPERATOR,
                    started_at=WINDOW_START,
                )
        with Session(engine) as session:
            tournament = session.get(Tournament, tournament_id)
            instances = tuple(
                session.scalars(
                    select(TournamentInstance).where(
                        TournamentInstance.tournament_id == tournament_id
                    )
                )
            )

        assert tournament is not None and tournament.status == "DRAFT"
        assert instances == ()
    finally:
        engine.dispose()
