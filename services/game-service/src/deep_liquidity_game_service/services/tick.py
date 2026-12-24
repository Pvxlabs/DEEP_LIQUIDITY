from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import Database
from deep_liquidity_market.market_state import MarketState

from ..models import BattleState, BattleStateStatus, GameAuditLog, GameSession, GameSessionStatus, GameTick
from .boss import evaluate_boss_for_tick

GAME_TICK_CREATED = "GAME_TICK_CREATED"


class TickProcessingError(RuntimeError):
    """Base error for a rejected server-side tick operation."""


class TickSessionNotFoundError(TickProcessingError):
    """Raised when a game session no longer exists."""


class InactiveGameSessionError(TickProcessingError):
    """Raised when a non-running session cannot generate a tick."""


class DuplicateTickNumberError(TickProcessingError):
    """Raised when a stale internal scheduler requests a duplicate tick number."""


class TickRevisionConflictError(TickProcessingError):
    """Raised when a stale internal scheduler observes an old battle revision."""


class TickEngine:
    """Server-only game-clock entry point for all currently active sessions."""

    def __init__(self, database: Database, *, market_provider: object | None = None) -> None:
        self._database = database
        self._market_provider = market_provider

    def process_active_sessions(self) -> list[GameTick]:
        with self._database.session() as discovery_session:
            active_rows = list(
                discovery_session.execute(
                    select(GameSession.id, GameSession.symbol).where(
                        GameSession.status == GameSessionStatus.RUNNING.value
                    )
                ).all()
            )

        get_market_state = getattr(self._market_provider, "get_market_state", None)
        ticks: list[GameTick] = []
        for session_id, symbol in active_rows:
            market_state: MarketState | None = None
            if callable(get_market_state):
                try:
                    candidate = get_market_state(symbol)
                    if isinstance(candidate, MarketState):
                        market_state = candidate
                except Exception:
                    market_state = None
            with self._database.session() as session:
                try:
                    ticks.append(
                        process_game_tick(
                            session,
                            session_id=session_id,
                            market_state=market_state,
                        )
                    )
                except InactiveGameSessionError:
                    # A terminal lifecycle command may win after discovery.
                    continue
        return ticks


def process_game_tick(
    session: Session,
    *,
    session_id: UUID,
    expected_revision: int | None = None,
    expected_tick_number: int | None = None,
    market_state: MarketState | None = None,
) -> GameTick:
    """Advance the server clock by exactly one persisted, ordered event."""

    with session.begin():
        game_session = session.scalar(
            select(GameSession).where(GameSession.id == session_id).with_for_update()
        )
        if game_session is None:
            raise TickSessionNotFoundError("Game session does not exist.")
        if game_session.status != GameSessionStatus.RUNNING.value:
            raise InactiveGameSessionError("Game session is not active for ticking.")

        battle_state = session.scalar(
            select(BattleState).where(BattleState.session_id == session_id).with_for_update()
        )
        if battle_state is None or battle_state.state != BattleStateStatus.ACTIVE.value:
            raise InactiveGameSessionError("Battle state is not active for ticking.")
        if expected_revision is not None and battle_state.revision != expected_revision:
            raise TickRevisionConflictError(
                f"Expected battle revision {expected_revision}, found {battle_state.revision}."
            )

        next_tick_number = (
            session.scalar(
                select(func.max(GameTick.tick_number)).where(GameTick.session_id == session_id)
            )
            or 0
        ) + 1
        if expected_tick_number is not None and expected_tick_number != next_tick_number:
            raise DuplicateTickNumberError(
                f"Expected tick number {expected_tick_number}, next tick is {next_tick_number}."
            )

        next_revision = battle_state.revision + 1
        tick = GameTick(
            id=uuid4(),
            event_id=uuid4(),
            session_id=session_id,
            tick_number=next_tick_number,
            state_revision=next_revision,
            timestamp=_utc_now(),
        )
        session.add(tick)
        battle_state.revision = next_revision
        session.add(
            GameAuditLog(
                user_id=game_session.user_id,
                event_type=GAME_TICK_CREATED,
                event_metadata={
                    "session_id": str(session_id),
                    "event_id": str(tick.event_id),
                    "tick_number": next_tick_number,
                    "state_revision": next_revision,
                },
            )
        )
        evaluate_boss_for_tick(session, tick=tick, user_id=game_session.user_id, market_state=market_state)
        session.flush()
        player_defeated = battle_state.player_hp <= 0
    if player_defeated:
        from .session import complete_game_session

        complete_game_session(
            session,
            session_id=session_id,
            result={"outcome": "defeat", "reason": "PLAYER_INTEGRITY_DEPLETED"},
        )
    return tick


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
