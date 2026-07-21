from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from .config.settings import GatewaySettings

AUTH_TOKEN_ISSUER = "deep-liquidity-auth"


class GatewayAuthenticationError(ValueError):
    """Raised when an external request cannot establish a user identity."""


@dataclass(frozen=True)
class AuthenticatedGatewayIdentity:
    user_id: UUID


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
        return AuthenticatedGatewayIdentity(user_id=UUID(str(payload["sub"])))
    except (ExpiredSignatureError, InvalidTokenError, KeyError, TypeError, ValueError):
        raise GatewayAuthenticationError("Authentication is required.") from None


def _bearer_token(authorization: str | None) -> str:
    if authorization is None:
        raise GatewayAuthenticationError("Authentication is required.")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token or " " in token:
        raise GatewayAuthenticationError("Authentication is required.")
    return token
