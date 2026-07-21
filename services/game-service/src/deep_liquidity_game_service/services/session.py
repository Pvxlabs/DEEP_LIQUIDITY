from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import GameAuditLog, GameResultEvent, GameResultType, GameSession, GameSessionStatus
from ..schemas import CreateGameSessionRequest
from .achievement import (
    ACHIEVEMENT_UNLOCKED,
    AchievementEvaluationError,
    evaluate_session_achievements,
)
from .battle import create_active_battle_state, finish_battle_state
from .boss import create_initial_boss_state
from .score import SCORE_ENGINE_VERSION, ScoreCalculationError, calculate_session_score

GAME_SESSION_CREATED = "GAME_SESSION_CREATED"
GAME_SESSION_COMPLETED = "GAME_SESSION_COMPLETED"
GAME_SESSION_FAILED = "GAME_SESSION_FAILED"
SCORE_CALCULATED = "SCORE_CALCULATED"


class GameSessionNotFoundError(LookupError):
    """Raised when a session is absent or inaccessible to the requesting user."""


class InvalidGameSessionTransitionError(ValueError):
    """Raised when an attempted lifecycle transition is not allowed."""


class InvalidGameSessionResultError(ValueError):
    """Raised when the private lifecycle caller does not provide a battle outcome."""


def create_game_session(
    session: Session,
    *,
    user_id: UUID,
    request: CreateGameSessionRequest,
) -> GameSession:
    with session.begin():
        game_session = GameSession(
            user_id=user_id,
            symbol=request.symbol,
            mode=request.mode,
            status=GameSessionStatus.CREATED.value,
            start_time=_utc_now(),
        )
        session.add(game_session)
        session.flush()
        session.add(
            GameAuditLog(
                user_id=user_id,
                event_type=GAME_SESSION_CREATED,
                event_metadata={
                    "session_id": str(game_session.id),
                    "symbol": game_session.symbol,
                    "mode": game_session.mode,
                },
            )
        )
        _transition(game_session, GameSessionStatus.RUNNING)
        create_active_battle_state(session, session_id=game_session.id)
        create_initial_boss_state(session, session_id=game_session.id)
    return game_session


def get_game_session_for_user(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> GameSession:
    game_session = session.scalar(
        select(GameSession).where(
            GameSession.id == session_id,
            GameSession.user_id == user_id,
        )
    )
    if game_session is None:
        raise GameSessionNotFoundError("Game session does not exist.")
    return game_session


def start_game_session(session: Session, *, session_id: UUID) -> GameSession:
    with session.begin():
        game_session = _get_internal_game_session(session, session_id)
        _transition(game_session, GameSessionStatus.RUNNING)
        create_active_battle_state(session, session_id=game_session.id)
        create_initial_boss_state(session, session_id=game_session.id)
    return game_session


def complete_game_session(
    session: Session,
    *,
    session_id: UUID,
    result: dict[str, Any],
) -> GameSession:
    result_type = _result_type(result)
    with session.begin():
        game_session = _get_internal_game_session(session, session_id)
        _transition(game_session, GameSessionStatus.COMPLETED)
        completed_at = _utc_now()
        game_session.end_time = completed_at
        game_session.result = result
        battle_state = finish_battle_state(session, session_id=session_id)
        result_event = GameResultEvent(
            id=uuid4(),
            event_id=uuid4(),
            session_id=session_id,
            result_type=result_type.value,
            state_revision=battle_state.revision,
            timestamp=completed_at,
            event_metadata={
                "source": "internal_game_session_complete",
                "result": result,
            },
        )
        session.add(result_event)
        session.flush()
        try:
            score_calculation = calculate_session_score(session, session_id=session_id)
        except ScoreCalculationError as error:
            raise InvalidGameSessionResultError(str(error)) from None
        try:
            achievement_awards = evaluate_session_achievements(
                session,
                session_id=session_id,
                user_id=game_session.user_id,
            )
        except AchievementEvaluationError as error:
            raise InvalidGameSessionResultError(str(error)) from None
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=GAME_SESSION_COMPLETED,
                event_metadata={
                    "session_id": str(game_session.id),
                    "state_revision": battle_state.revision,
                    "result_event_id": str(result_event.event_id),
                },
            )
        )
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=SCORE_CALCULATED,
                event_metadata={
                    "session_id": str(game_session.id),
                    "version": SCORE_ENGINE_VERSION,
                    "total_score": str(score_calculation.session_score.total_score),
                    "input_digest": score_calculation.session_score.input_provenance[
                        "input_digest"
                    ],
                },
            )
        )
        session.add_all(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=ACHIEVEMENT_UNLOCKED,
                event_metadata={
                    "session_id": str(game_session.id),
                    "achievement_code": award.code,
                    "achievement_id": str(award.achievement_id),
                    "event_id": str(award.event_id),
                    "source_event_id": str(award.source_event_id),
                },
            )
            for award in achievement_awards
        )
    return game_session


def fail_game_session(session: Session, *, session_id: UUID, reason: str) -> GameSession:
    with session.begin():
        game_session = _get_internal_game_session(session, session_id)
        _transition(game_session, GameSessionStatus.FAILED)
        game_session.end_time = _utc_now()
        game_session.result = {"reason": reason}
        battle_state = finish_battle_state(session, session_id=session_id)
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=GAME_SESSION_FAILED,
                event_metadata={
                    "session_id": str(game_session.id),
                    "reason": reason,
                    "state_revision": battle_state.revision,
                },
            )
        )
    return game_session


def _get_internal_game_session(session: Session, session_id: UUID) -> GameSession:
    game_session = session.scalar(
        select(GameSession).where(GameSession.id == session_id).with_for_update()
    )
    if game_session is None:
        raise GameSessionNotFoundError("Game session does not exist.")
    return game_session


def _transition(game_session: GameSession, target: GameSessionStatus) -> None:
    allowed_targets = {
        GameSessionStatus.CREATED: {GameSessionStatus.RUNNING},
        GameSessionStatus.RUNNING: {GameSessionStatus.COMPLETED, GameSessionStatus.FAILED},
        GameSessionStatus.COMPLETED: set(),
        GameSessionStatus.FAILED: set(),
    }
    current = GameSessionStatus(game_session.status)
    if target not in allowed_targets[current]:
        raise InvalidGameSessionTransitionError(
            f"Cannot transition from {current.value} to {target.value}."
        )
    game_session.status = target.value


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _result_type(result: dict[str, Any]) -> GameResultType:
    outcome = result.get("outcome")
    if not isinstance(outcome, str):
        raise InvalidGameSessionResultError("Completed game result requires an outcome.")
    normalized_outcome = outcome.strip().lower()
    if normalized_outcome in {"victory", "win"}:
        return GameResultType.BATTLE_WIN
    if normalized_outcome in {"loss", "defeat"}:
        return GameResultType.BATTLE_LOSS
    raise InvalidGameSessionResultError("Completed game result outcome must be victory or loss.")
