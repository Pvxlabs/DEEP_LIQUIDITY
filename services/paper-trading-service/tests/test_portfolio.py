from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from deep_liquidity_market import MarketEvent, MarketEventKind, Ticker
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_paper_trading_service.models import (
    PaperTradingAuditEvent,
    PortfolioSnapshot,
    Position,
    TradeLedgerEntry,
    VirtualAccount,
)
from deep_liquidity_paper_trading_service.schemas import OrderIntent
from deep_liquidity_paper_trading_service.services import (
    StalePortfolioMarketEventError,
    apply_market_ticker,
    create_virtual_account,
    place_market_order,
    replay_portfolio,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0016"
HEAD_REVISION = "20260721_0017"
MARKET_TIME = datetime(2026, 7, 21, 12, tzinfo=UTC)


def _configure_environment(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")


@pytest.fixture
def migrated_database(monkeypatch: pytest.MonkeyPatch, database_url: str) -> str:
    _configure_environment(monkeypatch, database_url)
    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    return database_url


def _account_id(database_url: str) -> UUID:
    user_id = uuid4()
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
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
                    "username": f"portfolio_{user_id.hex[:18]}",
                    "password_hash": "test-password-hash",
                },
            )
        with Session(engine) as session:
            return create_virtual_account(session, user_id=user_id).id
    finally:
        engine.dispose()


def _ticker_event(
    *,
    price: str,
    sequence: int,
    timestamp: datetime,
    symbol: str = "BTC-USDT",
) -> MarketEvent[object]:
    ticker = Ticker(
        symbol=symbol,
        price=Decimal(price),
        volume=Decimal("1000"),
        timestamp=timestamp,
    )
    return MarketEvent(
        event_id=uuid4(),
        kind=MarketEventKind.TICKER,
        sequence=sequence,
        payload=ticker,
        timestamp=timestamp,
    )


def _fill(
    engine: Engine,
    *,
    account_id: UUID,
    side: str,
    quantity: str,
    price: str,
    sequence: int,
    timestamp: datetime,
) -> UUID:
    with Session(engine) as session:
        order = place_market_order(
            session,
            account_id=account_id,
            intent=OrderIntent(
                symbol="BTC-USDT",
                side=side,
                order_type="MARKET",
                quantity=quantity,
            ),
            market_event=_ticker_event(
                price=price,
                sequence=sequence,
                timestamp=timestamp,
            ),
        )
        return order.id


@pytest.mark.integration
def test_portfolio_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        old_position_columns = {item["name"] for item in inspect(engine).get_columns("positions")}
        assert "entry_price" in old_position_columns
        assert "portfolio_snapshots" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        position_columns = {item["name"] for item in inspect(engine).get_columns("positions")}
        snapshot_columns = {
            item["name"] for item in inspect(engine).get_columns("portfolio_snapshots")
        }
        assert {"average_entry_price", "mark_price", "mark_sequence"} <= position_columns
        assert {
            "id",
            "account_id",
            "balance",
            "equity",
            "unrealized_pnl",
            "realized_pnl",
            "timestamp",
            "created_at",
        } <= snapshot_columns

        command.downgrade(config, PREVIOUS_REVISION)
        restored_columns = {item["name"] for item in inspect(engine).get_columns("positions")}
        assert "entry_price" in restored_columns
        assert "portfolio_snapshots" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "portfolio_snapshots" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_portfolio_creates_positions_snapshots_and_deterministic_average_realized_pnl(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        _fill(
            engine,
            account_id=account_id,
            side="BUY",
            quantity="1",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        _fill(
            engine,
            account_id=account_id,
            side="BUY",
            quantity="1",
            price="200",
            sequence=2,
            timestamp=MARKET_TIME + timedelta(seconds=1),
        )
        _fill(
            engine,
            account_id=account_id,
            side="SELL",
            quantity="1",
            price="220",
            sequence=3,
            timestamp=MARKET_TIME + timedelta(seconds=2),
        )
        with Session(engine) as session:
            position = session.scalar(select(Position).where(Position.account_id == account_id))
            snapshots = tuple(
                session.scalars(
                    select(PortfolioSnapshot)
                    .where(PortfolioSnapshot.account_id == account_id)
                    .order_by(PortfolioSnapshot.timestamp)
                )
            )
            audit_types = set(
                session.scalars(
                    select(PaperTradingAuditEvent.event_type).where(
                        PaperTradingAuditEvent.account_id == account_id
                    )
                )
            )

        assert position is not None
        assert position.quantity == Decimal("1.00000000")
        assert position.available_quantity == Decimal("1.00000000")
        assert position.average_entry_price == Decimal("150.00000000")
        assert position.mark_price == Decimal("220.00000000")
        assert position.realized_pnl == Decimal("69.78000000")
        assert position.unrealized_pnl == Decimal("70.00000000")
        assert len(snapshots) == 3
        assert {"POSITION_UPDATED", "PNL_UPDATED", "PORTFOLIO_SNAPSHOT_CREATED"} <= audit_types
    finally:
        engine.dispose()


@pytest.mark.integration
def test_market_ticker_updates_unrealized_pnl_equity_and_snapshot(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        _fill(
            engine,
            account_id=account_id,
            side="BUY",
            quantity="2",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        mark_event = _ticker_event(
            price="120",
            sequence=2,
            timestamp=MARKET_TIME + timedelta(seconds=1),
        )
        with Session(engine) as session:
            updates = apply_market_ticker(session, market_event=mark_event)
            assert len(updates) == 1
        with Session(engine) as session:
            position = session.scalar(select(Position).where(Position.account_id == account_id))
            account = session.get(VirtualAccount, account_id)
            snapshot = session.scalar(
                select(PortfolioSnapshot).where(
                    PortfolioSnapshot.account_id == account_id,
                    PortfolioSnapshot.source_event_id == mark_event.event_id,
                )
            )

        assert position is not None
        assert account is not None
        assert snapshot is not None
        assert position.mark_price == Decimal("120.00000000")
        assert position.unrealized_pnl == Decimal("40.00000000")
        assert snapshot.unrealized_pnl == Decimal("40.00000000")
        assert snapshot.equity == Decimal("9839.80000000")

        with Session(engine) as session:
            with pytest.raises(StalePortfolioMarketEventError):
                apply_market_ticker(
                    session,
                    market_event=_ticker_event(
                        price="90",
                        sequence=1,
                        timestamp=MARKET_TIME,
                    ),
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_portfolio_replay_is_deterministic_and_snapshots_are_immutable(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        _fill(
            engine,
            account_id=account_id,
            side="BUY",
            quantity="2",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        _fill(
            engine,
            account_id=account_id,
            side="SELL",
            quantity="1",
            price="120",
            sequence=2,
            timestamp=MARKET_TIME + timedelta(seconds=1),
        )
        with Session(engine) as session:
            entries = tuple(
                session.scalars(
                    select(TradeLedgerEntry)
                    .where(TradeLedgerEntry.account_id == account_id)
                    .order_by(TradeLedgerEntry.timestamp, TradeLedgerEntry.id)
                )
            )

        forward = replay_portfolio(entries)
        reverse = replay_portfolio(reversed(entries))
        assert forward == reverse
        assert len(forward) == 1
        assert forward[0].quantity == Decimal("1.00000000")
        assert forward[0].average_entry_price == Decimal("100.00000000")
        assert forward[0].realized_pnl == Decimal("19.88000000")
        assert forward[0].unrealized_pnl == Decimal("20.00000000")

        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(text("UPDATE portfolio_snapshots SET equity = 1"))
            connection.rollback()
    finally:
        engine.dispose()
