from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..context import TrustedUserContext, require_trusted_user_context
from ..models import BattleState, PlayerAction
from ..schemas import (
    BattleStateResponse,
    RecordPlayerActionRequest,
    RecordPlayerActionResponse,
)
from ..services import (
    BattleStateNotFoundError,
    get_battle_state_for_user,
    record_player_action,
)

router = APIRouter(prefix="/api/v1/game", tags=["game"])


@router.post("/action", response_model=RecordPlayerActionResponse, status_code=status.HTTP_201_CREATED)
def record_action(
    payload: RecordPlayerActionRequest,
    response: Response,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
) -> RecordPlayerActionResponse:
    try:
        action = record_player_action(
            session,
            session_id=payload.session_id,
            user_id=user_context.user_id,
            action_type=payload.action_type,
        )
    except BattleStateNotFoundError:
        raise _not_found() from None
    if not action.accepted:
        response.status_code = status.HTTP_409_CONFLICT
    return _action_response(action)


@router.get("/session/{session_id}/state", response_model=BattleStateResponse)
def get_state(
    session_id: UUID,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
) -> BattleStateResponse:
    try:
        battle_state = get_battle_state_for_user(
            session,
            session_id=session_id,
            user_id=user_context.user_id,
        )
    except BattleStateNotFoundError:
        raise _not_found() from None
    return _state_response(battle_state)


def _action_response(action: PlayerAction) -> RecordPlayerActionResponse:
    return RecordPlayerActionResponse(
        event_id=action.event_id,
        session_id=action.session_id,
        action_type=action.action_type,
        state_revision=action.state_revision,
        timestamp=action.timestamp,
        accepted=action.accepted,
        rejected_reason=action.rejected_reason,
    )


def _state_response(battle_state: BattleState) -> BattleStateResponse:
    return BattleStateResponse(
        player_hp=battle_state.player_hp,
        boss_hp=battle_state.boss_hp,
        state=battle_state.state,
        revision=battle_state.revision,
    )


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game session does not exist.")
