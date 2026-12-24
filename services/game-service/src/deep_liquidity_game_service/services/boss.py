from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from deep_liquidity_market.market_state import (
    MarketCondition,
    MarketPressure,
    MarketRegime,
    MarketState,
    MarketTrend,
    MarketVolatility,
)

from ..models import (
    BattleState,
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
MARKET_DRIVEN_SEED_POLICY = "MARKET_STATE_V1"
WARNING_INTERVAL_TICKS = 4
MAX_BOSS_DAMAGE_PER_TICK = 25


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


def compute_boss_damage(
    next_state: BossStateType,
    event_type: BossEventType | None,
    severity: BossEventSeverity | None,
    market_state: MarketState | None,
) -> int:
    """Compute deterministic player HP damage for a boss transition driven by MarketState."""

    if market_state is None or event_type is None or severity is None:
        return 0

    if next_state is BossStateType.WARNING:
        return 3 if market_state.condition is MarketCondition.SHOCK else 0

    if next_state is BossStateType.RECOVERY:
        return 2 if market_state.regime is MarketRegime.CONTAMINATION else 0

    if next_state is not BossStateType.ATTACKING:
        return 0

    damage = 6
    if market_state.condition is MarketCondition.SHOCK:
        damage += 8
    elif market_state.condition is MarketCondition.BREAKOUT:
        damage += 4

    if market_state.volatility is MarketVolatility.HIGH:
        damage += 4
    elif market_state.volatility is MarketVolatility.MEDIUM:
        damage += 2

    if market_state.pressure is MarketPressure.HIGH:
        damage += 3
    elif market_state.pressure is MarketPressure.MEDIUM:
        damage += 1

    if market_state.trend is MarketTrend.DOWN:
        damage += 2

    if market_state.regime is MarketRegime.CONTAMINATION:
        damage += 2
    elif market_state.regime is MarketRegime.EXPANSION:
        damage += 1

    return min(MAX_BOSS_DAMAGE_PER_TICK, damage)


def evaluate_boss_for_tick(
    session: Session,
    *,
    tick: GameTick,
    user_id: UUID,
    market_state: MarketState | None = None,
) -> BossEvent | None:
    """Apply the boss state machine (seedless or MarketState-driven) to one persisted tick."""

    boss_state = session.scalar(
        select(BossState).where(BossState.session_id == tick.session_id).with_for_update()
    )
    if boss_state is None:
        raise BossStateNotFoundError("Boss state does not exist.")

    transition = _determine_transition(boss_state, tick.tick_number, market_state=market_state)
    if transition is None:
        return None

    next_state, event_type, severity = transition
    boss_state.state = next_state.value
    if event_type is None or severity is None:
        return None

    player_damage = compute_boss_damage(next_state, event_type, severity, market_state)
    if player_damage > 0:
        battle_state = session.scalar(
            select(BattleState).where(BattleState.session_id == tick.session_id).with_for_update()
        )
        if battle_state is not None:
            battle_state.player_hp = max(0, battle_state.player_hp - player_damage)

    boss_state.last_event_tick = tick.tick_number
    event_metadata: dict[str, Any] = {
        "boss_state": next_state.value,
        "state_revision": tick.state_revision,
        "seed_policy": MARKET_DRIVEN_SEED_POLICY if market_state is not None else SEED_POLICY,
    }
    if market_state is not None:
        event_metadata["player_damage"] = player_damage
        event_metadata["market_state"] = {
            "symbol": market_state.symbol,
            "trend": market_state.trend.value,
            "volatility": market_state.volatility.value,
            "condition": market_state.condition.value,
            "regime": market_state.regime.value,
            "pressure": market_state.pressure.value,
            "classifier_version": market_state.classifier_version,
        }

    event = BossEvent(
        id=uuid4(),
        event_id=uuid4(),
        session_id=tick.session_id,
        event_type=event_type.value,
        severity=severity.value,
        tick_number=tick.tick_number,
        event_metadata=event_metadata,
    )
    session.add(event)
    audit_metadata: dict[str, Any] = {
        "session_id": str(tick.session_id),
        "event_id": str(event.event_id),
        "type": event.event_type,
        "severity": event.severity,
        "tick_number": tick.tick_number,
        "state_revision": tick.state_revision,
    }
    if market_state is not None:
        audit_metadata["player_damage"] = player_damage
    session.add(
        GameAuditLog(
            user_id=user_id,
            event_type=BOSS_EVENT_CREATED,
            event_metadata=audit_metadata,
        )
    )
    session.flush()
    return event


def _determine_transition(
    boss_state: BossState,
    tick_number: int,
    *,
    market_state: MarketState | None = None,
) -> tuple[BossStateType, BossEventType | None, BossEventSeverity | None] | None:
    current = BossStateType(boss_state.state)

    if market_state is None:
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

    if current is BossStateType.IDLE:
        if market_state.condition is MarketCondition.SHOCK:
            return (
                BossStateType.WARNING,
                BossEventType.LIQUIDITY_SPIKE,
                BossEventSeverity.HIGH,
            )
        if market_state.regime is MarketRegime.CONTAMINATION:
            return (
                BossStateType.WARNING,
                BossEventType.SIGNAL_CONTAMINATION,
                BossEventSeverity.MEDIUM,
            )
        if (
            market_state.condition is MarketCondition.BREAKOUT
            or tick_number % WARNING_INTERVAL_TICKS == 0
        ):
            return (
                BossStateType.WARNING,
                BossEventType.LIQUIDITY_SPIKE,
                BossEventSeverity.MEDIUM,
            )
        return None

    if current is BossStateType.WARNING:
        high_stress = (
            market_state.condition in {MarketCondition.SHOCK, MarketCondition.BREAKOUT}
            or market_state.volatility is MarketVolatility.HIGH
            or market_state.pressure is MarketPressure.HIGH
        )
        severity = BossEventSeverity.HIGH if high_stress else BossEventSeverity.MEDIUM
        if market_state.regime is MarketRegime.CONTAMINATION:
            return (BossStateType.ATTACKING, BossEventType.SIGNAL_CONTAMINATION, severity)
        if market_state.condition is MarketCondition.BREAKOUT:
            return (BossStateType.ATTACKING, BossEventType.LIQUIDITY_SPIKE, severity)
        return (BossStateType.ATTACKING, BossEventType.PRESSURE_WAVE, severity)

    if current is BossStateType.ATTACKING:
        recovery_severity = (
            BossEventSeverity.MEDIUM
            if market_state.regime is MarketRegime.CONTAMINATION
            else BossEventSeverity.LOW
        )
        return (
            BossStateType.RECOVERY,
            BossEventType.SIGNAL_CONTAMINATION,
            recovery_severity,
        )

    if current is BossStateType.RECOVERY:
        return (BossStateType.IDLE, None, None)

    raise ValueError(f"Unsupported boss state: {boss_state.state}")
