from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

import pytest
from pydantic import ValidationError

from deep_liquidity_ranking import (
    GameResultType,
    RankingAggregationError,
    RankingPeriod,
    VerifiedSessionScore,
    aggregate_ranking,
)


DAY = datetime(2026, 7, 21, 12, tzinfo=UTC)
SCORE_ENGINE_VERSION = "score_engine_v1"


def _score(
    *,
    user_number: int,
    session_number: int,
    total_score: str = "10",
    timestamp: datetime = DAY,
) -> VerifiedSessionScore:
    session_id = UUID(int=session_number)
    return VerifiedSessionScore(
        session_id=session_id,
        user_id=UUID(int=user_number),
        result_event_id=UUID(int=10_000 + session_number),
        result_type=GameResultType.BATTLE_WIN,
        membership_timestamp=timestamp,
        total_score=Decimal(total_score),
        score_engine_version=SCORE_ENGINE_VERSION,
        provenance_digest=sha256(str(session_id).encode("utf-8")).hexdigest(),
    )


def _scores_for_user(
    user_number: int,
    scores: list[str],
    *,
    start_session: int,
) -> list[VerifiedSessionScore]:
    return [
        _score(
            user_number=user_number,
            session_number=start_session + offset,
            total_score=score,
        )
        for offset, score in enumerate(scores)
    ]


def test_aggregation_is_deterministic_and_requires_ten_completed_sessions() -> None:
    contributions = [
        *_scores_for_user(1, ["10"] * 10, start_session=1),
        *_scores_for_user(2, ["15"] * 10, start_session=101),
        *_scores_for_user(3, ["99"] * 9, start_session=201),
    ]
    period = RankingPeriod.daily(DAY)

    first = aggregate_ranking(
        contributions,
        period=period,
        score_engine_version=SCORE_ENGINE_VERSION,
    )
    second = aggregate_ranking(
        reversed(contributions),
        period=period,
        score_engine_version=SCORE_ENGINE_VERSION,
    )

    assert first == second
    assert first.input_session_count == 29
    assert [(entry.user_id.int, entry.total_score, entry.games_played) for entry in first.entries] == [
        (2, Decimal("150"), 10),
        (1, Decimal("100"), 10),
    ]


def test_tie_breaking_uses_best_score_games_played_then_user_id() -> None:
    contributions = [
        *_scores_for_user(4, ["20", *(["10"] * 8), "0"], start_session=1),
        *_scores_for_user(3, ["20", *(["10"] * 8), "0"], start_session=101),
        *_scores_for_user(2, ["20", *(["10"] * 8), "0", "0"], start_session=201),
        *_scores_for_user(1, ["10"] * 10, start_session=301),
    ]

    result = aggregate_ranking(
        contributions,
        period=RankingPeriod.daily(DAY),
        score_engine_version=SCORE_ENGINE_VERSION,
    )

    assert [entry.user_id.int for entry in result.entries] == [3, 4, 2, 1]
    assert [entry.rank for entry in result.entries] == [1, 2, 3, 4]


def test_period_factories_follow_utc_calendar_and_iso_week_rules() -> None:
    daily = RankingPeriod.daily(datetime(2026, 7, 22, 1, tzinfo=UTC))
    weekly = RankingPeriod.weekly(datetime(2025, 12, 31, 23, tzinfo=UTC))
    season = RankingPeriod.season(
        key="season-2026-q3",
        start_time=datetime(2026, 7, 1, tzinfo=UTC),
        end_time=datetime(2026, 10, 1, tzinfo=UTC),
    )

    assert (daily.key, daily.start_time, daily.end_time) == (
        "2026-07-22",
        datetime(2026, 7, 22, tzinfo=UTC),
        datetime(2026, 7, 23, tzinfo=UTC),
    )
    assert weekly.key == "2026-W01"
    assert weekly.start_time == datetime(2025, 12, 29, tzinfo=UTC)
    assert season.contains(datetime(2026, 9, 30, 23, 59, 59, tzinfo=UTC))
    assert not season.contains(datetime(2026, 10, 1, tzinfo=UTC))


@pytest.mark.parametrize(
    ("contributions", "expected_message"),
    [
        (
            [
                _score(user_number=1, session_number=1),
                _score(user_number=1, session_number=1),
            ],
            "duplicate game session",
        ),
        (
            [
                _score(
                    user_number=1,
                    session_number=1,
                    timestamp=DAY + timedelta(days=1),
                )
            ],
            "outside the requested ranking period",
        ),
    ],
)
def test_aggregation_rejects_non_rebuildable_inputs(
    contributions: list[VerifiedSessionScore],
    expected_message: str,
) -> None:
    with pytest.raises(RankingAggregationError, match=expected_message):
        aggregate_ranking(
            contributions,
            period=RankingPeriod.daily(DAY),
            score_engine_version=SCORE_ENGINE_VERSION,
        )


def test_aggregation_rejects_score_engine_version_mismatch() -> None:
    contribution = _score(user_number=1, session_number=1).model_copy(
        update={"score_engine_version": "score_engine_v2"}
    )

    with pytest.raises(RankingAggregationError, match="requested score engine version"):
        aggregate_ranking(
            [contribution],
            period=RankingPeriod.daily(DAY),
            score_engine_version=SCORE_ENGINE_VERSION,
        )


def test_contract_rejects_client_fields_and_naive_membership_timestamps() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        VerifiedSessionScore(
            session_id=UUID(int=1),
            user_id=UUID(int=1),
            result_event_id=UUID(int=10_001),
            result_type=GameResultType.BATTLE_WIN,
            membership_timestamp=DAY,
            total_score=Decimal("10"),
            score_engine_version=SCORE_ENGINE_VERSION,
            provenance_digest=sha256(b"score").hexdigest(),
            client_score=Decimal("999"),
        )

    with pytest.raises(ValidationError, match="UTC offset"):
        VerifiedSessionScore(
            session_id=UUID(int=1),
            user_id=UUID(int=1),
            result_event_id=UUID(int=10_001),
            result_type=GameResultType.BATTLE_WIN,
            membership_timestamp=datetime(2026, 7, 21, 12),
            total_score=Decimal("10"),
            score_engine_version=SCORE_ENGINE_VERSION,
            provenance_digest=sha256(b"score").hexdigest(),
        )
