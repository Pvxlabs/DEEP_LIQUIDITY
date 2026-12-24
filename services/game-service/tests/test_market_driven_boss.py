from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text

from deep_liquidity_backend.database import Database
from deep_liquidity_game_service.models import (
    BattleState,
    BossEvent,
    BossEventSeverity,
    BossEventType,
    BossStateType,
)
from deep_liquidity_game_service.services.boss import (
    MAX_BOSS_DAMAGE_PER_TICK,
    compute_boss_damage,
)
from deep_liquidity_game_service.services.realtime import build_market_state_message
from deep_liquidity_game_service.services.replay import load_replay
from deep_liquidity_game_service.schemas.session import CreateGameSessionRequest
from deep_liquidity_game_service.services.session import complete_game_session, create_game_session
from deep_liquidity_game_service.services.tick import TickEngine
from deep_liquidity_market import BitgetWebSocketMarketProvider
from deep_liquidity_market.market_state import (
    MarketCondition,
    MarketPressure,
    MarketRegime,
    MarketState,
    MarketTrend,
    MarketVolatility,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
BASE_TIME = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


def _upgrade_db(database_url: str) -> None:
    cfg = Config(str(MIGRATIONS_CONFIG))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def _insert_user(database_url: str, user_id: UUID) -> None:
    engine = create_engine(database_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, username, password_hash, status) "
                    "VALUES (:id, :email, :username, 'hash', 'ACTIVE')"
                ),
                {
                    "id": user_id,
                    "email": f"boss-test-{user_id.hex[:8]}@example.com",
                    "username": f"boss_{user_id.hex[:8]}",
                },
            )
    finally:
        engine.dispose()


def _ticker_frame(price: str, *, offset_s: int, bid_sz: str = "8", ask_sz: str = "2") -> str:
    ts_ms = int((BASE_TIME + timedelta(seconds=offset_s)).timestamp() * 1000)
    return json.dumps(
        {
            "action": "snapshot",
            "arg": {"instType": "SPOT", "channel": "ticker", "instId": "BTCUSDT"},
            "data": [
                {
                    "instId": "BTCUSDT",
                    "lastPr": price,
                    "bidPr": price,
                    "askPr": price,
                    "bidSz": bid_sz,
                    "askSz": ask_sz,
                    "baseVolume": "1200.0",
                    "ts": str(ts_ms),
                }
            ],
        }
    )


def _make_state(
    *,
    trend: MarketTrend = MarketTrend.FLAT,
    volatility: MarketVolatility = MarketVolatility.LOW,
    condition: MarketCondition = MarketCondition.NORMAL,
    regime: MarketRegime = MarketRegime.RANGE,
    pressure: MarketPressure = MarketPressure.LOW,
) -> MarketState:
    return MarketState(
        id=uuid4(),
        symbol="BTC-USDT",
        trend=trend,
        volatility=volatility,
        condition=condition,
        regime=regime,
        pressure=pressure,
        confidence=Decimal("0.85"),
        source_sequence=1,
        classifier_version="market-state-v1",
        source_timestamp=BASE_TIME,
        received_timestamp=BASE_TIME,
        freshness_ms=0,
    )


def test_compute_boss_damage_scales_with_market_stress_and_caps() -> None:
    # Seedless (None) deals zero damage
    assert (
        compute_boss_damage(
            BossStateType.ATTACKING,
            BossEventType.PRESSURE_WAVE,
            BossEventSeverity.HIGH,
            None,
        )
        == 0
    )

    calm = _make_state()
    assert (
        compute_boss_damage(
            BossStateType.WARNING,
            BossEventType.LIQUIDITY_SPIKE,
            BossEventSeverity.MEDIUM,
            calm,
        )
        == 0
    )
    assert (
        compute_boss_damage(
            BossStateType.ATTACKING,
            BossEventType.PRESSURE_WAVE,
            BossEventSeverity.MEDIUM,
            calm,
        )
        == 6
    )

    extreme = _make_state(
        trend=MarketTrend.DOWN,
        volatility=MarketVolatility.HIGH,
        condition=MarketCondition.SHOCK,
        regime=MarketRegime.CONTAMINATION,
        pressure=MarketPressure.HIGH,
    )
    assert (
        compute_boss_damage(
            BossStateType.WARNING,
            BossEventType.LIQUIDITY_SPIKE,
            BossEventSeverity.HIGH,
            extreme,
        )
        == 3
    )
    assert (
        compute_boss_damage(
            BossStateType.ATTACKING,
            BossEventType.SIGNAL_CONTAMINATION,
            BossEventSeverity.HIGH,
            extreme,
        )
        == MAX_BOSS_DAMAGE_PER_TICK
    )
    assert (
        compute_boss_damage(
            BossStateType.RECOVERY,
            BossEventType.SIGNAL_CONTAMINATION,
            BossEventSeverity.MEDIUM,
            extreme,
        )
        == 2
    )


def test_bitget_ws_market_state_drives_boss_damage_and_deterministic_replay(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    _upgrade_db(database_url)
    user_id = uuid4()
    _insert_user(database_url, user_id)

    now = BASE_TIME + timedelta(seconds=3)
    provider = BitgetWebSocketMarketProvider(clock=lambda: now)
    provider.ingest_ws_message(_ticker_frame("50000.00", offset_s=1))
    provider.ingest_ws_message(_ticker_frame("51000.00", offset_s=2))
    shock_state = provider.ingest_ws_message(_ticker_frame("54600.00", offset_s=3))
    assert shock_state is not None
    assert shock_state.condition is MarketCondition.SHOCK

    database = Database(database_url)
    try:
        with database.session() as session:
            created = create_game_session(
                session,
                user_id=user_id,
                request=CreateGameSessionRequest(symbol="BTC-USDT", mode="SOLO"),
            )
            session_id = created.id

        # Market projection includes classified fields
        market_msg = build_market_state_message(
            provider,
            session_id=session_id,
            symbol="BTC-USDT",
            revision=1,
        )
        assert market_msg is not None
        assert market_msg.state.condition == "SHOCK"
        assert market_msg.state.trend == "UP"

        # Tick 1: SHOCK immediately escalates IDLE -> WARNING (bypasses 4-tick wait) and deals 3 chip damage
        engine = TickEngine(database, market_provider=provider)
        ticks_1 = engine.process_active_sessions()
        assert len(ticks_1) == 1

        # Tick 2: WARNING -> ATTACKING under SHOCK deals heavy primary hit
        ticks_2 = engine.process_active_sessions()
        assert len(ticks_2) == 1

        with database.session() as session:
            battle = session.scalar(
                select(BattleState).where(BattleState.session_id == session_id)
            )
            events = list(
                session.scalars(
                    select(BossEvent)
                    .where(BossEvent.session_id == session_id)
                    .order_by(BossEvent.tick_number)
                )
            )
            assert battle is not None
            assert len(events) == 2
            assert events[0].tick_number == 1
            assert events[0].event_metadata["boss_state"] == "WARNING"
            assert events[0].event_metadata["player_damage"] == 3
            assert events[0].event_metadata["market_state"]["condition"] == "SHOCK"

            assert events[1].tick_number == 2
            assert events[1].event_metadata["boss_state"] == "ATTACKING"
            attack_damage = events[1].event_metadata["player_damage"]
            assert attack_damage >= 14
            expected_hp = 100 - 3 - attack_damage
            assert battle.player_hp == expected_hp



        with database.session() as session:
            complete_game_session(session, session_id=session_id, result={"outcome": "WIN"})

        with database.session() as session:
            replay = load_replay(session, session_id=session_id)
            assert replay.state["battle"]["player_hp"] == expected_hp
            assert replay.state["boss"]["state"] == "ATTACKING"
            assert replay.state["boss"]["last_event_tick"] == 2
    finally:
        database.dispose()
