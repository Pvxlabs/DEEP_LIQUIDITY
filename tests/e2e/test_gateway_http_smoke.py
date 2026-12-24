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
        "/api/v1/auth/logout",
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
