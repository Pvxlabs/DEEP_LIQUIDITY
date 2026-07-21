from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    BattlePositionSnapshot,
    BattleState,
    BattleStateStatus,
    GameAuditLog,
    GameSession,
    GameSessionStatus,
    PositionDirection,
    RiskEvent,
    RiskSeverity,
)

BATTLE_POSITION_SNAPSHOT_RECORDED = "BATTLE_POSITION_SNAPSHOT_RECORDED"
RISK_EVENT_RECORDED = "RISK_EVENT_RECORDED"


class ScoringInputRejectedError(ValueError):
    """Raised when a server-side scoring input is outside the running session lifecycle."""


def record_battle_position_snapshot(
    session: Session,
    *,
    session_id: UUID,
    direction: PositionDirection,
    size: Decimal,
    entry_value: Decimal,
    exit_value: Decimal,
    leverage: Decimal,
    realized_pnl: Decimal,
) -> BattlePositionSnapshot:
    """Record one trusted simulated position state and its ordered state revision."""

    with session.begin():
        game_session, battle_state = _get_active_session_state(session, session_id=session_id)
        next_revision = battle_state.revision + 1
        snapshot = BattlePositionSnapshot(
            id=uuid4(),
            event_id=uuid4(),
            session_id=session_id,
            direction=direction.value,
            size=size,
            entry_value=entry_value,
            exit_value=exit_value,
            leverage=leverage,
            realized_pnl=realized_pnl,
            state_revision=next_revision,
        )
        session.add(snapshot)
        battle_state.revision = next_revision
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=BATTLE_POSITION_SNAPSHOT_RECORDED,
                event_metadata={
                    "session_id": str(session_id),
                    "event_id": str(snapshot.event_id),
                    "state_revision": next_revision,
                },
            )
        )
        session.flush()
    return snapshot


def record_risk_event(
    session: Session,
    *,
    session_id: UUID,
    risk_type: str,
    severity: RiskSeverity,
    value: Decimal,
    metadata: dict[str, object] | None = None,
) -> RiskEvent:
    """Record a trusted normalized game-risk event for later score calculation."""

    with session.begin():
        game_session, _battle_state = _get_active_session_state(session, session_id=session_id)
        event = RiskEvent(
            id=uuid4(),
            event_id=uuid4(),
            session_id=session_id,
            risk_type=risk_type,
            severity=severity.value,
            value=value,
            event_metadata=metadata or {},
        )
        session.add(event)
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=RISK_EVENT_RECORDED,
                event_metadata={
                    "session_id": str(session_id),
                    "event_id": str(event.event_id),
                    "risk_type": event.risk_type,
                    "severity": event.severity,
                    "value": str(event.value),
                },
            )
        )
        session.flush()
    return event


def _get_active_session_state(
    session: Session,
    *,
    session_id: UUID,
) -> tuple[GameSession, BattleState]:
    game_session = session.scalar(
        select(GameSession).where(GameSession.id == session_id).with_for_update()
    )
    if game_session is None:
        raise ScoringInputRejectedError("Game session does not exist.")
    if game_session.status != GameSessionStatus.RUNNING.value:
        raise ScoringInputRejectedError("Game session is not accepting scoring inputs.")
    battle_state = session.scalar(
        select(BattleState).where(BattleState.session_id == session_id).with_for_update()
    )
    if battle_state is None or battle_state.state != BattleStateStatus.ACTIVE.value:
        raise ScoringInputRejectedError("Battle state is not accepting scoring inputs.")
    return game_session, battle_state
