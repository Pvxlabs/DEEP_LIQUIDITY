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
    Execution,
    PaperTradingAuditEvent,
    TradeLedgerEntry,
)
from deep_liquidity_paper_trading_service.schemas import OrderIntent
from deep_liquidity_paper_trading_service.services import (
    InternalTradeHistoryContext,
    TradeHistoryCursor,
    create_order,
    create_virtual_account,
    list_trade_history,
    place_market_order,
    submit_order,
    verify_trade_provenance,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0015"
HEAD_REVISION = "20260721_0016"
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
                    "username": f"history_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                },
            )
    finally:
        engine.dispose()
    return user_id


def _account_id(database_url: str) -> UUID:
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            return create_virtual_account(session, user_id=_insert_user(database_url)).id
    finally:
        engine.dispose()


def _ticker_event(
    *,
    symbol: str,
    price: str,
    sequence: int,
    timestamp: datetime,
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


def _place_market_order(
    engine: Engine,
    *,
    account_id: UUID,
    symbol: str,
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
                symbol=symbol,
                side=side,
                order_type="MARKET",
                quantity=quantity,
            ),
            market_event=_ticker_event(
                symbol=symbol,
                price=price,
                sequence=sequence,
                timestamp=timestamp,
            ),
        )
        return order.id


@pytest.mark.integration
def test_trade_history_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "trade_ledger_entries" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        ledger_columns = {
            item["name"] for item in inspect(engine).get_columns("trade_ledger_entries")
        }
        assert {
            "id",
            "execution_id",
            "order_id",
            "account_id",
            "symbol",
            "side",
            "price",
            "quantity",
            "fee",
            "fee_currency",
            "realized_pnl",
            "timestamp",
            "provenance_hash",
            "provenance",
            "created_at",
        } <= ledger_columns

        command.downgrade(config, PREVIOUS_REVISION)
        assert "trade_ledger_entries" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "trade_ledger_entries" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_trade_ledger_is_created_from_execution_with_audit_and_realized_pnl(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        _place_market_order(
            engine,
            account_id=account_id,
            symbol="BTC-USDT",
            side="BUY",
            quantity="2",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        sell_order_id = _place_market_order(
            engine,
            account_id=account_id,
            symbol="BTC-USDT",
            side="SELL",
            quantity="1",
            price="120",
            sequence=2,
            timestamp=MARKET_TIME + timedelta(seconds=1),
        )
        with Session(engine) as session:
            execution = session.scalar(select(Execution).where(Execution.order_id == sell_order_id))
            entry = session.scalar(
                select(TradeLedgerEntry).where(TradeLedgerEntry.order_id == sell_order_id)
            )
            audit_types = set(
                session.scalars(
                    select(PaperTradingAuditEvent.event_type).where(
                        PaperTradingAuditEvent.order_id == sell_order_id
                    )
                )
            )

        assert execution is not None
        assert entry is not None
        assert entry.execution_id == execution.id
        assert entry.account_id == account_id
        assert entry.fee == Decimal("0.12000000")
        assert entry.fee_currency == "USDT"
        assert entry.realized_pnl == Decimal("19.88000000")
        assert entry.provenance["execution"]["market_event_id"] == str(execution.market_event_id)
        assert entry.provenance["market_input"] == execution.market_provenance
        assert verify_trade_provenance(entry)
        assert {"TRADE_EXECUTED", "TRADE_RECORDED"} <= audit_types
    finally:
        engine.dispose()


@pytest.mark.integration
def test_trade_ledger_record_is_immutable_and_provenance_tampering_is_detected(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        order_id = _place_market_order(
            engine,
            account_id=account_id,
            symbol="BTC-USDT",
            side="BUY",
            quantity="1",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        with Session(engine) as session:
            entry = session.scalar(
                select(TradeLedgerEntry).where(TradeLedgerEntry.order_id == order_id)
            )
            assert entry is not None
            assert verify_trade_provenance(entry)
            entry.provenance_hash = "0" * 64
            assert not verify_trade_provenance(entry)

        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(text("UPDATE trade_ledger_entries SET fee = 1"))
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_execution_ledger_and_trade_audits_roll_back_together_when_fill_audit_fails(
    migrated_database: str,
) -> None:
    account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            order = create_order(
                session,
                account_id=account_id,
                intent=OrderIntent(
                    symbol="BTC-USDT",
                    side="BUY",
                    order_type="LIMIT",
                    quantity="1",
                    price="100",
                ),
            )
            order_id = order.id
        with Session(engine) as session:
            with pytest.raises(DBAPIError):
                submit_order(
                    session,
                    order_id=order_id,
                    market_event=_ticker_event(
                        symbol="BTC-USDT",
                        price="99",
                        sequence=1,
                        timestamp=MARKET_TIME,
                    ),
                    operator="x" * 129,
                )
        with Session(engine) as session:
            execution = session.scalar(select(Execution).where(Execution.order_id == order_id))
            ledger_entry = session.scalar(
                select(TradeLedgerEntry).where(TradeLedgerEntry.order_id == order_id)
            )

        assert execution is None
        assert ledger_entry is None
    finally:
        engine.dispose()


@pytest.mark.integration
def test_trade_history_filters_account_scope_and_keyset_pagination(migrated_database: str) -> None:
    account_id = _account_id(migrated_database)
    other_account_id = _account_id(migrated_database)
    engine = create_engine(migrated_database)
    try:
        _place_market_order(
            engine,
            account_id=account_id,
            symbol="BTC-USDT",
            side="BUY",
            quantity="2",
            price="100",
            sequence=1,
            timestamp=MARKET_TIME,
        )
        _place_market_order(
            engine,
            account_id=account_id,
            symbol="ETH-USDT",
            side="BUY",
            quantity="1",
            price="50",
            sequence=2,
            timestamp=MARKET_TIME + timedelta(seconds=1),
        )
        _place_market_order(
            engine,
            account_id=account_id,
            symbol="BTC-USDT",
            side="SELL",
            quantity="1",
            price="120",
            sequence=3,
            timestamp=MARKET_TIME + timedelta(seconds=2),
        )
        _place_market_order(
            engine,
            account_id=other_account_id,
            symbol="BTC-USDT",
            side="BUY",
            quantity="1",
            price="80",
            sequence=4,
            timestamp=MARKET_TIME + timedelta(seconds=3),
        )
        context = InternalTradeHistoryContext(
            account_id=account_id,
            consumer="ranking-reconstruction",
        )
        with Session(engine) as session:
            btc_entries = list_trade_history(session, context=context, symbol="BTC-USDT").entries
            buy_entries = list_trade_history(session, context=context, side="BUY").entries
            period_entries = list_trade_history(
                session,
                context=context,
                start_time=MARKET_TIME + timedelta(seconds=1),
                end_time=MARKET_TIME + timedelta(seconds=1),
            ).entries
            first_page = list_trade_history(session, context=context, limit=1)
            assert first_page.next_cursor is not None
            second_page = list_trade_history(
                session,
                context=context,
                cursor=TradeHistoryCursor.decode(first_page.next_cursor),
                limit=1,
            )

        assert [entry.side for entry in btc_entries] == ["SELL", "BUY"]
        assert [entry.symbol for entry in buy_entries] == ["ETH-USDT", "BTC-USDT"]
        assert [entry.symbol for entry in period_entries] == ["ETH-USDT"]
        assert first_page.entries[0].timestamp == MARKET_TIME + timedelta(seconds=2)
        assert second_page.entries[0].timestamp == MARKET_TIME + timedelta(seconds=1)
    finally:
        engine.dispose()
