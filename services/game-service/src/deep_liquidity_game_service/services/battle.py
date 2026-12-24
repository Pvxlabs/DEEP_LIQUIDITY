from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    BattleState,
    BattleStateStatus,
    GameAuditLog,
    GameSession,
    GameSessionStatus,
    PlayerAction,
    PlayerActionType,
)

PLAYER_ACTION_RECORDED = "PLAYER_ACTION_RECORDED"
PLAYER_ACTION_REJECTED = "PLAYER_ACTION_REJECTED"


class BattleStateNotFoundError(LookupError):
    """Raised when a requested session has no battle state."""


class PlayerActionRejectedError(ValueError):
    """Raised when an action cannot be accepted for the current server state."""


def create_active_battle_state(session: Session, *, session_id: UUID) -> BattleState:
    battle_state = BattleState(
        session_id=session_id,
        player_hp=100,
        boss_hp=100,
        state=BattleStateStatus.ACTIVE.value,
        revision=1,
    )
    session.add(battle_state)
    session.flush()
    return battle_state


def get_battle_state_for_user(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> BattleState:
    battle_state = session.scalar(
        select(BattleState)
        .join(GameSession, BattleState.session_id == GameSession.id)
        .where(
            BattleState.session_id == session_id,
            GameSession.user_id == user_id,
        )
    )
    if battle_state is None:
        raise BattleStateNotFoundError("Battle state does not exist.")
    return battle_state


def record_player_action(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
    action_type: PlayerActionType,
) -> PlayerAction:
    """Persist one intent and its matching state revision atomically."""

    with session.begin():
        game_session = session.scalar(
            select(GameSession)
            .where(GameSession.id == session_id, GameSession.user_id == user_id)
            .with_for_update()
        )
        if game_session is None:
            raise BattleStateNotFoundError("Game session does not exist.")
        battle_state = session.scalar(
            select(BattleState)
            .where(BattleState.session_id == session_id)
            .with_for_update()
        )
        if battle_state is None:
            raise BattleStateNotFoundError("Battle state does not exist.")

        next_revision = battle_state.revision + 1
        rejected_reason = _rejection_reason(game_session, battle_state)
        accepted = rejected_reason is None
        event_metadata: dict[str, object] = {"source": "game_action_api"}
        boss_defeated = False
        if accepted:
            if action_type in {PlayerActionType.ASCEND, PlayerActionType.DESCEND}:
                boss_damage = 10
                battle_state.boss_hp = max(0, battle_state.boss_hp - boss_damage)
                event_metadata["boss_damage"] = boss_damage
            elif action_type is PlayerActionType.PROTOCOL:
                boss_damage = 18
                player_heal = 8
                battle_state.boss_hp = max(0, battle_state.boss_hp - boss_damage)
                battle_state.player_hp = min(100, battle_state.player_hp + player_heal)
                event_metadata["boss_damage"] = boss_damage
                event_metadata["player_heal"] = player_heal
            elif action_type is PlayerActionType.EXFIL:
                player_heal = 12
                battle_state.player_hp = min(100, battle_state.player_hp + player_heal)
                event_metadata["player_heal"] = player_heal
            boss_defeated = battle_state.boss_hp <= 0

        action = PlayerAction(
            event_id=uuid4(),
            session_id=session_id,
            action_type=action_type.value,
            price=None,
            timestamp=_utc_now(),
            state_revision=next_revision,
            accepted=accepted,
            rejected_reason=rejected_reason,
            event_metadata=event_metadata,
        )
        session.add(action)
        battle_state.revision = next_revision
        session.add(
            GameAuditLog(
                user_id=user_id,
                event_type=(
                    PLAYER_ACTION_RECORDED if action.accepted else PLAYER_ACTION_REJECTED
                ),
                event_metadata={
                    "session_id": str(session_id),
                    "event_id": str(action.event_id),
                    "action_type": action.action_type,
                    "state_revision": next_revision,
                    "accepted": action.accepted,
                    "rejected_reason": action.rejected_reason,
                },
            )
        )
        session.flush()
    if boss_defeated:
        from .session import complete_game_session

        complete_game_session(
            session,
            session_id=session_id,
            result={"outcome": "victory", "reason": "BOSS_CONTROL_BROKEN"},
        )
    return action


def finish_battle_state(session: Session, *, session_id: UUID) -> BattleState:
    battle_state = session.scalar(
        select(BattleState).where(BattleState.session_id == session_id).with_for_update()
    )
    if battle_state is None:
        raise BattleStateNotFoundError("Battle state does not exist.")
    if battle_state.state != BattleStateStatus.FINISHED.value:
        battle_state.state = BattleStateStatus.FINISHED.value
        battle_state.revision += 1
    return battle_state


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _rejection_reason(game_session: GameSession, battle_state: BattleState) -> str | None:
    if game_session.status != GameSessionStatus.RUNNING.value:
        return "SESSION_NOT_RUNNING"
    if battle_state.state != BattleStateStatus.ACTIVE.value:
        return "BATTLE_STATE_NOT_ACTIVE"
    return None
