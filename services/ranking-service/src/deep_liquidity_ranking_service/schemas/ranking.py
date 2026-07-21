from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class LeaderboardEntryResponse(BaseModel):
    """Public projection of a persisted ranking entry."""

    model_config = ConfigDict(frozen=True)

    rank: int = Field(ge=1)
    username: str
    score: Decimal = Field(ge=0)
    games_played: int = Field(ge=10)
    best_score: Decimal = Field(ge=0)


class LeaderboardResponse(BaseModel):
    """A stable page from a single published leaderboard snapshot."""

    model_config = ConfigDict(frozen=True)

    period: str
    period_key: str
    ranking_version: str
    entries: list[LeaderboardEntryResponse]
    next_cursor: str | None
