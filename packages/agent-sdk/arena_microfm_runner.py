#!/usr/bin/env python3
"""SNIPED Perpetual Arena — System 1 Millisecond Hot-Path Runner (MicroFM).

Connects to the bidirectional Arena Agent WebSocket stream (`WS /api/v1/arena/agent/stream`),
maintains a live 300-bar 1s causal OHLCV+flow ring buffer, evaluates a pluggable
`MicroFMSignalModel` on every tick (<1ms decision loop), and executes sniper entries,
4 tactical skills (OVERDRIVE, AEGIS, FLIP, LOCK), TP/SL exits, and auto-next-round
transitions strictly governed by the hot-reloaded `ArenaAgentPolicy` tuned by System 2
(Gemini / Claude / Loop via `tools/arena-mcp/server.py`).

Quickstart:
  ARENA_API_KEY="dl_ak_..." python3 packages/agent-sdk/arena_microfm_runner.py
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import math
import os
from pathlib import Path
import sys
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class MicroFMPrediction:
    p_up: float
    p_down: float
    expected_move_bps: float
    confidence: float
    rationale: str


class MicroFMSignalModel(Protocol):
    """Pluggable interface for Orion-MicroFM (.omfm / PyTorch readout) or causal microstructure models."""

    def predict(
        self,
        bars_1s: list[dict[str, Any]],
        features: dict[str, Any],
    ) -> MicroFMPrediction: ...


def _sigmoid(x: float) -> float:
    if x >= 12.0:
        return 0.999994
    if x <= -12.0:
        return 0.000006
    return 1.0 / (1.0 + math.exp(-x))


class CausalMicrostructureSmcModel:
    """Zero-weight causal baseline combining 1s/5s/15s orderflow, CVD slope, VWAP & LuxAlgo SMC."""

    def predict(
        self,
        bars_1s: list[dict[str, Any]],
        features: dict[str, Any],
    ) -> MicroFMPrediction:
        delta_15s = float(features.get("delta_15s", 0.0))
        delta_1s = float(features.get("delta_1s", 0.0))
        vwap_bps = float(features.get("vwap_diff_bps", 0.0))
        cvd_above = bool(features.get("cvd_above_ema", False))
        cvd_div = str(features.get("cvd_divergence", "NONE"))
        smc = features.get("smc") or {}

        # 5-second causal price impulse & flow acceleration from 1s ring buffer
        mom_5s_bps = 0.0
        flow_5s = delta_15s
        if len(bars_1s) >= 6:
            c_now = float(bars_1s[-1].get("close") or bars_1s[-1].get("price") or 0.0)
            c_prev = float(bars_1s[-6].get("close") or bars_1s[-6].get("price") or c_now)
            if c_prev > 0:
                mom_5s_bps = ((c_now - c_prev) / c_prev) * 10000.0
            flow_5s = sum(float(b.get("flow", 0.0)) for b in bars_1s[-5:]) / 5.0

        score = 0.0
        tags: list[str] = []

        # 1. Orderflow & 5s impulse
        flow_logit = 1.45 * flow_5s + 0.85 * delta_15s + 0.45 * delta_1s
        score += flow_logit
        if abs(flow_5s) >= 0.18:
            tags.append(f"flow5s={flow_5s:+.2f}")

        # 2. Micro-momentum + VWAP alignment
        score += max(-0.9, min(0.9, mom_5s_bps * 0.075))
        if abs(vwap_bps) <= 18.0:
            score += max(-0.45, min(0.45, vwap_bps * 0.03))
        else:
            # Mild stretch dampening above 18 bps from 60s VWAP
            score -= max(-0.35, min(0.35, (vwap_bps - math.copysign(18.0, vwap_bps)) * 0.02))

        # 3. CVD vs EMA14 & divergence
        score += 0.32 if cvd_above else -0.32
        if cvd_div == "BULL_DIV":
            score += 0.55
            tags.append("BULL_CVD_DIV")
        elif cvd_div == "BEAR_DIV":
            score -= 0.55
            tags.append("BEAR_CVD_DIV")

        # 4. LuxAlgo Smart Money Concepts confluence
        int_trend = str(smc.get("internal_trend", "NEUTRAL"))
        sw_trend = str(smc.get("swing_trend", "NEUTRAL"))
        p_zone = str(smc.get("price_zone", "UNKNOWN"))
        last_brk = str(smc.get("last_internal_break", "NONE"))
        brk_ago = smc.get("last_internal_break_bars_ago")

        if int_trend == "BULLISH":
            score += 0.30
        elif int_trend == "BEARISH":
            score -= 0.30

        if sw_trend == "BULLISH":
            score += 0.18
        elif sw_trend == "BEARISH":
            score -= 0.18

        if brk_ago is not None and int(brk_ago) <= 8:
            if "BULL" in last_brk:
                score += 0.42
                tags.append(last_brk)
            elif "BEAR" in last_brk:
                score -= 0.42
                tags.append(last_brk)

        if p_zone == "DISCOUNT":
            score += 0.24
            tags.append("DISCOUNT")
        elif p_zone == "PREMIUM":
            score -= 0.24
            tags.append("PREMIUM")

        bull_ob = smc.get("nearest_bull_ob")
        bear_ob = smc.get("nearest_bear_ob")
        if isinstance(bull_ob, dict) and float(bull_ob.get("distance_bps", 99.0)) <= 6.0:
            score += 0.28
            tags.append("BULL_OB")
        if isinstance(bear_ob, dict) and float(bear_ob.get("distance_bps", 99.0)) <= 6.0:
            score -= 0.28
            tags.append("BEAR_OB")

        p_up = _sigmoid(score)
        p_down = 1.0 - p_up
        conf = max(p_up, p_down)
        exp_bps = round((p_up - 0.5) * 24.0, 2)
        if not tags:
            tags.append(f"vwap={vwap_bps:+.1f}bp")
        return MicroFMPrediction(
            p_up=round(p_up, 4),
            p_down=round(p_down, 4),
            expected_move_bps=exp_bps,
            confidence=round(conf, 4),
            rationale=" + ".join(tags[:3]),
        )


def _load_local_agent_config() -> dict[str, Any]:
    cfg_path = Path(os.environ.get("SNIPED_AGENT_CONFIG", str(Path.home() / ".config" / "sniped" / "agent.json")))
    if not cfg_path.is_file():
        return {}
    try:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _load_custom_model(spec: str | None) -> MicroFMSignalModel:
    effective_spec = (spec or os.environ.get("ARENA_CUSTOM_MODEL") or "").strip()
    if not effective_spec or effective_spec.lower() in ("builtin", "smc", "default"):
        return CausalMicrostructureSmcModel()
    sdk_dir = str(Path(__file__).resolve().parent)
    if sdk_dir not in sys.path:
        sys.path.insert(0, sdk_dir)
    mod_name, _, attr = effective_spec.partition(":")
    if not mod_name or not attr:
        raise ValueError("--custom-model must have format 'module_path:ClassOrFactory'")
    module = importlib.import_module(mod_name)
    target = getattr(module, attr)
    return target() if callable(target) else target


def _skill_ready(round_summary: dict[str, Any], code: str) -> bool:
    for sk in round_summary.get("skills") or []:
        if sk.get("code") == code:
            return sk.get("status") == "READY"
    return False


def _passes_smc_zone_gate(gate: str, direction: str, smc: dict[str, Any]) -> bool:
    if gate == "ANY":
        return True
    zone = str(smc.get("price_zone", "UNKNOWN"))
    if gate == "DISCOUNT_PREMIUM":
        if zone == "UNKNOWN":
            return True
        return zone in ("DISCOUNT", "EQUILIBRIUM") if direction == "LONG" else zone in ("PREMIUM", "EQUILIBRIUM")
    if gate == "OB_OR_FVG":
        keys = ("nearest_bull_ob", "nearest_bull_fvg") if direction == "LONG" else ("nearest_bear_ob", "nearest_bear_fvg")
        for k in keys:
            z = smc.get(k)
            if isinstance(z, dict) and (z.get("inside") or float(z.get("distance_bps", 999.0)) <= 12.0):
                return True
        return False
    return True


def decide_hot_path_action(
    *,
    round_summary: dict[str, Any],
    features: dict[str, Any],
    policy: dict[str, Any],
    pred: MicroFMPrediction,
    peak_roe_pct: float | None = None,
) -> tuple[str, float, str] | None:
    """Pure <0.2ms tactical reflex state machine governed by System 2 ArenaAgentPolicy."""

    if policy.get("paused"):
        return None
    mode = str(policy.get("mode", "DUAL"))
    if mode in ("MANUAL", "LLM_DIRECT", "S2_STRATEGIST"):
        return None

    status = str(round_summary.get("status", "RUNNING"))
    if status != "RUNNING":
        if policy.get("auto_next_round", True):
            return ("NEXT_ROUND", 1.0, f"Auto-advance after {status}")
        return None

    side = str(round_summary.get("position_side", "FLAT"))
    stacks = int(round_summary.get("position_stacks") or 0)
    roe = float(features.get("unrealized_roe_pct", 0.0))
    smc = features.get("smc") or {}
    threshold = float(policy.get("microfm_threshold", 0.60))

    # --- Active Position Reflexes (Aegis Bunker, Lock Ratchet, BOS Overdrive, CHoCH Pivot, Adaptive Exit) ---
    if side in ("LONG", "SHORT"):
        if roe <= float(policy.get("aegis_roe_pct", -60.0)) and _skill_ready(round_summary, "AEGIS"):
            return ("AEGIS", pred.confidence, f"Aegis bunker @ {roe:.1f}% <= {policy.get('aegis_roe_pct')}%")

        if roe >= float(policy.get("lock_arm_roe_pct", 10.0)) and _skill_ready(round_summary, "LOCK"):
            return ("LOCK", pred.confidence, f"Arm 45% floor ratchet @ +{roe:.1f}% ROE")

        if policy.get("overdrive_on_bos", True) and roe >= 6.0 and _skill_ready(round_summary, "OVERDRIVE"):
            last_brk = str(smc.get("last_internal_break", "NONE")).upper()
            brk_ago = smc.get("last_internal_break_bars_ago")
            aligned_bos = (side == "LONG" and "BULL" in last_brk) or (side == "SHORT" and "BEAR" in last_brk)
            if aligned_bos and brk_ago is not None and int(brk_ago) <= 5:
                return ("OVERDRIVE", pred.confidence, f"Asym 2x surge on {last_brk} (+{roe:.1f}% ROE)")

        if policy.get("flip_on_choch", False) and _skill_ready(round_summary, "FLIP"):
            last_brk = str(smc.get("last_internal_break", "NONE")).upper()
            opp_prob = pred.p_down if side == "LONG" else pred.p_up
            is_choch = "CHOCH" in last_brk
            opp_choch = is_choch and (
                (side == "LONG" and "BEAR" in last_brk) or (side == "SHORT" and "BULL" in last_brk)
            )
            if opp_choch and opp_prob >= min(0.92, threshold + 0.06):
                return ("FLIP", opp_prob, f"1.2x pivot on {last_brk} p={opp_prob:.2f}")

        if roe >= float(policy.get("tp_roe_pct", 45.0)):
            return ("CLOSE", pred.confidence, f"TP hit +{roe:.1f}% >= +{policy.get('tp_roe_pct')}%")

        if roe <= float(policy.get("sl_roe_pct", -35.0)):
            return ("CLOSE", pred.confidence, f"SL guard {roe:.1f}% <= {policy.get('sl_roe_pct')}%")

        # Pure Taker close-fee ROE cushion (VIP3 0.0375% per side: 1.875% @ 50x, 3.75% @ 100x, 7.5% @ 200x).
        # Note: `roe` already reflects the entry taker fee, so closing at roe > close_fee_roe guarantees net profit.
        eff_lev = int(round_summary.get("effective_leverage") or round_summary.get("base_leverage") or policy.get("base_leverage", 100))
        fee_rate = float(round_summary.get("taker_fee_rate") or 0.000375)
        close_fee_roe = eff_lev * fee_rate * 100.0

        # S1 fee-aware peak-ROE ratchet: arm only after clearing close fee + margin, never exit into net fee burn
        eff_peak = max(roe, float(peak_roe_pct)) if peak_roe_pct is not None else roe
        ratchet_arm = max(10.0, close_fee_roe + 6.0)
        if eff_peak >= ratchet_arm:
            pullback_allow = max(2.6, min(5.0, eff_peak * 0.24))
            hard_floor = max(close_fee_roe + 1.5, eff_peak * 0.50)
            ratchet_stop = max(hard_floor, eff_peak - pullback_allow)
            if roe <= ratchet_stop:
                return ("CLOSE", pred.confidence, f"S1 ratchet +{roe:.1f}% (peak +{eff_peak:.1f}% · fee {close_fee_roe:.0f}%)")

        # Vol-adaptive & fee-aware reverse-sweep early exit: bank reversal pulses strictly above close fee
        vol_bps = float(features.get("vol_15s_bps", 0.0))
        rev_profit_floor = max(close_fee_roe + 2.0, min(18.0, close_fee_roe + 0.45 * vol_bps))
        opp_prob = pred.p_down if side == "LONG" else pred.p_up
        delta_1s = float(features.get("delta_1s", 0.0))
        adverse_flow = (side == "LONG" and delta_1s <= -0.15) or (side == "SHORT" and delta_1s >= 0.15)
        if roe >= rev_profit_floor and opp_prob >= min(0.90, max(0.66, threshold + 0.04)):
            return ("CLOSE", opp_prob, f"Reverse sweep p={opp_prob:.2f} · bank +{roe:.1f}% ROE")
        if roe <= -6.0 and adverse_flow and opp_prob >= min(0.92, max(0.70, threshold + 0.08)):
            return ("CLOSE", opp_prob, f"Adverse sweep p={opp_prob:.2f} · cut {roe:.1f}% ROE")

        # Optional Pyramiding Combo Add when strongly in-profit and under combo_max_stacks
        max_stacks = int(policy.get("combo_max_stacks", 2))
        dir_prob = pred.p_up if side == "LONG" else pred.p_down
        if stacks < max_stacks and roe >= 12.0 and dir_prob >= min(0.95, threshold + 0.10):
            return (side, dir_prob, f"Combo x{stacks + 1} add · {pred.rationale}")
        return None

    # --- Flat Sniper Entry Gate ---
    vol_bps = float(features.get("vol_15s_bps", 0.0))
    if vol_bps > float(policy.get("max_vol_bps", 35.0)):
        return None
    fire_score = int(features.get("fire_score", 0))
    if fire_score < int(policy.get("min_fire_score", 2)):
        return None

    bias = str(policy.get("directional_bias", "BOTH"))
    gate = str(policy.get("smc_zone_gate", "ANY"))

    can_long = bias in ("BOTH", "LONG_ONLY") and _passes_smc_zone_gate(gate, "LONG", smc)
    can_short = bias in ("BOTH", "SHORT_ONLY") and _passes_smc_zone_gate(gate, "SHORT", smc)

    if can_long and pred.p_up >= threshold and pred.p_up >= pred.p_down:
        return ("LONG", pred.p_up, f"MicroFM p_up={pred.p_up:.2f} · {pred.rationale}")
    if can_short and pred.p_down >= threshold and pred.p_down > pred.p_up:
        return ("SHORT", pred.p_down, f"MicroFM p_dn={pred.p_down:.2f} · {pred.rationale}")
    return None


async def run_hot_path(args: argparse.Namespace) -> int:
    try:
        import websockets
    except ImportError:
        print(
            "ERROR: 'websockets' package not found. Run with `uv run --directory services/api-gateway python ../../packages/agent-sdk/arena_microfm_runner.py` or `pip install websockets`.",
            file=sys.stderr,
        )
        return 2

    local_cfg = _load_local_agent_config()
    api_key = (
        args.api_key
        or os.environ.get("ARENA_API_KEY")
        or os.environ.get("SNIPED_API_KEY")
        or str(local_cfg.get("api_key") or "")
    ).strip()
    if not api_key:
        print("ERROR: ARENA_API_KEY (dl_ak_...) is required.", file=sys.stderr)
        return 2

    ws_url = (
        args.ws_url
        or os.environ.get("ARENA_WS_URL")
        or os.environ.get("SNIPED_WS_URL")
        or str(local_cfg.get("ws_url") or "")
        or "ws://100.77.218.95:8000/api/v1/arena/agent/stream"
    ).strip()
    model = _load_custom_model(args.custom_model)
    bars_ring: deque[dict[str, Any]] = deque(maxlen=300)

    started_at = time.monotonic()
    actions_sent = 0
    rounds_seen: set[str] = set()
    last_policy_version: int | None = None
    last_action_mono = 0.0
    settled_since_mono: float | None = None
    pos_tracker_key: tuple[str, str, int] | None = None
    pos_peak_roe = 0.0

    headers = {"Authorization": f"Bearer {api_key}"}
    print(f"[S1 · MICROFM] Connecting hot-path stream -> {ws_url}", flush=True)

    while True:
        if args.max_seconds and (time.monotonic() - started_at) >= args.max_seconds:
            print(f"[S1 · MICROFM] Reached --max-seconds={args.max_seconds}, exiting cleanly.", flush=True)
            return 0
        try:
            async with websockets.connect(ws_url, additional_headers=headers, ping_interval=15) as ws:
                print("[S1 · MICROFM] Connected (<2ms bidirectional frame loop active).", flush=True)
                while True:
                    if args.max_seconds and (time.monotonic() - started_at) >= args.max_seconds:
                        return 0
                    raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    frame = json.loads(raw)
                    ftype = frame.get("type")

                    if ftype == "act_result":
                        if frame.get("ok"):
                            print(
                                f"[S1 · ACK] action={frame.get('action')} "
                                f"side={(frame.get('round_summary') or {}).get('position_side')} "
                                f"mark={(frame.get('round_summary') or {}).get('mark_price')}",
                                flush=True,
                            )
                        else:
                            print(f"[S1 · REJECT] action={frame.get('action')} err={frame.get('error')}", flush=True)
                        continue

                    if ftype not in ("init", "tick"):
                        continue

                    policy = frame.get("policy") or {}
                    features = frame.get("features") or {}
                    if ftype == "init":
                        rnd = frame.get("round") or {}
                        bars_ring.clear()
                        for b in rnd.get("history") or []:
                            bars_ring.append(b)
                        round_summary = rnd
                    else:
                        round_summary = frame.get("round_summary") or {}
                        for b in frame.get("recent_bars") or []:
                            if bars_ring and bars_ring[-1].get("timestamp") == b.get("timestamp"):
                                bars_ring[-1] = b
                            else:
                                bars_ring.append(b)

                    rid = str(round_summary.get("round_id") or "")
                    if rid and rid not in rounds_seen:
                        rounds_seen.add(rid)
                        print(
                            f"[S1 · ROUND #{round_summary.get('round_number')}] "
                            f"{round_summary.get('symbol')} ${round_summary.get('initial_margin')} · "
                            f"{round_summary.get('base_leverage')}x (bars={len(bars_ring)})",
                            flush=True,
                        )
                        if args.max_rounds and len(rounds_seen) > args.max_rounds:
                            print(f"[S1 · MICROFM] Completed {args.max_rounds} rounds, exiting.", flush=True)
                            return 0

                    p_ver = policy.get("policy_version")
                    if p_ver != last_policy_version:
                        last_policy_version = p_ver
                        print(
                            f"[S1 · POLICY SYNC v{p_ver}] by={policy.get('updated_by')} "
                            f"bias={policy.get('directional_bias')} p_th={policy.get('microfm_threshold')} "
                            f"tp=+{policy.get('tp_roe_pct')}% sl={policy.get('sl_roe_pct')}% "
                            f"paused={policy.get('paused')} · {policy.get('note')}",
                            flush=True,
                        )

                    now_m = time.monotonic()
                    if round_summary.get("status") != "RUNNING":
                        if settled_since_mono is None:
                            settled_since_mono = now_m
                        if (now_m - settled_since_mono) < 1.0:
                            continue
                    else:
                        settled_since_mono = None

                    if (now_m - last_action_mono) < args.cooldown_sec:
                        continue

                    model_features = {
                        **features,
                        "symbol": round_summary.get("symbol") or policy.get("symbol") or "ETH-USDT",
                    }
                    cur_side = str(round_summary.get("position_side", "FLAT"))
                    cur_stacks = int(round_summary.get("position_stacks") or 0)
                    cur_roe = float(features.get("unrealized_roe_pct", 0.0))
                    if cur_side in ("LONG", "SHORT") and round_summary.get("status") == "RUNNING":
                        next_key = (rid, cur_side, cur_stacks)
                        if pos_tracker_key != next_key:
                            pos_tracker_key = next_key
                            pos_peak_roe = cur_roe
                        else:
                            pos_peak_roe = max(pos_peak_roe, cur_roe)
                    else:
                        pos_tracker_key = None
                        pos_peak_roe = 0.0

                    pred = model.predict(list(bars_ring), model_features)
                    decision = decide_hot_path_action(
                        round_summary=round_summary,
                        features=features,
                        policy=policy,
                        pred=pred,
                        peak_roe_pct=pos_peak_roe if pos_tracker_key is not None else None,
                    )
                    if decision is None:
                        continue

                    action_code, conf, reason = decision
                    last_action_mono = now_m
                    actions_sent += 1
                    req = {
                        "type": "act",
                        "req_id": f"s1-{actions_sent}",
                        "action": action_code,
                        "actor": args.actor,
                        "confidence": round(float(conf), 4),
                        "reason": reason,
                        "ref_price": features.get("mark_price"),
                        "max_slippage_bps": args.max_slippage_bps,
                    }
                    await ws.send(json.dumps(req))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if args.once:
                print(f"[S1 · ERROR] {exc}", file=sys.stderr)
                return 1
            print(f"[S1 · RECONNECT] {exc} — retrying in 1.5s...", file=sys.stderr, flush=True)
            await asyncio.sleep(1.5)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SNIPED System 1 MicroFM Hot-Path Runner")
    parser.add_argument("--ws-url", default=None, help="Arena Agent WebSocket URL")
    parser.add_argument("--api-key", default=None, help="Arena Agent Bearer Key (dl_ak_...)")
    parser.add_argument("--actor", default="S1 · MICROFM", help="Actor label shown in Execution Tape")
    parser.add_argument("--max-slippage-bps", type=float, default=4.5, help="Adverse slippage guard in bps")
    parser.add_argument("--cooldown-sec", type=float, default=1.25, help="Minimum seconds between S1 actions")
    parser.add_argument("--custom-model", default=None, help="Optional 'module:Class' MicroFMSignalModel plugin")
    parser.add_argument("--max-rounds", type=int, default=0, help="Exit after N rounds (0 = run continuously)")
    parser.add_argument("--max-seconds", type=float, default=0.0, help="Exit after S seconds (0 = run continuously)")
    parser.add_argument("--once", action="store_true", help="Do not auto-reconnect on connection error")
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(asyncio.run(run_hot_path(parse_args())))
