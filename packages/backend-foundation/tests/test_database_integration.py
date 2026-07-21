from __future__ import annotations

import pytest
from sqlalchemy import event, text

from deep_liquidity_backend.database import Database

@pytest.mark.integration
def test_database_connection(database_url: str) -> None:
    database = Database(database_url)
    try:
        assert database.ping() is True
    finally:
        database.dispose()


@pytest.mark.integration
def test_session_lifecycle_returns_connection_to_pool(database_url: str) -> None:
    database = Database(database_url, pool_size=1, max_overflow=0)
    checkins: list[object] = []

    def record_checkin(*_args: object) -> None:
        checkins.append(object())

    event.listen(database.engine, "checkin", record_checkin)
    try:
        with database.session() as session:
            assert session.execute(text("SELECT 1")).scalar_one() == 1

        assert checkins
    finally:
        database.dispose()
