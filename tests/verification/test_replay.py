from __future__ import annotations

from dataclasses import replace
import itertools

import pytest

from .replay import ReplayDeterminismError, ReplaySequenceError, verify_replay


def _sum_reducer(state: dict[str, int], event) -> dict[str, int]:
    return {"total": state["total"] + int(event.payload["amount"])}


def test_identical_immutable_events_produce_the_same_state_digest(event_factory) -> None:
    events = (
        event_factory.create("CREDIT", {"amount": 5}),
        event_factory.create("DEBIT", {"amount": -2}),
    )

    first = verify_replay(events, initial_state={"total": 0}, reducer=_sum_reducer)
    second = verify_replay(events, initial_state={"total": 0}, reducer=_sum_reducer)

    assert first == second
    assert first.event_count == 2


def test_replay_rejects_non_contiguous_event_order(event_factory) -> None:
    event = event_factory.create("CREDIT", {"amount": 5})

    with pytest.raises(ReplaySequenceError, match="contiguous"):
        verify_replay(
            (replace(event, sequence=2),),
            initial_state={"total": 0},
            reducer=_sum_reducer,
        )


def test_replay_detects_a_non_deterministic_reducer(event_factory) -> None:
    event = event_factory.create("CREDIT", {"amount": 5})
    counter = itertools.count()

    def non_deterministic_reducer(state: dict[str, int], _event) -> dict[str, int]:
        return {"total": state["total"] + next(counter)}

    with pytest.raises(ReplayDeterminismError, match="different state digests"):
        verify_replay(
            (event,),
            initial_state={"total": 0},
            reducer=non_deterministic_reducer,
        )
