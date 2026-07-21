from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import Database
from deep_liquidity_game_service.config import get_settings
from deep_liquidity_game_service.models import (
    AchievementDefinition,
    AchievementUnlockEvent,
    BattleState,
    BattlePositionSnapshot,
    BossEvent,
    BossState,
    GameAuditLog,
    GameResultEvent,
    GameSession,
    GameTick,
    PlayerAction,
    PositionDirection,
    RiskEvent,
    RiskSeverity,
    ScoreEvent,
    SessionScore,
    UserAchievement,
)
from deep_liquidity_game_service.services import (
    AchievementEvaluationError,
    DuplicateTickNumberError,
    InactiveGameSessionError,
    TickEngine,
    TickRevisionConflictError,
    ScoreCalculationError,
    calculate_session_score,
    create_replay_snapshot,
    evaluate_session_achievements,
    process_game_tick,
    record_battle_position_snapshot,
    record_risk_event,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0004"
HEAD_REVISION = "20260721_0017"


def _configure_environment(
    monkeypatch: pytest.MonkeyPatch,
    *,
    database_url: str,
    user_id: UUID,
    internal_commands_enabled: bool = True,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("GAME_SERVICE_DEVELOPMENT_USER_ID", str(user_id))
    monkeypatch.setenv(
        "GAME_SERVICE_DEVELOPMENT_INTERNAL_COMMANDS_ENABLED",
        str(internal_commands_enabled).lower(),
    )
    get_settings.cache_clear()


def _insert_user(database_url: str, user_id: UUID) -> None:
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (id, email, username, password_hash, status)
                    VALUES (:id, :email, :username, :password_hash, :status)
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id.hex}@example.com",
                    "username": f"user_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                    "status": "active",
                },
            )
    finally:
        engine.dispose()


@pytest.fixture
def game_client(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> Generator[tuple[TestClient, str, UUID], None, None]:
    user_id = uuid4()
    _configure_environment(monkeypatch, database_url=database_url, user_id=user_id)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    _insert_user(database_url, user_id)

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, database_url, user_id

    app.state.database.dispose()
    get_settings.cache_clear()


def _create_session(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/game/session",
        json={"symbol": "btc-usdt", "mode": "breach"},
    )
    assert response.status_code == 201
    return response.json()


@pytest.mark.integration
def test_game_session_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    user_id = uuid4()
    _configure_environment(monkeypatch, database_url=database_url, user_id=user_id)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)

    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "game_sessions" not in inspect(engine).get_table_names()

        command.upgrade(config, "head")
        assert "game_sessions" in inspect(engine).get_table_names()
        columns = {column["name"] for column in inspect(engine).get_columns("game_sessions")}
        assert {
            "id",
            "user_id",
            "symbol",
            "mode",
            "status",
            "start_time",
            "end_time",
            "result",
            "created_at",
            "updated_at",
        } <= columns
        battle_columns = {column["name"] for column in inspect(engine).get_columns("battle_states")}
        assert {
            "id",
            "session_id",
            "player_hp",
            "boss_hp",
            "state",
            "revision",
            "created_at",
            "updated_at",
        } <= battle_columns
        action_columns = {column["name"] for column in inspect(engine).get_columns("player_actions")}
        assert {
            "id",
            "event_id",
            "session_id",
            "action_type",
            "price",
            "timestamp",
            "state_revision",
            "metadata",
            "accepted",
            "rejected_reason",
        } <= action_columns
        assert "created_at" not in action_columns
        tick_columns = {column["name"] for column in inspect(engine).get_columns("game_ticks")}
        assert {
            "id",
            "event_id",
            "session_id",
            "tick_number",
            "state_revision",
            "timestamp",
            "created_at",
        } <= tick_columns
        assert "updated_at" not in tick_columns
        boss_state_columns = {column["name"] for column in inspect(engine).get_columns("boss_states")}
        assert {
            "id",
            "session_id",
            "state",
            "last_event_tick",
            "created_at",
            "updated_at",
        } <= boss_state_columns
        boss_event_columns = {column["name"] for column in inspect(engine).get_columns("boss_events")}
        assert {
            "id",
            "event_id",
            "session_id",
            "type",
            "severity",
            "tick_number",
            "metadata",
            "created_at",
        } <= boss_event_columns
        assert "updated_at" not in boss_event_columns
        result_columns = {
            column["name"] for column in inspect(engine).get_columns("game_result_events")
        }
        assert {
            "id",
            "event_id",
            "session_id",
            "result_type",
            "state_revision",
            "timestamp",
            "metadata",
            "created_at",
        } <= result_columns
        position_columns = {
            column["name"] for column in inspect(engine).get_columns("battle_position_snapshots")
        }
        assert {
            "id",
            "event_id",
            "session_id",
            "direction",
            "size",
            "entry_value",
            "exit_value",
            "leverage",
            "realized_pnl",
            "state_revision",
            "timestamp",
        } <= position_columns
        risk_columns = {column["name"] for column in inspect(engine).get_columns("risk_events")}
        assert {
            "id",
            "event_id",
            "session_id",
            "risk_type",
            "severity",
            "value",
            "timestamp",
            "metadata",
        } <= risk_columns
        score_event_columns = {
            column["name"] for column in inspect(engine).get_columns("score_events")
        }
        assert {
            "id",
            "event_id",
            "session_id",
            "score_type",
            "points",
            "reason",
            "version",
            "input_provenance",
            "created_at",
        } <= score_event_columns
        session_score_columns = {
            column["name"] for column in inspect(engine).get_columns("session_scores")
        }
        assert {
            "id",
            "session_id",
            "performance_score",
            "decision_score",
            "risk_score",
            "discipline_score",
            "total_score",
            "version",
            "input_provenance",
            "created_at",
        } <= session_score_columns
        replay_snapshot_columns = {
            column["name"] for column in inspect(engine).get_columns("replay_snapshots")
        }
        assert {"id", "session_id", "state_revision", "snapshot_data", "created_at"} <= (
            replay_snapshot_columns
        )
        achievement_columns = {column["name"] for column in inspect(engine).get_columns("achievements")}
        assert {"id", "code", "name", "description", "version", "created_at"} <= achievement_columns
        unlock_event_columns = {
            column["name"] for column in inspect(engine).get_columns("achievement_unlock_events")
        }
        assert {"event_id", "user_id", "achievement_id", "source_event_id", "created_at"} <= (
            unlock_event_columns
        )
        user_achievement_columns = {
            column["name"] for column in inspect(engine).get_columns("user_achievements")
        }
        assert {
            "id",
            "user_id",
            "achievement_id",
            "session_id",
            "event_id",
            "unlocked_at",
        } <= user_achievement_columns
        definitions = list(
            engine.connect()
            .execute(text("SELECT code FROM achievements ORDER BY code"))
            .scalars()
        )
        assert definitions == ["BOSS_HUNTER", "DISCIPLINED_TRADER", "FIRST_BREACH", "FIRST_WIN"]
        command.check(config)

        command.downgrade(config, PREVIOUS_REVISION)
        assert "game_sessions" not in inspect(engine).get_table_names()
        assert "battle_states" not in inspect(engine).get_table_names()
        assert "player_actions" not in inspect(engine).get_table_names()
        assert "game_ticks" not in inspect(engine).get_table_names()
        assert "boss_states" not in inspect(engine).get_table_names()
        assert "boss_events" not in inspect(engine).get_table_names()
        assert "game_result_events" not in inspect(engine).get_table_names()
        assert "battle_position_snapshots" not in inspect(engine).get_table_names()
        assert "risk_events" not in inspect(engine).get_table_names()
        assert "score_events" not in inspect(engine).get_table_names()
        assert "session_scores" not in inspect(engine).get_table_names()
        assert "replay_snapshots" not in inspect(engine).get_table_names()
        assert "achievements" not in inspect(engine).get_table_names()
        assert "achievement_unlock_events" not in inspect(engine).get_table_names()
        assert "user_achievements" not in inspect(engine).get_table_names()

        command.upgrade(config, "head")
        with engine.connect() as connection:
            revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
        assert revision == HEAD_REVISION
    finally:
        engine.dispose()


@pytest.mark.integration
def test_create_session_starts_lifecycle_and_creates_active_battle_state(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client

    body = _create_session(client)

    assert set(body) == {"session_id", "symbol", "mode", "start_time"}
    assert body["symbol"] == "BTC-USDT"
    assert body["mode"] == "BREACH"
    assert datetime.fromisoformat(body["start_time"])
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            game_session = session.get(GameSession, UUID(body["session_id"]))
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == UUID(body["session_id"]))
            )
            boss_state = session.scalar(
                select(BossState).where(BossState.session_id == UUID(body["session_id"]))
            )
            audit_events = list(
                session.scalars(
                    select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id)
                )
            )

            assert game_session is not None
            assert game_session.status == "RUNNING"
            assert game_session.end_time is None
            assert game_session.result is None
            assert battle_state is not None
            assert battle_state.player_hp == 100
            assert battle_state.boss_hp == 100
            assert battle_state.state == "ACTIVE"
            assert battle_state.revision == 1
            assert boss_state is not None
            assert boss_state.state == "IDLE"
            assert boss_state.last_event_tick is None
            assert audit_events == ["GAME_SESSION_CREATED"]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_query_session_returns_owner_scoped_state(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, _, _ = game_client
    created = _create_session(client)

    response = client.get(f"/api/v1/game/session/{created['session_id']}")

    assert response.status_code == 200
    assert response.json() == {
        **created,
        "status": "RUNNING",
        "end_time": None,
        "result": None,
    }


@pytest.mark.integration
def test_invalid_session_is_rejected(game_client: tuple[TestClient, str, UUID]) -> None:
    client, _, _ = game_client

    response = client.get(f"/api/v1/game/session/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Game session does not exist."}


@pytest.mark.integration
def test_internal_completion_rejects_invalid_terminal_transition_and_audits(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)

    completed = client.post(
        f"/internal/game/session/{created['session_id']}/complete",
        json={"result": {"outcome": "victory"}},
    )
    invalid_transition = client.post(
        f"/internal/game/session/{created['session_id']}/fail",
        json={"reason": "late failure"},
    )

    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"
    assert completed.json()["result"] == {"outcome": "victory"}
    assert completed.json()["end_time"] is not None
    assert invalid_transition.status_code == 409
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            event_types = list(
                session.scalars(select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id))
            )
        assert event_types == [
            "GAME_SESSION_CREATED",
            "GAME_SESSION_COMPLETED",
            "SCORE_CALCULATED",
            "ACHIEVEMENT_UNLOCKED",
            "ACHIEVEMENT_UNLOCKED",
        ]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_internal_failure_records_reason_and_audit(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)

    response = client.post(
        f"/internal/game/session/{created['session_id']}/fail",
        json={"reason": "simulation unavailable"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "FAILED"
    assert response.json()["result"] == {"reason": "simulation unavailable"}
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            event_types = list(
                session.scalars(select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id))
            )
        assert event_types == ["GAME_SESSION_CREATED", "GAME_SESSION_FAILED"]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_internal_commands_require_explicit_context(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    user_id = uuid4()
    _configure_environment(
        monkeypatch,
        database_url=database_url,
        user_id=user_id,
        internal_commands_enabled=False,
    )
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    _insert_user(database_url, user_id)

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/internal/game/session/{uuid4()}/complete",
            json={"result": {"outcome": "victory"}},
        )

    app.state.database.dispose()
    assert response.status_code == 403


@pytest.mark.integration
def test_battle_state_query_returns_server_owned_initial_values(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, _, _ = game_client
    created = _create_session(client)

    response = client.get(f"/api/v1/game/session/{created['session_id']}/state")

    assert response.status_code == 200
    assert response.json() == {
        "player_hp": 100,
        "boss_hp": 100,
        "state": "ACTIVE",
        "revision": 1,
    }


@pytest.mark.integration
def test_action_is_immutable_event_and_advances_state_revision(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)

    response = client.post(
        "/api/v1/game/action",
        json={"session_id": created["session_id"], "action_type": "ASCEND"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["session_id"] == created["session_id"]
    assert body["action_type"] == "ASCEND"
    assert body["accepted"] is True
    assert body["rejected_reason"] is None
    assert body["state_revision"] == 2
    assert datetime.fromisoformat(body["timestamp"])
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            action = session.scalar(
                select(PlayerAction).where(PlayerAction.event_id == UUID(body["event_id"]))
            )
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == UUID(created["session_id"]))
            )
            audit_events = list(
                session.scalars(
                    select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id)
                )
            )

            assert action is not None
            assert action.action_type == "ASCEND"
            assert action.accepted is True
            assert action.rejected_reason is None
            assert action.price is None
            assert action.state_revision == 2
            assert action.event_metadata == {"source": "game_action_api"}
            assert battle_state is not None
            assert battle_state.revision == 2
            assert audit_events == ["GAME_SESSION_CREATED", "PLAYER_ACTION_RECORDED"]

        with pytest.raises(DBAPIError, match="player_actions are immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE player_actions SET action_type = 'DESCEND' "
                        "WHERE event_id = :event_id"
                    ),
                    {"event_id": body["event_id"]},
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_invalid_action_is_rejected_without_state_mutation(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)

    response = client.post(
        "/api/v1/game/action",
        json={
            "session_id": created["session_id"],
            "action_type": "NOT_AN_ACTION",
        },
    )
    client_price_response = client.post(
        "/api/v1/game/action",
        json={
            "session_id": created["session_id"],
            "action_type": "ASCEND",
            "price": "999999.99",
        },
    )

    assert response.status_code == 422
    assert client_price_response.status_code == 422
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            action_count = len(
                list(
                    session.scalars(
                        select(PlayerAction.id).where(
                            PlayerAction.session_id == UUID(created["session_id"])
                        )
                    )
                )
            )
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == UUID(created["session_id"]))
            )

            assert action_count == 0
            assert battle_state is not None
            assert battle_state.revision == 1
    finally:
        engine.dispose()


@pytest.mark.integration
def test_unknown_or_finished_session_rejects_actions(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, _, _ = game_client
    unknown = client.post(
        "/api/v1/game/action",
        json={"session_id": str(uuid4()), "action_type": "ASCEND"},
    )
    created = _create_session(client)
    completed = client.post(
        f"/internal/game/session/{created['session_id']}/complete",
        json={"result": {"outcome": "victory"}},
    )
    finished = client.post(
        "/api/v1/game/action",
        json={"session_id": created["session_id"], "action_type": "ASCEND"},
    )

    assert unknown.status_code == 404
    assert completed.status_code == 200
    assert finished.status_code == 409
    assert finished.json()["accepted"] is False
    assert finished.json()["rejected_reason"] == "SESSION_NOT_RUNNING"
    assert client.get(f"/api/v1/game/session/{created['session_id']}/state").json() == {
        "player_hp": 100,
        "boss_hp": 100,
        "state": "FINISHED",
        "revision": 3,
    }


def test_action_requires_trusted_user_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/game")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.delenv("GAME_SERVICE_DEVELOPMENT_USER_ID", raising=False)
    get_settings.cache_clear()

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/game/action",
            json={"session_id": str(uuid4()), "action_type": "ASCEND"},
        )

    app.state.database.dispose()
    assert response.status_code == 401


@pytest.mark.integration
def test_tick_engine_processes_active_sessions_and_persists_audit(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)
    database = Database(database_url)

    try:
        ticks = TickEngine(database).process_active_sessions()
    finally:
        database.dispose()

    assert len(ticks) == 1
    tick = ticks[0]
    assert tick.session_id == UUID(created["session_id"])
    assert tick.tick_number == 1
    assert tick.state_revision == 2
    assert tick.event_id is not None
    assert tick.timestamp is not None
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            persisted_tick = session.get(GameTick, tick.id)
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == UUID(created["session_id"]))
            )
            audit_events = list(
                session.scalars(
                    select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id)
                )
            )

            assert persisted_tick is not None
            assert battle_state is not None
            assert battle_state.revision == 2
            assert audit_events == ["GAME_SESSION_CREATED", "GAME_TICK_CREATED"]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_ticks_advance_monotonically_and_reject_stale_requests(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        with Session(engine) as session:
            first_tick = process_game_tick(session, session_id=session_id)
            first_tick_values = (first_tick.tick_number, first_tick.state_revision)
        with Session(engine) as session:
            second_tick = process_game_tick(
                session,
                session_id=session_id,
                expected_revision=first_tick_values[1],
                expected_tick_number=2,
            )
            second_tick_values = (second_tick.tick_number, second_tick.state_revision)
        with pytest.raises(TickRevisionConflictError):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id, expected_revision=1)
        with pytest.raises(DuplicateTickNumberError):
            with Session(engine) as session:
                process_game_tick(
                    session,
                    session_id=session_id,
                    expected_revision=second_tick_values[1],
                    expected_tick_number=2,
                )

        assert first_tick_values == (1, 2)
        assert second_tick_values == (2, 3)
        with Session(engine) as session:
            persisted_ticks = list(
                session.scalars(
                    select(GameTick)
                    .where(GameTick.session_id == session_id)
                    .order_by(GameTick.tick_number)
                )
            )
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == session_id)
            )

            assert [(tick.tick_number, tick.state_revision) for tick in persisted_ticks] == [
                (1, 2),
                (2, 3),
            ]
            assert battle_state is not None
            assert battle_state.revision == 3
    finally:
        engine.dispose()


@pytest.mark.integration
def test_inactive_session_rejects_tick_without_writing_event(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    completed = client.post(
        f"/internal/game/session/{created['session_id']}/complete",
        json={"result": {"outcome": "victory"}},
    )
    engine = create_engine(database_url)

    try:
        with pytest.raises(InactiveGameSessionError):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id)
        with Session(engine) as session:
            tick_count = len(
                list(session.scalars(select(GameTick.id).where(GameTick.session_id == session_id)))
            )
            boss_event_count = len(
                list(session.scalars(select(BossEvent.id).where(BossEvent.session_id == session_id)))
            )
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == session_id)
            )

            assert completed.status_code == 200
            assert tick_count == 0
            assert boss_event_count == 0
            assert battle_state is not None
            assert battle_state.revision == 2
    finally:
        engine.dispose()


@pytest.mark.integration
def test_game_ticks_are_immutable(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        with Session(engine) as session:
            tick = process_game_tick(session, session_id=session_id)
            tick_event_id = tick.event_id
        with pytest.raises(DBAPIError, match="game_ticks are immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE game_ticks SET tick_number = 99 WHERE event_id = :event_id"),
                    {"event_id": str(tick_event_id)},
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_boss_events_follow_deterministic_tick_state_machine(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        for _ in range(7):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id)

        with Session(engine) as session:
            events = list(
                session.scalars(
                    select(BossEvent)
                    .where(BossEvent.session_id == session_id)
                    .order_by(BossEvent.tick_number)
                )
            )
            boss_state = session.scalar(
                select(BossState).where(BossState.session_id == session_id)
            )
            battle_state = session.scalar(
                select(BattleState).where(BattleState.session_id == session_id)
            )
            audit_events = list(
                session.scalars(
                    select(GameAuditLog.event_type).where(GameAuditLog.user_id == user_id)
                )
            )

            assert [(event.tick_number, event.event_type, event.severity) for event in events] == [
                (4, "LIQUIDITY_SPIKE", "MEDIUM"),
                (5, "PRESSURE_WAVE", "HIGH"),
                (6, "SIGNAL_CONTAMINATION", "LOW"),
            ]
            assert [event.event_metadata for event in events] == [
                {"boss_state": "WARNING", "state_revision": 5, "seed_policy": "NONE"},
                {"boss_state": "ATTACKING", "state_revision": 6, "seed_policy": "NONE"},
                {"boss_state": "RECOVERY", "state_revision": 7, "seed_policy": "NONE"},
            ]
            assert boss_state is not None
            assert boss_state.state == "IDLE"
            assert boss_state.last_event_tick == 6
            assert battle_state is not None
            assert battle_state.revision == 8
            assert audit_events.count("BOSS_EVENT_CREATED") == 3
    finally:
        engine.dispose()


@pytest.mark.integration
def test_boss_events_are_immutable(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        for _ in range(4):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id)
        with Session(engine) as session:
            event = session.scalar(
                select(BossEvent).where(BossEvent.session_id == session_id)
            )
            assert event is not None
            event_id = event.event_id
        with pytest.raises(DBAPIError, match="boss_events are immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE boss_events SET severity = 'LOW' WHERE event_id = :event_id"),
                    {"event_id": str(event_id)},
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_score_engine_generates_deterministic_versioned_scores_from_verified_events(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        for _ in range(4):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id)

        action = client.post(
            "/api/v1/game/action",
            json={"session_id": created["session_id"], "action_type": "ASCEND"},
        )
        assert action.status_code == 201

        with Session(engine) as session:
            snapshot = record_battle_position_snapshot(
                session,
                session_id=session_id,
                direction=PositionDirection.LONG,
                size=Decimal("2"),
                entry_value=Decimal("100"),
                exit_value=Decimal("110"),
                leverage=Decimal("2"),
                realized_pnl=Decimal("20"),
            )
            snapshot_id = snapshot.id
            snapshot_event_id = snapshot.event_id
        with Session(engine) as session:
            risk = record_risk_event(
                session,
                session_id=session_id,
                risk_type="PRESSURE_EXPOSURE",
                severity=RiskSeverity.HIGH,
                value=Decimal("50"),
                metadata={"source": "game_engine"},
            )
            risk_id = risk.id
            risk_event_id = risk.event_id

        completed = client.post(
            f"/internal/game/session/{created['session_id']}/complete",
            json={"result": {"outcome": "victory"}},
        )
        assert completed.status_code == 200

        with Session(engine) as session:
            result_event = session.scalar(
                select(GameResultEvent).where(GameResultEvent.session_id == session_id)
            )
            persisted_snapshot = session.get(BattlePositionSnapshot, snapshot_id)
            persisted_risk = session.get(RiskEvent, risk_id)
            score_events = list(
                session.scalars(
                    select(ScoreEvent)
                    .where(ScoreEvent.session_id == session_id)
                    .order_by(ScoreEvent.score_type)
                )
            )
            session_score = session.scalar(
                select(SessionScore).where(SessionScore.session_id == session_id)
            )
            audit_types = list(
                session.scalars(
                    select(GameAuditLog.event_type)
                    .where(GameAuditLog.user_id == user_id)
                    .order_by(GameAuditLog.created_at)
                )
            )

            assert result_event is not None
            assert result_event.result_type == "BATTLE_WIN"
            assert result_event.event_metadata["result"] == {"outcome": "victory"}
            assert persisted_snapshot is not None
            assert persisted_risk is not None
            assert [(event.score_type, event.points) for event in score_events] == [
                ("DECISION", Decimal("25.0000")),
                ("DISCIPLINE", Decimal("15.0000")),
                ("PERFORMANCE", Decimal("40.0000")),
                ("RISK", Decimal("15.0000")),
            ]
            assert session_score is not None
            assert session_score.performance_score == Decimal("40.0000")
            assert session_score.decision_score == Decimal("25.0000")
            assert session_score.risk_score == Decimal("15.0000")
            assert session_score.discipline_score == Decimal("15.0000")
            assert session_score.total_score == Decimal("95.0000")
            assert session_score.version == "score_engine_v1"
            assert len(session_score.input_provenance["input_digest"]) == 64
            assert session_score.input_provenance["input_event_ids"]["game_result_events"] == [
                str(result_event.event_id)
            ]
            assert audit_types[:11] == [
                "GAME_SESSION_CREATED",
                "GAME_TICK_CREATED",
                "GAME_TICK_CREATED",
                "GAME_TICK_CREATED",
                "GAME_TICK_CREATED",
                "BOSS_EVENT_CREATED",
                "PLAYER_ACTION_RECORDED",
                "BATTLE_POSITION_SNAPSHOT_RECORDED",
                "RISK_EVENT_RECORDED",
                "GAME_SESSION_COMPLETED",
                "SCORE_CALCULATED",
            ]
            assert audit_types[11:] == [
                "ACHIEVEMENT_UNLOCKED",
                "ACHIEVEMENT_UNLOCKED",
                "ACHIEVEMENT_UNLOCKED",
            ]

        for table_name, event_id in (
            ("game_result_events", result_event.event_id),
            ("battle_position_snapshots", snapshot_event_id),
            ("risk_events", risk_event_id),
            ("score_events", score_events[0].event_id),
        ):
            with pytest.raises(DBAPIError, match=f"{table_name} are immutable"):
                with engine.begin() as connection:
                    connection.execute(
                        text(f"UPDATE {table_name} SET event_id = event_id WHERE event_id = :event_id"),
                        {"event_id": str(event_id)},
                    )
        with pytest.raises(DBAPIError, match="session_scores are immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE session_scores SET total_score = total_score "
                        "WHERE session_id = :session_id"
                    ),
                    {"session_id": str(session_id)},
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_terminal_result_requires_a_supported_battle_outcome(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])

    response = client.post(
        f"/internal/game/session/{created['session_id']}/complete",
        json={"result": {"outcome": "aborted"}},
    )

    assert response.status_code == 422
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            game_session = session.get(GameSession, session_id)
            assert game_session is not None
            assert game_session.status == "RUNNING"
            assert session.scalar(
                select(GameResultEvent).where(GameResultEvent.session_id == session_id)
            ) is None
            assert session.scalar(
                select(SessionScore).where(SessionScore.session_id == session_id)
            ) is None
    finally:
        engine.dispose()


@pytest.mark.integration
def test_score_engine_rejects_verified_events_after_terminal_result(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)
    result_timestamp = datetime.now(timezone.utc)

    try:
        with Session(engine) as session:
            with session.begin():
                game_session = session.get(GameSession, session_id)
                battle_state = session.scalar(
                    select(BattleState).where(BattleState.session_id == session_id)
                )
                assert game_session is not None
                assert battle_state is not None
                game_session.status = "COMPLETED"
                game_session.end_time = result_timestamp
                game_session.result = {"outcome": "victory"}
                battle_state.state = "FINISHED"
                battle_state.revision = 2
                session.add(
                    GameResultEvent(
                        event_id=uuid4(),
                        session_id=session_id,
                        result_type="BATTLE_WIN",
                        state_revision=2,
                        timestamp=result_timestamp,
                        event_metadata={"source": "test"},
                    )
                )
                session.add(
                    PlayerAction(
                        event_id=uuid4(),
                        session_id=session_id,
                        action_type="ASCEND",
                        price=None,
                        timestamp=result_timestamp + timedelta(seconds=1),
                        state_revision=3,
                        accepted=True,
                        rejected_reason=None,
                        event_metadata={"source": "test"},
                    )
                )
                session.flush()
                with pytest.raises(ScoreCalculationError, match="after the terminal result event"):
                    calculate_session_score(session, session_id=session_id)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_replay_reconstructs_authoritative_timeline_and_restores_snapshot(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        for _ in range(4):
            with Session(engine) as session:
                process_game_tick(session, session_id=session_id)
        action = client.post(
            "/api/v1/game/action",
            json={"session_id": created["session_id"], "action_type": "ASCEND"},
        )
        assert action.status_code == 201
        with Session(engine) as session:
            record_risk_event(
                session,
                session_id=session_id,
                risk_type="PRESSURE_EXPOSURE",
                severity=RiskSeverity.HIGH,
                value=Decimal("50"),
                metadata={"source": "game_engine"},
            )
        completed = client.post(
            f"/internal/game/session/{created['session_id']}/complete",
            json={"result": {"outcome": "victory"}},
        )
        assert completed.status_code == 200

        with Session(engine) as session:
            snapshot = create_replay_snapshot(
                session,
                session_id=session_id,
                state_revision=6,
            )
            snapshot_id = snapshot.id

        first_response = client.get(f"/api/v1/game/replay/{created['session_id']}")
        second_response = client.get(f"/api/v1/game/replay/{created['session_id']}")

        assert first_response.status_code == 200
        assert second_response.status_code == 200
        assert first_response.json() == second_response.json()
        body = first_response.json()
        assert body["session_id"] == created["session_id"]
        assert body["replay_version"] == "replay_v1"
        assert len(body["timeline_digest"]) == 64
        assert body["snapshot"] == {
            "available": True,
            "restored": True,
            "snapshot_id": str(snapshot_id),
            "state_revision": 6,
            "last_event_index": 6,
            "timeline_prefix_digest": body["snapshot"]["timeline_prefix_digest"],
        }
        assert [event["event_type"] for event in body["events"]] == [
            "GAME_TICK",
            "GAME_TICK",
            "GAME_TICK",
            "GAME_TICK",
            "BOSS_EVENT",
            "PLAYER_ACTION",
            "RISK",
            "GAME_RESULT",
            "SCORE",
            "SCORE",
            "SCORE",
            "SCORE",
        ]
        assert [event["state_revision"] for event in body["events"]] == sorted(
            event["state_revision"] for event in body["events"]
        )
        assert body["state"] == {
            "battle": {"player_hp": 100, "boss_hp": 100, "state": "FINISHED", "revision": 7},
            "player": {
                "last_action": {
                    "event_id": body["events"][5]["event_id"],
                    "action_type": "ASCEND",
                    "accepted": True,
                    "rejected_reason": None,
                    "price": None,
                    "metadata": {"source": "game_action_api"},
                },
                "accepted_actions": 1,
                "rejected_actions": 0,
            },
            "boss": {"state": "WARNING", "last_event_tick": 4},
            "risk": {
                "event_count": 1,
                "last_event": {
                    "event_id": body["events"][6]["event_id"],
                    "risk_type": "PRESSURE_EXPOSURE",
                    "severity": "HIGH",
                    "value": "50.0000",
                    "metadata": {"source": "game_engine"},
                },
            },
            "score": {
                "version": "score_engine_v1",
                "components": {
                    "PERFORMANCE": "20.0000",
                    "DECISION": "25.0000",
                    "RISK": "15.0000",
                    "DISCIPLINE": "15.0000",
                },
                "total_score": "75.0000",
            },
            "result": {
                "event_id": body["events"][7]["event_id"],
                "result_type": "BATTLE_WIN",
                "metadata": {
                    "source": "internal_game_session_complete",
                    "result": {"outcome": "victory"},
                },
            },
        }

        with pytest.raises(DBAPIError, match="replay_snapshots are immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE replay_snapshots SET state_revision = state_revision "
                        "WHERE id = :snapshot_id"
                    ),
                    {"snapshot_id": str(snapshot_id)},
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_replay_detects_missing_boss_source_tick(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, _ = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    completed = client.post(
        f"/internal/game/session/{created['session_id']}/complete",
        json={"result": {"outcome": "victory"}},
    )
    assert completed.status_code == 200
    engine = create_engine(database_url)

    try:
        with Session(engine) as session:
            with session.begin():
                session.add(
                    BossEvent(
                        event_id=uuid4(),
                        session_id=session_id,
                        event_type="LIQUIDITY_SPIKE",
                        severity="MEDIUM",
                        tick_number=999,
                        event_metadata={"state_revision": 999, "boss_state": "WARNING"},
                    )
                )

        response = client.get(f"/api/v1/game/replay/{created['session_id']}")

        assert response.status_code == 409
        assert response.json() == {"detail": "Boss event has no immutable source tick."}
    finally:
        engine.dispose()


@pytest.mark.integration
def test_achievement_engine_awards_v1_rules_from_verified_replays_once(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    engine = create_engine(database_url)

    try:
        first_session = _create_session(client)
        first_completed = client.post(
            f"/internal/game/session/{first_session['session_id']}/complete",
            json={"result": {"outcome": "loss"}},
        )
        assert first_completed.status_code == 200

        winning_session = _create_session(client)
        winning_session_id = UUID(winning_session["session_id"])
        for _ in range(5):
            with Session(engine) as session:
                process_game_tick(session, session_id=winning_session_id)
        action = client.post(
            "/api/v1/game/action",
            json={"session_id": winning_session["session_id"], "action_type": "ASCEND"},
        )
        assert action.status_code == 201
        winning_completed = client.post(
            f"/internal/game/session/{winning_session['session_id']}/complete",
            json={"result": {"outcome": "victory"}},
        )
        assert winning_completed.status_code == 200

        repeated_session = _create_session(client)
        repeated_completed = client.post(
            f"/internal/game/session/{repeated_session['session_id']}/complete",
            json={"result": {"outcome": "victory"}},
        )
        assert repeated_completed.status_code == 200

        with Session(engine) as session:
            awarded = list(
                session.execute(
                    select(
                        AchievementDefinition.code,
                        UserAchievement.session_id,
                        UserAchievement.event_id,
                        AchievementUnlockEvent.source_event_id,
                    )
                    .join(
                        UserAchievement,
                        UserAchievement.achievement_id == AchievementDefinition.id,
                    )
                    .join(
                        AchievementUnlockEvent,
                        AchievementUnlockEvent.event_id == UserAchievement.event_id,
                    )
                    .where(UserAchievement.user_id == user_id)
                    .order_by(AchievementDefinition.code)
                )
            )

            assert [row.code for row in awarded] == [
                "BOSS_HUNTER",
                "DISCIPLINED_TRADER",
                "FIRST_BREACH",
                "FIRST_WIN",
            ]
            assert {
                row.code: row.session_id
                for row in awarded
            } == {
                "FIRST_BREACH": UUID(first_session["session_id"]),
                "FIRST_WIN": winning_session_id,
                "BOSS_HUNTER": winning_session_id,
                "DISCIPLINED_TRADER": winning_session_id,
            }
            assert all(row.event_id != row.source_event_id for row in awarded)

        for table_name in ("achievement_unlock_events", "user_achievements"):
            with pytest.raises(DBAPIError, match=f"{table_name} are immutable"):
                with engine.begin() as connection:
                    connection.execute(text(f"UPDATE {table_name} SET event_id = event_id"))
    finally:
        engine.dispose()


@pytest.mark.integration
def test_achievement_engine_rejects_unverified_source_history(
    game_client: tuple[TestClient, str, UUID],
) -> None:
    client, database_url, user_id = game_client
    created = _create_session(client)
    session_id = UUID(created["session_id"])
    engine = create_engine(database_url)

    try:
        with pytest.raises(AchievementEvaluationError, match="not replay-verified"):
            with Session(engine) as session:
                with session.begin():
                    evaluate_session_achievements(
                        session,
                        session_id=session_id,
                        user_id=user_id,
                    )
        with Session(engine) as session:
            assert (
                session.scalar(select(UserAchievement.id).where(UserAchievement.user_id == user_id))
                is None
            )
    finally:
        engine.dispose()
