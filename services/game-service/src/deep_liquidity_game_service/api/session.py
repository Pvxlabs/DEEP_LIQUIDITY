from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..context import (
    TrustedInternalContext,
    TrustedUserContext,
    require_trusted_internal_context,
    require_trusted_user_context,
)
from ..models import GameSession
from ..schemas import (
    CompleteGameSessionRequest,
    CreateGameSessionRequest,
    CreateGameSessionResponse,
    FailGameSessionRequest,
    GameSessionResponse,
)
from ..services import (
    GameSessionNotFoundError,
    InvalidGameSessionTransitionError,
    InvalidGameSessionResultError,
    complete_game_session,
    create_game_session,
    fail_game_session,
    get_game_session_for_user,
)

external_router = APIRouter(prefix="/api/v1/game", tags=["game"])
internal_router = APIRouter(prefix="/internal/game", tags=["internal-game"])


@external_router.post("/session", response_model=CreateGameSessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: CreateGameSessionRequest,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
) -> CreateGameSessionResponse:
    game_session = create_game_session(session, user_id=user_context.user_id, request=payload)
    return CreateGameSessionResponse(
        session_id=game_session.id,
        symbol=game_session.symbol,
        mode=game_session.mode,
        start_time=game_session.start_time,
    )


@external_router.get("/session/{session_id}", response_model=GameSessionResponse)
def get_session_state(
    session_id: UUID,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
) -> GameSessionResponse:
    try:
        game_session = get_game_session_for_user(
            session,
            session_id=session_id,
            user_id=user_context.user_id,
        )
    except GameSessionNotFoundError:
        raise _session_not_found() from None
    return _session_response(game_session)


@internal_router.post("/session/{session_id}/complete", response_model=GameSessionResponse)
def complete_session(
    session_id: UUID,
    payload: CompleteGameSessionRequest,
    _internal_context: Annotated[TrustedInternalContext, Depends(require_trusted_internal_context)],
    session: Annotated[Session, Depends(get_session)],
) -> GameSessionResponse:
    try:
        game_session = complete_game_session(session, session_id=session_id, result=payload.result)
    except GameSessionNotFoundError:
        raise _session_not_found() from None
    except InvalidGameSessionTransitionError as error:
        raise _invalid_transition(error) from None
    except InvalidGameSessionResultError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from None
    return _session_response(game_session)


@internal_router.post("/session/{session_id}/fail", response_model=GameSessionResponse)
def fail_session(
    session_id: UUID,
    payload: FailGameSessionRequest,
    _internal_context: Annotated[TrustedInternalContext, Depends(require_trusted_internal_context)],
    session: Annotated[Session, Depends(get_session)],
) -> GameSessionResponse:
    try:
        game_session = fail_game_session(session, session_id=session_id, reason=payload.reason)
    except GameSessionNotFoundError:
        raise _session_not_found() from None
    except InvalidGameSessionTransitionError as error:
        raise _invalid_transition(error) from None
    return _session_response(game_session)


def _session_response(game_session: GameSession) -> GameSessionResponse:
    return GameSessionResponse(
        session_id=game_session.id,
        symbol=game_session.symbol,
        mode=game_session.mode,
        status=game_session.status,
        start_time=game_session.start_time,
        end_time=game_session.end_time,
        result=game_session.result,
    )


def _session_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game session does not exist.")


def _invalid_transition(error: InvalidGameSessionTransitionError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
