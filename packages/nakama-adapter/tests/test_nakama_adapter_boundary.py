from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from deep_liquidity_nakama_adapter import (
    InMemoryNakamaAdapter,
    NakamaMatchAdapter,
    NakamaMatchBindingError,
    NakamaPresenceAdapter,
    NakamaRealtimeAdapter,
    NakamaRevisionOrderError,
    NakamaSessionBroker,
    NakamaSessionRevokedError,
    PresenceState,
    RealtimeEnvelope,
)

BASE_TIME = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


def test_in_memory_adapter_satisfies_all_adr0005_protocols() -> None:
    adapter = InMemoryNakamaAdapter(clock=lambda: BASE_TIME)
    assert isinstance(adapter, NakamaSessionBroker)
    assert isinstance(adapter, NakamaRealtimeAdapter)
    assert isinstance(adapter, NakamaMatchAdapter)
    assert isinstance(adapter, NakamaPresenceAdapter)


def test_session_broker_binds_identity_and_propagates_revocation() -> None:
    adapter = InMemoryNakamaAdapter(clock=lambda: BASE_TIME)
    user_id = uuid4()
    session_id = uuid4()

    grant = adapter.exchange_session(user_id, deep_session_id=session_id, request_id=uuid4())
    assert grant.deep_user_id == user_id
    assert grant.replaces_deep_auth is False
    assert adapter.is_grant_active(user_id, deep_session_id=session_id)

    binding = adapter.resolve_binding(user_id)
    assert binding is not None and binding.nakama_user_id == grant.nakama_user_id

    revoked_count = adapter.revoke_deep_session(user_id, deep_session_id=session_id)
    assert revoked_count == 1
    assert not adapter.is_grant_active(user_id, deep_session_id=session_id)

    with pytest.raises(NakamaSessionRevokedError):
        adapter.exchange_session(user_id, deep_session_id=session_id, request_id=uuid4())


def test_realtime_enforces_revision_order_and_non_authoritative_receipts() -> None:
    adapter = InMemoryNakamaAdapter(clock=lambda: BASE_TIME)
    session_id = uuid4()
    binding = adapter.bind_match(session_id, room_label="btc-solo")

    rev2 = RealtimeEnvelope(
        event_id=uuid4(),
        deep_session_id=session_id,
        message_type="STATE_UPDATE",
        state_revision=2,
        timestamp=BASE_TIME,
        payload={"player_hp": 82},
    )
    receipt = adapter.publish_projection(binding, rev2)
    assert receipt.committed_gameplay_result is False
    assert receipt.state_revision == 2

    stale_rev1 = RealtimeEnvelope(
        event_id=uuid4(),
        deep_session_id=session_id,
        message_type="STATE_UPDATE",
        state_revision=1,
        timestamp=BASE_TIME,
        payload={"player_hp": 100},
    )
    with pytest.raises(NakamaRevisionOrderError):
        adapter.publish_projection(binding, stale_rev1)


def test_match_tick_signals_absorb_duplicates_and_presence_cleans_on_unbind() -> None:
    adapter = InMemoryNakamaAdapter(clock=lambda: BASE_TIME)
    user_id = uuid4()
    session_id = uuid4()
    binding = adapter.bind_match(session_id, room_label="eth-arena")

    s1 = adapter.emit_tick_signal(binding.match_id, signal_sequence=1)
    assert s1.accepted is True
    assert s1.duplicate_or_stale is False
    assert s1.authoritative is False

    # Duplicate / out-of-order signals are absorbed idempotently
    s1_dup = adapter.emit_tick_signal(binding.match_id, signal_sequence=1)
    assert s1_dup.accepted is False
    assert s1_dup.duplicate_or_stale is True

    snap = adapter.record_presence(binding, deep_user_id=user_id, state=PresenceState.CONNECTED)
    assert snap.state is PresenceState.CONNECTED
    assert len(adapter.list_room_presence(binding.match_id)) == 1

    adapter.unbind_match(session_id)
    assert adapter.get_binding(session_id) is None
    assert adapter.list_room_presence(binding.match_id) == ()
    with pytest.raises(NakamaMatchBindingError):
        adapter.emit_tick_signal(binding.match_id, signal_sequence=2)
