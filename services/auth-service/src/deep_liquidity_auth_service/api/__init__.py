"""API route modules are added by their owning issue."""
from .authentication import router as authentication_router
from .player_profile import router as player_profile_router
from .registration import router as registration_router

__all__ = ["authentication_router", "player_profile_router", "registration_router"]
