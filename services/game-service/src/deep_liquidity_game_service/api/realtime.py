from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, WebSocketException
from pydantic import ValidationError
from starlette.status import WS_1008_POLICY_VIOLATION

from ..context import require_trusted_websocket_user_context
from ..schemas.realtime import (
    RealtimeAuthenticateMessage,
    RealtimeAuthenticatedMessage,
    RealtimeErrorMessage,
    RealtimeSubscribeSessionMessage,
    parse_realtime_client_message,
)
from ..services.realtime import (
    RealtimeSessionNotFoundError,
    build_market_state_message,
    get_boss_events_after_tick,
    get_realtime_session_cursor,
    get_realtime_state_for_user,
    get_session_symbol_for_user,
)

from .arena_agent import stream_arena_agent

router = APIRouter(tags=["game-realtime"])


@router.websocket("/api/v1/arena/agent/stream")
async def realtime_stream_arena_agent(websocket: WebSocket) -> None:
    await stream_arena_agent(websocket)
logger = logging.getLogger(__name__)


@router.websocket("/api/v1/game/{session_id}/stream")
async def stream_game_session(session_id: UUID, websocket: WebSocket) -> None:
    """Stream owner-scoped projections without accepting gameplay mutations."""

    try:
        user_context = require_trusted_websocket_user_context(websocket)
    except WebSocketException as error:
        await websocket.close(code=error.code, reason=error.reason)
        return

    await websocket.accept()
    try:
        authenticate_message = await _receive_client_message(websocket)
        if not isinstance(authenticate_message, RealtimeAuthenticateMessage):
            await _reject(websocket, code="AUTHENTICATION_REQUIRED", message="AUTHENTICATE is required.")
            return
        await _send_model(websocket, RealtimeAuthenticatedMessage())

        subscribe_message = await _receive_client_message(websocket)
        if not isinstance(subscribe_message, RealtimeSubscribeSessionMessage):
            await _reject(
                websocket,
                code="SUBSCRIPTION_REQUIRED",
                message="SUBSCRIBE_SESSION is required.",
            )
            return
        if subscribe_message.session_id != session_id:
            await _reject(
                websocket,
                code="SESSION_MISMATCH",
                message="Subscribed session does not match the stream route.",
            )
            return

        database = websocket.app.state.database
        with database.session() as database_session:
            try:
                state = get_realtime_state_for_user(
                    database_session,
                    session_id=session_id,
                    user_id=user_context.user_id,
                )
                cursor = get_realtime_session_cursor(
                    database_session,
                    session_id=session_id,
                    user_id=user_context.user_id,
                )
                symbol = get_session_symbol_for_user(
                    database_session,
                    session_id=session_id,
                    user_id=user_context.user_id,
                )
            except RealtimeSessionNotFoundError:
                await _reject(websocket, code="SESSION_NOT_FOUND", message="Game session does not exist.")
                return
        nakama_adapter = getattr(websocket.app.state, "nakama_adapter", None)
        nakama_binding = None
        if nakama_adapter is not None:
            get_binding = getattr(nakama_adapter, "get_binding", None)
            if callable(get_binding):
                nakama_binding = await asyncio.to_thread(get_binding, session_id)
            if nakama_binding is not None:
                await _nakama_record_presence(
                    nakama_adapter, nakama_binding, user_context.user_id, connected=True
                )
                await _nakama_publish_state(nakama_adapter, nakama_binding, session_id, state)
        await _send_model(websocket, state)

        market_provider = getattr(websocket.app.state, "market_provider", None)
        last_market_key: tuple[float, float, str] | None = None
        if market_provider is not None:
            market_msg = await asyncio.to_thread(
                build_market_state_message,
                market_provider,
                session_id=session_id,
                symbol=symbol,
                revision=state.revision,
            )
            if market_msg is not None:
                await _send_model(websocket, market_msg)
                last_market_key = (
                    market_msg.state.price,
                    market_msg.state.flow,
                    market_msg.state.timestamp.isoformat(),
                )

        last_revision = cursor.revision
        last_boss_event_tick = cursor.boss_event_tick
        poll_seconds = websocket.app.state.settings.game_service_realtime_poll_interval_ms / 1000

        while True:
            try:
                unexpected_message = await asyncio.wait_for(
                    _receive_client_message(websocket),
                    timeout=poll_seconds,
                )
            except TimeoutError:
                pass
            else:
                await _reject(
                    websocket,
                    code="UNEXPECTED_MESSAGE",
                    message=f"{unexpected_message.type} is not allowed after subscription.",
                )
                return

            with database.session() as database_session:
                try:
                    state = get_realtime_state_for_user(
                        database_session,
                        session_id=session_id,
                        user_id=user_context.user_id,
                    )
                    boss_events = get_boss_events_after_tick(
                        database_session,
                        session_id=session_id,
                        user_id=user_context.user_id,
                        after_tick_number=last_boss_event_tick,
                    )
                except RealtimeSessionNotFoundError:
                    await _reject(websocket, code="SESSION_NOT_FOUND", message="Game session does not exist.")
                    return

            if state.revision < last_revision:
                await _reject(
                    websocket,
                    code="REVISION_REGRESSION",
                    message="Authoritative session revision regressed.",
                )
                return
            if state.revision > last_revision:
                if nakama_adapter is not None and nakama_binding is not None:
                    await _nakama_publish_state(nakama_adapter, nakama_binding, session_id, state)
                await _send_model(websocket, state)
                last_revision = state.revision
            for boss_event in boss_events:
                await _send_model(websocket, boss_event)
                last_boss_event_tick = boss_event.tick_number

            if market_provider is not None:
                market_msg = await asyncio.to_thread(
                    build_market_state_message,
                    market_provider,
                    session_id=session_id,
                    symbol=symbol,
                    revision=last_revision,
                )
                if market_msg is not None:
                    market_key = (
                        market_msg.state.price,
                        market_msg.state.flow,
                        market_msg.state.timestamp.isoformat(),
                    )
                    if market_key != last_market_key:
                        await _send_model(websocket, market_msg)
                        last_market_key = market_key
    except WebSocketDisconnect:
        return
    except RealtimeProtocolError as error:
        await _reject(websocket, code=error.code, message=error.message)
    finally:
        if "nakama_adapter" in locals() and nakama_adapter is not None and "nakama_binding" in locals() and nakama_binding is not None:
            await _nakama_record_presence(
                nakama_adapter, nakama_binding, user_context.user_id, connected=False
            )


class RealtimeProtocolError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


async def _receive_client_message(websocket: WebSocket) -> Any:
    try:
        raw_message = await websocket.receive_text()
        decoded_message = json.loads(raw_message)
    except json.JSONDecodeError as error:
        raise RealtimeProtocolError("MALFORMED_MESSAGE", "Realtime message must be JSON.") from error
    try:
        return parse_realtime_client_message(decoded_message)
    except ValidationError as error:
        raise RealtimeProtocolError("MALFORMED_MESSAGE", "Realtime message is not valid.") from error


async def _send_model(websocket: WebSocket, model: Any) -> None:
    await websocket.send_json(model.model_dump(mode="json"))


async def _reject(websocket: WebSocket, *, code: str, message: str) -> None:
    await _send_model(websocket, RealtimeErrorMessage(code=code, message=message))
    await websocket.close(code=WS_1008_POLICY_VIOLATION, reason=message)


async def _nakama_record_presence(
    nakama_adapter: Any,
    binding: Any,
    user_id: UUID,
    *,
    connected: bool,
) -> None:
    from deep_liquidity_nakama_adapter import PresenceState

    record_presence = getattr(nakama_adapter, "record_presence", None)
    if not callable(record_presence):
        return
    try:
        await asyncio.to_thread(
            record_presence,
            binding,
            deep_user_id=user_id,
            state=PresenceState.CONNECTED if connected else PresenceState.DISCONNECTED,
        )
    except Exception as error:  # pragma: no cover - best-effort transport boundary
        logger.warning("Nakama record_presence skipped for match %s: %s", binding.match_id, error)


async def _nakama_publish_state(
    nakama_adapter: Any,
    binding: Any,
    session_id: UUID,
    state_model: Any,
) -> None:
    from deep_liquidity_nakama_adapter import RealtimeEnvelope

    publish_projection = getattr(nakama_adapter, "publish_projection", None)
    if not callable(publish_projection):
        return
    try:
        envelope = RealtimeEnvelope(
            event_id=uuid5(NAMESPACE_URL, f"deep-state:{session_id}:{state_model.revision}"),
            deep_session_id=session_id,
            message_type="STATE_UPDATE",
            state_revision=state_model.revision,
            timestamp=datetime.now(UTC),
            payload=state_model.model_dump(mode="json"),
        )
        await asyncio.to_thread(publish_projection, binding, envelope)
    except Exception as error:  # pragma: no cover - best-effort transport boundary
        logger.warning("Nakama publish_projection skipped for match %s: %s", binding.match_id, error)
