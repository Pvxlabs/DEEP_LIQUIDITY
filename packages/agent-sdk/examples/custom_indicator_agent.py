#!/usr/bin/env python3
"""Example 2: Player Custom Indicator Agent (EMA Ribbon + RSI + VWAP Z-Score).

Demonstrates how players/developers register their own custom indicators on top of
SNIPED's 1-second candle stream and trade them live.

Run:
    SNIPED_API_KEY="sk_arena_..." python3 examples/custom_indicator_agent.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sniped_agent_sdk import (
    ActionDecision,
    SnipedAgentClient,
    SnipedStrategy,
    TickContext,
    ema,
    rsi,
    vwap_zscore,
)


class CustomIndicatorStrategy(SnipedStrategy):
    actor_name = "SDK · CUSTOM IND"

    def __init__(self) -> None:
        super().__init__()
        # Register any custom indicators computed automatically on every 1s tick
        self.register_indicator("ema_9", lambda bars: ema([b.close for b in bars], 9), color="#38bdf8", overlay=True)
        self.register_indicator("ema_21", lambda bars: ema([b.close for b in bars], 21), color="#f472b6", overlay=True)
        self.register_indicator("rsi_14", lambda bars: rsi([b.close for b in bars], 14), color="#f5b942", overlay=False)
        self.register_indicator("vwap_z", lambda bars: vwap_zscore(bars, 60), color="#a78bfa", overlay=False)

    def on_tick(self, ctx: TickContext) -> ActionDecision | None:
        if ctx.status != "RUNNING":
            return ActionDecision("NEXT_ROUND", 1.0, "Auto-next round")

        ind = ctx.custom_indicators
        if not {"ema_9", "ema_21", "rsi_14", "vwap_z"}.issubset(ind.keys()):
            return None

        ema9, ema21, rsi14, vz = ind["ema_9"], ind["ema_21"], ind["rsi_14"], ind["vwap_z"]

        if ctx.side in ("LONG", "SHORT"):
            if ctx.roe_pct <= -15.0 and ctx.skill_ready("AEGIS"):
                return ActionDecision("AEGIS", 0.88, f"Aegis @ {ctx.roe_pct:.1f}%")
            if ctx.roe_pct >= 10.0 and ctx.skill_ready("OVERDRIVE"):
                return ActionDecision("OVERDRIVE", 0.85, f"Overdrive @ +{ctx.roe_pct:.1f}%")
            if ctx.roe_pct >= 18.0 and ctx.skill_ready("LOCK"):
                return ActionDecision("LOCK", 0.85, f"Lock @ +{ctx.roe_pct:.1f}%")
            if ctx.roe_pct >= 30.0 or ctx.roe_pct <= -22.0:
                return ActionDecision("CLOSE", 0.90, f"Exit {ctx.roe_pct:+.1f}% (RSI={rsi14:.0f})")
            return None

        if ctx.seconds_since_last_close < 10.0 or ctx.vol_15s_bps < 9.5:
            return None

        # Long pullback in bullish EMA ribbon + oversold VWAP Z-score
        if ema9 > ema21 and rsi14 <= 38.0 and vz <= -1.2 and ctx.delta_1s > 0.1:
            return ActionDecision("LONG", 0.78, f"EMA9>21 RSI={rsi14:.0f} Z={vz:.1f}")

        # Short bounce in bearish EMA ribbon + overbought VWAP Z-score
        if ema9 < ema21 and rsi14 >= 62.0 and vz >= 1.2 and ctx.delta_1s < -0.1:
            return ActionDecision("SHORT", 0.78, f"EMA9<21 RSI={rsi14:.0f} Z={vz:.1f}")

        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="SNIPED Custom Indicator Example Agent")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--ws-url", default=None)
    args = parser.parse_args()

    client = SnipedAgentClient(
        CustomIndicatorStrategy(),
        api_key=args.api_key,
        ws_url=args.ws_url,
    )
    asyncio.run(client.run_forever())


if __name__ == "__main__":
    main()
