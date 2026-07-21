from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError, DataError
from sqlalchemy.orm import Session

from deep_liquidity_paper_trading_service.models import (
    VirtualAccount,
    VirtualAccountAuditEvent,
    VirtualAccountStatus,
)
from deep_liquidity_paper_trading_service.services import (
    VirtualAccountAlreadyExistsError,
    VirtualAccountLifecycleError,
    create_virtual_account,
    transition_virtual_account,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_CONFIG = REPOSITORY_ROOT / "packages/backend-foundation/alembic.ini"
PREVIOUS_REVISION = "20260721_0013"
HEAD_REVISION = "20260721_0014"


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


@pytest.mark.integration
def test_virtual_account_migration_upgrade_downgrade_and_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    _configure_environment(monkeypatch, database_url)
    config = Config(str(MIGRATIONS_CONFIG))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, PREVIOUS_REVISION)
        assert "virtual_accounts" not in inspect(engine).get_table_names()

        command.upgrade(config, HEAD_REVISION)
        tables = set(inspect(engine).get_table_names())
        assert {"virtual_accounts", "virtual_account_audit_events"} <= tables
        account_columns = {item["name"] for item in inspect(engine).get_columns("virtual_accounts")}
        assert {
            "id",
            "user_id",
            "currency",
            "balance",
            "available_balance",
            "status",
            "created_at",
            "updated_at",
        } <= account_columns

        command.downgrade(config, PREVIOUS_REVISION)
        assert "virtual_accounts" not in inspect(engine).get_table_names()
        command.upgrade(config, HEAD_REVISION)
        assert "virtual_account_audit_events" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_account_creation_uses_server_defaults_and_immutable_audit(migrated_database: str) -> None:
    user_id = _insert_user(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            account = create_virtual_account(session, user_id=user_id)
            account_id = account.id
        with Session(engine) as session:
            stored_account = session.get(VirtualAccount, account_id)
            audits = tuple(
                session.scalars(
                    select(VirtualAccountAuditEvent).where(
                        VirtualAccountAuditEvent.account_id == account_id
                    )
                )
            )

        assert stored_account is not None
        assert stored_account.currency == "USDT"
        assert stored_account.balance == Decimal("10000.00000000")
        assert stored_account.available_balance == Decimal("10000.00000000")
        assert stored_account.status == "ACTIVE"
        assert len(audits) == 1
        assert audits[0].event_type == "VIRTUAL_ACCOUNT_CREATED"
        assert audits[0].user_id == user_id
        assert audits[0].event_provenance["operation"] == "create"

        with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="immutable"):
                connection.execute(
                    text("UPDATE virtual_account_audit_events SET operator = 'tampered'")
                )
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_duplicate_account_is_rejected(migrated_database: str) -> None:
    user_id = _insert_user(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            create_virtual_account(session, user_id=user_id)
        with Session(engine) as session:
            with pytest.raises(VirtualAccountAlreadyExistsError, match="already has"):
                create_virtual_account(session, user_id=user_id)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_account_lifecycle_accepts_only_server_valid_transitions(migrated_database: str) -> None:
    user_id = _insert_user(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            account = create_virtual_account(session, user_id=user_id)
            account_id = account.id
        with Session(engine) as session:
            locked = transition_virtual_account(
                session,
                account_id=account_id,
                target_status=VirtualAccountStatus.LOCKED,
            )
            assert locked.status == "LOCKED"
        with Session(engine) as session:
            closed = transition_virtual_account(
                session,
                account_id=account_id,
                target_status=VirtualAccountStatus.CLOSED,
            )
            assert closed.status == "CLOSED"
        with Session(engine) as session:
            with pytest.raises(VirtualAccountLifecycleError, match="CLOSED to ACTIVE"):
                transition_virtual_account(
                    session,
                    account_id=account_id,
                    target_status=VirtualAccountStatus.ACTIVE,
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_account_and_audit_roll_back_together_when_audit_insert_fails(
    migrated_database: str,
) -> None:
    user_id = _insert_user(migrated_database)
    engine = create_engine(migrated_database)
    try:
        with Session(engine) as session:
            with pytest.raises(DataError):
                create_virtual_account(session, user_id=user_id, operator="x" * 129)
        with Session(engine) as session:
            assert (
                session.scalar(select(VirtualAccount.id).where(VirtualAccount.user_id == user_id))
                is None
            )
            assert (
                session.scalar(
                    select(VirtualAccountAuditEvent.event_id).where(
                        VirtualAccountAuditEvent.user_id == user_id
                    )
                )
                is None
            )
    finally:
        engine.dispose()
