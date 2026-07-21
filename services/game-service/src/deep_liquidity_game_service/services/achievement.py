from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AchievementCode,
    AchievementDefinition,
    AchievementUnlockEvent,
    GameSession,
    UserAchievement,
)
from .replay import ReplayError, ReplayReconstruction, load_replay
from .score import DISCIPLINE_WEIGHT, SCORE_ENGINE_VERSION

ACHIEVEMENT_ENGINE_VERSION = "achievement_engine_v1"
ACHIEVEMENT_UNLOCKED = "ACHIEVEMENT_UNLOCKED"


class AchievementEvaluationError(ValueError):
    """Raised when achievement eligibility cannot be verified from replay evidence."""


@dataclass(frozen=True)
class AchievementAward:
    code: str
    achievement_id: UUID
    event_id: UUID
    source_event_id: UUID


def evaluate_session_achievements(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> tuple[AchievementAward, ...]:
    """Award eligible v1 badges from a complete, deterministic replay only.

    Definition rows are locked in a stable order. This keeps concurrent terminal
    session processing idempotent without accepting client-provided award claims.
    """

    game_session = session.scalar(select(GameSession).where(GameSession.id == session_id))
    if game_session is None or game_session.user_id != user_id:
        raise AchievementEvaluationError("Game session does not belong to the achievement user.")
    try:
        replay = load_replay(session, session_id=session_id)
    except ReplayError as error:
        raise AchievementEvaluationError("Achievement source history is not replay-verified.") from error

    definitions = _locked_definitions(session)
    source_events = _eligible_source_events(replay)
    awards: list[AchievementAward] = []
    for code in AchievementCode:
        source_event_id = source_events.get(code)
        if source_event_id is None:
            continue
        definition = definitions[code]
        if session.scalar(
            select(UserAchievement.id).where(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == definition.id,
            )
        ) is not None:
            continue

        unlock_event = AchievementUnlockEvent(
            event_id=uuid4(),
            user_id=user_id,
            achievement_id=definition.id,
            source_event_id=source_event_id,
        )
        award = UserAchievement(
            id=uuid4(),
            user_id=user_id,
            achievement_id=definition.id,
            session_id=session_id,
            event_id=unlock_event.event_id,
        )
        session.add_all((unlock_event, award))
        session.flush()
        awards.append(
            AchievementAward(
                code=code.value,
                achievement_id=definition.id,
                event_id=unlock_event.event_id,
                source_event_id=source_event_id,
            )
        )
    return tuple(awards)


def _locked_definitions(session: Session) -> dict[AchievementCode, AchievementDefinition]:
    definitions = list(
        session.scalars(
            select(AchievementDefinition)
            .where(
                AchievementDefinition.version == ACHIEVEMENT_ENGINE_VERSION,
                AchievementDefinition.code.in_([code.value for code in AchievementCode]),
            )
            .order_by(AchievementDefinition.code)
            .with_for_update()
        )
    )
    by_code = {AchievementCode(definition.code): definition for definition in definitions}
    missing = [code.value for code in AchievementCode if code not in by_code]
    if missing:
        raise AchievementEvaluationError(
            f"Achievement definition migration is incomplete: {', '.join(missing)}."
        )
    return by_code


def _eligible_source_events(replay: ReplayReconstruction) -> dict[AchievementCode, UUID]:
    terminal_result = _single_event(replay, "GAME_RESULT")
    if terminal_result is None:
        raise AchievementEvaluationError("Replay does not contain one terminal result event.")

    sources: dict[AchievementCode, UUID] = {
        AchievementCode.FIRST_BREACH: terminal_result.event_id,
    }
    is_win = terminal_result.payload.get("result_type") == "BATTLE_WIN"
    if is_win:
        sources[AchievementCode.FIRST_WIN] = terminal_result.event_id

    pressure_wave = next(
        (
            event
            for event in replay.events
            if event.event_type == "BOSS_EVENT" and event.payload.get("type") == "PRESSURE_WAVE"
        ),
        None,
    )
    if is_win and pressure_wave is not None:
        sources[AchievementCode.BOSS_HUNTER] = pressure_wave.event_id

    actions = [event for event in replay.events if event.event_type == "PLAYER_ACTION"]
    discipline_score = next(
        (
            event
            for event in replay.events
            if event.event_type == "SCORE"
            and event.payload.get("score_type") == "DISCIPLINE"
            and event.payload.get("version") == SCORE_ENGINE_VERSION
            and Decimal(str(event.payload.get("points"))) == DISCIPLINE_WEIGHT
        ),
        None,
    )
    if (
        actions
        and all(event.payload.get("accepted") is True for event in actions)
        and discipline_score is not None
    ):
        sources[AchievementCode.DISCIPLINED_TRADER] = discipline_score.event_id
    return sources


def _single_event(replay: ReplayReconstruction, event_type: str):
    events = [event for event in replay.events if event.event_type == event_type]
    if len(events) == 1:
        return events[0]
    return None
