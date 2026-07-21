from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from deep_liquidity_market import MarketEvent, MarketEventKind, Ticker
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_paper_trading_service.models import (
    Execution,
    Order,
    PaperTradingAuditEvent,
    Position,
    VirtualAccount,
)
from deep_liquidity_paper_trading_service.schemas import OrderIntent
from deep_liquidity_paper_trading_service.services import (
    InvalidOrderLifecycleError,
    cancel_order,
    create_order,
    create_virtual_account,
    place_market_order,
    submit_order,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0014"
HEAD_REVISION = "20260721_0015"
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


def _insert_user(database_url: str) -> UUID:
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
                    "username": f"user_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                },
            )
    finally:
        engine.dispose()
    return user_id


def _account_id(database_url: str) -> UUID:
    user_id = _insert_user(database_url)
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            return create_virtual_account(session, user_id=user_id).id
    finally:
        engine.dispose()


def _ticker_event(*, price: str, sequence: int = 1) -> MarketEvent[object]:
    ticker = Ticker(
        symbol="BTC-USDT", price=Decimal(price), volume=Decimal("1000"), timestamp=MARKET_TIME
    )
    return MarketEvent(
        event_id=uuid4(),
        kind=MarketEventKind.TICKER,
        sequence=sequence,
        payload=ticker,
        timestamp=MARKET_TIME,
    )


@pytest.mark.integration
def test_order_simulation_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "orders" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        tables = set(inspect(engine).get_table_names())
        assert {"orders", "executions", "positions", "paper_trading_audit_events"} <= tables
        execution_columns = {item["name"] for item in inspect(engine).get_columns("executions")}
        assert {
            "id",
            "order_id",
            "price",
            "quantity",
            "timestamp",
            "created_at",
            "fee",
            "market_event_id",
            "market_sequence",
            "execution_policy_version",
        } <= execution_columns

        command.downgrade(config, PREVIOUS_REVISION)
        assert "orders" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "paper_trading_audit_events" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_limit_order_creation_reserves_balance_and_cancel_releases_it(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    intent = OrderIntent(
        symbol="BTC-USDT",
        side="BUY",
        order_type="LIMIT",
        quantity=Decimal("1"),
        price=Decimal("100"),
    )
    try:
        with Session(engine) as session:
            order = create_order(session, account_id=account_id, intent=intent)
            order_id = order.id
            assert order.status == "CREATED"
            assert order.reserved_balance == Decimal("100.10000000")
        with Session(engine) as session:
            account = session.get(VirtualAccount, account_id)
            assert account is not None
            assert account.balance == Decimal("10000.00000000")
            assert account.available_balance == Decimal("9899.90000000")
        with Session(engine) as session:
            cancelled = cancel_order(session, order_id=order_id)
            assert cancelled.status == "CANCELLED"
        with Session(engine) as session:
            account = session.get(VirtualAccount, account_id)
            events = tuple(
                session.scalars(
                    select(PaperTradingAuditEvent.event_type)
                    .where(PaperTradingAuditEvent.order_id == order_id)
                    .order_by(PaperTradingAuditEvent.created_at, PaperTradingAuditEvent.event_id)
                )
            )

        assert account is not None
        assert account.available_balance == Decimal("10000.00000000")
        assert events == ("ORDER_CREATED", "ORDER_CANCELLED")
    finally:
        engine.dispose()


@pytest.mark.integration
def test_market_fill_updates_cash_position_execution_and_audit(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    intent = OrderIntent(symbol="BTC-USDT", side="BUY", order_type="MARKET", quantity="2")
    event = _ticker_event(price="100", sequence=7)
    try:
        with Session(engine) as session:
            order = place_market_order(
                session,
                account_id=account_id,
                intent=intent,
                market_event=event,
            )
            order_id = order.id
        with Session(engine) as session:
            stored_order = session.get(Order, order_id)
            account = session.get(VirtualAccount, account_id)
            position = session.scalar(select(Position).where(Position.account_id == account_id))
            execution = session.scalar(select(Execution).where(Execution.order_id == order_id))
            events = tuple(
                session.scalars(
                    select(PaperTradingAuditEvent.event_type)
                    .where(PaperTradingAuditEvent.order_id == order_id)
                    .order_by(PaperTradingAuditEvent.created_at, PaperTradingAuditEvent.event_id)
                )
            )

        assert stored_order is not None and stored_order.status == "FILLED"
        assert stored_order.filled_quantity == Decimal("2.00000000")
        assert account is not None
        assert account.balance == Decimal("9799.80000000")
        assert account.available_balance == Decimal("9799.80000000")
        assert position is not None
        assert position.side == "LONG"
        assert position.quantity == Decimal("2.00000000")
        assert position.average_entry_price == Decimal("100.00000000")
        assert position.mark_price == Decimal("100.00000000")
        assert execution is not None
        assert execution.price == Decimal("100.00000000")
        assert execution.fee == Decimal("0.20000000")
        assert execution.market_event_id == event.event_id
        assert execution.market_sequence == 7
        assert execution.market_provenance["market_event_id"] == str(event.event_id)
        assert set(events) == {
            "ORDER_CREATED",
            "ORDER_FILLED",
            "POSITION_UPDATED",
            "TRADE_EXECUTED",
            "TRADE_RECORDED",
            "PORTFOLIO_SNAPSHOT_CREATED",
            "PNL_UPDATED",
        }

        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(text("UPDATE executions SET price = 1"))
            connection.rollback()
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(
                    text("UPDATE paper_trading_audit_events SET operator = 'tampered'")
                )
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_sell_fill_updates_position_and_realized_pnl(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            place_market_order(
                session,
                account_id=account_id,
                intent=OrderIntent(
                    symbol="BTC-USDT", side="BUY", order_type="MARKET", quantity="2"
                ),
                market_event=_ticker_event(price="100", sequence=1),
            )
        with Session(engine) as session:
            sell_order = place_market_order(
                session,
                account_id=account_id,
                intent=OrderIntent(
                    symbol="BTC-USDT", side="SELL", order_type="MARKET", quantity="1"
                ),
                market_event=_ticker_event(price="120", sequence=2),
            )
            sell_order_id = sell_order.id
        with Session(engine) as session:
            account = session.get(VirtualAccount, account_id)
            position = session.scalar(select(Position).where(Position.account_id == account_id))
            sell_execution = session.scalar(
                select(Execution).where(Execution.order_id == sell_order_id)
            )

        assert account is not None
        assert account.balance == Decimal("9919.68000000")
        assert account.available_balance == Decimal("9919.68000000")
        assert position is not None
        assert position.quantity == Decimal("1.00000000")
        assert position.available_quantity == Decimal("1.00000000")
        assert position.realized_pnl == Decimal("19.88000000")
        assert position.unrealized_pnl == Decimal("20.00000000")
        assert sell_execution is not None and sell_execution.fee == Decimal("0.12000000")
    finally:
        engine.dispose()


@pytest.mark.integration
def test_same_account_state_intent_and_market_snapshot_reproduce_execution_economics(
    migrated_database: str,
) -> None:
    account_ids = (_account_id(migrated_database), _account_id(migrated_database))
    engine = create_engine(migrated_database)
    event = _ticker_event(price="123.456", sequence=11)
    intent = OrderIntent(symbol="BTC-USDT", side="BUY", order_type="MARKET", quantity="3")
    try:
        order_ids: list[UUID] = []
        for account_id in account_ids:
            with Session(engine) as session:
                order_ids.append(
                    place_market_order(
                        session,
                        account_id=account_id,
                        intent=intent,
                        market_event=event,
                    ).id
                )
        with Session(engine) as session:
            executions = tuple(
                session.scalars(
                    select(Execution)
                    .where(Execution.order_id.in_(order_ids))
                    .order_by(Execution.order_id)
                )
            )

        assert len(executions) == 2
        assert [
            (
                execution.price,
                execution.quantity,
                execution.fee,
                execution.market_event_id,
                execution.market_sequence,
                execution.execution_policy_version,
                execution.market_provenance,
            )
            for execution in executions
        ] == [
            (
                Decimal("123.45600000"),
                Decimal("3.00000000"),
                Decimal("0.37036800"),
                event.event_id,
                11,
                "paper-execution-v1",
                {
                    "market_event_kind": "TICKER",
                    "market_event_id": str(event.event_id),
                    "market_sequence": 11,
                    "market_timestamp": MARKET_TIME.isoformat(),
                    "ticker_volume": "1000",
                },
            )
        ] * 2
    finally:
        engine.dispose()


@pytest.mark.integration
def test_untriggered_limit_order_stays_submitted_until_triggered(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    intent = OrderIntent(
        symbol="BTC-USDT",
        side="BUY",
        order_type="LIMIT",
        quantity="1",
        price="100",
    )
    try:
        with Session(engine) as session:
            order = create_order(session, account_id=account_id, intent=intent)
            order_id = order.id
        with Session(engine) as session:
            pending = submit_order(
                session,
                order_id=order_id,
                market_event=_ticker_event(price="101", sequence=3),
            )
            assert pending.status == "SUBMITTED"
        with Session(engine) as session:
            filled = submit_order(
                session,
                order_id=order_id,
                market_event=_ticker_event(price="99", sequence=4),
            )
            assert filled.status == "FILLED"
        with Session(engine) as session:
            account = session.get(VirtualAccount, account_id)
            execution = session.scalar(select(Execution).where(Execution.order_id == order_id))

        assert account is not None
        assert account.balance == Decimal("9900.90100000")
        assert account.available_balance == Decimal("9900.90100000")
        assert execution is not None and execution.price == Decimal("99.00000000")
    finally:
        engine.dispose()


@pytest.mark.integration
def test_invalid_order_cannot_change_balance_or_position(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            rejected = place_market_order(
                session,
                account_id=account_id,
                intent=OrderIntent(
                    symbol="BTC-USDT", side="BUY", order_type="MARKET", quantity="100"
                ),
                market_event=_ticker_event(price="200", sequence=10),
            )
            order_id = rejected.id
            assert rejected.status == "REJECTED"
        with Session(engine) as session:
            account = session.get(VirtualAccount, account_id)
            position = session.scalar(select(Position).where(Position.account_id == account_id))
            executions = tuple(
                session.scalars(select(Execution).where(Execution.order_id == order_id))
            )

        assert account is not None
        assert account.balance == Decimal("10000.00000000")
        assert account.available_balance == Decimal("10000.00000000")
        assert position is None
        assert executions == ()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_terminal_order_lifecycle_transition_is_rejected(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            order = place_market_order(
                session,
                account_id=account_id,
                intent=OrderIntent(
                    symbol="BTC-USDT", side="BUY", order_type="MARKET", quantity="1"
                ),
                market_event=_ticker_event(price="100", sequence=5),
            )
            order_id = order.id
        with Session(engine) as session:
            with pytest.raises(InvalidOrderLifecycleError, match="FILLED"):
                cancel_order(session, order_id=order_id)
        with Session(engine) as session:
            stored = session.get(Order, order_id)

        assert stored is not None and stored.status == "FILLED"
    finally:
        engine.dispose()
