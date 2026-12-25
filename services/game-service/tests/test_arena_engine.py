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


def test_wait_entry_100x_and_200x_win_loss_settlement() -> None:
    now = [100.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(1000.0)

    # Round 1: $10 margin @ 100x. Wait 120s before entering -> timer stays 60.0s!
    r1 = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=provider
    )
    assert r1.equity == 10.0
    assert r1.base_leverage == 100
    assert r1.timer_active is False
    now[0] += 120.0
    r1 = engine.get_round(user_id=user_id, round_id=r1.round_id, market_provider=provider)
    assert r1.status is ArenaRoundStatus.RUNNING
    assert r1.remaining_seconds == 60.0
    assert r1.timer_active is False

    # Enter LONG at 100x -> +1% wins ($20), -1% liquidates ($0)
    r1 = engine.execute_action(
        user_id=user_id, round_id=r1.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    assert r1.position_side is ArenaPositionSide.LONG
    assert r1.timer_active is True
    assert r1.liquidation_price == 990.0
    assert r1.target_price == 1010.0

    provider.price = 1010.0
    now[0] += 5.0
    r1 = engine.get_round(user_id=user_id, round_id=r1.round_id, market_provider=provider)
    assert r1.status is ArenaRoundStatus.WIN
    assert r1.end_reason is ArenaEndReason.TARGET_HIT
    assert r1.equity == 20.0
    assert r1.stats.wins == 1

    # Round 2: $5 margin @ 200x -> -0.5% liquidates immediately
    provider.price = 1000.0
    r2 = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=5.0, base_leverage=200, market_provider=provider
    )
    assert r2.initial_margin == 5.0
    assert r2.base_leverage == 200
    r2 = engine.execute_action(
        user_id=user_id, round_id=r2.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    assert r2.liquidation_price == 995.0
    assert r2.target_price == 1005.0
    provider.price = 995.0
    now[0] += 3.0
    r2 = engine.get_round(user_id=user_id, round_id=r2.round_id, market_provider=provider)
    assert r2.status is ArenaRoundStatus.LOSS
    assert r2.end_reason is ArenaEndReason.LIQUIDATED
    assert r2.equity == 0.0
    assert r2.stats.losses == 1


def test_overdrive_200x_cap_and_combo_margin_scaling() -> None:
    now = [200.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(2000.0)

    r = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=1.0, base_leverage=200, market_provider=provider
    )
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.OVERDRIVE, market_provider=provider
    )
    # Exchange max leverage is strictly capped at 200x; 200x + OVERDRIVE grants 1.5x profit crit
    assert r.effective_leverage == 200

    # Hold 20s in profit, then manual CLOSE -> banks PnL into session stats & resets cleanly to 60.0s FLAT
    provider.price = 2001.0
    now[0] += 20.0
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.CLOSE, market_provider=provider
    )
    assert r.position_side is ArenaPositionSide.FLAT
    assert r.remaining_seconds == 60.0
    assert r.timer_active is False
    assert r.trade_count == 0
    assert r.balance == 1.0
    assert r.stats.rounds_played == 1
    assert r.stats.wins == 1
    assert r.stats.cumulative_pnl > 0.0

    now[0] += 100.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.status is ArenaRoundStatus.RUNNING
    assert r.remaining_seconds == 60.0

    # Re-enter resets hold timer to 60.0s; same-direction shot pyramids Combo x2 & refreshes 60.0s again
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    assert r.position_stacks == 1
    assert r.remaining_seconds == 60.0

    now[0] += 25.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.remaining_seconds == 35.0

    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    assert r.position_stacks == 2
    assert r.remaining_seconds == 60.0
    assert r.initial_margin == 2.0
    assert r.target_profit == 2.0
    assert r.effective_leverage == 200

    provider.price = 2002.0
    now[0] += 60.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.status is ArenaRoundStatus.WIN
    assert r.end_reason is ArenaEndReason.TIME_UP
    assert r.remaining_seconds == 0.0


def test_50x_base_leverage_and_overdrive_boost_to_100x() -> None:
    provider = _StubPerpProvider(price=2000.0)
    engine = PerpetualArenaEngine()
    user_id = uuid4()

    r = engine.start_round(
        user_id=user_id,
        symbol="ETH-USDT",
        initial_margin=10.0,
        base_leverage=50,
        market_provider=provider,
    )
    assert r.base_leverage == 50
    assert r.effective_leverage == 50
    od_skill = next(s for s in r.skills if s.code == "OVERDRIVE")
    assert od_skill.name == "OVERDRIVE // 100x"
    assert od_skill.description == "8s · BOOST TO 100x"

    r_od = engine.execute_action(
        user_id=user_id,
        round_id=r.round_id,
        action_type=ArenaActionType.OVERDRIVE,
        market_provider=provider,
    )
    assert r_od.effective_leverage == 100
