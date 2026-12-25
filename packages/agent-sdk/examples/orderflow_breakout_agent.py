#!/usr/bin/env python3
"""Example 1: Pure Orderflow Breakout + Liquidity Sweep + 4-Skill Convexity Agent.

Zero ML dependencies. Demonstrates how to build a fee-aware VIP3 (0.0375%) pure-Taker
SNIPED agent using volatility gating, post-close cooldown, and SNIPED's 4 asymmetric skills.

Run:
    SNIPED_API_KEY="sk_arena_..." python3 examples/orderflow_breakout_agent.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sniped_agent_sdk import ActionDecision, SnipedAgentClient, SnipedStrategy, TickContext


class OrderflowBreakoutStrategy(SnipedStrategy):
    actor_name = "SDK · ORDERFLOW"

    def __init__(self, *, min_vol_bps: float = 10.0, post_close_cooldown_sec: float = 10.0) -> None:
        super().__init__()
        self.min_vol_bps = min_vol_bps
        self.post_close_cooldown_sec = post_close_cooldown_sec

    def on_tick(self, ctx: TickContext) -> ActionDecision | None:
        if ctx.status != "RUNNING":
            return ActionDecision("NEXT_ROUND", 1.0, f"Auto-next after {ctx.status}")

        roe = ctx.roe_pct
        close_fee_roe = ctx.close_fee_roe_pct

        # --- Active Position Management (Asymmetric 4-Skill Playbook) ---
        if ctx.side in ("LONG", "SHORT"):
            # 1. Deploy AEGIS bunker on sharp drawdown to survive stop-hunt wicks
            if roe <= -14.0 and ctx.skill_ready("AEGIS"):
                return ActionDecision("AEGIS", 0.90, f"Bunker shield @ {roe:.1f}% ROE")

            # 2. Deploy OVERDRIVE (2x upside / 1x downside +12s) once breakout confirms
            if roe >= 8.0 and ctx.skill_ready("OVERDRIVE"):
                aligned_flow = (ctx.side == "LONG" and ctx.delta_15s > 0.25) or (
                    ctx.side == "SHORT" and ctx.delta_15s < -0.25
                )
                if aligned_flow:
                    return ActionDecision("OVERDRIVE", 0.85, f"2x upside surge @ +{roe:.1f}% ROE")

            # 3. Arm LOCK ratchet once comfortably past round-trip fees
            if roe >= max(16.0, close_fee_roe + 12.0) and ctx.skill_ready("LOCK"):
                return ActionDecision("LOCK", 0.85, f"Arm 45% floor ratchet @ +{roe:.1f}% ROE")

            # 4. Hard TP / SL guards (wide enough to avoid fee-noise whipsaws)
            if roe >= 32.0:
                return ActionDecision("CLOSE", 0.90, f"TP target +{roe:.1f}% ROE")
            if roe <= -22.0:
                return ActionDecision("CLOSE", 0.90, f"SL guard {roe:.1f}% ROE")
            return None

        # --- Flat Entry Gate: Skip Dead Chop & Enforce Cooldown ---
        if ctx.seconds_since_last_close < self.post_close_cooldown_sec:
            return None
        if ctx.vol_15s_bps < self.min_vol_bps or ctx.vol_15s_bps > 45.0:
            return None

        smc = ctx.smc
        last_brk = str(smc.get("last_internal_break", "NONE")).upper()
        brk_ago = smc.get("last_internal_break_bars_ago")
        recent_brk = brk_ago is not None and int(brk_ago) <= 4
        vwap_bps = float(ctx.features.get("vwap_diff_bps", 0.0))
        cvd_div = str(ctx.features.get("cvd_divergence", "NONE"))

        # Setup A: Momentum Breakout (BOS + strong 15s & 1s delta + VWAP alignment)
        if recent_brk and "BULL" in last_brk and ctx.delta_15s >= 0.45 and ctx.delta_1s > 0.15 and vwap_bps >= 0:
            return ActionDecision("LONG", 0.80, f"Breakout {last_brk} vol={ctx.vol_15s_bps:.1f}bp")
        if recent_brk and "BEAR" in last_brk and ctx.delta_15s <= -0.45 and ctx.delta_1s < -0.15 and vwap_bps <= 0:
            return ActionDecision("SHORT", 0.80, f"Breakout {last_brk} vol={ctx.vol_15s_bps:.1f}bp")

        # Setup B: Stop-Hunt Liquidity Sweep Fade (CVD divergence + sharp 1s reversal)
        if cvd_div == "BULL_DIV" and ctx.delta_1s >= 0.45 and smc.get("price_zone") == "DISCOUNT":
            return ActionDecision("LONG", 0.76, f"Sweep fade BULL_DIV in DISCOUNT")
        if cvd_div == "BEAR_DIV" and ctx.delta_1s <= -0.45 and smc.get("price_zone") == "PREMIUM":
            return ActionDecision("SHORT", 0.76, f"Sweep fade BEAR_DIV in PREMIUM")

        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="SNIPED Orderflow Breakout Example Agent")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--ws-url", default=None)
    parser.add_argument("--min-vol-bps", type=float, default=10.0)
    args = parser.parse_args()

    client = SnipedAgentClient(
        OrderflowBreakoutStrategy(min_vol_bps=args.min_vol_bps),
        api_key=args.api_key,
        ws_url=args.ws_url,
    )
    asyncio.run(client.run_forever())


if __name__ == "__main__":
    main()
