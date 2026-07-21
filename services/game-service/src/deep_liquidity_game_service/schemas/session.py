from __future__ import annotations

from datetime import datetime
from typing import Any, Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from ..models import GameSessionStatus

Symbol = Annotated[str, Field(min_length=2, max_length=64)]
Mode = Annotated[str, Field(min_length=2, max_length=32)]


class CreateGameSessionRequest(BaseModel):
    symbol: Symbol
    mode: Mode

    @field_validator("symbol", "mode", mode="before")
    @classmethod
    def normalize_game_identifier(cls, value: str) -> str:
        return value.strip().upper() if isinstance(value, str) else value


class CreateGameSessionResponse(BaseModel):
    session_id: UUID
    symbol: str
    mode: str
    start_time: datetime


class GameSessionResponse(CreateGameSessionResponse):
    status: GameSessionStatus
    end_time: datetime | None
    result: dict[str, Any] | None


class CompleteGameSessionRequest(BaseModel):
    result: dict[str, Any] = Field(min_length=1)


class FailGameSessionRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=512)]

    @field_validator("reason", mode="before")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value
