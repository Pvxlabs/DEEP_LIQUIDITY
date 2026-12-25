"""Unit tests for the external SNIPED Agent SDK and official strategy examples."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SDK_DIR = ROOT / "packages" / "agent-sdk"
EXAMPLES_DIR = SDK_DIR / "examples"
for p in (str(SDK_DIR), str(EXAMPLES_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sniped_agent_sdk import (  # noqa: E402
    Bar,
    SnipedStrategy,
    TickContext,
    bollinger,
    donchian,
    ema,
    rsi,
    sma,
    vwap_zscore,
)
from orderflow_breakout_agent import OrderflowBreakoutStrategy  # noqa: E402
from custom_indicator_agent import CustomIndicatorStrategy  # noqa: E402


def _make_bars(closes: list[float], *, vol: float = 10.0) -> list[Bar]:
    bars: list[Bar] = []
    for i, c in enumerate(closes):
        bars.append(
            Bar(
                open=c - 0.1,
                high=c + 0.5,
                low=c - 0.5,
                close=c,
                volume=vol,
                flow=0.25,
                timestamp=f"2026-12-25T00:00:{i % 60:02d}Z",
            )
        )
    return bars


def _make_ctx(
    *,
    position_side: str = "FLAT",
    roe_pct: float = 0.0,
    vol_15s_bps: float = 14.0,
    delta_15s: float = 0.55,
    delta_1s: float = 0.45,
    vwap_60s_bps: float = 4.0,
    fire_score: int = 4,
    skills_ready: list[str] | None = None,
    closes: list[float] | None = None,
    seconds_since_last_close: float = 999.0,
) -> TickContext:
    bars = _make_bars(closes or [1500.0 + i * 0.2 for i in range(65)])
    last_price = bars[-1].close
    skills = [
        {"code": code, "status": "READY"}
        for code in (skills_ready if skills_ready is not None else ["OVERDRIVE", "AEGIS", "FLIP", "LOCK"])
    ]
    return TickContext(
        round_summary={
            "symbol": "ETH-USDT",
            "status": "RUNNING",
            "position_side": position_side,
            "position_stacks": 1 if position_side != "FLAT" else 0,
            "mark_price": last_price,
            "taker_fee_rate": 0.000375,
            "effective_leverage": 100,
            "skills": skills,
        },
        features={
            "mark_price": last_price,
            "unrealized_roe_pct": roe_pct,
            "vol_15s_bps": vol_15s_bps,
            "delta_15s": delta_15s,
            "delta_1s": delta_1s,
            "vwap_diff_bps": vwap_60s_bps,
            "fire_score": fire_score,
            "smc": {"last_internal_break": "BULL_BOS", "last_internal_break_bars_ago": 2, "price_zone": "DISCOUNT"},
        },
        policy={"base_leverage": 100},
        bars=bars,
        custom_indicators={},
        peak_roe_pct=max(roe_pct, 0.0) if position_side != "FLAT" else None,
        seconds_since_last_close=seconds_since_last_close,
    )


def test_builtin_math_indicators():
    vals = [100.0 + i for i in range(30)]
    assert sma(vals, 5) == 127.0
    assert sma(vals[:3], 5) is None
    e = ema(vals, 10)
    assert e is not None and 120.0 < e < 129.0
    r = rsi(vals, 14)
    assert r is not None and r > 90.0
    bb = bollinger(vals, 20, 2.0)
    assert bb is not None
    hi, mid, lo = bb
    assert lo < mid < hi
    bars = _make_bars(vals)
    dc = donchian(bars, 10)
    assert dc is not None and dc[0] > dc[1]
    z = vwap_zscore(bars, 20)
    assert z is not None and z > 0.0


def test_custom_indicator_registration_and_computation():
    class MyStrat(SnipedStrategy):
        def __init__(self) -> None:
            super().__init__()
            self.register_indicator("my_sma5", lambda bars: sma([b.close for b in bars], 5))

        def on_tick(self, ctx: TickContext):
            return None

    strat = MyStrat()
    ctx = _make_ctx(closes=[10.0, 20.0, 30.0, 40.0, 50.0])
    out = strat.compute_indicators(ctx.bars)
    assert out["my_sma5"] == 30.0


def test_orderflow_breakout_agent_filters_low_vol_and_enters_breakout():
    agent = OrderflowBreakoutStrategy()
    # Low vol -> should stay flat (no fee bleed)
    ctx_calm = _make_ctx(vol_15s_bps=4.5, delta_15s=0.6, delta_1s=0.5, vwap_60s_bps=5.0)
    assert agent.on_tick(ctx_calm) is None

    # Strong bullish breakout above Donchian high
    closes = [1500.0] * 19 + [1502.5]
    ctx_break = _make_ctx(
        vol_15s_bps=15.0,
        delta_15s=0.55,
        delta_1s=0.50,
        vwap_60s_bps=5.0,
        fire_score=4,
        closes=closes,
    )
    dec = agent.on_tick(ctx_break)
    assert dec is not None and dec.action == "LONG"


def test_orderflow_breakout_agent_convexity_skill_and_stop():
    agent = OrderflowBreakoutStrategy()
    # Profitable trend -> LOCK skill or OVERDRIVE
    ctx_win = _make_ctx(position_side="LONG", roe_pct=25.0, delta_1s=0.35, delta_15s=0.55)
    dec_skill = agent.on_tick(ctx_win)
    assert dec_skill is not None and dec_skill.action in ("LOCK", "OVERDRIVE", "CLOSE")

    # Adverse drawdown with no skills left -> CLOSE
    ctx_loss = _make_ctx(
        position_side="LONG",
        roe_pct=-22.0,
        delta_1s=-0.50,
        delta_15s=-0.50,
        skills_ready=[],
    )
    dec_close = agent.on_tick(ctx_loss)
    assert dec_close is not None and dec_close.action == "CLOSE"


def test_custom_indicator_agent_registers_player_indicators():
    agent = CustomIndicatorStrategy()
    ctx = _make_ctx(closes=[1500.0 + i * 0.3 for i in range(65)])
    computed = agent.compute_indicators(ctx.bars)
    assert "ema_9" in computed
    assert "ema_21" in computed
    assert "rsi_14" in computed
    assert "vwap_z" in computed
    assert computed["ema_9"] > computed["ema_21"]


def test_custom_indicator_agent_exports_color_and_overlay_meta():
    agent = CustomIndicatorStrategy()
    meta = agent.indicator_meta()
    assert meta["ema_9"]["overlay"] is True
    assert meta["ema_9"]["color"] == "#38bdf8"
    assert meta["rsi_14"]["overlay"] is False


def test_engine_publish_agent_indicators_syncs_to_snapshot():
    from uuid import uuid4
    from deep_liquidity_game_service.services.arena import PerpetualArenaEngine

    clock = [100.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: clock[0])
    uid = uuid4()
    rnd = engine.start_round(user_id=uid, symbol="ETH-USDT", market_provider=None)
    ts = rnd.history[-1].timestamp

    series = engine.publish_agent_indicators(
        user_id=uid,
        actor="SDK · CUSTOM",
        values={"ema_9": 1500.5, "rsi_14": 64.2},
        meta={"ema_9": {"color": "#38bdf8", "overlay": True}, "rsi_14": {"color": "#f5b942", "overlay": False}},
        timestamp=ts,
    )
    assert len(series) == 2

    snap = engine.get_round(user_id=uid, round_id=rnd.round_id, market_provider=None)
    by_name = {s.name: s for s in snap.agent_indicators}
    assert by_name["ema_9"].overlay is True
    assert by_name["ema_9"].latest == 1500.5
    assert by_name["rsi_14"].overlay is False
    assert by_name["rsi_14"].latest == 64.2

    # Advance past 60s TTL -> stale agent indicators expire cleanly
    clock[0] = 170.0
    snap_after = engine.get_round(user_id=uid, round_id=rnd.round_id, market_provider=None)
    assert snap_after.agent_indicators == []
