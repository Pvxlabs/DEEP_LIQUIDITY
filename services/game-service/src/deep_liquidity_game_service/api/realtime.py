from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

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

router = APIRouter(tags=["game-realtime"])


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
