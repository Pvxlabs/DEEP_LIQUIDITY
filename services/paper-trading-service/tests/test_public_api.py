from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from deep_liquidity_backend.trusted_context import TRUSTED_CONTEXT_HEADER, issue_trusted_request_context
from deep_liquidity_market import MarketRead, MarketDataStatus, Ticker
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from deep_liquidity_paper_trading_service.config import get_settings
from deep_liquidity_paper_trading_service.context import PAPER_TRADING_SERVICE_CONTEXT

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
TEST_SIGNING_KEY = "paper-trading-test-signing-key"


class _StubMarketProvider:
    def __init__(self, prices: dict[str, Decimal]) -> None:
        self._prices = prices
        self._now = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        price = self._prices[symbol]
        return MarketRead(
            status=MarketDataStatus.FRESH,
            observed_at=self._now,
            max_age_ms=5000,
            data=Ticker(
                symbol=symbol,
                price=float(price),
                volume=1500.0,
                timestamp=self._now,
            ),
        )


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
                    "username": f"pt_{user_id.hex[:20]}",
                    "password_hash": "test-password-hash",
                },
            )
    finally:
        engine.dispose()
    return user_id


def _auth_headers(user_id: UUID) -> dict[str, str]:
    token = issue_trusted_request_context(
        signing_key=TEST_SIGNING_KEY,
        user_id=user_id,
        request_id=uuid4(),
        service_context=PAPER_TRADING_SERVICE_CONTEXT,
        ttl_seconds=60,
    )
    return {TRUSTED_CONTEXT_HEADER: token}


@pytest.mark.integration
def test_paper_trading_public_api_lifecycle_and_adr0004_boundary(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", TEST_SIGNING_KEY)
    monkeypatch.setenv("PAPER_TRADING_MARKET_SOURCE", "none")
    get_settings.cache_clear()

    command.upgrade(Config(str(MIGRATIONS_CONFIG)), "head")
    user_id = _insert_user(database_url)
    headers = _auth_headers(user_id)

    from deep_liquidity_paper_trading_service.main import create_app

    app = create_app()
    app.state.market_provider = _StubMarketProvider(
        {"BTC-USDT": Decimal("50000"), "ETH-USDT": Decimal("2500")}
    )

    with TestClient(app) as client:
        # Unauthenticated request rejected
        unauth = client.get("/api/v1/paper-trading/account")
        assert unauth.status_code == 401

        # ADR-0004: reserved live-trading namespace must not be exposed
        reserved = client.post("/api/v1/trading/order", json={}, headers=headers)
        assert reserved.status_code == 404

        # Initialize account
        created = client.post("/api/v1/paper-trading/account", headers=headers)
        assert created.status_code == 201, created.text
        account_data = created.json()
        assert account_data["user_id"] == str(user_id)
        assert Decimal(account_data["balance"]) == Decimal("10000")
        assert account_data["currency"] == "USDT"

        # Duplicate initialization rejected with 409
        duplicate = client.post("/api/v1/paper-trading/account", headers=headers)
        assert duplicate.status_code == 409

        # Fetch account
        fetched = client.get("/api/v1/paper-trading/account", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["id"] == account_data["id"]

        # Place MARKET BUY order (0.1 BTC @ 50,000)
        market_buy = client.post(
            "/api/v1/paper-trading/orders",
            json={
                "symbol": "BTC-USDT",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": "0.1",
            },
            headers=headers,
        )
        assert market_buy.status_code == 201, market_buy.text
        buy_data = market_buy.json()
        assert buy_data["status"] == "FILLED"
        assert Decimal(buy_data["quantity"]) == Decimal("0.1")

        # Place LIMIT BUY order and cancel it
        limit_buy = client.post(
            "/api/v1/paper-trading/orders",
            json={
                "symbol": "ETH-USDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "1",
                "price": "2000",
            },
            headers=headers,
        )
        assert limit_buy.status_code == 201, limit_buy.text
        limit_data = limit_buy.json()
        assert limit_data["status"] == "CREATED"

        cancelled = client.post(
            f"/api/v1/paper-trading/orders/{limit_data['id']}/cancel",
            headers=headers,
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"

        # List orders
        orders = client.get("/api/v1/paper-trading/orders", headers=headers)
        assert orders.status_code == 200
        assert len(orders.json()) == 2

        # List positions
        positions = client.get("/api/v1/paper-trading/positions", headers=headers)
        assert positions.status_code == 200
        pos_list = positions.json()
        assert len(pos_list) == 1
        assert pos_list[0]["symbol"] == "BTC-USDT"
        assert Decimal(pos_list[0]["quantity"]) == Decimal("0.1")

        # Portfolio snapshot
        portfolio = client.get("/api/v1/paper-trading/portfolio", headers=headers)
        assert portfolio.status_code == 200
        portfolio_data = portfolio.json()
        assert len(portfolio_data["positions"]) == 1
        assert Decimal(portfolio_data["equity"]) > Decimal("0")

        # Trade history
        trades = client.get("/api/v1/paper-trading/trades", headers=headers)
        assert trades.status_code == 200
        trade_page = trades.json()
        assert len(trade_page["entries"]) == 1
        assert trade_page["entries"][0]["symbol"] == "BTC-USDT"

    get_settings.cache_clear()
