from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.models import User, UserSession

from .config.settings import GatewaySettings

AUTH_TOKEN_ISSUER = "deep-liquidity-auth"
AGENT_KEY_PREFIX = "dl_ak_"
AGENT_KEY_TOKEN_TYPE = "arena_agent"
AGENT_KEY_DEFAULT_TTL_DAYS = 30


class GatewayAuthenticationError(ValueError):
    """Raised when an external request cannot establish a user identity."""


@dataclass(frozen=True)
class AuthenticatedGatewayIdentity:
    user_id: UUID
    session_id: UUID | None = None
    is_agent_key: bool = False
    agent_label: str | None = None


def issue_arena_agent_key(
    *,
    user_id: UUID,
    settings: GatewaySettings,
    label: str = "ARENA_DUAL_AGENT",
    ttl_days: int = AGENT_KEY_DEFAULT_TTL_DAYS,
) -> tuple[str, datetime]:
    """Mint a stateless 30-day HS256 Bearer key scoped strictly to Arena endpoints."""

    clamped_days = max(1, min(int(ttl_days), 90))
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=clamped_days)
    clean_label = (label.strip() or "ARENA_DUAL_AGENT")[:48]
    payload = {
        "iss": AUTH_TOKEN_ISSUER,
        "sub": str(user_id),
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "token_type": AGENT_KEY_TOKEN_TYPE,
        "scope": "arena:agent",
        "lbl": clean_label,
    }
    encoded = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    return f"{AGENT_KEY_PREFIX}{encoded}", expires_at


def authenticate_bearer_token(
    authorization: str | None,
    *,
    settings: GatewaySettings,
    allow_agent_key: bool = False,
) -> AuthenticatedGatewayIdentity:
    token = _bearer_token(authorization)
    if token.startswith(AGENT_KEY_PREFIX):
        if not allow_agent_key:
            raise GatewayAuthenticationError("Agent API key is restricted to Arena endpoints.")
        raw_jwt = token[len(AGENT_KEY_PREFIX) :]
        if not raw_jwt:
            raise GatewayAuthenticationError("Authentication is required.")
        try:
            payload = jwt.decode(
                raw_jwt,
                settings.jwt_secret_key.get_secret_value(),
                algorithms=["HS256"],
                issuer=AUTH_TOKEN_ISSUER,
                options={"require": ["exp", "iat", "iss", "jti", "sub", "token_type"]},
            )
            if payload["token_type"] != AGENT_KEY_TOKEN_TYPE:
                raise ValueError
            return AuthenticatedGatewayIdentity(
                user_id=UUID(str(payload["sub"])),
                session_id=None,
                is_agent_key=True,
                agent_label=str(payload.get("lbl") or "ARENA_DUAL_AGENT"),
            )
        except (ExpiredSignatureError, InvalidTokenError, KeyError, TypeError, ValueError):
            raise GatewayAuthenticationError("Authentication is required.") from None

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
            is_agent_key=False,
        )
    except (ExpiredSignatureError, InvalidTokenError, KeyError, TypeError, ValueError):
        raise GatewayAuthenticationError("Authentication is required.") from None


def verify_active_gateway_session(
    session: Session,
    identity: AuthenticatedGatewayIdentity,
) -> None:
    """Reject tokens whose user is inactive or whose browser session is revoked/expired."""

    try:
        user = session.get(User, identity.user_id)
        if user is None or user.status != "active":
            raise GatewayAuthenticationError("Authentication is required.")
        if identity.is_agent_key:
            return
        if identity.session_id is None:
            raise GatewayAuthenticationError("Authentication is required.")
        active_session = session.get(UserSession, identity.session_id)
        if (
            active_session is None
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
