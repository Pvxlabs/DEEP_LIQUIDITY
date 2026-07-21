from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

DisplayName = Annotated[str, Field(min_length=3, max_length=32)]


class PlayerAchievementResponse(BaseModel):
    code: str
    name: str
    description: str
    version: str
    session_id: UUID
    unlocked_at: datetime


class PlayerProfileResponse(BaseModel):
    username: str
    display_name: str
    avatar: str | None
    level: int
    xp: int
    ranking: int | None = None
    achievements: list[PlayerAchievementResponse] = Field(default_factory=list)
    statistics: dict[str, object] = Field(default_factory=dict)


class UpdatePlayerProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None = None
    avatar_url: HttpUrl | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_requested_fields(self) -> UpdatePlayerProfileRequest:
        if not self.model_fields_set:
            raise ValueError("at least one profile field must be supplied")
        if "display_name" in self.model_fields_set and self.display_name is None:
            raise ValueError("display_name cannot be null")
        return self
