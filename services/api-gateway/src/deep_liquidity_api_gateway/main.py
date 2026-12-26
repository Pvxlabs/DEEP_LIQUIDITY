from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Request, WebSocket, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from starlette.status import WS_1008_POLICY_VIOLATION

from deep_liquidity_auth_service.api import (
    authentication_router,
    player_profile_router,
    registration_router,
)
from deep_liquidity_backend.application import create_application
from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    issue_trusted_request_context,
)
from deep_liquidity_game_service.api import (
    arena_router,
    battle_router,
    replay_router,
    session_router,
)
from deep_liquidity_game_service.api.arena_agent import stream_arena_agent
from deep_liquidity_game_service.api.realtime import stream_game_session
from deep_liquidity_game_service.context import TrustedUserContext, require_trusted_user_context
from deep_liquidity_game_service.services.scheduler import GameTickScheduler
from deep_liquidity_market import BitgetWebSocketMarketProvider, HotParquetPerpMarketProvider
from deep_liquidity_nakama_adapter import (
    InMemoryNakamaAdapter,
    NakamaRuntimeAdapter,
    NakamaRuntimeConfig,
)
from deep_liquidity_paper_trading_service.api import router as paper_trading_router
from deep_liquidity_ranking_service.api import router as ranking_router

from .api import nakama_router
from .authentication import (
    AGENT_KEY_DEFAULT_TTL_DAYS,
    GatewayAuthenticationError,
    authenticate_bearer_token,
    issue_arena_agent_key,
    verify_active_gateway_session,
)
from .config import get_settings
from .config.settings import GatewaySettings
from .middleware import (
    GAME_SERVICE_CONTEXT,
    REQUEST_ID_HEADER,
    GatewayAuthenticationMiddleware,
    _UNTRUSTED_HEADERS,
)

SERVICE_NAME = "api-gateway"


class MintArenaAgentKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(default="ARENA_DUAL_AGENT", min_length=1, max_length=48)
    ttl_days: int = Field(default=AGENT_KEY_DEFAULT_TTL_DAYS, ge=1, le=90)


class MintArenaAgentKeyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str
    label: str
    expires_at: str
    scope: str = "arena:agent"


def _build_market_provider(source: str) -> object | None:
    normalized = source.strip().lower()
    if normalized in {"hot_perp", "hot-perp", "hot"}:
        return HotParquetPerpMarketProvider()
    if normalized in {"bitget", "bitget_ws", "bitget-ws", "bitgetws"}:
        return BitgetWebSocketMarketProvider()
    return None


def _build_nakama_adapter(
    settings: GatewaySettings,
) -> InMemoryNakamaAdapter | NakamaRuntimeAdapter | None:
    if not settings.api_gateway_nakama_enabled:
        return None
    mode = settings.api_gateway_nakama_mode.strip().lower()
    if mode == "memory":
        return InMemoryNakamaAdapter()
    return NakamaRuntimeAdapter(
        NakamaRuntimeConfig(
            base_url=settings.nakama_base_url,
            server_key=settings.nakama_server_key,
            http_key=settings.nakama_http_key,
            timeout_seconds=settings.nakama_timeout_seconds,
        )
    )


def _parse_cors_origins(raw: str) -> list[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_application(service_name=SERVICE_NAME, settings=settings)
    app.state.market_provider = _build_market_provider(settings.game_service_market_source)
    app.state.nakama_adapter = _build_nakama_adapter(settings)

    scheduler: GameTickScheduler | None = None
    if settings.game_service_tick_scheduler_enabled:
        scheduler = GameTickScheduler(
            app.state.database,
            interval_ms=settings.game_service_tick_interval_ms,
            market_provider=app.state.market_provider,
        )
        app.state.tick_scheduler = scheduler

    market_provider = app.state.market_provider
    nakama_adapter = app.state.nakama_adapter
    if (
        scheduler is not None
        or callable(getattr(market_provider, "start", None))
        or callable(getattr(nakama_adapter, "close", None))
    ):
        original_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application: FastAPI):
            async with original_lifespan(application):
                start_provider = getattr(market_provider, "start", None)
                stop_provider = getattr(market_provider, "stop", None)
                close_nakama = getattr(nakama_adapter, "close", None)
                if callable(start_provider):
                    start_provider()
                if scheduler is not None:
                    scheduler.start()
                try:
                    yield
                finally:
                    if scheduler is not None:
                        await scheduler.stop()
                    if callable(stop_provider):
                        await stop_provider()
                    if callable(close_nakama):
                        close_nakama()

        app.router.lifespan_context = lifespan

    app.add_middleware(GatewayAuthenticationMiddleware)

    cors_origins = _parse_cors_origins(settings.cors_allowed_origins)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
            expose_headers=["X-Request-Id"],
        )
    app.include_router(registration_router)
    app.include_router(authentication_router)
    app.include_router(player_profile_router)
    app.include_router(session_router)
    app.include_router(arena_router)
    app.include_router(battle_router)
    app.include_router(replay_router)
    app.include_router(paper_trading_router)
    app.include_router(ranking_router)
    app.include_router(nakama_router)

    @app.websocket("/api/v1/game/{session_id}/stream")
    async def gateway_stream_game_session(session_id: UUID, websocket: WebSocket) -> None:
        """Authenticate WebSocket upgrades and forward signed trusted context to Game Service."""

        gateway_settings: GatewaySettings = websocket.app.state.settings
        authorization = websocket.headers.get("authorization")
        if authorization is None:
            query_token = websocket.query_params.get("access_token")
            if query_token:
                authorization = f"Bearer {query_token}"

        request_id = uuid4()
        try:
            identity = authenticate_bearer_token(authorization, settings=gateway_settings)
            with websocket.app.state.database.session() as database_session:
                verify_active_gateway_session(database_session, identity)
            envelope = issue_trusted_request_context(
                signing_key=gateway_settings.trusted_context_signing_key.get_secret_value(),
                user_id=identity.user_id,
                request_id=request_id,
                service_context=GAME_SERVICE_CONTEXT,
                ttl_seconds=gateway_settings.trusted_context_ttl_seconds,
            )
        except GatewayAuthenticationError as error:
            await websocket.close(code=WS_1008_POLICY_VIOLATION, reason=str(error))
            return

        websocket.scope["headers"] = [
            (name, value)
            for name, value in websocket.scope["headers"]
            if name.lower() not in _UNTRUSTED_HEADERS
        ] + [
            (TRUSTED_CONTEXT_HEADER.lower().encode("ascii"), envelope.encode("ascii")),
            (REQUEST_ID_HEADER.lower().encode("ascii"), str(request_id).encode("ascii")),
        ]
        if hasattr(websocket, "_headers"):
            delattr(websocket, "_headers")
        await stream_game_session(session_id, websocket)

    @app.post(
        "/api/v1/arena/agent/key",
        response_model=MintArenaAgentKeyResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["arena-agent"],
    )
    def gateway_issue_arena_agent_key(
        request: Request,
        user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
        payload: MintArenaAgentKeyRequest | None = None,
    ) -> MintArenaAgentKeyResponse:
        req = payload or MintArenaAgentKeyRequest()
        gateway_settings: GatewaySettings = request.app.state.settings
        api_key, expires_at = issue_arena_agent_key(
            user_id=user_context.user_id,
            settings=gateway_settings,
            label=req.label,
            ttl_days=req.ttl_days,
        )
        return MintArenaAgentKeyResponse(
            api_key=api_key,
            label=req.label.strip() or "ARENA_DUAL_AGENT",
            expires_at=expires_at.isoformat(),
        )

    @app.websocket("/api/v1/arena/agent/stream")
    async def gateway_stream_arena_agent(websocket: WebSocket) -> None:
        """Authenticate user JWT or dl_ak_ Agent Key and connect System 1 hot-path stream."""

        gateway_settings: GatewaySettings = websocket.app.state.settings
        authorization = websocket.headers.get("authorization")
        if authorization is None:
            query_token = websocket.query_params.get("access_token")
            if query_token:
                authorization = f"Bearer {query_token}"

        request_id = uuid4()
        try:
            identity = authenticate_bearer_token(
                authorization,
                settings=gateway_settings,
                allow_agent_key=True,
            )
            with websocket.app.state.database.session() as database_session:
                verify_active_gateway_session(database_session, identity)
            envelope = issue_trusted_request_context(
                signing_key=gateway_settings.trusted_context_signing_key.get_secret_value(),
                user_id=identity.user_id,
                request_id=request_id,
                service_context=GAME_SERVICE_CONTEXT,
                ttl_seconds=gateway_settings.trusted_context_ttl_seconds,
            )
        except GatewayAuthenticationError as error:
            await websocket.close(code=WS_1008_POLICY_VIOLATION, reason=str(error))
            return

        websocket.scope["headers"] = [
            (name, value)
            for name, value in websocket.scope["headers"]
            if name.lower() not in _UNTRUSTED_HEADERS
        ] + [
            (TRUSTED_CONTEXT_HEADER.lower().encode("ascii"), envelope.encode("ascii")),
            (REQUEST_ID_HEADER.lower().encode("ascii"), str(request_id).encode("ascii")),
        ]
        if hasattr(websocket, "_headers"):
            delattr(websocket, "_headers")
        await stream_arena_agent(websocket)

    return app


app = create_app()
