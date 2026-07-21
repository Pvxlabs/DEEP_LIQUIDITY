from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config.settings import AuthSettings
from ..models import AuditLog, User, UserSession
from ..schemas import LoginRequest
from .registration import hash_password, verify_password
from .tokens import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    TokenValidationError,
    create_access_token,
    create_refresh_token,
    verify_token,
)

SESSION_REVOKED = "SESSION_REVOKED"
USER_LOGIN_FAILED = "USER_LOGIN_FAILED"
USER_LOGIN_SUCCESS = "USER_LOGIN_SUCCESS"
USER_LOGOUT = "USER_LOGOUT"


class InvalidCredentialsError(ValueError):
    """Raised without distinguishing an unknown user from an incorrect password."""


class InvalidSessionError(ValueError):
    """Raised when a session or refresh token cannot be used."""


class AuthenticationRequiredError(ValueError):
    """Raised when an access token cannot authorize a protected route."""


@dataclass(frozen=True)
class AuthenticationTokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_in: int


@dataclass(frozen=True)
class AuthenticatedSession:
    user_id: UUID
    session_id: UUID


def login(
    session: Session,
    settings: AuthSettings,
    request: LoginRequest,
    *,
    device_info: str | None,
) -> AuthenticationTokens:
    tokens: AuthenticationTokens | None = None
    login_failed = False
    now = _utc_now()

    with session.begin():
        user = session.scalar(select(User).where(User.email == str(request.email)))
        if user is None or user.status != "active" or not verify_password(
            request.password.get_secret_value(),
            user.password_hash if user is not None else "",
        ):
            session.add(
                AuditLog(
                    user_id=user.id if user is not None else None,
                    event_type=USER_LOGIN_FAILED,
                    event_metadata={"reason": "invalid_credentials"},
                )
            )
            login_failed = True
        else:
            tokens = _create_session_tokens(
                session,
                settings,
                user_id=user.id,
                device_info=_device_info(device_info),
                now=now,
            )
            session.add(
                AuditLog(
                    user_id=user.id,
                    event_type=USER_LOGIN_SUCCESS,
                    event_metadata={"source": "auth-service"},
                )
            )

    if login_failed:
        raise InvalidCredentialsError("Invalid email or password.")
    if tokens is None:
        raise RuntimeError("Authentication token issuance failed.")
    return tokens


def rotate_refresh_token(
    session: Session,
    settings: AuthSettings,
    refresh_token: str,
) -> AuthenticationTokens:
    try:
        claims = verify_token(settings, refresh_token, expected_type=REFRESH_TOKEN_TYPE)
    except TokenValidationError:
        raise InvalidSessionError("Refresh token is invalid.") from None

    tokens: AuthenticationTokens | None = None
    token_rejected = False
    now = _utc_now()

    with session.begin():
        existing_session = session.get(UserSession, claims.session_id)
        user = session.get(User, claims.user_id)
        if (
            existing_session is None
            or user is None
            or user.status != "active"
            or existing_session.user_id != claims.user_id
            or existing_session.revoked_at is not None
        ):
            token_rejected = True
        elif existing_session.expires_at <= now:
            _revoke(
                session,
                existing_session,
                user_id=user.id,
                now=now,
                reason="expired",
            )
            token_rejected = True
        elif not verify_password(refresh_token, existing_session.refresh_token_hash):
            _revoke(
                session,
                existing_session,
                user_id=user.id,
                now=now,
                reason="invalid_refresh_token",
            )
            token_rejected = True
        else:
            _revoke(
                session,
                existing_session,
                user_id=user.id,
                now=now,
                reason="refresh_rotation",
            )
            tokens = _create_session_tokens(
                session,
                settings,
                user_id=user.id,
                device_info=existing_session.device_info,
                now=now,
            )

    if token_rejected or tokens is None:
        raise InvalidSessionError("Refresh token is invalid.")
    return tokens


def authenticate_access_token(
    session: Session,
    settings: AuthSettings,
    access_token: str,
) -> AuthenticatedSession:
    try:
        claims = verify_token(settings, access_token, expected_type=ACCESS_TOKEN_TYPE)
        active_session = session.get(UserSession, claims.session_id)
        user = session.get(User, claims.user_id)
        if (
            active_session is None
            or user is None
            or user.status != "active"
            or active_session.user_id != claims.user_id
            or active_session.revoked_at is not None
            or active_session.expires_at <= _utc_now()
        ):
            raise AuthenticationRequiredError("Authentication is required.")
        return AuthenticatedSession(user_id=user.id, session_id=active_session.id)
    except TokenValidationError:
        raise AuthenticationRequiredError("Authentication is required.") from None
    finally:
        # Complete the read transaction before the endpoint opens a write transaction.
        session.rollback()


def logout(session: Session, authenticated_session: AuthenticatedSession) -> None:
    now = _utc_now()
    session_rejected = False

    with session.begin():
        active_session = session.get(UserSession, authenticated_session.session_id)
        if (
            active_session is None
            or active_session.user_id != authenticated_session.user_id
            or active_session.revoked_at is not None
        ):
            session_rejected = True
        else:
            session.add(
                AuditLog(
                    user_id=authenticated_session.user_id,
                    event_type=USER_LOGOUT,
                    event_metadata={"source": "auth-service"},
                )
            )
            _revoke(
                session,
                active_session,
                user_id=authenticated_session.user_id,
                now=now,
                reason="logout",
            )

    if session_rejected:
        raise InvalidSessionError("Session is invalid.")


def _create_session_tokens(
    session: Session,
    settings: AuthSettings,
    *,
    user_id: UUID,
    device_info: str,
    now: datetime,
) -> AuthenticationTokens:
    session_id = uuid4()
    access_expires_at = now + timedelta(seconds=settings.access_token_ttl_seconds)
    refresh_expires_at = now + timedelta(seconds=settings.refresh_token_ttl_seconds)
    refresh_token = create_refresh_token(
        settings,
        user_id=user_id,
        session_id=session_id,
        expires_at=refresh_expires_at,
    )
    session.add(
        UserSession(
            id=session_id,
            user_id=user_id,
            refresh_token_hash=hash_password(refresh_token),
            device_info=device_info,
            expires_at=refresh_expires_at,
        )
    )
    return AuthenticationTokens(
        access_token=create_access_token(
            settings,
            user_id=user_id,
            session_id=session_id,
            expires_at=access_expires_at,
        ),
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl_seconds,
    )


def _revoke(
    session: Session,
    user_session: UserSession,
    *,
    user_id: UUID,
    now: datetime,
    reason: str,
) -> None:
    user_session.revoked_at = now
    session.add(
        AuditLog(
            user_id=user_id,
            event_type=SESSION_REVOKED,
            event_metadata={"reason": reason},
        )
    )


def _device_info(value: str | None) -> str:
    return value[:512] if value else "unknown"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
