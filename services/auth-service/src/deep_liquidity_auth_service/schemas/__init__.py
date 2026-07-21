"""No domain schemas exist in the backend foundation."""
from .registration import RegistrationRequest, RegistrationResponse
from .player_profile import (
    PlayerAchievementResponse,
    PlayerProfileResponse,
    UpdatePlayerProfileRequest,
)
from .session import (
    AuthenticatedIdentityResponse,
    LoginRequest,
    RefreshTokenRequest,
    TokenResponse,
)

__all__ = [
    "AuthenticatedIdentityResponse",
    "LoginRequest",
    "PlayerProfileResponse",
    "PlayerAchievementResponse",
    "RefreshTokenRequest",
    "RegistrationRequest",
    "RegistrationResponse",
    "TokenResponse",
    "UpdatePlayerProfileRequest",
]
