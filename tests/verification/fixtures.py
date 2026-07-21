"""Test-only fixtures for repeatable clocks, events, database names, and providers."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4, uuid5

import pytest

from .serialization import canonical_json


DEFAULT_TIMESTAMP = datetime(2026, 1, 1, tzinfo=UTC)
VERIFICATION_NAMESPACE = UUID("b8e6763f-6399-4ee0-a22b-78006cd836fd")


class DeterministicClock:
    """Monotonic UTC clock whose output is fully determined by its inputs."""

    def __init__(
        self,
        *,
        start: datetime = DEFAULT_TIMESTAMP,
        step: timedelta = timedelta(seconds=1),
    ) -> None:
        if start.tzinfo is None or start.utcoffset() is None:
            raise ValueError("start must include a UTC offset")
        if step <= timedelta(0):
            raise ValueError("step must be positive")
        self._start = start.astimezone(UTC)
        self._step = step
        self._ticks = 0

    def now(self) -> datetime:
        timestamp = self.peek()
        self._ticks += 1
        return timestamp

    def peek(self) -> datetime:
        return self._start + self._step * self._ticks


@dataclass(frozen=True)
class VerificationEvent:
    """Immutable generic event for deterministic replay framework tests."""

    event_id: UUID
    sequence: int
    event_type: str
    timestamp: datetime
    payload: Mapping[str, Any]


class DeterministicEventFactory:
    """Generates UUIDv5 event identities from canonical test inputs."""

    def __init__(
        self,
        *,
        clock: DeterministicClock,
        namespace: UUID = VERIFICATION_NAMESPACE,
    ) -> None:
        self._clock = clock
        self._namespace = namespace
        self._sequence = 0

    def create(
        self,
        event_type: str,
        payload: Mapping[str, Any] | None = None,
        *,
        timestamp: datetime | None = None,
    ) -> VerificationEvent:
        normalized_type = event_type.strip()
        if not normalized_type or any(character.isspace() for character in normalized_type):
            raise ValueError("event_type must be a non-empty normalized identifier")
        self._sequence += 1
        event_timestamp = timestamp or self._clock.now()
        if event_timestamp.tzinfo is None or event_timestamp.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset")
        frozen_payload = _freeze_mapping(payload or {})
        identity_input = {
            "sequence": self._sequence,
            "event_type": normalized_type,
            "timestamp": event_timestamp.astimezone(UTC),
            "payload": frozen_payload,
        }
        return VerificationEvent(
            event_id=uuid5(self._namespace, canonical_json(identity_input)),
            sequence=self._sequence,
            event_type=normalized_type,
            timestamp=event_timestamp.astimezone(UTC),
            payload=frozen_payload,
        )


@dataclass(frozen=True)
class DatabaseIsolation:
    """Derives a safe unique test database name; callers own create/drop operations."""

    run_id: UUID
    prefix: str = "dlq_verify"

    def database_name(self, component: str) -> str:
        normalized_component = _database_identifier(component)
        normalized_prefix = _database_identifier(self.prefix)
        return f"{normalized_prefix}_{normalized_component}_{self.run_id.hex}"

    def database_url(self, base_url: str, component: str) -> str:
        parsed = urlsplit(base_url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError("base_url must be an absolute database URL")
        return urlunsplit(
            (
                parsed.scheme,
                parsed.netloc,
                f"/{self.database_name(component)}",
                parsed.query,
                parsed.fragment,
            )
        )


@dataclass(frozen=True)
class ProviderCall:
    operation: str
    arguments: tuple[Any, ...]
    keyword_arguments: Mapping[str, Any]


class ProviderMockExhaustedError(LookupError):
    """Raised when a deterministic provider script has no response left."""


class ScriptedProviderMock:
    """A local, ordered provider double with no network behavior."""

    def __init__(self) -> None:
        self._responses: dict[str, deque[Any]] = defaultdict(deque)
        self.calls: list[ProviderCall] = []

    def script(self, operation: str, *responses: Any) -> None:
        normalized_operation = _provider_operation(operation)
        self._responses[normalized_operation].extend(responses)

    def call(self, operation: str, *arguments: Any, **keyword_arguments: Any) -> Any:
        normalized_operation = _provider_operation(operation)
        self.calls.append(
            ProviderCall(
                operation=normalized_operation,
                arguments=arguments,
                keyword_arguments=_freeze_mapping(keyword_arguments),
            )
        )
        if not self._responses[normalized_operation]:
            raise ProviderMockExhaustedError(
                f"No scripted response for provider operation {normalized_operation}."
            )
        response = self._responses[normalized_operation].popleft()
        if isinstance(response, BaseException):
            raise response
        return response


@pytest.fixture
def deterministic_clock() -> DeterministicClock:
    return DeterministicClock()


@pytest.fixture
def fixed_timestamp() -> datetime:
    return DEFAULT_TIMESTAMP


@pytest.fixture
def event_factory(deterministic_clock: DeterministicClock) -> DeterministicEventFactory:
    return DeterministicEventFactory(clock=deterministic_clock)


@pytest.fixture
def database_isolation() -> DatabaseIsolation:
    return DatabaseIsolation(run_id=uuid4())


@pytest.fixture
def provider_mock() -> ScriptedProviderMock:
    return ScriptedProviderMock()


def _freeze_mapping(value: Mapping[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType({key: _freeze_value(item) for key, item in value.items()})


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _freeze_mapping(value)
    if isinstance(value, list):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze_value(item) for item in value)
    return value


def _database_identifier(value: str) -> str:
    normalized = value.strip().lower().replace("-", "_")
    if not normalized or not normalized.replace("_", "").isalnum():
        raise ValueError("database identifiers must contain letters, numbers, underscores, or hyphens")
    return normalized


def _provider_operation(value: str) -> str:
    normalized = value.strip()
    if not normalized or any(character.isspace() for character in normalized):
        raise ValueError("provider operation must be a non-empty normalized identifier")
    return normalized
