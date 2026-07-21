import httpx
import pytest

from deep_liquidity_api_gateway.config import get_settings


@pytest.mark.anyio
async def test_health_is_database_independent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("JWT_SECRET_KEY", "gateway-test-jwt-secret-with-at-least-thirty-two-characters")
    monkeypatch.setenv(
        "TRUSTED_CONTEXT_SIGNING_KEY",
        "gateway-test-context-secret-with-at-least-thirty-two-characters",
    )
    get_settings.cache_clear()

    from deep_liquidity_api_gateway.main import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
