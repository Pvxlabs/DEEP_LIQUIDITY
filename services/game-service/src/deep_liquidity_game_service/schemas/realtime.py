from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ..models import BattleStateStatus, BossEventSeverity, BossEventType, GameSessionStatus


class RealtimeAuthenticateMessage(BaseModel):
    """Control frame confirming a gateway-authenticated WebSocket connection."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["AUTHENTICATE"]


class RealtimeSubscribeSessionMessage(BaseModel):
    """Owner-scoped subscription request for the session embedded in the route."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["SUBSCRIBE_SESSION"]
    session_id: UUID


RealtimeClientMessage = Annotated[
    RealtimeAuthenticateMessage | RealtimeSubscribeSessionMessage,
    Field(discriminator="type"),
]
_client_message_adapter = TypeAdapter(RealtimeClientMessage)


def parse_realtime_client_message(value: object) -> RealtimeClientMessage:
    return _client_message_adapter.validate_python(value)


class RealtimeAuthenticatedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["AUTHENTICATED"] = "AUTHENTICATED"


class RealtimeStateProjection(BaseModel):
    """Current server projection; all fields are owned by Game Service."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    player_hp: int = Field(ge=0)
    boss_hp: int = Field(ge=0)
    battle_state: BattleStateStatus
    status: GameSessionStatus


class RealtimeStateUpdateMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["STATE_UPDATE"] = "STATE_UPDATE"
    session_id: UUID
    revision: int = Field(ge=1)
    state: RealtimeStateProjection


class RealtimeBossEventMessage(BaseModel):
    """Immutable Boss event tied to the authoritative source tick/revision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["BOSS_EVENT"] = "BOSS_EVENT"
    event_id: UUID
    session_id: UUID
    event_type: BossEventType
    severity: BossEventSeverity
    tick_number: int = Field(ge=1)
    state_revision: int = Field(ge=1)
    timestamp: datetime
    metadata: dict[str, Any]


class RealtimeErrorMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["ERROR"] = "ERROR"
    code: str
    message: str


class RealtimeMarketStateProjection(BaseModel):
    """Normalized market snapshot streamed alongside battle projections."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str = Field(min_length=1)
    price: float = Field(gt=0)
    flow: float = Field(ge=-1.0, le=1.0)
    timestamp: datetime
    trend: str | None = None
    volatility: str | None = None
    condition: str | None = None
    regime: str | None = None
    pressure: str | None = None


class RealtimeMarketStateMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["MARKET_STATE"] = "MARKET_STATE"
    session_id: UUID
    revision: int = Field(ge=1)
    state: RealtimeMarketStateProjection
