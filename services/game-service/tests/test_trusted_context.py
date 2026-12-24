from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from deep_liquidity_game_service.config import get_settings

TRUSTED_CONTEXT_SIGNING_KEY = "game-context-test-key-with-at-least-thirty-two-characters"


def test_production_game_route_rejects_forged_user_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/game")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", TRUSTED_CONTEXT_SIGNING_KEY)
    get_settings.cache_clear()

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/game/session",
            json={"symbol": "BTC-USDT", "mode": "BREACH"},
            headers={"x-deep-liquidity-user-id": str(uuid4())},
        )
    app.state.database.dispose()
    get_settings.cache_clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Trusted API Gateway user context is required."}


def test_production_internal_route_rejects_unsigned_caller_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/game")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("TRUSTED_CONTEXT_SIGNING_KEY", TRUSTED_CONTEXT_SIGNING_KEY)
    get_settings.cache_clear()

    from deep_liquidity_game_service.main import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/internal/game/session/{uuid4()}/complete",
            json={"result": {"outcome": "victory"}},
            headers={"x-deep-liquidity-internal-caller": "forged-worker"},
        )
    app.state.database.dispose()
    get_settings.cache_clear()

    assert response.status_code == 403
    assert response.json() == {"detail": "Trusted internal service context is required."}
