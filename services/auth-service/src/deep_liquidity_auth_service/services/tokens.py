from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from ..config.settings import AuthSettings

TOKEN_ISSUER = "deep-liquidity-auth"
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"
TokenType = Literal["access", "refresh"]


class TokenValidationError(ValueError):
    """Raised when a token cannot be trusted for the requested operation."""


class TokenExpiredError(TokenValidationError):
    """Raised when a JWT has passed its expiration time."""


@dataclass(frozen=True)
class TokenClaims:
    user_id: UUID
    session_id: UUID
    token_id: UUID
    token_type: TokenType
    expires_at: datetime


def create_access_token(
    settings: AuthSettings,
    *,
    user_id: UUID,
    session_id: UUID,
    expires_at: datetime | None = None,
) -> str:
    expiration = expires_at or (
        _utc_now().replace(microsecond=0)
        + timedelta(seconds=settings.access_token_ttl_seconds)
    )
    return _encode_token(
        settings,
        user_id=user_id,
        session_id=session_id,
        token_type=ACCESS_TOKEN_TYPE,
        expires_at=expiration,
    )


def create_refresh_token(
    settings: AuthSettings,
    *,
    user_id: UUID,
    session_id: UUID,
    expires_at: datetime,
) -> str:
    return _encode_token(
        settings,
        user_id=user_id,
        session_id=session_id,
        token_type=REFRESH_TOKEN_TYPE,
        expires_at=expires_at,
    )


def verify_token(
    settings: AuthSettings,
    token: str,
    *,
    expected_type: TokenType,
) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=["HS256"],
            issuer=TOKEN_ISSUER,
            options={
                "require": ["exp", "iat", "iss", "jti", "sid", "sub", "token_type"],
            },
        )
    except ExpiredSignatureError:
        raise TokenExpiredError("Token has expired.") from None
    except InvalidTokenError:
        raise TokenValidationError("Token is invalid.") from None

    try:
        token_type = payload["token_type"]
        if token_type != expected_type:
            raise ValueError
        return TokenClaims(
            user_id=UUID(str(payload["sub"])),
            session_id=UUID(str(payload["sid"])),
            token_id=UUID(str(payload["jti"])),
            token_type=token_type,
            expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc),
        )
    except (KeyError, TypeError, ValueError):
        raise TokenValidationError("Token claims are invalid.") from None


def _encode_token(
    settings: AuthSettings,
    *,
    user_id: UUID,
    session_id: UUID,
    token_type: TokenType,
    expires_at: datetime,
) -> str:
    issued_at = _utc_now().replace(microsecond=0)
    return jwt.encode(
        {
            "exp": expires_at,
            "iat": issued_at,
            "iss": TOKEN_ISSUER,
            "jti": str(uuid4()),
            "sid": str(session_id),
            "sub": str(user_id),
            "token_type": token_type,
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
