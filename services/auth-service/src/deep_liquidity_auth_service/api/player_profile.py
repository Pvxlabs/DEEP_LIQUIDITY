from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..models import User, UserProfile
from ..schemas import PlayerAchievementResponse, PlayerProfileResponse, UpdatePlayerProfileRequest
from ..services import (
    AuthenticatedSession,
    PlayerProfileNotFoundError,
    VerifiedPlayerAchievement,
    get_player_profile,
    get_verified_player_achievements,
    update_player_profile,
)
from .authentication import require_authenticated_session

router = APIRouter(prefix="/api/v1/user", tags=["user"])


@router.get("/profile", response_model=PlayerProfileResponse)
def get_current_player_profile(
    authenticated_session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
    session: Annotated[Session, Depends(get_session)],
) -> PlayerProfileResponse:
    try:
        profile = get_player_profile(session, user_id=authenticated_session.user_id)
    except PlayerProfileNotFoundError:
        raise _profile_not_found() from None

    user = session.get(User, authenticated_session.user_id)
    if user is None:
        raise _profile_not_found()
    achievements = get_verified_player_achievements(session, user_id=authenticated_session.user_id)
    return _profile_response(username=user.username, profile=profile, achievements=achievements)


@router.patch("/profile", response_model=PlayerProfileResponse)
def update_current_player_profile(
    payload: UpdatePlayerProfileRequest,
    authenticated_session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
    session: Annotated[Session, Depends(get_session)],
) -> PlayerProfileResponse:
    try:
        profile = update_player_profile(
            session,
            user_id=authenticated_session.user_id,
            request=payload,
        )
    except PlayerProfileNotFoundError:
        raise _profile_not_found() from None

    user = session.get(User, authenticated_session.user_id)
    if user is None:
        raise _profile_not_found()
    achievements = get_verified_player_achievements(session, user_id=authenticated_session.user_id)
    return _profile_response(username=user.username, profile=profile, achievements=achievements)


def _profile_response(
    *,
    username: str,
    profile: UserProfile,
    achievements: tuple[VerifiedPlayerAchievement, ...],
) -> PlayerProfileResponse:
    return PlayerProfileResponse(
        username=username,
        display_name=profile.display_name,
        avatar=profile.avatar_url,
        level=profile.level,
        xp=profile.xp,
        achievements=[
            PlayerAchievementResponse(
                code=achievement.code,
                name=achievement.name,
                description=achievement.description,
                version=achievement.version,
                session_id=achievement.session_id,
                unlocked_at=achievement.unlocked_at,
            )
            for achievement in achievements
        ],
    )


def _profile_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Player profile does not exist.",
    )
