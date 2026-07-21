from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ReplayEventResponse(BaseModel):
    event_id: UUID
    event_type: str
    state_revision: int = Field(ge=1)
    timestamp: datetime
    payload: dict[str, Any]


class ReplaySnapshotResponse(BaseModel):
    available: bool
    restored: bool
    snapshot_id: UUID | None = None
    state_revision: int | None = Field(default=None, ge=1)
    last_event_index: int | None = Field(default=None, ge=0)
    timeline_prefix_digest: str | None = None


class ReplayResponse(BaseModel):
    session_id: UUID
    replay_version: str
    timeline_digest: str
    events: list[ReplayEventResponse]
    snapshot: ReplaySnapshotResponse
    state: dict[str, Any]
