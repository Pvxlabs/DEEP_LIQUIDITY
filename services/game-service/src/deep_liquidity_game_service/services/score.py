from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    BattlePositionSnapshot,
    BossEvent,
    GameResultEvent,
    GameResultType,
    GameSession,
    GameSessionStatus,
    GameTick,
    PlayerAction,
    RiskEvent,
    ScoreEvent,
    ScoreType,
    SessionScore,
)

SCORE_ENGINE_VERSION = "score_engine_v1"
PERFORMANCE_WEIGHT = Decimal("40")
DECISION_WEIGHT = Decimal("25")
RISK_WEIGHT = Decimal("20")
DISCIPLINE_WEIGHT = Decimal("15")
OUTCOME_WIN_POINTS = Decimal("20")
PROFIT_MAX_POINTS = Decimal("20")
PROFIT_TARGET_RATIO = Decimal("0.10")
RISK_SEVERITY_PENALTIES = {
    "LOW": Decimal("3"),
    "MEDIUM": Decimal("6"),
    "HIGH": Decimal("10"),
}
SCORE_QUANTUM = Decimal("0.0001")


class ScoreCalculationError(ValueError):
    """Raised when a score cannot be derived from a complete verified history."""


class ScoreAlreadyCalculatedError(ScoreCalculationError):
    """Raised when the immutable snapshot for this engine version already exists."""


@dataclass(frozen=True)
class ScoreCalculation:
    session_score: SessionScore
    score_events: tuple[ScoreEvent, ...]


def calculate_session_score(
    session: Session,
    *,
    session_id: UUID,
    version: str = SCORE_ENGINE_VERSION,
) -> ScoreCalculation:
    """Persist a v1 score snapshot from immutable, server-owned records only."""

    game_session = session.scalar(select(GameSession).where(GameSession.id == session_id))
    if game_session is None:
        raise ScoreCalculationError("Game session does not exist.")
    if game_session.status != GameSessionStatus.COMPLETED.value:
        raise ScoreCalculationError("Only completed game sessions can be scored.")

    existing_score = session.scalar(
        select(SessionScore).where(
            SessionScore.session_id == session_id,
            SessionScore.version == version,
        )
    )
    if existing_score is not None:
        raise ScoreAlreadyCalculatedError(
            f"A {version} score snapshot already exists for this game session."
        )

    result_event = session.scalar(
        select(GameResultEvent)
        .where(GameResultEvent.session_id == session_id)
        .with_for_update()
    )
    if result_event is None:
        raise ScoreCalculationError("Completed game session has no immutable result event.")

    actions = list(
        session.scalars(
            select(PlayerAction)
            .where(PlayerAction.session_id == session_id)
            .order_by(PlayerAction.state_revision, PlayerAction.event_id)
        )
    )
    ticks = list(
        session.scalars(
            select(GameTick)
            .where(GameTick.session_id == session_id)
            .order_by(GameTick.tick_number, GameTick.event_id)
        )
    )
    boss_events = list(
        session.scalars(
            select(BossEvent)
            .where(BossEvent.session_id == session_id)
            .order_by(BossEvent.tick_number, BossEvent.event_id)
        )
    )
    position_snapshots = list(
        session.scalars(
            select(BattlePositionSnapshot)
            .where(BattlePositionSnapshot.session_id == session_id)
            .order_by(BattlePositionSnapshot.state_revision, BattlePositionSnapshot.event_id)
        )
    )
    risk_events = list(
        session.scalars(
            select(RiskEvent)
            .where(RiskEvent.session_id == session_id)
            .order_by(RiskEvent.timestamp, RiskEvent.event_id)
        )
    )

    _validate_input_history(
        result_event=result_event,
        actions=actions,
        ticks=ticks,
        boss_events=boss_events,
        position_snapshots=position_snapshots,
        risk_events=risk_events,
    )

    performance_score = _performance_score(result_event, position_snapshots)
    decision_score = _decision_score(result_event, actions, ticks, boss_events)
    risk_score = _risk_score(risk_events)
    discipline_score = _discipline_score(actions)
    total_score = _round_score(
        performance_score + decision_score + risk_score + discipline_score
    )
    provenance = _input_provenance(
        version=version,
        result_event=result_event,
        actions=actions,
        ticks=ticks,
        boss_events=boss_events,
        position_snapshots=position_snapshots,
        risk_events=risk_events,
    )

    component_scores = (
        (ScoreType.PERFORMANCE, performance_score, "verified battle outcome and simulated realized PNL"),
        (ScoreType.DECISION, decision_score, "accepted action timing in verified boss-event windows"),
        (ScoreType.RISK, risk_score, "normalized server-produced risk-event penalties"),
        (ScoreType.DISCIPLINE, discipline_score, "accepted versus rejected server-recorded actions"),
    )
    score_events = tuple(
        ScoreEvent(
            id=uuid4(),
            event_id=uuid4(),
            session_id=session_id,
            score_type=score_type.value,
            points=points,
            reason=reason,
            version=version,
            input_provenance=provenance,
        )
        for score_type, points, reason in component_scores
    )
    session_score = SessionScore(
        id=uuid4(),
        session_id=session_id,
        performance_score=performance_score,
        decision_score=decision_score,
        risk_score=risk_score,
        discipline_score=discipline_score,
        total_score=total_score,
        version=version,
        input_provenance=provenance,
    )
    session.add_all([*score_events, session_score])
    session.flush()
    return ScoreCalculation(session_score=session_score, score_events=score_events)


def _validate_input_history(
    *,
    result_event: GameResultEvent,
    actions: list[PlayerAction],
    ticks: list[GameTick],
    boss_events: list[BossEvent],
    position_snapshots: list[BattlePositionSnapshot],
    risk_events: list[RiskEvent],
) -> None:
    if result_event.result_type not in {
        GameResultType.BATTLE_WIN.value,
        GameResultType.BATTLE_LOSS.value,
    }:
        raise ScoreCalculationError("Unsupported immutable battle result type.")

    result_timestamp = result_event.timestamp
    for action in actions:
        if action.state_revision >= result_event.state_revision or action.timestamp > result_timestamp:
            raise ScoreCalculationError("Player action occurs after the terminal result event.")
        if action.accepted and action.rejected_reason is not None:
            raise ScoreCalculationError("Accepted player action has a rejection reason.")
        if not action.accepted and action.rejected_reason is None:
            raise ScoreCalculationError("Rejected player action lacks a rejection reason.")
    for tick in ticks:
        if tick.state_revision >= result_event.state_revision or tick.timestamp > result_timestamp:
            raise ScoreCalculationError("Game tick occurs after the terminal result event.")
    tick_numbers = {tick.tick_number for tick in ticks}
    for event in boss_events:
        if event.tick_number not in tick_numbers:
            raise ScoreCalculationError("Boss event has no corresponding immutable game tick.")
        if event.created_at > result_timestamp:
            raise ScoreCalculationError("Boss event occurs after the terminal result event.")
    for snapshot in position_snapshots:
        if (
            snapshot.state_revision >= result_event.state_revision
            or snapshot.timestamp > result_timestamp
        ):
            raise ScoreCalculationError("Position snapshot occurs after the terminal result event.")
    for event in risk_events:
        if event.timestamp > result_timestamp:
            raise ScoreCalculationError("Risk event occurs after the terminal result event.")


def _performance_score(
    result_event: GameResultEvent,
    position_snapshots: list[BattlePositionSnapshot],
) -> Decimal:
    outcome_points = (
        OUTCOME_WIN_POINTS
        if result_event.result_type == GameResultType.BATTLE_WIN.value
        else Decimal("0")
    )
    exposure = sum((abs(snapshot.size * snapshot.entry_value) for snapshot in position_snapshots), Decimal())
    realized_pnl = sum((snapshot.realized_pnl for snapshot in position_snapshots), Decimal())
    if exposure <= 0 or realized_pnl <= 0:
        profit_points = Decimal("0")
    else:
        profit_ratio = realized_pnl / exposure
        profit_points = min(PROFIT_MAX_POINTS, (profit_ratio / PROFIT_TARGET_RATIO) * PROFIT_MAX_POINTS)
    return _round_score(min(PERFORMANCE_WEIGHT, outcome_points + profit_points))


def _decision_score(
    result_event: GameResultEvent,
    actions: list[PlayerAction],
    ticks: list[GameTick],
    boss_events: list[BossEvent],
) -> Decimal:
    accepted_actions = [action for action in actions if action.accepted]
    if not accepted_actions:
        return Decimal("0")

    ticks_by_number = {tick.tick_number: tick for tick in ticks}
    tick_numbers = sorted(ticks_by_number)
    response_windows: list[tuple[datetime, datetime]] = []
    contamination_windows: list[tuple[datetime, datetime]] = []
    for event in boss_events:
        source_tick = ticks_by_number[event.tick_number]
        window_end = _next_tick_timestamp(
            tick_numbers=tick_numbers,
            ticks_by_number=ticks_by_number,
            tick_number=event.tick_number,
            fallback=result_event.timestamp,
        )
        if event.event_type == "LIQUIDITY_SPIKE":
            response_windows.append((source_tick.timestamp, window_end))
        if event.event_type == "SIGNAL_CONTAMINATION":
            contamination_windows.append((source_tick.timestamp, window_end))

    timely_actions = sum(
        _within_any_window(action.timestamp, response_windows)
        and not _within_any_window(action.timestamp, contamination_windows)
        for action in accepted_actions
    )
    contaminated_actions = sum(
        _within_any_window(action.timestamp, contamination_windows) for action in accepted_actions
    )
    quality_ratio = max(
        Decimal("0"),
        Decimal(timely_actions - contaminated_actions) / Decimal(len(accepted_actions)),
    )
    return _round_score(DECISION_WEIGHT * quality_ratio)


def _risk_score(risk_events: list[RiskEvent]) -> Decimal:
    penalty = sum(
        (event.value / Decimal("100")) * RISK_SEVERITY_PENALTIES[event.severity]
        for event in risk_events
    )
    return _round_score(max(Decimal("0"), RISK_WEIGHT - min(RISK_WEIGHT, penalty)))


def _discipline_score(actions: list[PlayerAction]) -> Decimal:
    if not actions:
        return DISCIPLINE_WEIGHT
    accepted_count = sum(action.accepted for action in actions)
    return _round_score(DISCIPLINE_WEIGHT * Decimal(accepted_count) / Decimal(len(actions)))


def _next_tick_timestamp(
    *,
    tick_numbers: list[int],
    ticks_by_number: dict[int, GameTick],
    tick_number: int,
    fallback: datetime,
) -> datetime:
    for candidate in tick_numbers:
        if candidate > tick_number:
            return ticks_by_number[candidate].timestamp
    return fallback


def _within_any_window(timestamp: datetime, windows: list[tuple[datetime, datetime]]) -> bool:
    return any(start <= timestamp < end for start, end in windows)


def _input_provenance(
    *,
    version: str,
    result_event: GameResultEvent,
    actions: list[PlayerAction],
    ticks: list[GameTick],
    boss_events: list[BossEvent],
    position_snapshots: list[BattlePositionSnapshot],
    risk_events: list[RiskEvent],
) -> dict[str, Any]:
    inputs = {
        "game_result_events": [_event_record(result_event)],
        "player_actions": [_event_record(action) for action in actions],
        "game_ticks": [_event_record(tick) for tick in ticks],
        "boss_events": [_event_record(event) for event in boss_events],
        "battle_position_snapshots": [_event_record(snapshot) for snapshot in position_snapshots],
        "risk_events": [_event_record(event) for event in risk_events],
    }
    canonical_inputs = json.dumps(inputs, sort_keys=True, separators=(",", ":"), default=_json_default)
    return {
        "score_engine_version": version,
        "input_digest": sha256(canonical_inputs.encode("utf-8")).hexdigest(),
        "input_event_ids": {
            table: [record["event_id"] for record in records]
            for table, records in inputs.items()
        },
    }


def _event_record(event: Any) -> dict[str, Any]:
    record = {
        "event_id": str(event.event_id),
        "timestamp": event.timestamp if hasattr(event, "timestamp") else event.created_at,
    }
    for field in (
        "result_type",
        "state_revision",
        "action_type",
        "accepted",
        "rejected_reason",
        "tick_number",
        "event_type",
        "severity",
        "direction",
        "size",
        "entry_value",
        "exit_value",
        "leverage",
        "realized_pnl",
        "risk_type",
        "value",
    ):
        if hasattr(event, field):
            record[field] = getattr(event, field)
    return record


def _json_default(value: object) -> str:
    if isinstance(value, (datetime, UUID, Decimal)):
        return str(value)
    raise TypeError(f"Unsupported immutable score input value: {type(value)!r}")


def _round_score(value: Decimal) -> Decimal:
    return value.quantize(SCORE_QUANTUM, rounding=ROUND_HALF_UP)
