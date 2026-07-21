from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_ranking import RankingPeriod
from deep_liquidity_ranking_service.models import (
    RankingAuditEvent,
    RankingEntry,
)
from deep_liquidity_ranking_service.services import (
    compute_and_persist,
    load_persisted_projection,
    publish_snapshot,
    rebuild_cache,
)
from deep_liquidity_ranking_service.config import get_settings
from deep_liquidity_ranking_service.services.cache import (
    CachedLeaderboardProjection,
    RedisLeaderboardCache,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0011"
HEAD_REVISION = "20260721_0012"
SCORE_ENGINE_VERSION = "score_engine_v1"
RANKING_OPERATOR = "ranking-worker:test"
DAY = datetime(2026, 7, 21, 12, tzinfo=UTC)


class FakeRedisPipeline:
    def __init__(self, client: FakeRedis) -> None:
        self._client = client
        self._operations: list[tuple[str, tuple[Any, ...]]] = []

    def delete(self, key: str) -> FakeRedisPipeline:
        self._operations.append(("delete", (key,)))
        return self

    def zadd(self, key: str, members: dict[str, float]) -> FakeRedisPipeline:
        self._operations.append(("zadd", (key, members)))
        return self

    def set(self, key: str, value: str) -> FakeRedisPipeline:
        self._operations.append(("set", (key, value)))
        return self

    def execute(self) -> list[bool]:
        for name, values in self._operations:
            if name == "delete":
                self._client.values.pop(values[0], None)
                self._client.sorted_sets.pop(values[0], None)
            elif name == "zadd":
                self._client.sorted_sets[values[0]] = dict(values[1])
            else:
                self._client.values[values[0]] = values[1]
        return [True] * len(self._operations)


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.sorted_sets: dict[str, dict[str, float]] = {}

    def pipeline(self, *, transaction: bool) -> FakeRedisPipeline:
        assert transaction is True
        return FakeRedisPipeline(self)

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def flushdb(self) -> None:
        self.values.clear()
        self.sorted_sets.clear()


class RecordingCache:
    def __init__(self, redis: FakeRedis) -> None:
        from deep_liquidity_ranking_service.services.cache import RedisLeaderboardCache

        self._cache = RedisLeaderboardCache(redis)  # type: ignore[arg-type]

    def replace(self, projection: object) -> None:
        self._cache.replace(projection)  # type: ignore[arg-type]


class UnavailableCache:
    def replace(self, projection: object) -> None:
        raise ConnectionError("Redis is unavailable")


class UnavailableReadCache:
    def get_active_projection(self, *, period_type: str, period_key: str) -> object:
        raise ConnectionError("Redis is unavailable")


class StaticReadCache:
    def __init__(self, projection: CachedLeaderboardProjection) -> None:
        self._projection = projection
        self.read_calls = 0

    def get_active_projection(
        self,
        *,
        period_type: str,
        period_key: str,
    ) -> CachedLeaderboardProjection:
        self.read_calls += 1
        return self._projection


class SpyRedisLeaderboardCache(RedisLeaderboardCache):
    def __init__(self, client: FakeRedis) -> None:
        super().__init__(client)  # type: ignore[arg-type]
        self.read_calls = 0

    def get_active_projection(self, *, period_type: str, period_key: str) -> object:
        self.read_calls += 1
        return super().get_active_projection(period_type=period_type, period_key=period_key)


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")


def _configure_ranking_read_environment(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    monkeypatch.setenv("RANKING_SERVICE_DEVELOPMENT_USER_ID", str(uuid4()))
    get_settings.cache_clear()


async def _read_global_ranking(
    *,
    cache: object,
    period: str,
    cursor: str | None = None,
    limit: int | None = None,
) -> httpx.Response:
    from deep_liquidity_ranking_service.main import create_app

    app = create_app()
    app.state.leaderboard_cache = cache
    params: dict[str, str | int] = {"period": period}
    if cursor is not None:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = limit
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/api/v1/ranking/global", params=params)


def _insert_contributions(database_url: str) -> tuple[UUID, UUID]:
    engine = create_engine(database_url)
    user_ids = (uuid4(), uuid4())
    try:
        with engine.begin() as connection:
            for user_id in user_ids:
                connection.execute(
                    text(
                        """
                        INSERT INTO users (id, email, username, password_hash, status)
                        VALUES (:id, :email, :username, :password_hash, 'active')
                        """
                    ),
                    {
                        "id": user_id,
                        "email": f"{user_id.hex}@example.com",
                        "username": f"user_{user_id.hex[:20]}",
                        "password_hash": "test-password-hash",
                    },
                )
            for user_index, user_id in enumerate(user_ids):
                for session_index in range(10):
                    session_id = uuid4()
                    result_event_id = uuid4()
                    score = Decimal("20") if user_index == 0 else Decimal("10")
                    timestamp = DAY + timedelta(seconds=(user_index * 10) + session_index)
                    digest = sha256(str(result_event_id).encode("utf-8")).hexdigest()
                    connection.execute(
                        text(
                            """
                            INSERT INTO game_sessions
                                (id, user_id, symbol, mode, status, start_time, end_time, result)
                            VALUES
                                (:id, :user_id, 'BTC-USDT', 'BREACH', 'COMPLETED',
                                 :start_time, :end_time, CAST(:result AS jsonb))
                            """
                        ),
                        {
                            "id": session_id,
                            "user_id": user_id,
                            "start_time": timestamp - timedelta(minutes=1),
                            "end_time": timestamp,
                            "result": json.dumps({"result_type": "BATTLE_WIN"}),
                        },
                    )
                    connection.execute(
                        text(
                            """
                            INSERT INTO game_result_events
                                (id, event_id, session_id, result_type, state_revision, timestamp, metadata)
                            VALUES
                                (:id, :event_id, :session_id, 'BATTLE_WIN', 2, :timestamp,
                                 CAST(:metadata AS jsonb))
                            """
                        ),
                        {
                            "id": uuid4(),
                            "event_id": result_event_id,
                            "session_id": session_id,
                            "timestamp": timestamp,
                            "metadata": json.dumps({"test": True}),
                        },
                    )
                    connection.execute(
                        text(
                            """
                            INSERT INTO session_scores
                                (id, session_id, performance_score, decision_score, risk_score,
                                 discipline_score, total_score, version, input_provenance)
                            VALUES
                                (:id, :session_id, :performance_score, 0, 0, 0, :total_score,
                                 :version, CAST(:provenance AS jsonb))
                            """
                        ),
                        {
                            "id": uuid4(),
                            "session_id": session_id,
                            "performance_score": score,
                            "total_score": score,
                            "version": SCORE_ENGINE_VERSION,
                            "provenance": json.dumps(
                                {
                                    "score_engine_version": SCORE_ENGINE_VERSION,
                                    "input_digest": digest,
                                }
                            ),
                        },
                    )
    finally:
        engine.dispose()
    return user_ids


@pytest.fixture
def migrated_database(monkeypatch: pytest.MonkeyPatch, database_url: str) -> str:
    _configure_environment(monkeypatch, database_url)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    return database_url


@pytest.mark.integration
def test_leaderboard_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "ranking_snapshots" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        tables = inspect(engine).get_table_names()
        assert {"ranking_snapshots", "ranking_entries", "ranking_audit_events"} <= set(tables)
        snapshot_columns = {
            item["name"] for item in inspect(engine).get_columns("ranking_snapshots")
        }
        assert {
            "id",
            "period_type",
            "period_key",
            "period_start_time",
            "period_end_time",
            "ranking_rule_version",
            "score_engine_version",
            "source_digest",
            "computed_at",
            "created_at",
        } <= snapshot_columns

        command.downgrade(config, PREVIOUS_REVISION)
        assert "ranking_snapshots" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "ranking_snapshots" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_snapshot_persistence_is_idempotent_and_uses_verified_inputs(
    migrated_database: str,
) -> None:
    expected_user_ids = _insert_contributions(migrated_database)
    engine = create_engine(migrated_database)
    period = RankingPeriod.daily(DAY)
    try:
        with Session(engine) as session:
            first = compute_and_persist(
                session,
                period=period,
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY,
            )
        with Session(engine) as session:
            second = compute_and_persist(
                session,
                period=period,
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY + timedelta(minutes=1),
            )
        with Session(engine) as session:
            entries = tuple(
                session.scalars(
                    select(RankingEntry)
                    .where(RankingEntry.snapshot_id == first.snapshot.id)
                    .order_by(RankingEntry.rank)
                )
            )
            audits = tuple(session.scalars(select(RankingAuditEvent)))

        assert first.created is True
        assert second.created is False
        assert first.snapshot.id == second.snapshot.id
        assert first.snapshot.source_digest == second.snapshot.source_digest
        assert [(entry.user_id, entry.total_score, entry.games_played) for entry in entries] == [
            (expected_user_ids[0], Decimal("200.0000"), 10),
            (expected_user_ids[1], Decimal("100.0000"), 10),
        ]
        assert [audit.event_type for audit in audits] == ["RANKING_COMPUTED", "RANKING_COMPUTED"]
        assert {audit.source_digest for audit in audits} == {first.snapshot.source_digest}
        assert {audit.rule_version for audit in audits} == {first.snapshot.ranking_rule_version}
        assert {audit.operator for audit in audits} == {RANKING_OPERATOR}
    finally:
        engine.dispose()


@pytest.mark.integration
def test_cache_loss_recovery_is_derived_from_postgresql_truth(migrated_database: str) -> None:
    _insert_contributions(migrated_database)
    engine = create_engine(migrated_database)
    period = RankingPeriod.daily(DAY)
    redis = FakeRedis()
    cache = RecordingCache(redis)
    try:
        with Session(engine) as session:
            persisted = compute_and_persist(
                session,
                period=period,
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY,
            )
        with Session(engine) as session:
            published = publish_snapshot(
                session,
                cache,
                snapshot_id=persisted.snapshot.id,
                operator=RANKING_OPERATOR,
            )

        projection_key = f"{published.key}:projection"
        scores_key = f"{published.key}:scores"
        published_payload = redis.values[projection_key]
        assert [item["rank"] for item in json.loads(published_payload)["entries"]] == [1, 2]
        assert redis.sorted_sets[scores_key]

        redis.flushdb()
        with Session(engine) as session:
            rebuilt = rebuild_cache(
                session,
                cache,
                snapshot_id=persisted.snapshot.id,
                operator="ranking-rebuild:test",
                provenance={"reason": "cache_loss"},
            )
        with Session(engine) as session:
            database_projection = load_persisted_projection(
                session, snapshot_id=persisted.snapshot.id
            )
            audits = tuple(
                session.scalars(
                    select(RankingAuditEvent.event_type)
                    .where(RankingAuditEvent.snapshot_id == persisted.snapshot.id)
                    .order_by(RankingAuditEvent.created_at)
                )
            )

        assert rebuilt.as_json() == published.as_json() == database_projection.as_json()
        assert redis.values[projection_key] == published_payload
        assert audits == ("RANKING_COMPUTED", "RANKING_PUBLISHED", "RANKING_REBUILT")
    finally:
        engine.dispose()


@pytest.mark.integration
def test_postgresql_snapshot_survives_cache_unavailability_and_audits_are_immutable(
    migrated_database: str,
) -> None:
    _insert_contributions(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            persisted = compute_and_persist(
                session,
                period=RankingPeriod.daily(DAY),
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY,
            )
        with Session(engine) as session:
            with pytest.raises(ConnectionError, match="unavailable"):
                publish_snapshot(
                    session,
                    UnavailableCache(),
                    snapshot_id=persisted.snapshot.id,
                    operator=RANKING_OPERATOR,
                )
        with Session(engine) as session:
            projection = load_persisted_projection(session, snapshot_id=persisted.snapshot.id)
            assert projection.source_digest == persisted.snapshot.source_digest

        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(text("UPDATE ranking_audit_events SET operator = 'tampered'"))
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
@pytest.mark.anyio
async def test_global_ranking_reads_matching_redis_projection(
    migrated_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_ranking_read_environment(monkeypatch, migrated_database)
    user_ids = _insert_contributions(migrated_database)
    engine = create_engine(migrated_database)
    redis = FakeRedis()
    cache = SpyRedisLeaderboardCache(redis)
    try:
        with Session(engine) as session:
            persisted = compute_and_persist(
                session,
                period=RankingPeriod.daily(DAY),
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY,
            )
        with Session(engine) as session:
            publish_snapshot(
                session,
                cache,
                snapshot_id=persisted.snapshot.id,
                operator=RANKING_OPERATOR,
            )

        response = await _read_global_ranking(cache=cache, period="DAILY:2026-07-21")

        assert response.status_code == 200
        body = response.json()
        assert set(body) == {
            "period",
            "period_key",
            "ranking_version",
            "entries",
            "next_cursor",
        }
        assert body["period"] == "DAILY"
        assert body["period_key"] == "2026-07-21"
        assert body["ranking_version"] == persisted.snapshot.ranking_rule_version
        assert body["next_cursor"] is None
        assert [entry["rank"] for entry in body["entries"]] == [1, 2]
        assert set(body["entries"][0]) == {
            "rank",
            "username",
            "score",
            "games_played",
            "best_score",
        }
        assert [entry["username"] for entry in body["entries"]] == [
            f"user_{user_ids[0].hex[:20]}",
            f"user_{user_ids[1].hex[:20]}",
        ]
        assert cache.read_calls == 1
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.mark.integration
@pytest.mark.anyio
async def test_global_ranking_cursor_is_snapshot_pinned_and_falls_back_to_postgresql(
    migrated_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_ranking_read_environment(monkeypatch, migrated_database)
    _insert_contributions(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            persisted = compute_and_persist(
                session,
                period=RankingPeriod.daily(DAY),
                score_engine_version=SCORE_ENGINE_VERSION,
                operator=RANKING_OPERATOR,
                computed_at=DAY,
            )
            session.commit()
        with Session(engine) as session:
            session.add(
                RankingAuditEvent(
                    event_id=uuid4(),
                    snapshot_id=persisted.snapshot.id,
                    event_type="RANKING_PUBLISHED",
                    source_digest=persisted.snapshot.source_digest,
                    rule_version=persisted.snapshot.ranking_rule_version,
                    operator=RANKING_OPERATOR,
                    event_provenance={"operation": "test_publish"},
                )
            )
            session.commit()
        stale_projection = replace(
            CachedLeaderboardProjection.from_persisted(
                persisted.snapshot,
                persisted.entries,
            ),
            snapshot_id=uuid4(),
        )
        cache = StaticReadCache(stale_projection)

        first_page = await _read_global_ranking(
            cache=cache,
            period="DAILY:2026-07-21",
            limit=1,
        )
        assert first_page.status_code == 200
        first_body = first_page.json()
        assert [entry["rank"] for entry in first_body["entries"]] == [1]
        assert first_body["next_cursor"] is not None

        second_page = await _read_global_ranking(
            cache=cache,
            period="DAILY:2026-07-21",
            cursor=first_body["next_cursor"],
            limit=1,
        )
        assert second_page.status_code == 200
        second_body = second_page.json()
        assert [entry["rank"] for entry in second_body["entries"]] == [2]
        assert second_body["next_cursor"] is None
        assert cache.read_calls == 2
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.mark.anyio
async def test_global_ranking_rejects_invalid_period_and_requires_trusted_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_environment(
        monkeypatch,
        "postgresql+psycopg://user:password@localhost:5432/ranking",
    )
    get_settings.cache_clear()

    unauthorized = await _read_global_ranking(
        cache=UnavailableReadCache(),
        period="DAILY:2026-07-21",
    )
    assert unauthorized.status_code == 401

    monkeypatch.setenv("RANKING_SERVICE_DEVELOPMENT_USER_ID", str(uuid4()))
    get_settings.cache_clear()
    invalid_period = await _read_global_ranking(
        cache=UnavailableReadCache(), period="MONTHLY:2026-07"
    )

    assert invalid_period.status_code == 422
    assert "Period must be" in invalid_period.json()["detail"]
    get_settings.cache_clear()
