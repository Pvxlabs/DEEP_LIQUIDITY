from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
import re
from typing import Any, Protocol
from uuid import UUID

from redis import Redis

from ..models import RankingEntry, RankingSnapshot


class LeaderboardCache(Protocol):
    """Derived cache boundary; implementations must never create ranking truth."""

    def replace(self, projection: CachedLeaderboardProjection) -> None: ...


class LeaderboardProjectionReader(Protocol):
    """Read-only cache boundary for an already persisted projection."""

    def get_active_projection(
        self,
        *,
        period_type: str,
        period_key: str,
    ) -> CachedLeaderboardProjection | None: ...


class CachedLeaderboardProjectionError(ValueError):
    """Raised when a Redis payload cannot safely represent a leaderboard."""


@dataclass(frozen=True)
class CachedLeaderboardEntry:
    rank: int
    user_id: UUID
    total_score: Decimal
    best_score: Decimal
    games_played: int

    def as_payload(self) -> dict[str, object]:
        return {
            "rank": self.rank,
            "user_id": str(self.user_id),
            "total_score": format(self.total_score, "f"),
            "best_score": format(self.best_score, "f"),
            "games_played": self.games_played,
        }


@dataclass(frozen=True)
class CachedLeaderboardProjection:
    """The complete cache value, reconstructed only from a persisted snapshot."""

    snapshot_id: UUID
    period_type: str
    period_key: str
    ranking_rule_version: str
    score_engine_version: str
    source_digest: str
    entries: tuple[CachedLeaderboardEntry, ...]

    @classmethod
    def from_persisted(
        cls,
        snapshot: RankingSnapshot,
        entries: tuple[RankingEntry, ...],
    ) -> CachedLeaderboardProjection:
        return cls(
            snapshot_id=snapshot.id,
            period_type=snapshot.period_type,
            period_key=snapshot.period_key,
            ranking_rule_version=snapshot.ranking_rule_version,
            score_engine_version=snapshot.score_engine_version,
            source_digest=snapshot.source_digest,
            entries=tuple(
                CachedLeaderboardEntry(
                    rank=entry.rank,
                    user_id=entry.user_id,
                    total_score=entry.total_score,
                    best_score=entry.best_score,
                    games_played=entry.games_played,
                )
                for entry in entries
            ),
        )

    @property
    def key(self) -> str:
        return (
            "deep-liquidity:ranking:v1:"
            f"{self.period_type.lower()}:{self.period_key}:"
            f"{self.ranking_rule_version}:{self.score_engine_version}"
        )

    @property
    def active_key(self) -> str:
        return f"deep-liquidity:ranking:v1:active:{self.period_type.lower()}:{self.period_key}"

    def as_json(self) -> str:
        return json.dumps(
            {
                "snapshot_id": str(self.snapshot_id),
                "period_type": self.period_type,
                "period_key": self.period_key,
                "ranking_rule_version": self.ranking_rule_version,
                "score_engine_version": self.score_engine_version,
                "source_digest": self.source_digest,
                "entries": [entry.as_payload() for entry in self.entries],
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, payload: str) -> CachedLeaderboardProjection:
        """Decode a cache payload strictly before it is eligible for a read."""

        try:
            raw = json.loads(payload)
        except json.JSONDecodeError as error:
            raise CachedLeaderboardProjectionError(
                "Cached leaderboard is not valid JSON."
            ) from error
        if not isinstance(raw, dict) or set(raw) != {
            "snapshot_id",
            "period_type",
            "period_key",
            "ranking_rule_version",
            "score_engine_version",
            "source_digest",
            "entries",
        }:
            raise CachedLeaderboardProjectionError("Cached leaderboard has an invalid shape.")

        snapshot_id = _uuid_value(raw["snapshot_id"], "snapshot_id")
        period_type = _string_value(raw["period_type"], "period_type")
        period_key = _string_value(raw["period_key"], "period_key")
        ranking_rule_version = _string_value(raw["ranking_rule_version"], "ranking_rule_version")
        score_engine_version = _string_value(raw["score_engine_version"], "score_engine_version")
        source_digest = _string_value(raw["source_digest"], "source_digest")
        if period_type not in {"DAILY", "WEEKLY", "SEASON"}:
            raise CachedLeaderboardProjectionError("Cached leaderboard has an invalid period type.")
        if not re.fullmatch(r"[a-f0-9]{64}", source_digest):
            raise CachedLeaderboardProjectionError(
                "Cached leaderboard has an invalid source digest."
            )
        raw_entries = raw["entries"]
        if not isinstance(raw_entries, list):
            raise CachedLeaderboardProjectionError("Cached leaderboard entries must be a list.")

        entries = tuple(_cached_entry(item) for item in raw_entries)
        if tuple(entry.rank for entry in entries) != tuple(range(1, len(entries) + 1)):
            raise CachedLeaderboardProjectionError(
                "Cached leaderboard entries are not strictly ordered."
            )
        return cls(
            snapshot_id=snapshot_id,
            period_type=period_type,
            period_key=period_key,
            ranking_rule_version=ranking_rule_version,
            score_engine_version=score_engine_version,
            source_digest=source_digest,
            entries=entries,
        )


class RedisLeaderboardCache:
    """Redis projection adapter with no database or aggregation responsibilities."""

    def __init__(self, client: Redis[str]) -> None:
        self._client = client

    @classmethod
    def from_url(cls, redis_url: str) -> RedisLeaderboardCache:
        return cls(Redis.from_url(redis_url, decode_responses=True))

    def replace(self, projection: CachedLeaderboardProjection) -> None:
        """Atomically replace cache data with the persisted projection only."""

        scores_key = f"{projection.key}:scores"
        projection_key = f"{projection.key}:projection"
        pipeline = self._client.pipeline(transaction=True)
        pipeline.delete(scores_key)
        if projection.entries:
            pipeline.zadd(
                scores_key,
                {str(entry.user_id): float(entry.total_score) for entry in projection.entries},
            )
        pipeline.set(projection_key, projection.as_json())
        pipeline.set(projection.active_key, projection_key)
        pipeline.execute()

    def get_active_projection(
        self,
        *,
        period_type: str,
        period_key: str,
    ) -> CachedLeaderboardProjection | None:
        active_key = f"deep-liquidity:ranking:v1:active:{period_type.lower()}:{period_key}"
        projection_key = self._client.get(active_key)
        if projection_key is None:
            return None
        if not isinstance(projection_key, str) or not projection_key.startswith(
            "deep-liquidity:ranking:v1:"
        ):
            raise CachedLeaderboardProjectionError("Cached leaderboard pointer is invalid.")
        payload = self._client.get(projection_key)
        if payload is None:
            return None
        if not isinstance(payload, str):
            raise CachedLeaderboardProjectionError("Cached leaderboard payload is invalid.")
        return CachedLeaderboardProjection.from_json(payload)


def _cached_entry(raw: Any) -> CachedLeaderboardEntry:
    if not isinstance(raw, dict) or set(raw) != {
        "rank",
        "user_id",
        "total_score",
        "best_score",
        "games_played",
    }:
        raise CachedLeaderboardProjectionError("Cached leaderboard entry has an invalid shape.")
    rank = raw["rank"]
    games_played = raw["games_played"]
    if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        raise CachedLeaderboardProjectionError("Cached leaderboard rank is invalid.")
    if isinstance(games_played, bool) or not isinstance(games_played, int) or games_played < 10:
        raise CachedLeaderboardProjectionError("Cached leaderboard games played is invalid.")
    return CachedLeaderboardEntry(
        rank=rank,
        user_id=_uuid_value(raw["user_id"], "user_id"),
        total_score=_decimal_value(raw["total_score"], "total_score"),
        best_score=_decimal_value(raw["best_score"], "best_score"),
        games_played=games_played,
    )


def _string_value(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise CachedLeaderboardProjectionError(f"Cached leaderboard {field_name} is invalid.")
    return value


def _uuid_value(value: Any, field_name: str) -> UUID:
    if not isinstance(value, str):
        raise CachedLeaderboardProjectionError(f"Cached leaderboard {field_name} is invalid.")
    try:
        return UUID(value)
    except ValueError as error:
        raise CachedLeaderboardProjectionError(
            f"Cached leaderboard {field_name} is invalid."
        ) from error


def _decimal_value(value: Any, field_name: str) -> Decimal:
    if not isinstance(value, str):
        raise CachedLeaderboardProjectionError(f"Cached leaderboard {field_name} is invalid.")
    try:
        decimal_value = Decimal(value)
    except Exception as error:
        raise CachedLeaderboardProjectionError(
            f"Cached leaderboard {field_name} is invalid."
        ) from error
    if not decimal_value.is_finite() or decimal_value < 0:
        raise CachedLeaderboardProjectionError(f"Cached leaderboard {field_name} is invalid.")
    return decimal_value
