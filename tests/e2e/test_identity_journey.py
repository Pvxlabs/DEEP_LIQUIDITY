from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from deep_liquidity_auth_service.models import AuditLog, User, UserProfile, UserSession

from fixtures import register_identity


def test_registration_authentication_and_profile_journey(auth_client, e2e_engine: Engine) -> None:
    identity = register_identity(auth_client, label="identity")

    profile_response = auth_client.get(
        "/api/v1/user/profile",
        headers={"authorization": f"Bearer {identity.access_token}"},
    )
    assert profile_response.status_code == 200, profile_response.text
    assert profile_response.json() == {
        "username": "e2e_identity",
        "display_name": "e2e_identity",
        "avatar": None,
        "level": 1,
        "xp": 0,
        "ranking": None,
        "achievements": [],
        "statistics": {},
    }

    with Session(e2e_engine) as database_session:
        user = database_session.get(User, identity.user_id)
        profile = database_session.get(UserProfile, identity.user_id)
        user_session = database_session.scalar(
            select(UserSession).where(UserSession.user_id == identity.user_id)
        )
        audit_types = tuple(
            database_session.scalars(
                select(AuditLog.event_type)
                .where(AuditLog.user_id == identity.user_id)
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        )

    assert user is not None and user.username == identity.username
    assert profile is not None and profile.display_name == identity.username
    assert user_session is not None
    assert user_session.refresh_token_hash != identity.refresh_token
    assert len(audit_types) == 3
    assert set(audit_types) == {
        "USER_REGISTERED",
        "PLAYER_PROFILE_CREATED",
        "USER_LOGIN_SUCCESS",
    }
