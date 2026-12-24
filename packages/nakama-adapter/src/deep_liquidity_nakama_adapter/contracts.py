from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NakamaAdapterError(RuntimeError):
    """Base error for Nakama adapter boundary violations."""


class NakamaSessionRevokedError(NakamaAdapterError):
    """Raised when a revoked DEEP session attempts to use or broker a Nakama session."""


class NakamaRevisionOrderError(NakamaAdapterError):
    """Raised when a realtime projection violates monotonic state_revision ordering."""


class NakamaMatchBindingError(NakamaAdapterError):
    """Raised when a match-to-session binding is missing or already bound."""


class NakamaTransportError(NakamaAdapterError):
    """Raised when the Nakama HTTP/gRPC-gateway transport fails or returns an error status."""

    def __init__(self, message: str, *, endpoint: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.endpoint = endpoint
        self.status_code = status_code


class PresenceState(StrEnum):
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"


class NakamaIdentityBinding(BaseModel):
    """Operational mapping between canonical DEEP identity and Nakama identity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    deep_user_id: UUID
    nakama_user_id: UUID
    bound_at: datetime


class NakamaSessionGrant(BaseModel):
    """Separately scoped Nakama infrastructure session; never replaces DEEP JWTs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    deep_user_id: UUID
    deep_session_id: UUID
    nakama_user_id: UUID
    nakama_session_id: UUID
    scoped_token: str = Field(min_length=16)
    issued_at: datetime
    expires_at: datetime
    replaces_deep_auth: Literal[False] = False


class MatchSessionBinding(BaseModel):
    """Adapter-owned operational link between a DEEP game session and a Nakama match room."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    deep_session_id: UUID
    match_id: str = Field(min_length=1)
    room_label: str = Field(min_length=1)
    bound_at: datetime


class RealtimeEnvelope(BaseModel):
    """Immutable DEEP projection frame handed to Nakama for transport delivery only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    deep_session_id: UUID
    message_type: str = Field(min_length=1)
    state_revision: int = Field(ge=1)
    timestamp: datetime
    payload: dict[str, Any]


class DeliveryReceipt(BaseModel):
    """Transport delivery receipt; explicitly NOT a committed gameplay result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    match_id: str
    state_revision: int = Field(ge=1)
    delivered_at: datetime
    committed_gameplay_result: Literal[False] = False


class TickScheduleSignal(BaseModel):
    """Non-authoritative scheduling signal emitted by a Nakama Match Loop."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    match_id: str = Field(min_length=1)
    deep_session_id: UUID
    signal_sequence: int = Field(ge=1)
    emitted_at: datetime
    accepted: bool
    duplicate_or_stale: bool = False
    authoritative: Literal[False] = False


class PresenceSnapshot(BaseModel):
    """Connection presence record owned by infrastructure transport."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    match_id: str = Field(min_length=1)
    deep_user_id: UUID
    nakama_user_id: UUID
    state: PresenceState
    observed_at: datetime
