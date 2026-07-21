from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..config.settings import AuthSettings, get_settings
from ..schemas import (
    AuthenticatedIdentityResponse,
    LoginRequest,
    RefreshTokenRequest,
    TokenResponse,
)
from ..services import (
    AuthenticationRequiredError,
    AuthenticatedSession,
    InvalidCredentialsError,
    InvalidSessionError,
    authenticate_access_token,
    login,
    logout,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


def require_authenticated_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[AuthSettings, Depends(get_settings)],
) -> AuthenticatedSession:
    if credentials is None:
        raise _authentication_required()
    try:
        return authenticate_access_token(session, settings, credentials.credentials)
    except AuthenticationRequiredError:
        raise _authentication_required() from None


@router.post("/login", response_model=TokenResponse)
def login_user(
    payload: LoginRequest,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[AuthSettings, Depends(get_settings)],
) -> TokenResponse:
    try:
        tokens = login(
            session,
            settings,
            payload,
            device_info=request.headers.get("user-agent"),
        )
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        ) from None
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(
    payload: RefreshTokenRequest,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[AuthSettings, Depends(get_settings)],
) -> TokenResponse:
    try:
        tokens = rotate_refresh_token(
            session,
            settings,
            payload.refresh_token.get_secret_value(),
        )
    except InvalidSessionError:
        raise _authentication_required() from None
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_user(
    authenticated_session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    try:
        logout(session, authenticated_session)
    except InvalidSessionError:
        raise _authentication_required() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=AuthenticatedIdentityResponse)
def current_identity(
    authenticated_session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
) -> AuthenticatedIdentityResponse:
    return AuthenticatedIdentityResponse(user_id=authenticated_session.user_id)


def _authentication_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
