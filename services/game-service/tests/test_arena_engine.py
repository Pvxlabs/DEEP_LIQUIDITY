from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from deep_liquidity_market import MarketDataStatus, MarketFlow, MarketRead, Ticker

from deep_liquidity_game_service.services.arena import (
    ArenaActionType,
    ArenaEndReason,
    ArenaPositionSide,
    ArenaRoundStatus,
    PerpetualArenaEngine,
)


class _StubPerpProvider:
    def __init__(self, price: float, flow: float = 0.2) -> None:
        self.price = price
        self.flow = flow

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        now = datetime.now(UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=Ticker(symbol=symbol, price=Decimal(str(self.price)), volume=Decimal("10"), timestamp=now),
            observed_at=now,
            max_age_ms=5000,
        )

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        now = datetime.now(UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=MarketFlow(symbol=symbol, flow=Decimal(str(self.flow)), timestamp=now),
            observed_at=now,
            max_age_ms=5000,
        )

    def get_recent_bars(self, symbol: str, count: int = 30) -> list[tuple[float, float]]:
        return [(self.price, self.flow)] * 5


def test_50x_long_plus_2pct_wins_and_minus_2pct_liquidates() -> None:
    now = [100.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(1000.0)

    r1 = engine.start_round(user_id=user_id, symbol="ETH-USDT", market_provider=provider)
    assert r1.equity == 10.0
    assert r1.base_leverage == 50

    r1 = engine.execute_action(user_id=user_id, round_id=r1.round_id, action_type=ArenaActionType.LONG, market_provider=provider)
    assert r1.position_side is ArenaPositionSide.LONG
    assert r1.liquidation_price == 980.0
    assert r1.target_price == 1020.0

    provider.price = 1020.0
    now[0] += 5.0
    r1 = engine.get_round(user_id=user_id, round_id=r1.round_id, market_provider=provider)
    assert r1.status is ArenaRoundStatus.WIN
    assert r1.end_reason is ArenaEndReason.TARGET_HIT
    assert r1.equity == 20.0
    assert r1.stats.wins == 1

    provider.price = 1000.0
    r2 = engine.start_round(user_id=user_id, symbol="ETH-USDT", market_provider=provider)
    r2 = engine.execute_action(user_id=user_id, round_id=r2.round_id, action_type=ArenaActionType.LONG, market_provider=provider)
    provider.price = 980.0
    now[0] += 5.0
    r2 = engine.get_round(user_id=user_id, round_id=r2.round_id, market_provider=provider)
    assert r2.status is ArenaRoundStatus.LOSS
    assert r2.end_reason is ArenaEndReason.LIQUIDATED
    assert r2.equity == 0.0
    assert r2.stats.losses == 1


def test_skills_and_timeout_settlement() -> None:
    now = [200.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(2000.0)

    r = engine.start_round(user_id=user_id, symbol="ETH-USDT", market_provider=provider)
    r = engine.execute_action(user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider)
    r = engine.execute_action(user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.OVERDRIVE, market_provider=provider)
    assert r.effective_leverage == 100

    r = engine.execute_action(user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.AEGIS, market_provider=provider)
    provider.price = 1970.0
    now[0] += 2.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.status is ArenaRoundStatus.RUNNING

    r = engine.execute_action(user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.FLIP, market_provider=provider)
    assert r.position_side is ArenaPositionSide.SHORT

    provider.price = 1900.0
    now[0] += 3.0
    r = engine.execute_action(user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.CLOSE, market_provider=provider)
    assert r.position_side is ArenaPositionSide.FLAT
    assert r.balance > 10.0

    now[0] += 60.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.status is ArenaRoundStatus.WIN
    assert r.end_reason is ArenaEndReason.TIME_UP
