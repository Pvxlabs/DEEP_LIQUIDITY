from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    BossEvent,
    BossEventSeverity,
    BossEventType,
    BossState,
    BossStateType,
    GameAuditLog,
    GameTick,
)

BOSS_EVENT_CREATED = "BOSS_EVENT_CREATED"
SEED_POLICY = "NONE"
WARNING_INTERVAL_TICKS = 4


class BossStateNotFoundError(LookupError):
    """Raised when a running session is missing its boss-state initialization."""


def create_initial_boss_state(session: Session, *, session_id: UUID) -> BossState:
    boss_state = BossState(
        session_id=session_id,
        state=BossStateType.IDLE.value,
        last_event_tick=None,
    )
    session.add(boss_state)
    session.flush()
    return boss_state


def evaluate_boss_for_tick(
    session: Session,
    *,
    tick: GameTick,
    user_id: UUID,
) -> BossEvent | None:
    """Apply the seedless boss state machine to one persisted server tick."""

    boss_state = session.scalar(
        select(BossState).where(BossState.session_id == tick.session_id).with_for_update()
    )
    if boss_state is None:
        raise BossStateNotFoundError("Boss state does not exist.")

    transition = _determine_transition(boss_state, tick.tick_number)
    if transition is None:
        return None

    next_state, event_type, severity = transition
    boss_state.state = next_state.value
    if event_type is None or severity is None:
        return None

    boss_state.last_event_tick = tick.tick_number
    event = BossEvent(
        id=uuid4(),
        event_id=uuid4(),
        session_id=tick.session_id,
        event_type=event_type.value,
        severity=severity.value,
        tick_number=tick.tick_number,
        event_metadata={
            "boss_state": next_state.value,
            "state_revision": tick.state_revision,
            "seed_policy": SEED_POLICY,
        },
    )
    session.add(event)
    session.add(
        GameAuditLog(
            user_id=user_id,
            event_type=BOSS_EVENT_CREATED,
            event_metadata={
                "session_id": str(tick.session_id),
                "event_id": str(event.event_id),
                "type": event.event_type,
                "severity": event.severity,
                "tick_number": tick.tick_number,
                "state_revision": tick.state_revision,
            },
        )
    )
    session.flush()
    return event


def _determine_transition(
    boss_state: BossState,
    tick_number: int,
) -> tuple[BossStateType, BossEventType | None, BossEventSeverity | None] | None:
    current = BossStateType(boss_state.state)
    if current is BossStateType.IDLE:
        if tick_number % WARNING_INTERVAL_TICKS == 0:
            return (
                BossStateType.WARNING,
                BossEventType.LIQUIDITY_SPIKE,
                BossEventSeverity.MEDIUM,
            )
        return None
    if current is BossStateType.WARNING:
        return (
            BossStateType.ATTACKING,
            BossEventType.PRESSURE_WAVE,
            BossEventSeverity.HIGH,
        )
    if current is BossStateType.ATTACKING:
        return (
            BossStateType.RECOVERY,
            BossEventType.SIGNAL_CONTAMINATION,
            BossEventSeverity.LOW,
        )
    if current is BossStateType.RECOVERY:
        return (BossStateType.IDLE, None, None)
    raise ValueError(f"Unsupported boss state: {boss_state.state}")
