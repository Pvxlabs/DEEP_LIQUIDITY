from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..models import BattleStateStatus, PlayerActionType


class RecordPlayerActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    action_type: PlayerActionType


class RecordPlayerActionResponse(BaseModel):
    event_id: UUID
    session_id: UUID
    action_type: PlayerActionType
    state_revision: int = Field(ge=1)
    timestamp: datetime
    accepted: bool
    rejected_reason: str | None


class BattleStateResponse(BaseModel):
    player_hp: int = Field(ge=0)
    boss_hp: int = Field(ge=0)
    state: BattleStateStatus
    revision: int = Field(ge=1)


class PositionSnapshot(BaseModel):
    """Server-produced position contract reserved for the future tick/trading owner."""

    model_config = ConfigDict(frozen=True)

    session_id: UUID
    symbol: str
    quantity: Decimal
    entry_price: Decimal
    unrealized_pnl: Decimal
    state_revision: int = Field(ge=1)
