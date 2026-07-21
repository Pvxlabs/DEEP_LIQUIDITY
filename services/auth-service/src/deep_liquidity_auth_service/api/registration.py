from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..schemas import RegistrationRequest, RegistrationResponse
from ..services import IdentityAlreadyExistsError, register_identity

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=RegistrationResponse, status_code=status.HTTP_201_CREATED)
def register(
    request: RegistrationRequest,
    session: Annotated[Session, Depends(get_session)],
) -> RegistrationResponse:
    try:
        user = register_identity(session, request)
    except IdentityAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username is already registered.",
        ) from None

    return RegistrationResponse(
        user_id=user.id,
        username=user.username,
        created_at=user.created_at,
    )
