from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from deep_liquidity_ranking import RankingPeriod, VerifiedSessionScore


class VerifiedScoreSource(Protocol):
    """Read boundary for immutable completed-game contributions."""

    def load(
        self,
        *,
        period: RankingPeriod,
        score_engine_version: str,
    ) -> Iterable[VerifiedSessionScore]: ...


class PostgresVerifiedScoreSource:
    """Read-only adapter over the Game-to-Ranking persistence contract.

    The adapter imports neither Game Service code nor mutable game fields. It
    accepts only a completed session with a terminal result event and matching
    Score Engine provenance.
    """

    _QUERY = text(
        """
        SELECT
            game_sessions.id AS session_id,
            game_sessions.user_id AS user_id,
            game_result_events.event_id AS result_event_id,
            game_result_events.result_type AS result_type,
            game_result_events.timestamp AS membership_timestamp,
            session_scores.total_score AS total_score,
            session_scores.version AS score_engine_version,
            session_scores.input_provenance ->> 'input_digest' AS provenance_digest
        FROM game_sessions
        JOIN game_result_events ON game_result_events.session_id = game_sessions.id
        JOIN session_scores ON session_scores.session_id = game_sessions.id
        WHERE game_sessions.status = 'COMPLETED'
          AND game_result_events.result_type IN ('BATTLE_WIN', 'BATTLE_LOSS')
          AND game_result_events.timestamp >= :period_start_time
          AND game_result_events.timestamp < :period_end_time
          AND session_scores.version = :score_engine_version
          AND session_scores.input_provenance ->> 'score_engine_version' = :score_engine_version
        ORDER BY game_result_events.timestamp, game_result_events.event_id
        """
    )

    def __init__(self, session: Session) -> None:
        self._session = session

    def load(
        self,
        *,
        period: RankingPeriod,
        score_engine_version: str,
    ) -> tuple[VerifiedSessionScore, ...]:
        records = self._session.execute(
            self._QUERY,
            {
                "period_start_time": period.start_time,
                "period_end_time": period.end_time,
                "score_engine_version": score_engine_version,
            },
        ).mappings()
        return tuple(VerifiedSessionScore.model_validate(dict(record)) for record in records)
