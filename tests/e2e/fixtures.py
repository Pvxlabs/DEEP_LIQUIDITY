from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from deep_liquidity_game_service.models import (
    GameResultEvent,
    PlayerActionType,
    PositionDirection,
    RiskSeverity,
    SessionScore,
)
from deep_liquidity_game_service.schemas import CreateGameSessionRequest
from deep_liquidity_game_service.services import (
    complete_game_session,
    create_game_session,
    load_replay,
    process_game_tick,
    record_battle_position_snapshot,
    record_player_action,
    record_risk_event,
)
from deep_liquidity_market import MarketEvent, MarketEventKind, Ticker
from deep_liquidity_paper_trading_service.services import create_virtual_account
from deep_liquidity_ranking_service.services.cache import CachedLeaderboardProjection


E2E_DAY = datetime(2026, 7, 21, tzinfo=UTC)


@dataclass(frozen=True)
class RegisteredIdentity:
    user_id: UUID
    access_token: str
    refresh_token: str
    username: str


@dataclass(frozen=True)
class GameJourneyEvidence:
    session_id: UUID
    result_event_id: UUID
    completed_at: datetime
    total_score: Decimal
    score_input_digest: str
    replay_digest: str
    replay_event_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class TradingOrderScenario:
    buy: MarketEvent[object]
    mark: MarketEvent[object]
    sell: MarketEvent[object]


class InMemoryLeaderboardCache:
    """A test-only projection reader that accepts only persisted leaderboard output."""

    def __init__(self) -> None:
        self.projection: CachedLeaderboardProjection | None = None

    def replace(self, projection: CachedLeaderboardProjection) -> None:
        self.projection = projection

    def get_active_projection(
        self,
        *,
        period_type: str,
        period_key: str,
    ) -> CachedLeaderboardProjection | None:
        if self.projection is None:
            return None
        if (self.projection.period_type, self.projection.period_key) != (period_type, period_key):
            return None
        return self.projection


def register_identity(client: TestClient, *, label: str) -> RegisteredIdentity:
    registration = client.post(
        "/auth/register",
        json={
            "email": f"{label}@e2e.example.com",
            "username": f"e2e_{label}",
            "password": "E2ERegressionPassword2026",
        },
    )
    assert registration.status_code == 201, registration.text
    registered = registration.json()

    login = client.post(
        "/auth/login",
        json={"email": f"{label}@e2e.example.com", "password": "E2ERegressionPassword2026"},
        headers={"user-agent": "DLQ-084 E2E regression"},
    )
    assert login.status_code == 200, login.text
    tokens = login.json()
    identity = client.get("/auth/me", headers={"authorization": f"Bearer {tokens['access_token']}"})
    assert identity.status_code == 200, identity.text
    assert identity.json()["user_id"] == registered["user_id"]

    return RegisteredIdentity(
        user_id=UUID(registered["user_id"]),
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        username=registered["username"],
    )


def complete_game_journey(
    engine: Engine,
    *,
    user_id: UUID,
    full_battle: bool,
) -> GameJourneyEvidence:
    with Session(engine) as database_session:
        game_session = create_game_session(
            database_session,
            user_id=user_id,
            request=CreateGameSessionRequest(symbol="BTC-USDT", mode="BREACH"),
        )
        session_id = game_session.id

    if full_battle:
        for _ in range(5):
            with Session(engine) as database_session:
                process_game_tick(database_session, session_id=session_id)
        with Session(engine) as database_session:
            record_player_action(
                database_session,
                session_id=session_id,
                user_id=user_id,
                action_type=PlayerActionType.ASCEND,
            )
        with Session(engine) as database_session:
            record_battle_position_snapshot(
                database_session,
                session_id=session_id,
                direction=PositionDirection.LONG,
                size=Decimal("2"),
                entry_value=Decimal("100"),
                exit_value=Decimal("110"),
                leverage=Decimal("2"),
                realized_pnl=Decimal("20"),
            )
        with Session(engine) as database_session:
            record_risk_event(
                database_session,
                session_id=session_id,
                risk_type="PRESSURE_EXPOSURE",
                severity=RiskSeverity.HIGH,
                value=Decimal("50"),
                metadata={"source": "dlq084-e2e"},
            )

    with Session(engine) as database_session:
        complete_game_session(
            database_session,
            session_id=session_id,
            result={"outcome": "victory"},
        )

    with Session(engine) as database_session:
        score = database_session.scalar(select(SessionScore).where(SessionScore.session_id == session_id))
        result = database_session.scalar(
            select(GameResultEvent).where(GameResultEvent.session_id == session_id)
        )
        replay = load_replay(database_session, session_id=session_id)
        assert score is not None
        assert result is not None
        return GameJourneyEvidence(
            session_id=session_id,
            result_event_id=result.event_id,
            completed_at=result.timestamp,
            total_score=score.total_score,
            score_input_digest=score.input_provenance["input_digest"],
            replay_digest=replay.timeline_digest,
            replay_event_ids=tuple(event.event_id for event in replay.events),
        )


def deterministic_ticker(
    *,
    label: str,
    price: str,
    sequence: int,
    timestamp: datetime,
) -> MarketEvent[object]:
    return MarketEvent(
        event_id=uuid5(NAMESPACE_URL, f"dlq084:{label}:{sequence}"),
        kind=MarketEventKind.TICKER,
        sequence=sequence,
        payload=Ticker(
            symbol="BTC-USDT",
            price=Decimal(price),
            volume=Decimal("1000"),
            timestamp=timestamp,
        ),
        timestamp=timestamp,
    )


def create_trading_account(engine: Engine, *, user_id: UUID) -> UUID:
    with Session(engine) as database_session:
        account = create_virtual_account(
            database_session,
            user_id=user_id,
            provenance={"source": "dlq084-e2e"},
        )
        return account.id


def deterministic_trading_order_scenario() -> TradingOrderScenario:
    start = E2E_DAY + timedelta(hours=12)
    return TradingOrderScenario(
        buy=deterministic_ticker(
            label="trading-buy",
            price="100",
            sequence=1,
            timestamp=start,
        ),
        mark=deterministic_ticker(
            label="trading-mark",
            price="110",
            sequence=2,
            timestamp=start + timedelta(seconds=1),
        ),
        sell=deterministic_ticker(
            label="trading-sell",
            price="120",
            sequence=3,
            timestamp=start + timedelta(seconds=2),
        ),
    )
