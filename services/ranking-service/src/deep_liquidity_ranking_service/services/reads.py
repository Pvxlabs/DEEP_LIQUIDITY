"""Read published leaderboard projections without recalculating ranking truth."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import json
import re
from typing import Iterable
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import String, Uuid, column, select, table
from sqlalchemy.orm import Session

from ..models import RankingAuditEvent, RankingAuditEventType, RankingEntry, RankingSnapshot
from .cache import (
    CachedLeaderboardEntry,
    CachedLeaderboardProjection,
    CachedLeaderboardProjectionError,
    LeaderboardProjectionReader,
)

_DAILY_PERIOD = re.compile(r"^DAILY:(\d{4}-\d{2}-\d{2})$")
_WEEKLY_PERIOD = re.compile(r"^WEEKLY:(\d{4}-W\d{2})$")
_SEASON_PERIOD = re.compile(r"^SEASON:([^\s:][^\s]{0,127})$")
_USERS = table("users", column("id", Uuid(as_uuid=True)), column("username", String(64)))


class LeaderboardReadError(ValueError):
    """Base error for safe leaderboard read failures."""


class InvalidLeaderboardPeriodError(LeaderboardReadError):
    """Raised when a public period selector is not canonical."""


class InvalidLeaderboardCursorError(LeaderboardReadError):
    """Raised when a cursor cannot resume one published projection."""


class PublishedLeaderboardUnavailableError(LeaderboardReadError):
    """Raised when PostgreSQL has no published projection for the request."""


@dataclass(frozen=True)
class RankingPeriodSelector:
    period_type: str
    period_key: str

    @classmethod
    def parse(cls, value: str) -> RankingPeriodSelector:
        daily_match = _DAILY_PERIOD.fullmatch(value)
        if daily_match:
            try:
                date.fromisoformat(daily_match.group(1))
            except ValueError as error:
                raise InvalidLeaderboardPeriodError(
                    "Daily period must use YYYY-MM-DD UTC."
                ) from error
            return cls(period_type="DAILY", period_key=daily_match.group(1))

        weekly_match = _WEEKLY_PERIOD.fullmatch(value)
        if weekly_match:
            year, week = weekly_match.group(1).split("-W")
            try:
                date.fromisocalendar(int(year), int(week), 1)
            except ValueError as error:
                raise InvalidLeaderboardPeriodError(
                    "Weekly period must use ISO YYYY-Www UTC."
                ) from error
            return cls(period_type="WEEKLY", period_key=weekly_match.group(1))

        season_match = _SEASON_PERIOD.fullmatch(value)
        if season_match:
            return cls(period_type="SEASON", period_key=season_match.group(1))
        raise InvalidLeaderboardPeriodError(
            "Period must be DAILY:YYYY-MM-DD, WEEKLY:YYYY-Www, or SEASON:<key>."
        )


@dataclass(frozen=True)
class LeaderboardCursor:
    snapshot_id: UUID
    rank: int

    @classmethod
    def decode(cls, value: str) -> LeaderboardCursor:
        try:
            padded = value + ("=" * (-len(value) % 4))
            raw = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
            raise InvalidLeaderboardCursorError("Leaderboard cursor is invalid.") from error
        if not isinstance(raw, dict) or set(raw) != {"snapshot_id", "rank"}:
            raise InvalidLeaderboardCursorError("Leaderboard cursor is invalid.")
        if not isinstance(raw["snapshot_id"], str):
            raise InvalidLeaderboardCursorError("Leaderboard cursor is invalid.")
        if isinstance(raw["rank"], bool) or not isinstance(raw["rank"], int) or raw["rank"] < 1:
            raise InvalidLeaderboardCursorError("Leaderboard cursor is invalid.")
        try:
            return cls(snapshot_id=UUID(raw["snapshot_id"]), rank=raw["rank"])
        except ValueError as error:
            raise InvalidLeaderboardCursorError("Leaderboard cursor is invalid.") from error

    def encode(self) -> str:
        payload = json.dumps(
            {"rank": self.rank, "snapshot_id": str(self.snapshot_id)},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


@dataclass(frozen=True)
class PublicLeaderboardEntry:
    rank: int
    username: str
    score: Decimal
    games_played: int
    best_score: Decimal


@dataclass(frozen=True)
class LeaderboardPage:
    period_type: str
    period_key: str
    ranking_version: str
    entries: tuple[PublicLeaderboardEntry, ...]
    next_cursor: str | None


class LeaderboardReader:
    """Serve one persisted, published snapshot with Redis as an optional accelerator."""

    def __init__(self, session: Session, cache: LeaderboardProjectionReader) -> None:
        self._session = session
        self._cache = cache

    def read(
        self,
        *,
        selector: RankingPeriodSelector,
        cursor: LeaderboardCursor | None,
        limit: int,
    ) -> LeaderboardPage:
        snapshot = self._snapshot_for_request(selector=selector, cursor=cursor)
        entries = self._cache_entries(snapshot) or self._database_entries(snapshot)
        if cursor is not None and cursor.rank not in {entry.rank for entry in entries}:
            raise InvalidLeaderboardCursorError(
                "Leaderboard cursor does not match the published snapshot."
            )

        after_cursor = tuple(
            entry for entry in entries if cursor is None or entry.rank > cursor.rank
        )
        visible_entries = after_cursor[:limit]
        usernames = self._usernames(entry.user_id for entry in visible_entries)
        if len(usernames) != len(visible_entries):
            raise PublishedLeaderboardUnavailableError(
                "Published leaderboard identity projection is incomplete."
            )

        result_entries = tuple(
            PublicLeaderboardEntry(
                rank=entry.rank,
                username=usernames[entry.user_id],
                score=entry.total_score,
                games_played=entry.games_played,
                best_score=entry.best_score,
            )
            for entry in visible_entries
        )
        next_cursor = None
        if len(after_cursor) > len(visible_entries):
            next_cursor = LeaderboardCursor(
                snapshot_id=snapshot.id,
                rank=visible_entries[-1].rank,
            ).encode()
        return LeaderboardPage(
            period_type=snapshot.period_type,
            period_key=snapshot.period_key,
            ranking_version=snapshot.ranking_rule_version,
            entries=result_entries,
            next_cursor=next_cursor,
        )

    def _snapshot_for_request(
        self,
        *,
        selector: RankingPeriodSelector,
        cursor: LeaderboardCursor | None,
    ) -> RankingSnapshot:
        statement = (
            select(RankingSnapshot)
            .join(RankingAuditEvent, RankingAuditEvent.snapshot_id == RankingSnapshot.id)
            .where(
                RankingSnapshot.period_type == selector.period_type,
                RankingSnapshot.period_key == selector.period_key,
                RankingAuditEvent.event_type == RankingAuditEventType.RANKING_PUBLISHED.value,
            )
        )
        if cursor is None:
            statement = statement.order_by(
                RankingAuditEvent.created_at.desc(),
                RankingAuditEvent.event_id.desc(),
            ).limit(1)
        else:
            statement = statement.where(RankingSnapshot.id == cursor.snapshot_id).limit(1)
        snapshot = self._session.scalar(statement)
        if snapshot is None:
            if cursor is not None:
                raise InvalidLeaderboardCursorError(
                    "Leaderboard cursor does not match a published snapshot."
                )
            raise PublishedLeaderboardUnavailableError(
                "No published leaderboard is available for this period."
            )
        return snapshot

    def _cache_entries(
        self, snapshot: RankingSnapshot
    ) -> tuple[CachedLeaderboardEntry, ...] | None:
        try:
            projection = self._cache.get_active_projection(
                period_type=snapshot.period_type,
                period_key=snapshot.period_key,
            )
        except (CachedLeaderboardProjectionError, RedisError, ConnectionError, OSError):
            return None
        if projection is None or not _cache_matches_snapshot(projection, snapshot):
            return None
        return projection.entries

    def _database_entries(self, snapshot: RankingSnapshot) -> tuple[CachedLeaderboardEntry, ...]:
        entries = self._session.scalars(
            select(RankingEntry)
            .where(RankingEntry.snapshot_id == snapshot.id)
            .order_by(RankingEntry.rank)
        )
        return tuple(
            CachedLeaderboardEntry(
                rank=entry.rank,
                user_id=entry.user_id,
                total_score=entry.total_score,
                best_score=entry.best_score,
                games_played=entry.games_played,
            )
            for entry in entries
        )

    def _usernames(self, user_ids: Iterable[UUID]) -> dict[UUID, str]:
        identifiers = tuple(user_ids)
        if not identifiers:
            return {}
        rows = self._session.execute(
            select(_USERS.c.id, _USERS.c.username).where(_USERS.c.id.in_(identifiers))
        )
        return {row.id: row.username for row in rows}


def _cache_matches_snapshot(
    projection: CachedLeaderboardProjection,
    snapshot: RankingSnapshot,
) -> bool:
    return (
        projection.snapshot_id == snapshot.id
        and projection.period_type == snapshot.period_type
        and projection.period_key == snapshot.period_key
        and projection.ranking_rule_version == snapshot.ranking_rule_version
        and projection.score_engine_version == snapshot.score_engine_version
        and projection.source_digest == snapshot.source_digest
    )
