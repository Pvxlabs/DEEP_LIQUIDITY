from .battle import router as battle_router
from .replay import router as replay_router
from .realtime import router as realtime_router
from .session import external_router as session_router

__all__ = ["battle_router", "realtime_router", "replay_router", "session_router"]
