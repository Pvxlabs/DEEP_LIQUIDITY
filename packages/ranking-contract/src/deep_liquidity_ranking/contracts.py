"""Immutable, storage-independent contracts for ranking aggregation."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RankingContract(BaseModel):
    """Strict immutable base for values crossing into Ranking Service."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class RankingPeriodKind(StrEnum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    SEASON = "SEASON"


class GameResultType(StrEnum):
    BATTLE_WIN = "BATTLE_WIN"
    BATTLE_LOSS = "BATTLE_LOSS"


class RankingPeriod(RankingContract):
    """UTC period definition for one deterministic ranking computation."""

    kind: RankingPeriodKind
    key: str = Field(min_length=1, max_length=128)
    start_time: datetime
    end_time: datetime

    @field_validator("key")
    @classmethod
    def key_must_be_normalized(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or any(character.isspace() for character in normalized):
            raise ValueError("ranking period key must be a non-empty normalized identifier")
        return normalized

    @field_validator("start_time", "end_time")
    @classmethod
    def timestamps_must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("ranking period timestamps must include a UTC offset")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def period_must_match_kind(self) -> RankingPeriod:
        if self.start_time >= self.end_time:
            raise ValueError("ranking period start_time must precede end_time")

        if self.kind is RankingPeriodKind.DAILY:
            expected_key = self.start_time.date().isoformat()
            if (
                self.key != expected_key
                or self.start_time.time() != time.min
                or self.end_time != self.start_time + timedelta(days=1)
            ):
                raise ValueError("daily period must be one UTC calendar day with key YYYY-MM-DD")
        elif self.kind is RankingPeriodKind.WEEKLY:
            iso_year, iso_week, iso_weekday = self.start_time.isocalendar()
            expected_key = f"{iso_year}-W{iso_week:02d}"
            if (
                self.key != expected_key
                or iso_weekday != 1
                or self.start_time.time() != time.min
                or self.end_time != self.start_time + timedelta(days=7)
            ):
                raise ValueError("weekly period must be one UTC ISO week with key YYYY-Www")
        return self

    @classmethod
    def daily(cls, value: datetime | date) -> RankingPeriod:
        day = _utc_date(value)
        start_time = datetime.combine(day, time.min, tzinfo=UTC)
        return cls(
            kind=RankingPeriodKind.DAILY,
            key=day.isoformat(),
            start_time=start_time,
            end_time=start_time + timedelta(days=1),
        )

    @classmethod
    def weekly(cls, value: datetime | date) -> RankingPeriod:
        day = _utc_date(value)
        start_day = day - timedelta(days=day.isoweekday() - 1)
        start_time = datetime.combine(start_day, time.min, tzinfo=UTC)
        iso_year, iso_week, _ = start_day.isocalendar()
        return cls(
            kind=RankingPeriodKind.WEEKLY,
            key=f"{iso_year}-W{iso_week:02d}",
            start_time=start_time,
            end_time=start_time + timedelta(days=7),
        )

    @classmethod
    def season(
        cls,
        *,
        key: str,
        start_time: datetime,
        end_time: datetime,
    ) -> RankingPeriod:
        return cls(
            kind=RankingPeriodKind.SEASON,
            key=key,
            start_time=start_time,
            end_time=end_time,
        )

    def contains(self, timestamp: datetime) -> bool:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("membership timestamp must include a UTC offset")
        normalized = timestamp.astimezone(UTC)
        return self.start_time <= normalized < self.end_time


class RankingRules(RankingContract):
    """Versioned aggregation rules, intentionally separate from score rules."""

    version: str = Field(default="ranking_aggregation_v1", min_length=1, max_length=64)
    minimum_completed_sessions: int = Field(default=10, ge=10)


class VerifiedSessionScore(RankingContract):
    """One immutable completed-game contribution accepted by ranking."""

    session_id: UUID
    user_id: UUID
    result_event_id: UUID
    result_type: GameResultType
    membership_timestamp: datetime
    total_score: Decimal = Field(ge=0, le=100)
    score_engine_version: str = Field(min_length=1, max_length=64)
    provenance_digest: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("membership_timestamp")
    @classmethod
    def membership_timestamp_must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("membership timestamp must include a UTC offset")
        return value.astimezone(UTC)


class RankingEntry(RankingContract):
    """Eligible user result in stable leaderboard order."""

    rank: int = Field(ge=1)
    user_id: UUID
    total_score: Decimal = Field(ge=0)
    best_score: Decimal = Field(ge=0)
    games_played: int = Field(ge=10)


class RankingComputation(RankingContract):
    """Deterministic aggregation output for later persistence and publication."""

    period: RankingPeriod
    rule_version: str = Field(min_length=1, max_length=64)
    score_engine_version: str = Field(min_length=1, max_length=64)
    source_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    input_session_count: int = Field(ge=0)
    entries: tuple[RankingEntry, ...]


def _utc_date(value: datetime | date) -> date:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("ranking period timestamp must include a UTC offset")
        return value.astimezone(UTC).date()
    return value
