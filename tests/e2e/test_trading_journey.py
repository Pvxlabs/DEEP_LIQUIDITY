from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from deep_liquidity_paper_trading_service.models import (
    Execution,
    Order,
    PortfolioSnapshot,
    Position,
    TradeLedgerEntry,
    VirtualAccount,
    VirtualAccountAuditEvent,
)
from deep_liquidity_paper_trading_service.schemas import OrderIntent
from deep_liquidity_paper_trading_service.services import (
    apply_market_ticker,
    place_market_order,
    replay_portfolio,
    verify_trade_provenance,
)

from fixtures import (
    create_trading_account,
    deterministic_trading_order_scenario,
    register_identity,
)


def test_virtual_account_to_portfolio_journey(auth_client, e2e_engine: Engine) -> None:
    identity = register_identity(auth_client, label="trading")
    account_id = create_trading_account(e2e_engine, user_id=identity.user_id)
    scenario = deterministic_trading_order_scenario()

    with Session(e2e_engine) as database_session:
        buy_order = place_market_order(
            database_session,
            account_id=account_id,
            intent=OrderIntent(
                symbol="BTC-USDT",
                side="BUY",
                order_type="MARKET",
                quantity=Decimal("1"),
            ),
            market_event=scenario.buy,
        )
        buy_order_id = buy_order.id
    with Session(e2e_engine) as database_session:
        updates = apply_market_ticker(database_session, market_event=scenario.mark)
    with Session(e2e_engine) as database_session:
        sell_order = place_market_order(
            database_session,
            account_id=account_id,
            intent=OrderIntent(
                symbol="BTC-USDT",
                side="SELL",
                order_type="MARKET",
                quantity=Decimal("1"),
            ),
            market_event=scenario.sell,
        )
        sell_order_id = sell_order.id

    with Session(e2e_engine) as database_session:
        account = database_session.get(VirtualAccount, account_id)
        orders = tuple(
            database_session.scalars(
                select(Order).where(Order.account_id == account_id).order_by(Order.created_at)
            )
        )
        executions = tuple(
            database_session.scalars(
                select(Execution).join(Order).where(Order.account_id == account_id).order_by(Execution.timestamp)
            )
        )
        ledger = tuple(
            database_session.scalars(
                select(TradeLedgerEntry)
                .where(TradeLedgerEntry.account_id == account_id)
                .order_by(TradeLedgerEntry.timestamp, TradeLedgerEntry.id)
            )
        )
        position = database_session.scalar(select(Position).where(Position.account_id == account_id))
        snapshots = tuple(
            database_session.scalars(
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.account_id == account_id)
                .order_by(PortfolioSnapshot.timestamp, PortfolioSnapshot.id)
            )
        )
        creation_audit = database_session.scalar(
            select(VirtualAccountAuditEvent).where(VirtualAccountAuditEvent.account_id == account_id)
        )

    first_replay = replay_portfolio(ledger)
    second_replay = replay_portfolio(reversed(ledger))
    assert len(updates) == 1
    assert account is not None and account.status == "ACTIVE"
    assert [(order.id, order.status) for order in orders] == [
        (buy_order_id, "FILLED"),
        (sell_order_id, "FILLED"),
    ]
    assert [execution.market_sequence for execution in executions] == [1, 3]
    assert len(ledger) == 2 and all(verify_trade_provenance(entry) for entry in ledger)
    assert creation_audit is not None and creation_audit.event_type == "VIRTUAL_ACCOUNT_CREATED"
    assert position is not None
    assert position.quantity == Decimal("0.00000000")
    assert position.realized_pnl == Decimal("19.88000000")
    assert position.unrealized_pnl == Decimal("0.00000000")
    assert len(snapshots) == 3
    assert snapshots[-1].realized_pnl == Decimal("19.88000000")
    assert first_replay == second_replay
    assert first_replay[0].realized_pnl == Decimal("19.88000000")

    with pytest.raises(DBAPIError, match="immutable"):
        with e2e_engine.begin() as connection:
            connection.execute(
                text("UPDATE trade_ledger_entries SET fee = fee WHERE account_id = :account_id"),
                {"account_id": str(account_id)},
            )
