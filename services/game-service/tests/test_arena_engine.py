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
    # $10 @ 100x ($1,000 notional) -> Group A 1.5bp (0.015%) open taker fee = $0.15 -> balance $9.85
    assert r1.liquidation_price == 990.15
    assert r1.target_price == 1010.15
    assert r1.fees_paid == 0.15

    provider.price = 1010.20
    now[0] += 5.0
    r1 = engine.get_round(user_id=user_id, round_id=r1.round_id, market_provider=provider)
    assert r1.status is ArenaRoundStatus.WIN
    assert r1.end_reason is ArenaEndReason.TARGET_HIT
    assert r1.equity < 20.0 and r1.equity > 19.8  # close Group A 1.5bp taker fee deducted from $20 target
    assert r1.fees_paid >= 0.30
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
    # $5 @ 200x ($1,000 notional) -> Group A 1.5bp (0.015%) open taker fee = $0.15 -> balance $4.85
    assert r2.liquidation_price == 995.15
    assert r2.target_price == 1005.15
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

    # Hold 20s in profit, then manual CLOSE -> banks net PnL (after 0.06% open+close taker fees) & resets to 60.0s FLAT
    provider.price = 2005.0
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

    provider.price = 2010.0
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
    assert od_skill.description == "10s · 100x SURGE +12s"

    r_od = engine.execute_action(
        user_id=user_id,
        round_id=r.round_id,
        action_type=ArenaActionType.OVERDRIVE,
        market_provider=provider,
    )
    assert r_od.effective_leverage == 100


def test_arena_250ms_polling_does_not_duplicate_1s_candles() -> None:
    now = [500.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()

    class _CandleStub(_StubPerpProvider):
        def __init__(self) -> None:
            super().__init__(1500.0, 0.25)
            self.sec = 0

        def get_recent_candles(self, symbol: str, count: int = 48):
            return [
                {
                    "open": 1500.0,
                    "high": 1500.5,
                    "low": 1499.5,
                    "close": 1500.0,
                    "flow": 0.25,
                    "volume": 2.0,
                    "ts_ns": 1_797_984_000_000_000_000,
                    "timestamp": "2026-12-23T00:00:00+00:00",
                }
            ]

        def get_latest_candle(self, symbol: str):
            ts_ns = 1_797_984_000_000_000_000 + self.sec * 1_000_000_000
            return {
                "open": 1500.0 + self.sec,
                "high": 1500.5 + self.sec,
                "low": 1499.5 + self.sec,
                "close": 1500.0 + self.sec,
                "flow": 0.25,
                "volume": 2.0,
                "ts_ns": ts_ns,
                "timestamp": f"2026-12-23T00:00:0{self.sec}+00:00",
            }

    provider = _CandleStub()
    r = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=provider
    )
    assert len(r.history) == 1

    # Poll 4 times within the same 1s bar (250ms cadence) -> still 1 bar
    for dt in (0.25, 0.50, 0.75):
        now[0] = 500.0 + dt
        r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
        assert len(r.history) == 1

    # Advance to next 1s bar -> appends exactly 1 new bar
    provider.sec = 1
    now[0] = 501.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert len(r.history) == 2
    assert r.history[-1].close == 1501.0


def test_v1_skills_asymmetric_overdrive_bunker_flip_and_ratchet() -> None:
    now = [1000.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(1000.0)

    r = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=provider
    )
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )

    # 1. Elapsed 20s -> remaining 40s; OVERDRIVE refunds +12s -> 52s and protects downside at 1x while boosting upside 2x
    now[0] += 20.0
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.OVERDRIVE, market_provider=provider
    )
    assert r.remaining_seconds == 52.0
    provider.price = 999.0  # -0.1% adverse move -> -$1.00 (100x base), NOT -$2.00
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.unrealized_pnl == -1.0

    # 2. AEGIS Bunker absorbs 65% of adverse drawdown (-$1.00 -> -$0.35)
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.AEGIS, market_provider=provider
    )
    assert r.unrealized_pnl == -0.35

    # 3. FLIP Pivot reverses LONG -> SHORT with 1.2x counter notional boost
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.FLIP, market_provider=provider
    )
    assert r.position_side is ArenaPositionSide.SHORT
    provider.price = 995.0  # favorable drop clears 4-leg 0.06% taker fees with active OVERDRIVE 2x
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.unrealized_pnl > 5.0

    # 4. LOCK Ratchet arms hard 45% floor & tight 25% pullback -> closes cleanly in profit on slight bounce
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LOCK, market_provider=provider
    )
    assert r.trailing_lock_armed is True
    provider.price = 996.8  # counter-bounce triggers RATCHET LOCK while banking net profit after all fees
    now[0] += 1.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert r.position_side is ArenaPositionSide.FLAT
    assert r.balance > 10.0


def test_taker_fee_vip3_00375_pct_exact_accounting() -> None:
    now = [2000.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()
    provider = _StubPerpProvider(1000.0)

    r = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=provider
    )
    assert r.fee_group == 'A'
    assert r.taker_fee_rate == 0.00015
    assert r.fees_paid == 0.0
    assert r.stats.cumulative_fees == 0.0

    # Open LONG $10 @ 100x -> $1,000 notional -> Group A 1.5bp open fee = $0.15
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.LONG, market_provider=provider
    )
    assert r.fees_paid == 0.15
    assert r.balance == 9.85
    assert r.net_pnl == -0.15
    # Unsettled round fees stay in fees_paid and must NOT pollute settled stats.cumulative_fees
    assert r.stats.cumulative_fees == 0.0

    # Flat close at entry price ($1,000) -> close fee = $0.15 -> total round-trip fee = $0.30
    r = engine.execute_action(
        user_id=user_id, round_id=r.round_id, action_type=ArenaActionType.CLOSE, market_provider=provider
    )
    assert r.stats.rounds_played == 1
    assert r.stats.losses == 1
    assert r.stats.cumulative_pnl == -0.30
    assert r.stats.cumulative_fees == 0.30

    # Verify Group B (SUI-USDT: 2.0bp) and Group C (NVDA-USDT: 0.65bp)
    rb = engine.start_round(user_id=user_id, symbol='SUI-USDT', initial_margin=10.0, base_leverage=100, market_provider=provider)
    assert rb.fee_group == 'B' and rb.taker_fee_rate == 0.00020
    rc = engine.start_round(user_id=user_id, symbol='NVDA-USDT', initial_margin=10.0, base_leverage=100, market_provider=provider)
    assert rc.fee_group == 'C' and rc.taker_fee_rate == 0.000065
    assert r.fees_paid == 0.0  # reset cleanly for next round


def test_arena_tick_finalizes_prev_bar_backfills_gaps_and_resets_after_long_pause() -> None:
    now = [1000.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    user_id = uuid4()

    class _ContinuousCandleStub(_StubPerpProvider):
        def __init__(self) -> None:
            super().__init__(1575.0, 0.1)
            self.bars: list[dict[str, object]] = [
                {
                    "open": 1575.0,
                    "high": 1575.05,
                    "low": 1574.98,
                    "close": 1575.02,  # mid-second partial close
                    "flow": 0.1,
                    "volume": 1.0,
                    "ts_ns": 1_800_000_000_000_000_000,
                    "timestamp": "2026-12-26T10:59:00+00:00",
                }
            ]

        def get_recent_candles(self, symbol: str, count: int = 300):
            return list(self.bars[-count:])

        def get_latest_candle(self, symbol: str):
            return dict(self.bars[-1])

    provider = _ContinuousCandleStub()
    r = engine.start_round(
        user_id=user_id, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=provider
    )
    assert len(r.history) == 1
    assert r.history[-1].close == 1575.02

    # Bar 0 finalizes higher at 1575.15, and 3 seconds pass before next poll (secs 1, 2, 3)
    provider.bars[0] = {
        **provider.bars[0],
        "high": 1575.18,
        "close": 1575.15,
        "volume": 5.0,
    }
    for offset, (o, c) in enumerate([(1575.15, 1575.20), (1575.20, 1575.10), (1575.10, 1575.25)], start=1):
        provider.bars.append(
            {
                "open": o,
                "high": max(o, c) + 0.02,
                "low": min(o, c) - 0.02,
                "close": c,
                "flow": 0.1,
                "volume": 2.0,
                "ts_ns": 1_800_000_000_000_000_000 + offset * 1_000_000_000,
                "timestamp": f"2026-12-26T10:59:0{offset}+00:00",
            }
        )
    provider.price = 1575.25
    now[0] = 1003.2
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert len(r.history) == 4
    # Bar 0 got finalized (no mid-second freeze gap!), and every bar chains open == prev.close
    assert r.history[0].close == 1575.15
    for idx in range(1, len(r.history)):
        assert r.history[idx].open == r.history[idx - 1].close

    # Simulate 5-minute background tab pause (>60s gap): history snaps cleanly to fresh continuous tail
    provider.bars = [
        {
            "open": 1580.0 + i * 0.1,
            "high": 1580.1 + i * 0.1,
            "low": 1579.95 + i * 0.1,
            "close": 1580.1 + i * 0.1,
            "flow": 0.2,
            "volume": 3.0,
            "ts_ns": 1_800_000_300_000_000_000 + i * 1_000_000_000,
            "timestamp": f"2026-12-26T11:04:0{i}+00:00",
        }
        for i in range(5)
    ]
    provider.price = 1580.5
    now[0] = 1305.0
    r = engine.get_round(user_id=user_id, round_id=r.round_id, market_provider=provider)
    assert len(r.history) == 5
    assert r.history[0].open == 1580.0
