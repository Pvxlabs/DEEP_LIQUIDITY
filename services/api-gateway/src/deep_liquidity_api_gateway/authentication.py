from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.models import User, UserSession

from .config.settings import GatewaySettings

AUTH_TOKEN_ISSUER = "deep-liquidity-auth"


class GatewayAuthenticationError(ValueError):
    """Raised when an external request cannot establish a user identity."""


@dataclass(frozen=True)
class AuthenticatedGatewayIdentity:
    user_id: UUID
    session_id: UUID


def authenticate_bearer_token(
    authorization: str | None,
    *,
    settings: GatewaySettings,
) -> AuthenticatedGatewayIdentity:
    token = _bearer_token(authorization)
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=["HS256"],
            issuer=AUTH_TOKEN_ISSUER,
            options={"require": ["exp", "iat", "iss", "jti", "sid", "sub", "token_type"]},
        )
        if payload["token_type"] != "access":
            raise ValueError
        return AuthenticatedGatewayIdentity(
            user_id=UUID(str(payload["sub"])),
            session_id=UUID(str(payload["sid"])),
        )
    except (ExpiredSignatureError, InvalidTokenError, KeyError, TypeError, ValueError):
        raise GatewayAuthenticationError("Authentication is required.") from None


def verify_active_gateway_session(
    session: Session,
    identity: AuthenticatedGatewayIdentity,
) -> None:
    """Reject access tokens whose Auth session is revoked, expired, or inactive."""

    try:
        active_session = session.get(UserSession, identity.session_id)
        user = session.get(User, identity.user_id)
        if (
            active_session is None
            or user is None
            or user.status != "active"
            or active_session.user_id != identity.user_id
            or active_session.revoked_at is not None
            or active_session.expires_at <= datetime.now(timezone.utc)
        ):
            raise GatewayAuthenticationError("Authentication is required.")
    finally:
        session.rollback()


def _bearer_token(authorization: str | None) -> str:
    if authorization is None:
        raise GatewayAuthenticationError("Authentication is required.")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token or " " in token:
        raise GatewayAuthenticationError("Authentication is required.")
    return token
