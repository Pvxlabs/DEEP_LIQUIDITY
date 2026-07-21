"""No domain services exist in the backend foundation."""
from .authentication import (
    AuthenticationRequiredError,
    AuthenticationTokens,
    AuthenticatedSession,
    InvalidCredentialsError,
    InvalidSessionError,
    authenticate_access_token,
    login,
    logout,
    rotate_refresh_token,
)
from .registration import (
    IdentityAlreadyExistsError,
    hash_password,
    register_identity,
    verify_password,
)
from .player_profile import (
    PLAYER_PROFILE_CREATED,
    PLAYER_PROFILE_UPDATED,
    PlayerProfileNotFoundError,
    VerifiedPlayerAchievement,
    get_player_profile,
    get_verified_player_achievements,
    update_player_profile,
)

__all__ = [
    "AuthenticationRequiredError",
    "AuthenticationTokens",
    "AuthenticatedSession",
    "IdentityAlreadyExistsError",
    "InvalidCredentialsError",
    "InvalidSessionError",
    "PLAYER_PROFILE_CREATED",
    "PLAYER_PROFILE_UPDATED",
    "PlayerProfileNotFoundError",
    "VerifiedPlayerAchievement",
    "authenticate_access_token",
    "hash_password",
    "login",
    "logout",
    "get_player_profile",
    "get_verified_player_achievements",
    "register_identity",
    "rotate_refresh_token",
    "update_player_profile",
    "verify_password",
]
