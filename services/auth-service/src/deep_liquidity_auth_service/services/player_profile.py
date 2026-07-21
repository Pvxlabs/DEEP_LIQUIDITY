from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..models import AuditLog, UserProfile
from ..schemas import UpdatePlayerProfileRequest

PLAYER_PROFILE_CREATED = "PLAYER_PROFILE_CREATED"
PLAYER_PROFILE_UPDATED = "PLAYER_PROFILE_UPDATED"


@dataclass(frozen=True)
class VerifiedPlayerAchievement:
    code: str
    name: str
    description: str
    version: str
    session_id: UUID
    unlocked_at: datetime


class PlayerProfileNotFoundError(LookupError):
    """Raised when a user has no player identity profile."""


def get_player_profile(session: Session, *, user_id: UUID) -> UserProfile:
    profile = session.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None:
        raise PlayerProfileNotFoundError("Player profile does not exist.")
    return profile


def get_verified_player_achievements(
    session: Session, *, user_id: UUID
) -> tuple[VerifiedPlayerAchievement, ...]:
    """Read only awards backed by their immutable Game Service unlock event."""

    rows = session.execute(
        text(
            """
            SELECT
                achievements.code,
                achievements.name,
                achievements.description,
                achievements.version,
                user_achievements.session_id,
                user_achievements.unlocked_at
            FROM user_achievements
            INNER JOIN achievement_unlock_events
                ON achievement_unlock_events.event_id = user_achievements.event_id
                AND achievement_unlock_events.user_id = user_achievements.user_id
                AND achievement_unlock_events.achievement_id = user_achievements.achievement_id
            INNER JOIN achievements
                ON achievements.id = user_achievements.achievement_id
            WHERE user_achievements.user_id = :user_id
            ORDER BY user_achievements.unlocked_at, achievements.code
            """
        ),
        {"user_id": user_id},
    ).mappings()
    return tuple(
        VerifiedPlayerAchievement(
            code=str(row["code"]),
            name=str(row["name"]),
            description=str(row["description"]),
            version=str(row["version"]),
            session_id=UUID(str(row["session_id"])),
            unlocked_at=row["unlocked_at"],
        )
        for row in rows
    )


def update_player_profile(
    session: Session,
    *,
    user_id: UUID,
    request: UpdatePlayerProfileRequest,
) -> UserProfile:
    with session.begin():
        profile = session.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
        if profile is None:
            raise PlayerProfileNotFoundError("Player profile does not exist.")

        updated_fields: list[str] = []
        if "display_name" in request.model_fields_set:
            profile.display_name = request.display_name
            updated_fields.append("display_name")
        if "avatar_url" in request.model_fields_set:
            profile.avatar_url = str(request.avatar_url) if request.avatar_url is not None else None
            updated_fields.append("avatar_url")

        session.add(
            AuditLog(
                user_id=user_id,
                event_type=PLAYER_PROFILE_UPDATED,
                event_metadata={"fields": updated_fields},
            )
        )

    return profile
