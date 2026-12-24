from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BattleState, BossEvent, GameSession, GameTick
from ..schemas.realtime import (
    RealtimeBossEventMessage,
    RealtimeMarketStateMessage,
    RealtimeMarketStateProjection,
    RealtimeStateProjection,
    RealtimeStateUpdateMessage,
)


class RealtimeSessionNotFoundError(LookupError):
    """Raised when a requested projection is missing or not owned by the user."""


@dataclass(frozen=True)
class RealtimeSessionCursor:
    """Cursor anchors a subscription at the current authoritative projection."""

    revision: int
    boss_event_tick: int


def get_realtime_state_for_user(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> RealtimeStateUpdateMessage:
    row = session.execute(
        select(GameSession, BattleState)
        .join(BattleState, BattleState.session_id == GameSession.id)
        .where(GameSession.id == session_id, GameSession.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise RealtimeSessionNotFoundError("Game session does not exist.")

    game_session, battle_state = row
    return RealtimeStateUpdateMessage(
        session_id=game_session.id,
        revision=battle_state.revision,
        state=RealtimeStateProjection(
            player_hp=battle_state.player_hp,
            boss_hp=battle_state.boss_hp,
            battle_state=battle_state.state,
            status=game_session.status,
        ),
    )


def get_realtime_session_cursor(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> RealtimeSessionCursor:
    state = get_realtime_state_for_user(session, session_id=session_id, user_id=user_id)
    latest_boss_event_tick = session.scalar(
        select(func.max(BossEvent.tick_number)).where(BossEvent.session_id == session_id)
    )
    return RealtimeSessionCursor(
        revision=state.revision,
        boss_event_tick=latest_boss_event_tick or 0,
    )


def get_boss_events_after_tick(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
    after_tick_number: int,
) -> list[RealtimeBossEventMessage]:
    # Ownership is checked on every poll, including after a deleted session.
    get_realtime_state_for_user(session, session_id=session_id, user_id=user_id)
    rows = session.execute(
        select(BossEvent, GameTick)
        .join(
            GameTick,
            (GameTick.session_id == BossEvent.session_id)
            & (GameTick.tick_number == BossEvent.tick_number),
        )
        .where(
            BossEvent.session_id == session_id,
            BossEvent.tick_number > after_tick_number,
        )
        .order_by(BossEvent.tick_number, BossEvent.event_id)
    ).all()
    return [
        RealtimeBossEventMessage(
            event_id=boss_event.event_id,
            session_id=boss_event.session_id,
            event_type=boss_event.event_type,
            severity=boss_event.severity,
            tick_number=boss_event.tick_number,
            state_revision=game_tick.state_revision,
            timestamp=game_tick.timestamp,
            metadata=boss_event.event_metadata,
        )
        for boss_event, game_tick in rows
    ]


def get_session_symbol_for_user(
    session: Session,
    *,
    session_id: UUID,
    user_id: UUID,
) -> str:
    symbol = session.scalar(
        select(GameSession.symbol).where(
            GameSession.id == session_id,
            GameSession.user_id == user_id,
        )
    )
    if symbol is None:
        raise RealtimeSessionNotFoundError("Game session does not exist.")
    return symbol


def build_market_state_message(
    market_provider: object | None,
    *,
    session_id: UUID,
    symbol: str,
    revision: int,
) -> RealtimeMarketStateMessage | None:
    """Build a normalized MARKET_STATE message when a live market provider is attached."""

    if market_provider is None:
        return None
    get_ticker = getattr(market_provider, "get_ticker", None)
    get_flow = getattr(market_provider, "get_flow", None)
    if not callable(get_ticker):
        return None
    ticker_read = get_ticker(symbol)
    ticker = getattr(ticker_read, "data", None)
    if ticker is None:
        return None
    flow_value = 0.0
    if callable(get_flow):
        flow_read = get_flow(symbol)
        flow_data = getattr(flow_read, "data", None)
        if flow_data is not None:
            flow_value = float(flow_data.flow)
    trend: str | None = None
    volatility: str | None = None
    condition: str | None = None
    regime: str | None = None
    pressure: str | None = None
    get_market_state = getattr(market_provider, "get_market_state", None)
    if callable(get_market_state):
        try:
            classified = get_market_state(symbol)
            if classified is not None:
                trend = str(classified.trend.value)
                volatility = str(classified.volatility.value)
                condition = str(classified.condition.value)
                regime = str(classified.regime.value)
                pressure = str(classified.pressure.value)
        except Exception:
            pass
    return RealtimeMarketStateMessage(
        session_id=session_id,
        revision=revision,
        state=RealtimeMarketStateProjection(
            symbol=ticker.symbol,
            price=float(ticker.price),
            flow=flow_value,
            timestamp=ticker.timestamp,
            trend=trend,
            volatility=volatility,
            condition=condition,
            regime=regime,
            pressure=pressure,
        ),
    )
