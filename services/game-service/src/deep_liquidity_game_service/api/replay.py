from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..context import TrustedUserContext, require_trusted_user_context
from ..schemas import ReplayResponse
from ..services import (
    GameSessionNotFoundError,
    ReplayIntegrityError,
    ReplaySessionNotFoundError,
    ReplayUnavailableError,
    get_game_session_for_user,
    load_replay,
)

router = APIRouter(prefix="/api/v1/game", tags=["game"])


@router.get("/replay/{session_id}", response_model=ReplayResponse)
def get_replay(
    session_id: UUID,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
) -> ReplayResponse:
    try:
        get_game_session_for_user(session, session_id=session_id, user_id=user_context.user_id)
        replay = load_replay(session, session_id=session_id)
    except (GameSessionNotFoundError, ReplaySessionNotFoundError):
        raise HTTPException(status_code=404, detail="Game session does not exist.") from None
    except ReplayUnavailableError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ReplayIntegrityError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return ReplayResponse(
        session_id=replay.session_id,
        replay_version="replay_v1",
        timeline_digest=replay.timeline_digest,
        events=[event.api_payload for event in replay.events],
        snapshot=replay.api_snapshot,
        state=replay.state,
    )
