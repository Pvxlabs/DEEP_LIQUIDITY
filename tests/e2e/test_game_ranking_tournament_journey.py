from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_game_service.models import (
    AchievementUnlockEvent,
    BattleState,
    BossEvent,
    GameResultEvent,
    GameSession,
    GameTick,
    ScoreEvent,
    SessionScore,
    UserAchievement,
)
from deep_liquidity_game_service.services import load_replay
from deep_liquidity_ranking import RankingPeriod
from deep_liquidity_ranking_service.models import (
    RankingEntry,
    RankingSnapshot,
    Tournament,
    TournamentInstance,
)
from deep_liquidity_ranking_service.services import (
    complete_tournament,
    compute_and_persist,
    create_tournament,
    get_tournament_standings_source,
    join_tournament,
    load_persisted_projection,
    open_tournament,
    publish_snapshot,
    start_tournament,
)

from fixtures import (
    InMemoryLeaderboardCache,
    complete_game_journey,
    register_identity,
)


RANKING_OPERATOR = "dlq084-e2e-ranking"
TOURNAMENT_OPERATOR = "dlq084-e2e-tournament"


def test_game_ranking_tournament_journey(
    auth_client,
    e2e_engine: Engine,
) -> None:
    identity = register_identity(auth_client, label="game")

    full_game = complete_game_journey(e2e_engine, user_id=identity.user_id, full_battle=True)
    additional_games = tuple(
        complete_game_journey(e2e_engine, user_id=identity.user_id, full_battle=False)
        for _ in range(9)
    )

    with Session(e2e_engine) as database_session:
        game_session = database_session.get(GameSession, full_game.session_id)
        battle = database_session.scalar(
            select(BattleState).where(BattleState.session_id == full_game.session_id)
        )
        ticks = tuple(
            database_session.scalars(
                select(GameTick)
                .where(GameTick.session_id == full_game.session_id)
                .order_by(GameTick.tick_number)
            )
        )
        boss_events = tuple(
            database_session.scalars(
                select(BossEvent)
                .where(BossEvent.session_id == full_game.session_id)
                .order_by(BossEvent.tick_number)
            )
        )
        score_events = tuple(
            database_session.scalars(
                select(ScoreEvent)
                .where(ScoreEvent.session_id == full_game.session_id)
                .order_by(ScoreEvent.score_type)
            )
        )
        score = database_session.scalar(
            select(SessionScore).where(SessionScore.session_id == full_game.session_id)
        )
        result = database_session.scalar(
            select(GameResultEvent).where(GameResultEvent.session_id == full_game.session_id)
        )
        first_replay = load_replay(database_session, session_id=full_game.session_id)
    with Session(e2e_engine) as database_session:
        second_replay = load_replay(database_session, session_id=full_game.session_id)
        achievements = tuple(
            database_session.scalars(
                select(UserAchievement).where(UserAchievement.user_id == identity.user_id)
            )
        )
        achievement_evidence = tuple(
            database_session.scalars(
                select(AchievementUnlockEvent).where(AchievementUnlockEvent.user_id == identity.user_id)
            )
        )

    assert game_session is not None and game_session.status == "COMPLETED"
    assert battle is not None and battle.state == "FINISHED"
    assert [tick.tick_number for tick in ticks] == [1, 2, 3, 4, 5]
    assert [event.event_type for event in boss_events] == ["LIQUIDITY_SPIKE", "PRESSURE_WAVE"]
    assert [event.score_type for event in score_events] == [
        "DECISION",
        "DISCIPLINE",
        "PERFORMANCE",
        "RISK",
    ]
    assert result is not None and result.event_id == full_game.result_event_id
    assert score is not None and score.total_score == full_game.total_score
    assert score.input_provenance["input_digest"] == full_game.score_input_digest
    assert len(full_game.score_input_digest) == 64
    assert first_replay.timeline_digest == second_replay.timeline_digest == full_game.replay_digest
    assert tuple(event.event_id for event in first_replay.events) == full_game.replay_event_ids
    assert len(achievements) == len(achievement_evidence) == 4
    achievement_event_ids = {award.event_id for award in achievements}
    source_event_ids = {event.source_event_id for event in achievement_evidence}
    assert achievement_event_ids == {event.event_id for event in achievement_evidence}
    assert achievement_event_ids.isdisjoint(source_event_ids)

    period = RankingPeriod.daily(full_game.completed_at)
    with Session(e2e_engine) as database_session:
        first_ranking = compute_and_persist(
            database_session,
            period=period,
            score_engine_version="score_engine_v1",
            operator=RANKING_OPERATOR,
            computed_at=full_game.completed_at + timedelta(minutes=1),
        )
    cache = InMemoryLeaderboardCache()
    with Session(e2e_engine) as database_session:
        published = publish_snapshot(
            database_session,
            cache,
            snapshot_id=first_ranking.snapshot.id,
            operator=RANKING_OPERATOR,
        )
        persisted_projection = load_persisted_projection(
            database_session,
            snapshot_id=first_ranking.snapshot.id,
        )
    with Session(e2e_engine) as database_session:
        second_ranking = compute_and_persist(
            database_session,
            period=period,
            score_engine_version="score_engine_v1",
            operator=RANKING_OPERATOR,
            computed_at=full_game.completed_at + timedelta(minutes=2),
        )
        ranking_entries = tuple(
            database_session.scalars(
                select(RankingEntry)
                .where(RankingEntry.snapshot_id == first_ranking.snapshot.id)
                .order_by(RankingEntry.rank)
            )
        )

    expected_total = sum((game.total_score for game in (full_game, *additional_games)), Decimal())
    assert first_ranking.created is True
    assert second_ranking.created is False
    assert first_ranking.snapshot.id == second_ranking.snapshot.id
    assert first_ranking.snapshot.source_digest == second_ranking.snapshot.source_digest
    assert [(entry.rank, entry.user_id, entry.total_score, entry.games_played) for entry in ranking_entries] == [
        (1, identity.user_id, expected_total, 10)
    ]
    assert cache.get_active_projection(period_type=period.kind.value, period_key=period.key) == published
    assert published.as_json() == persisted_projection.as_json()

    tournament_start = period.start_time + timedelta(hours=20)
    tournament_end = tournament_start + timedelta(hours=2)
    with Session(e2e_engine) as database_session:
        tournament = create_tournament(
            database_session,
            name="DLQ-084 Regression Cup",
            description="Local persisted-state E2E lifecycle verification.",
            rule_version="tournament_v1",
            start_time=tournament_start,
            end_time=tournament_end,
            operator=TOURNAMENT_OPERATOR,
        )
        tournament_id = tournament.id
    with Session(e2e_engine) as database_session:
        open_tournament(database_session, tournament_id=tournament_id, operator=TOURNAMENT_OPERATOR)
    with Session(e2e_engine) as database_session:
        join_tournament(
            database_session,
            tournament_id=tournament_id,
            user_id=identity.user_id,
            joined_at=tournament_start - timedelta(minutes=5),
        )
    with Session(e2e_engine) as database_session:
        running = start_tournament(
            database_session,
            tournament_id=tournament_id,
            operator=TOURNAMENT_OPERATOR,
            started_at=tournament_start,
        )
        instance_id = running.id
    with Session(e2e_engine) as database_session:
        complete_tournament(
            database_session,
            tournament_id=tournament_id,
            ranking_snapshot_id=first_ranking.snapshot.id,
            operator=TOURNAMENT_OPERATOR,
            completed_at=tournament_start + timedelta(hours=1),
        )
        standings = get_tournament_standings_source(
            database_session,
            tournament_instance_id=instance_id,
        )
    with Session(e2e_engine) as database_session:
        stored_tournament = database_session.get(Tournament, tournament_id)
        stored_instance = database_session.get(TournamentInstance, instance_id)

    assert stored_tournament is not None and stored_tournament.status == "COMPLETED"
    assert stored_instance is not None and stored_instance.ranking_snapshot_id == first_ranking.snapshot.id
    assert standings.ranking_snapshot_id == first_ranking.snapshot.id

    with pytest.raises(DBAPIError, match="immutable"):
        with e2e_engine.begin() as connection:
            connection.execute(
                text("UPDATE ranking_snapshots SET source_digest = source_digest WHERE id = :id"),
                {"id": str(first_ranking.snapshot.id)},
            )
    with Session(e2e_engine) as database_session:
        snapshot = database_session.get(RankingSnapshot, first_ranking.snapshot.id)
    assert snapshot is not None and snapshot.source_digest == first_ranking.snapshot.source_digest
