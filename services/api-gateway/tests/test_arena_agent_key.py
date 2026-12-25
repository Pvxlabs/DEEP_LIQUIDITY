from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest

from deep_liquidity_api_gateway.authentication import (
    AGENT_KEY_PREFIX,
    AUTH_TOKEN_ISSUER,
    GatewayAuthenticationError,
    authenticate_bearer_token,
    issue_arena_agent_key,
)
from deep_liquidity_api_gateway.config.settings import GatewaySettings
from deep_liquidity_api_gateway.middleware import _allows_arena_agent_key


def _settings() -> GatewaySettings:
    return GatewaySettings(
        environment="test",
        jwt_secret_key="test-gateway-jwt-secret-key-minimum-32",
        trusted_context_signing_key="test-gateway-trusted-context-key-min-32",
    )


def test_agent_key_mint_verify_and_scope_isolation() -> None:
    settings = _settings()
    uid = uuid4()
    key, expires_at = issue_arena_agent_key(
        user_id=uid,
        settings=settings,
        label="MICROFM_P620",
        ttl_days=30,
    )
    assert key.startswith(AGENT_KEY_PREFIX)
    assert expires_at > datetime.now(timezone.utc) + timedelta(days=29)

    # Disallowed on non-arena endpoints and on /api/v1/arena/agent/key
    assert _allows_arena_agent_key("/api/v1/paper-trading/accounts") is False
    assert _allows_arena_agent_key("/api/v1/game/sessions") is False
    assert _allows_arena_agent_key("/api/v1/arena/agent/key") is False
    assert _allows_arena_agent_key("/api/v1/arena/agent/digest") is True
    assert _allows_arena_agent_key("/api/v1/arena/rounds/active") is True

    with pytest.raises(GatewayAuthenticationError):
        authenticate_bearer_token(f"Bearer {key}", settings=settings, allow_agent_key=False)

    ident = authenticate_bearer_token(f"Bearer {key}", settings=settings, allow_agent_key=True)
    assert ident.user_id == uid
    assert ident.is_agent_key is True
    assert ident.session_id is None
    assert ident.agent_label == "MICROFM_P620"

    # Standard access token cannot impersonate dl_ak_ prefix
    now = datetime.now(timezone.utc)
    fake_raw = jwt.encode(
        {
            "iss": AUTH_TOKEN_ISSUER,
            "sub": str(uid),
            "jti": str(uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
            "token_type": "access",
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(GatewayAuthenticationError):
        authenticate_bearer_token(f"Bearer dl_ak_{fake_raw}", settings=settings, allow_agent_key=True)
