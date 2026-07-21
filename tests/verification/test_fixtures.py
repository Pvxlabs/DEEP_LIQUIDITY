from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from uuid import UUID

import pytest

from .fixtures import (
    DatabaseIsolation,
    DeterministicClock,
    DeterministicEventFactory,
    ProviderMockExhaustedError,
)


def test_deterministic_clock_returns_monotonic_utc_timestamps() -> None:
    clock = DeterministicClock(
        start=datetime(2026, 7, 22, 12, tzinfo=UTC),
        step=timedelta(milliseconds=250),
    )

    assert clock.now() == datetime(2026, 7, 22, 12, tzinfo=UTC)
    assert clock.now() == datetime(2026, 7, 22, 12, 0, 0, 250000, tzinfo=UTC)


def test_event_factory_reproduces_event_identity_and_immutable_payload() -> None:
    left = DeterministicEventFactory(clock=DeterministicClock())
    right = DeterministicEventFactory(clock=DeterministicClock())

    first = left.create("STATE_UPDATED", {"nested": {"revision": 1}})
    same = right.create("STATE_UPDATED", {"nested": {"revision": 1}})

    assert first == same
    assert isinstance(first.payload, MappingProxyType)
    with pytest.raises(TypeError):
        first.payload["revision"] = 2  # type: ignore[index]


def test_database_isolation_derives_safe_unique_urls_without_connecting() -> None:
    isolation = DatabaseIsolation(run_id=UUID("ec9a5a4a-e4f5-46c1-9e20-a0e5ba8d9718"))

    assert isolation.database_name("Game-Service") == "dlq_verify_game_service_ec9a5a4ae4f546c19e20a0e5ba8d9718"
    assert isolation.database_url(
        "postgresql+psycopg://user:password@localhost:5432/source?sslmode=disable",
        "Game-Service",
    ).endswith("/dlq_verify_game_service_ec9a5a4ae4f546c19e20a0e5ba8d9718?sslmode=disable")


def test_scripted_provider_mock_is_ordered_and_never_uses_network(provider_mock) -> None:
    provider_mock.script("ticker", {"price": "100"}, {"price": "101"})

    assert provider_mock.call("ticker", "BTC-USDT") == {"price": "100"}
    assert provider_mock.call("ticker", "BTC-USDT") == {"price": "101"}
    assert [call.operation for call in provider_mock.calls] == ["ticker", "ticker"]
    with pytest.raises(ProviderMockExhaustedError):
        provider_mock.call("ticker", "BTC-USDT")
