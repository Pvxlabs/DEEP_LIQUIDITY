"""Generic deterministic replay and state-digest verification helpers."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Callable, Iterable, TypeVar

from .fixtures import VerificationEvent
from .serialization import digest


StateT = TypeVar("StateT")
Reducer = Callable[[StateT, VerificationEvent], StateT]


class ReplaySequenceError(ValueError):
    """Raised when immutable verification events are not strictly replayable."""


class ReplayDeterminismError(AssertionError):
    """Raised when repeated replay of identical inputs yields different state digests."""


@dataclass(frozen=True)
class ReplayVerification:
    event_digest: str
    state_digest: str
    event_count: int


def verify_replay(
    events: Iterable[VerificationEvent],
    *,
    initial_state: StateT,
    reducer: Reducer[StateT],
) -> ReplayVerification:
    """Replay a strict event sequence twice and verify a stable canonical state digest."""

    ordered_events = tuple(events)
    _validate_sequence(ordered_events)
    first_state = _replay(ordered_events, initial_state=initial_state, reducer=reducer)
    second_state = _replay(ordered_events, initial_state=initial_state, reducer=reducer)
    first_digest = digest(first_state)
    second_digest = digest(second_state)
    if first_digest != second_digest:
        raise ReplayDeterminismError("identical event sequences produced different state digests")
    return ReplayVerification(
        event_digest=digest(ordered_events),
        state_digest=first_digest,
        event_count=len(ordered_events),
    )


def _replay(
    events: tuple[VerificationEvent, ...],
    *,
    initial_state: StateT,
    reducer: Reducer[StateT],
) -> StateT:
    state = deepcopy(initial_state)
    for event in events:
        state = reducer(state, event)
    return state


def _validate_sequence(events: tuple[VerificationEvent, ...]) -> None:
    event_ids = [event.event_id for event in events]
    if len(event_ids) != len(set(event_ids)):
        raise ReplaySequenceError("event sequence contains duplicate event identities")
    for expected_sequence, event in enumerate(events, start=1):
        if event.sequence != expected_sequence:
            raise ReplaySequenceError("event sequence must be contiguous and ordered from one")
        if event.timestamp.tzinfo is None or event.timestamp.utcoffset() is None:
            raise ReplaySequenceError("event timestamps must include a UTC offset")
