from __future__ import annotations

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from deep_liquidity_game_service.models import GameResultEvent, GameSession
from deep_liquidity_game_service.services import complete_game_session
from deep_liquidity_ranking import RankingPeriod
from deep_liquidity_ranking_service.services import compute_and_persist, publish_snapshot

from fixtures import InMemoryLeaderboardCache, complete_game_journey, register_identity


RANKING_OPERATOR = "dlq085-gateway-smoke"


def test_gateway_authentication_and_game_to_ranking_http_flow(
    gateway_client: TestClient,
    e2e_engine: Engine,
) -> None:
    request_payload = {"symbol": "BTC-USDT", "mode": "BREACH"}
    forged_user_id = uuid4()

    missing_token = gateway_client.post("/api/v1/game/session", json=request_payload)
    invalid_token = gateway_client.post(
        "/api/v1/game/session",
        json=request_payload,
        headers={"authorization": "Bearer not-a-valid-token"},
    )
    forged_header = gateway_client.post(
        "/api/v1/game/session",
        json=request_payload,
        headers={"x-deep-liquidity-user-id": str(forged_user_id)},
    )

    assert missing_token.status_code == invalid_token.status_code == forged_header.status_code == 401
    assert missing_token.headers["www-authenticate"] == "Bearer"

    identity = register_identity(gateway_client, label="gateway")
    internal_route = gateway_client.post(
        f"/internal/game/session/{uuid4()}/complete",
        json={"result": {"outcome": "victory"}},
        headers={
            "authorization": f"Bearer {identity.access_token}",
            "x-deep-liquidity-internal-caller": "forged-client",
        },
    )
    created = gateway_client.post(
        "/api/v1/game/session",
        json=request_payload,
        headers={
            "authorization": f"Bearer {identity.access_token}",
            "x-deep-liquidity-user-id": str(forged_user_id),
        },
    )

    assert internal_route.status_code == 404
    assert created.status_code == 201, created.text
    request_id = UUID(created.headers["x-request-id"])
    session_id = UUID(created.json()["session_id"])
    with Session(e2e_engine) as database_session:
        created_session = database_session.get(GameSession, session_id)
    assert created_session is not None and created_session.user_id == identity.user_id
    assert request_id != forged_user_id

    with Session(e2e_engine) as database_session:
        complete_game_session(
            database_session,
            session_id=session_id,
            result={"outcome": "victory"},
        )
    for _ in range(9):
        complete_game_journey(e2e_engine, user_id=identity.user_id, full_battle=False)
    with Session(e2e_engine) as database_session:
        result = database_session.scalar(
            select(GameResultEvent).where(GameResultEvent.session_id == session_id)
        )
    assert result is not None

    period = RankingPeriod.daily(result.timestamp)
    cache = InMemoryLeaderboardCache()
    gateway_client.app.state.leaderboard_cache = cache
    with Session(e2e_engine) as database_session:
        ranking = compute_and_persist(
            database_session,
            period=period,
            score_engine_version="score_engine_v1",
            operator=RANKING_OPERATOR,
        )
    with Session(e2e_engine) as database_session:
        publish_snapshot(
            database_session,
            cache,
            snapshot_id=ranking.snapshot.id,
            operator=RANKING_OPERATOR,
        )

    leaderboard = gateway_client.get(
        "/api/v1/ranking/global",
        params={"period": f"DAILY:{period.key}"},
        headers={"authorization": f"Bearer {identity.access_token}"},
    )

    assert leaderboard.status_code == 200, leaderboard.text
    assert UUID(leaderboard.headers["x-request-id"])
    assert leaderboard.json()["entries"][0]["rank"] == 1
    assert leaderboard.json()["entries"][0]["username"] == identity.username
    assert leaderboard.json()["entries"][0]["games_played"] == 10

    logout_response = gateway_client.post(
        "/auth/logout",
        headers={"authorization": f"Bearer {identity.access_token}"},
    )
    assert logout_response.status_code == 204, logout_response.text

    revoked_game = gateway_client.post(
        "/api/v1/game/session",
        json=request_payload,
        headers={"authorization": f"Bearer {identity.access_token}"},
    )
    revoked_ranking = gateway_client.get(
        "/api/v1/ranking/global",
        params={"period": f"DAILY:{period.key}"},
        headers={"authorization": f"Bearer {identity.access_token}"},
    )
    assert revoked_game.status_code == 401
    assert revoked_ranking.status_code == 401


def test_gateway_websocket_stream_and_bitget_market_state(
    gateway_client: TestClient,
    e2e_engine: Engine,
) -> None:
    from datetime import datetime, timezone
    from starlette.websockets import WebSocketDisconnect
    import pytest

    from deep_liquidity_game_service.services.tick import TickEngine
    from deep_liquidity_market import BitgetPublicMarketProvider

    now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)
    now_ms = str(int(now.timestamp() * 1000))

    def fake_bitget_get(url: str, timeout: float) -> dict[str, object]:
        return {
            "code": "00000",
            "msg": "success",
            "data": [
                {
                    "symbol": "BTCUSDT",
                    "lastPr": "48250.50",
                    "baseVolume": "1234.5",
                    "bidSz": "4.0",
                    "askSz": "1.0",
                    "ts": now_ms,
                }
            ],
        }

    gateway_client.app.state.market_provider = BitgetPublicMarketProvider(
        http_get=fake_bitget_get,
        clock=lambda: now,
    )

    identity = register_identity(gateway_client, label="ws_bitget")
    created = gateway_client.post(
        "/api/v1/game/session",
        json={"symbol": "BTC-USDT", "mode": "BREACH"},
        headers={"authorization": f"Bearer {identity.access_token}"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session_id"]

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with gateway_client.websocket_connect(f"/api/v1/game/{session_id}/stream"):
            pass
    assert exc_info.value.code == 1008

    with gateway_client.websocket_connect(
        f"/api/v1/game/{session_id}/stream?access_token={identity.access_token}"
    ) as websocket:
        websocket.send_json({"type": "AUTHENTICATE"})
        assert websocket.receive_json() == {"type": "AUTHENTICATED"}

        websocket.send_json({"type": "SUBSCRIBE_SESSION", "session_id": session_id})
        initial_state = websocket.receive_json()
        assert initial_state["type"] == "STATE_UPDATE"
        assert initial_state["session_id"] == session_id
        assert initial_state["revision"] == 1

        market_state = websocket.receive_json()
        assert market_state["type"] == "MARKET_STATE"
        assert market_state["session_id"] == session_id
        assert market_state["state"]["symbol"] == "BTC-USDT"
        assert market_state["state"]["price"] == 48250.5
        assert market_state["state"]["flow"] == 0.6

        TickEngine(gateway_client.app.state.database).process_active_sessions()
        next_state = websocket.receive_json()
        assert next_state["type"] == "STATE_UPDATE"
        assert next_state["revision"] > initial_state["revision"]


def test_gateway_paper_trading_public_api_flow(
    gateway_client: TestClient,
) -> None:
    from datetime import datetime, timezone
    from decimal import Decimal

    from deep_liquidity_market import BitgetPublicMarketProvider

    now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)
    now_ms = str(int(now.timestamp() * 1000))

    def fake_bitget_get(url: str, timeout: float) -> dict[str, object]:
        return {
            "code": "00000",
            "msg": "success",
            "data": [
                {
                    "symbol": "BTCUSDT",
                    "lastPr": "50000.00",
                    "baseVolume": "2500.0",
                    "bidSz": "3.0",
                    "askSz": "2.0",
                    "ts": now_ms,
                }
            ],
        }

    gateway_client.app.state.market_provider = BitgetPublicMarketProvider(
        http_get=fake_bitget_get,
        clock=lambda: now,
    )

    # Unauthenticated paper-trading request rejected by Gateway
    assert gateway_client.get("/api/v1/paper-trading/account").status_code == 401

    identity = register_identity(gateway_client, label="paper_api")
    auth = {"authorization": f"Bearer {identity.access_token}"}

    # ADR-0004: /api/v1/trading/* remains unexposed
    assert gateway_client.post("/api/v1/trading/order", json={}, headers=auth).status_code == 404

    account = gateway_client.post("/api/v1/paper-trading/account", headers=auth)
    assert account.status_code == 201, account.text
    assert Decimal(account.json()["balance"]) == Decimal("10000")

    order = gateway_client.post(
        "/api/v1/paper-trading/orders",
        json={"symbol": "BTC-USDT", "side": "BUY", "order_type": "MARKET", "quantity": "0.05"},
        headers=auth,
    )
    assert order.status_code == 201, order.text
    assert order.json()["status"] == "FILLED"

    portfolio = gateway_client.get("/api/v1/paper-trading/portfolio", headers=auth)
    assert portfolio.status_code == 200, portfolio.text
    assert len(portfolio.json()["positions"]) == 1
    assert portfolio.json()["positions"][0]["symbol"] == "BTC-USDT"
