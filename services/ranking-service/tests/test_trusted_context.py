from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from deep_liquidity_ranking_service.config import get_settings

TRUSTED_CONTEXT_SIGNING_KEY = "ranking-context-test-key-with-at-least-thirty-two-characters"


def test_production_ranking_route_rejects_forged_user_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/ranking")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", TRUSTED_CONTEXT_SIGNING_KEY)
    get_settings.cache_clear()

    from deep_liquidity_ranking_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(
            "/api/v1/ranking/global",
            params={"period": "DAILY:2026-07-21"},
            headers={"x-deep-liquidity-user-id": str(uuid4())},
        )
    app.state.database.dispose()
    get_settings.cache_clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Trusted API Gateway user context is required."}
