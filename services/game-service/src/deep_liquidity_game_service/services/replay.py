from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..models import (
    BossEvent,
    GameAuditLog,
    GameResultEvent,
    GameSession,
    GameSessionStatus,
    GameTick,
    PlayerAction,
    ReplaySnapshot,
    RiskEvent,
    ScoreEvent,
)

REPLAY_VERSION = "replay_v1"
REPLAY_SNAPSHOT_CREATED = "REPLAY_SNAPSHOT_CREATED"
REQUIRED_SCORE_TYPES = {"PERFORMANCE", "DECISION", "RISK", "DISCIPLINE"}


class ReplayError(ValueError):
    """Base error for unavailable or invalid deterministic replay data."""


class ReplaySessionNotFoundError(ReplayError):
    """Raised when a session cannot be reconstructed."""


class ReplayUnavailableError(ReplayError):
    """Raised when a session has not reached a completed replayable state."""


class ReplayIntegrityError(ReplayError):
    """Raised when immutable records do not form a deterministic replay history."""


class ReplaySnapshotExistsError(ReplayError):
    """Raised when an immutable replay snapshot already covers a revision."""


@dataclass(frozen=True)
class ReplayTimelineEvent:
    event_id: UUID
    event_type: str
    state_revision: int
    timestamp: datetime
    payload: dict[str, Any]
    priority: int

    @property
    def api_payload(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "state_revision": self.state_revision,
            "timestamp": self.timestamp,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class ReplaySnapshotInfo:
    snapshot_id: UUID
    state_revision: int
    last_event_index: int
    timeline_prefix_digest: str

    @property
    def api_payload(self) -> dict[str, Any]:
        return {
            "available": True,
            "restored": True,
            "snapshot_id": self.snapshot_id,
            "state_revision": self.state_revision,
            "last_event_index": self.last_event_index,
            "timeline_prefix_digest": self.timeline_prefix_digest,
        }


@dataclass(frozen=True)
class ReplayReconstruction:
    session_id: UUID
    events: tuple[ReplayTimelineEvent, ...]
    state: dict[str, Any]
    timeline_digest: str
    snapshot: ReplaySnapshotInfo | None

    @property
    def api_snapshot(self) -> dict[str, Any]:
        if self.snapshot is not None:
            return self.snapshot.api_payload
        return {"available": False, "restored": False}


def load_replay(session: Session, *, session_id: UUID) -> ReplayReconstruction:
    """Reconstruct a completed session from authoritative immutable records only."""

    game_session = _get_completed_game_session(session, session_id=session_id)
    timeline = _load_timeline(session, session_id=session_id)
    _validate_timeline(game_session=game_session, timeline=timeline)
    snapshot, state, start_index = _restore_latest_snapshot(session, session_id=session_id, timeline=timeline)
    if snapshot is None:
        state = _initial_state()
        start_index = 0
    for event in timeline[start_index:]:
        _apply_event(state, event)
    return ReplayReconstruction(
        session_id=session_id,
        events=tuple(timeline),
        state=state,
        timeline_digest=_timeline_digest(timeline),
        snapshot=snapshot,
    )


def create_replay_snapshot(
    session: Session,
    *,
    session_id: UUID,
    state_revision: int | None = None,
) -> ReplaySnapshot:
    """Persist one immutable derived checkpoint without creating gameplay truth."""

    with session.begin():
        game_session = session.scalar(
            select(GameSession).where(GameSession.id == session_id).with_for_update()
        )
        if game_session is None:
            raise ReplaySessionNotFoundError("Game session does not exist.")
        if game_session.status != GameSessionStatus.COMPLETED.value:
            raise ReplayUnavailableError("Only completed game sessions can be snapshotted.")

        timeline = _load_timeline(session, session_id=session_id)
        _validate_timeline(game_session=game_session, timeline=timeline)
        target_revision = state_revision or timeline[-1].state_revision
        prefix = [event for event in timeline if event.state_revision <= target_revision]
        if not prefix or prefix[-1].state_revision != target_revision:
            raise ReplayIntegrityError("Replay snapshot revision is not present in the event timeline.")
        existing_snapshot = session.scalar(
            select(ReplaySnapshot).where(
                ReplaySnapshot.session_id == session_id,
                ReplaySnapshot.state_revision == target_revision,
            )
        )
        if existing_snapshot is not None:
            raise ReplaySnapshotExistsError("Replay snapshot already exists for this state revision.")

        state = _fold_events(prefix)
        snapshot_data = {
            "replay_version": REPLAY_VERSION,
            "last_event_index": len(prefix) - 1,
            "timeline_prefix_digest": _timeline_digest(prefix),
            "state": state,
        }
        snapshot = ReplaySnapshot(
            id=uuid4(),
            session_id=session_id,
            state_revision=target_revision,
            snapshot_data=snapshot_data,
        )
        session.add(snapshot)
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=REPLAY_SNAPSHOT_CREATED,
                event_metadata={
                    "session_id": str(session_id),
                    "snapshot_id": str(snapshot.id),
                    "state_revision": target_revision,
                    "timeline_prefix_digest": snapshot_data["timeline_prefix_digest"],
                },
            )
        )
        session.flush()
    return snapshot


def _get_completed_game_session(session: Session, *, session_id: UUID) -> GameSession:
    game_session = session.scalar(select(GameSession).where(GameSession.id == session_id))
    if game_session is None:
        raise ReplaySessionNotFoundError("Game session does not exist.")
    if game_session.status != GameSessionStatus.COMPLETED.value:
        raise ReplayUnavailableError("Only completed game sessions can be replayed.")
    return game_session


def _load_timeline(session: Session, *, session_id: UUID) -> list[ReplayTimelineEvent]:
    actions = list(
        session.scalars(
            select(PlayerAction)
            .where(PlayerAction.session_id == session_id)
            .order_by(PlayerAction.state_revision, PlayerAction.timestamp, PlayerAction.event_id)
        )
    )
    ticks = list(
        session.scalars(
            select(GameTick)
            .where(GameTick.session_id == session_id)
            .order_by(GameTick.state_revision, GameTick.timestamp, GameTick.event_id)
        )
    )
    result_events = list(
        session.scalars(
            select(GameResultEvent)
            .where(GameResultEvent.session_id == session_id)
            .order_by(GameResultEvent.state_revision, GameResultEvent.timestamp, GameResultEvent.event_id)
        )
    )
    primary_events = [
        *(_action_event(action) for action in actions),
        *(_tick_event(tick) for tick in ticks),
        *(_result_event(event) for event in result_events),
    ]
    _validate_primary_revisions(primary_events)

    ticks_by_number = {tick.tick_number: tick for tick in ticks}
    boss_events = list(
        session.scalars(
            select(BossEvent)
            .where(BossEvent.session_id == session_id)
            .order_by(BossEvent.tick_number, BossEvent.created_at, BossEvent.event_id)
        )
    )
    boss_timeline_events = [_boss_event(event, ticks_by_number=ticks_by_number) for event in boss_events]

    if len(result_events) != 1:
        raise ReplayIntegrityError("Completed game session requires exactly one immutable result event.")
    terminal_result = result_events[0]
    score_events = list(
        session.scalars(
            select(ScoreEvent)
            .where(ScoreEvent.session_id == session_id)
            .order_by(ScoreEvent.score_type, ScoreEvent.event_id)
        )
    )
    score_timeline_events = [
        _score_event(event, terminal_result=terminal_result) for event in score_events
    ]

    risk_events = list(
        session.scalars(
            select(RiskEvent)
            .where(RiskEvent.session_id == session_id)
            .order_by(RiskEvent.timestamp, RiskEvent.event_id)
        )
    )
    risk_timeline_events = [
        _risk_event(event, primary_events=primary_events) for event in risk_events
    ]

    timeline = [
        *primary_events,
        *boss_timeline_events,
        *risk_timeline_events,
        *score_timeline_events,
    ]
    return sorted(timeline, key=_event_sort_key)


def _validate_timeline(
    *,
    game_session: GameSession,
    timeline: list[ReplayTimelineEvent],
) -> None:
    if not timeline:
        raise ReplayIntegrityError("Replay timeline contains no authoritative events.")
    event_ids = [event.event_id for event in timeline]
    if len(event_ids) != len(set(event_ids)):
        raise ReplayIntegrityError("Replay timeline contains duplicate event identities.")

    result_events = [event for event in timeline if event.event_type == "GAME_RESULT"]
    if len(result_events) != 1:
        raise ReplayIntegrityError("Replay timeline requires exactly one terminal result event.")
    result_event = result_events[0]
    if game_session.end_time is None:
        raise ReplayIntegrityError("Completed game session has no terminal end time.")
    if result_event.timestamp > game_session.end_time:
        raise ReplayIntegrityError("Terminal result event occurs after the completed session end time.")

    score_events = [event for event in timeline if event.event_type == "SCORE"]
    score_types = {str(event.payload["score_type"]) for event in score_events}
    versions = {str(event.payload["version"]) for event in score_events}
    if score_types != REQUIRED_SCORE_TYPES or len(score_events) != len(REQUIRED_SCORE_TYPES):
        raise ReplayIntegrityError("Replay timeline is missing a required Score Engine v1 component.")
    if len(versions) != 1:
        raise ReplayIntegrityError("Replay score events contain multiple score-engine versions.")
    for event in score_events:
        provenance = event.payload["input_provenance"]
        result_event_ids = provenance.get("input_event_ids", {}).get("game_result_events", [])
        if str(result_event.event_id) not in result_event_ids:
            raise ReplayIntegrityError("Score event provenance does not reference the terminal result event.")

    for event in timeline:
        if event.event_type == "RISK" and event.timestamp > result_event.timestamp:
            raise ReplayIntegrityError("Risk event occurs after the terminal result event.")


def _validate_primary_revisions(events: list[ReplayTimelineEvent]) -> None:
    previous_revision = 1
    for event in sorted(events, key=_event_sort_key):
        if event.state_revision <= previous_revision:
            raise ReplayIntegrityError("Primary replay events have duplicate or out-of-order revisions.")
        previous_revision = event.state_revision


def _action_event(action: PlayerAction) -> ReplayTimelineEvent:
    return ReplayTimelineEvent(
        event_id=action.event_id,
        event_type="PLAYER_ACTION",
        state_revision=action.state_revision,
        timestamp=action.timestamp,
        payload={
            "action_type": action.action_type,
            "accepted": action.accepted,
            "rejected_reason": action.rejected_reason,
            "price": _json_value(action.price),
            "metadata": _json_value(action.event_metadata),
        },
        priority=20,
    )


def _tick_event(tick: GameTick) -> ReplayTimelineEvent:
    return ReplayTimelineEvent(
        event_id=tick.event_id,
        event_type="GAME_TICK",
        state_revision=tick.state_revision,
        timestamp=tick.timestamp,
        payload={"tick_number": tick.tick_number},
        priority=10,
    )


def _boss_event(
    event: BossEvent,
    *,
    ticks_by_number: dict[int, GameTick],
) -> ReplayTimelineEvent:
    tick = ticks_by_number.get(event.tick_number)
    if tick is None:
        raise ReplayIntegrityError("Boss event has no immutable source tick.")
    state_revision = event.event_metadata.get("state_revision")
    if not isinstance(state_revision, int) or state_revision != tick.state_revision:
        raise ReplayIntegrityError("Boss event state revision does not match its source tick.")
    boss_state = event.event_metadata.get("boss_state")
    if not isinstance(boss_state, str):
        raise ReplayIntegrityError("Boss event lacks a deterministic boss-state transition.")
    return ReplayTimelineEvent(
        event_id=event.event_id,
        event_type="BOSS_EVENT",
        state_revision=state_revision,
        timestamp=tick.timestamp,
        payload={
            "type": event.event_type,
            "severity": event.severity,
            "tick_number": event.tick_number,
            "boss_state": boss_state,
            "metadata": _json_value(event.event_metadata),
        },
        priority=30,
    )


def _risk_event(
    event: RiskEvent,
    *,
    primary_events: list[ReplayTimelineEvent],
) -> ReplayTimelineEvent:
    prior_events = [candidate for candidate in primary_events if candidate.timestamp <= event.timestamp]
    state_revision = max((candidate.state_revision for candidate in prior_events), default=1)
    return ReplayTimelineEvent(
        event_id=event.event_id,
        event_type="RISK",
        state_revision=state_revision,
        timestamp=event.timestamp,
        payload={
            "risk_type": event.risk_type,
            "severity": event.severity,
            "value": _json_value(event.value),
            "metadata": _json_value(event.event_metadata),
        },
        priority=40,
    )


def _score_event(
    event: ScoreEvent,
    *,
    terminal_result: GameResultEvent,
) -> ReplayTimelineEvent:
    return ReplayTimelineEvent(
        event_id=event.event_id,
        event_type="SCORE",
        state_revision=terminal_result.state_revision,
        timestamp=terminal_result.timestamp,
        payload={
            "score_type": event.score_type,
            "points": _json_value(event.points),
            "reason": event.reason,
            "version": event.version,
            "input_provenance": _json_value(event.input_provenance),
        },
        priority=60,
    )


def _result_event(event: GameResultEvent) -> ReplayTimelineEvent:
    return ReplayTimelineEvent(
        event_id=event.event_id,
        event_type="GAME_RESULT",
        state_revision=event.state_revision,
        timestamp=event.timestamp,
        payload={
            "result_type": event.result_type,
            "metadata": _json_value(event.event_metadata),
        },
        priority=50,
    )


def _restore_latest_snapshot(
    session: Session,
    *,
    session_id: UUID,
    timeline: list[ReplayTimelineEvent],
) -> tuple[ReplaySnapshotInfo | None, dict[str, Any], int]:
    snapshot = session.scalar(
        select(ReplaySnapshot)
        .where(ReplaySnapshot.session_id == session_id)
        .order_by(desc(ReplaySnapshot.state_revision), desc(ReplaySnapshot.created_at))
    )
    if snapshot is None:
        return None, {}, 0

    data = snapshot.snapshot_data
    if data.get("replay_version") != REPLAY_VERSION:
        raise ReplayIntegrityError("Replay snapshot uses an unsupported replay version.")
    last_event_index = data.get("last_event_index")
    prefix_digest = data.get("timeline_prefix_digest")
    snapshot_state = data.get("state")
    if not isinstance(last_event_index, int) or not isinstance(prefix_digest, str):
        raise ReplayIntegrityError("Replay snapshot lacks its deterministic boundary metadata.")
    if not isinstance(snapshot_state, dict) or last_event_index < 0 or last_event_index >= len(timeline):
        raise ReplayIntegrityError("Replay snapshot has an invalid event boundary.")
    prefix = timeline[: last_event_index + 1]
    if _timeline_digest(prefix) != prefix_digest:
        raise ReplayIntegrityError("Replay snapshot no longer matches its immutable event prefix.")
    if timeline[last_event_index].state_revision != snapshot.state_revision:
        raise ReplayIntegrityError("Replay snapshot state revision does not match its event boundary.")
    reconstructed_prefix = _fold_events(prefix)
    if snapshot_state != reconstructed_prefix:
        raise ReplayIntegrityError("Replay snapshot state does not match its immutable event prefix.")
    return (
        ReplaySnapshotInfo(
            snapshot_id=snapshot.id,
            state_revision=snapshot.state_revision,
            last_event_index=last_event_index,
            timeline_prefix_digest=prefix_digest,
        ),
        deepcopy(snapshot_state),
        last_event_index + 1,
    )


def _fold_events(events: list[ReplayTimelineEvent]) -> dict[str, Any]:
    state = _initial_state()
    for event in events:
        _apply_event(state, event)
    return state


def _initial_state() -> dict[str, Any]:
    return {
        "battle": {"player_hp": 100, "boss_hp": 100, "state": "ACTIVE", "revision": 1},
        "player": {"last_action": None, "accepted_actions": 0, "rejected_actions": 0},
        "boss": {"state": "IDLE", "last_event_tick": None},
        "risk": {"event_count": 0, "last_event": None},
        "score": {"version": None, "components": {}, "total_score": "0"},
        "result": None,
    }


def _apply_event(state: dict[str, Any], event: ReplayTimelineEvent) -> None:
    if event.event_type in {"GAME_TICK", "PLAYER_ACTION", "GAME_RESULT"}:
        state["battle"]["revision"] = event.state_revision
    if event.event_type == "PLAYER_ACTION":
        state["player"]["last_action"] = {
            "event_id": str(event.event_id),
            **event.payload,
        }
        if event.payload["accepted"]:
            state["player"]["accepted_actions"] += 1
            metadata = event.payload.get("metadata")
            if isinstance(metadata, dict):
                boss_damage = metadata.get("boss_damage")
                if isinstance(boss_damage, int) and not isinstance(boss_damage, bool) and boss_damage > 0:
                    state["battle"]["boss_hp"] = max(0, state["battle"]["boss_hp"] - boss_damage)
                player_heal = metadata.get("player_heal")
                if isinstance(player_heal, int) and not isinstance(player_heal, bool) and player_heal > 0:
                    state["battle"]["player_hp"] = min(100, state["battle"]["player_hp"] + player_heal)
        else:
            state["player"]["rejected_actions"] += 1
    elif event.event_type == "BOSS_EVENT":
        state["boss"] = {
            "state": event.payload["boss_state"],
            "last_event_tick": event.payload["tick_number"],
        }
        metadata = event.payload.get("metadata")
        if isinstance(metadata, dict):
            player_damage = metadata.get("player_damage")
            if isinstance(player_damage, int) and not isinstance(player_damage, bool) and player_damage > 0:
                state["battle"]["player_hp"] = max(0, state["battle"]["player_hp"] - player_damage)
    elif event.event_type == "RISK":
        state["risk"]["event_count"] += 1
        state["risk"]["last_event"] = {"event_id": str(event.event_id), **event.payload}
    elif event.event_type == "SCORE":
        state["score"]["version"] = event.payload["version"]
        state["score"]["components"][event.payload["score_type"]] = event.payload["points"]
        state["score"]["total_score"] = _score_total(state["score"]["components"])
    elif event.event_type == "GAME_RESULT":
        state["battle"]["state"] = "FINISHED"
        state["result"] = {"event_id": str(event.event_id), **event.payload}


def _score_total(components: dict[str, str]) -> str:
    return str(sum((Decimal(points) for points in components.values()), Decimal("0")))


def _event_sort_key(event: ReplayTimelineEvent) -> tuple[int, datetime, int, str]:
    return (event.state_revision, event.timestamp, event.priority, str(event.event_id))


def _timeline_digest(events: list[ReplayTimelineEvent]) -> str:
    canonical_events = [
        {
            "event_id": str(event.event_id),
            "event_type": event.event_type,
            "state_revision": event.state_revision,
            "timestamp": event.timestamp.isoformat(),
            "payload": event.payload,
        }
        for event in events
    ]
    canonical = json.dumps(canonical_events, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    return value
