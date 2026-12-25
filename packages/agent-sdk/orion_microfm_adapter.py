#!/usr/bin/env python3
"""SNIPED System 1 — Genuine P620 Orion-MicroFM v0.4 (.omfm AVX2) Hot-Path Adapter.

Connects `arena_microfm_runner.py` to the zero-unsafe Rust AVX2 hot-path bridge
(`sniped-microfm-bridge`), evaluating `best_hotpath_v04.omfm` (`55,440` params,
`DynamicMakerReadoutV04` 8-channel readout) strictly causally (`ts_ns <= bar_end_ns`)
over P620's `/hot/orion-data/canonical` cross-venue (`binance` + `bitget` + `okx`)
perpetual streams, calibrated against sealed `val_qcal` empirical quantiles.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from arena_microfm_runner import CausalMicrostructureSmcModel, MicroFMPrediction, _sigmoid

DEFAULT_BRIDGE_CANDIDATES: tuple[Path, ...] = (
    Path("/lab/cache/sniped-microfm-target/release/sniped-microfm-bridge"),
    Path(__file__).resolve().parents[2] / "tools" / "microfm-bridge" / "target" / "release" / "sniped-microfm-bridge",
)
DEFAULT_QCAL_SCAN_JSON = Path(
    "/hot/orion-research/orion-microfm/runs/stage2_v0.4_r2_m1_sw250_incr_8h/val_qcal/scan_v04_val1516_raw.json"
)


def _bar_close_cutoff_ns(bar: dict[str, Any]) -> int | None:
    raw_ts_ns = bar.get("ts_ns")
    if raw_ts_ns is not None:
        return int(raw_ts_ns) + 999_999_999
    ts_str = str(bar.get("timestamp") or "").strip()
    if not ts_str:
        return None
    try:
        if ts_str.endswith("Z"):
            ts_str = ts_str[:-1] + "+00:00"
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        sec = int(dt.timestamp())
        return sec * 1_000_000_000 + 999_999_999
    except Exception:
        return None


class OrionMicroFMHotPathModel:
    """Real Orion-MicroFM v0.4 AVX2 (.omfm) signal model backed by P620 /hot canonical tape."""

    def __init__(self, bridge_bin: str | Path | None = None) -> None:
        self._fallback = CausalMicrostructureSmcModel()
        self._proc: subprocess.Popen[str] | None = None
        self._bridge_path = self._resolve_bridge_path(bridge_bin)
        self._qcal = self._load_qcal_anchors()
        self._ewma_by_symbol: dict[str, tuple[float, float, float]] = {}
        self._start_bridge()

    @staticmethod
    def _resolve_bridge_path(explicit: str | Path | None) -> Path | None:
        env_bin = os.environ.get("SNIPED_MICROFM_BRIDGE_BIN", "").strip()
        if explicit:
            p = Path(explicit)
            return p if p.is_file() else None
        if env_bin:
            p = Path(env_bin)
            return p if p.is_file() else None
        for cand in DEFAULT_BRIDGE_CANDIDATES:
            if cand.is_file() and os.access(cand, os.X_OK):
                return cand
        return None

    @staticmethod
    def _load_qcal_anchors() -> dict[str, float]:
        # Sealed v04_r2_incr8h val_qcal empirical anchors (loaded dynamically when present)
        anchors = {
            "sw_p50": 0.0049,
            "sw_p90": 0.0692,
            "sw_p95": 0.1280,
            "skew_std": 0.0298,
        }
        qcal_path = Path(os.environ.get("ORION_MICROFM_QCAL_JSON", str(DEFAULT_QCAL_SCAN_JSON)))
        if qcal_path.is_file():
            try:
                raw = json.loads(qcal_path.read_text(encoding="utf-8"))
                q = raw.get("quantiles") or {}
                o0 = q.get("o0_p_sweep_bid") or {}
                o1 = q.get("o1_p_sweep_ask") or {}
                o6 = q.get("o6_quote_skew_hs") or {}
                anchors["sw_p50"] = max(1e-4, 0.5 * (float(o0.get("p50", 0.0048)) + float(o1.get("p50", 0.0050))))
                anchors["sw_p90"] = max(1e-3, 0.5 * (float(o0.get("p90", 0.0691)) + float(o1.get("p90", 0.0694))))
                anchors["sw_p95"] = max(1e-3, 0.5 * (float(o0.get("p95", 0.1292)) + float(o1.get("p95", 0.1269))))
                anchors["skew_std"] = max(1e-3, float(o6.get("std", 0.0298)))
            except Exception:
                pass
        return anchors

    def _start_bridge(self) -> None:
        if self._bridge_path is None:
            print(
                "[S1 · OMFM-v0.4] WARNING: sniped-microfm-bridge binary not found; falling back to 1s causal SMC baseline.",
                file=sys.stderr,
                flush=True,
            )
            return
        try:
            self._proc = subprocess.Popen(
                [str(self._bridge_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=sys.stderr,
                text=True,
                bufsize=1,
            )
            assert self._proc.stdin is not None and self._proc.stdout is not None
            self._proc.stdin.write('{"type":"ping"}\n')
            self._proc.stdin.flush()
            hello = json.loads(self._proc.stdout.readline())
            print(
                f"[S1 · OMFM-v0.4] Loaded AVX2 hot-path engine -> {hello.get('omfm')} "
                f"(fv={hello.get('feature_version')}, v04_8ch={hello.get('is_v04')})",
                flush=True,
            )
        except Exception as exc:
            print(f"[S1 · OMFM-v0.4] Bridge init failed ({exc}); using fallback.", file=sys.stderr, flush=True)
            self._close_bridge()

    def _close_bridge(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def _query_hotpath(self, symbol: str, cutoff_ns: int) -> dict[str, Any] | None:
        if self._proc is None or self._proc.poll() is not None:
            self._start_bridge()
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            return None
        try:
            req_line = json.dumps({"symbol": symbol, "cutoff_ns": cutoff_ns})
            self._proc.stdin.write(req_line + "\n")
            self._proc.stdin.flush()
            resp_line = self._proc.stdout.readline()
            if not resp_line:
                return None
            out = json.loads(resp_line)
            return out if isinstance(out, dict) and out.get("ok") and out.get("ready") else None
        except Exception:
            self._close_bridge()
            return None

    def predict(
        self,
        bars_1s: list[dict[str, Any]],
        features: dict[str, Any],
    ) -> MicroFMPrediction:
        macro_pred = self._fallback.predict(bars_1s, features)
        if not bars_1s:
            return macro_pred

        cutoff_ns = _bar_close_cutoff_ns(bars_1s[-1])
        if cutoff_ns is None:
            return macro_pred

        symbol = str(features.get("symbol") or os.environ.get("ARENA_SYMBOL") or "ETH-USDT")
        ro = self._query_hotpath(symbol, cutoff_ns)
        if ro is None:
            return macro_pred

        # 1. Per-side causal EWMA de-biased sub-second sweep innovation (eliminates unmodulated FiLM intercept offset)
        skew_std = self._qcal["skew_std"]

        peak_ask = float(ro.get("max_p_sweep_ask_1s", ro.get("p_sweep_ask", 0.0)))
        peak_bid = float(ro.get("max_p_sweep_bid_1s", ro.get("p_sweep_bid", 0.0)))
        mean_ask = float(ro.get("mean_p_sweep_ask_1s", ro.get("p_sweep_ask", 0.0)))
        mean_bid = float(ro.get("mean_p_sweep_bid_1s", ro.get("p_sweep_bid", 0.0)))
        skew_now = float(ro.get("quote_skew_hs", 0.0))
        skew_1s = float(ro.get("mean_quote_skew_hs_1s", skew_now))
        eff_skew = 0.55 * skew_now + 0.45 * skew_1s

        eff_ask = 0.55 * peak_ask + 0.45 * mean_ask
        eff_bid = 0.55 * peak_bid + 0.45 * mean_bid

        prev_ewma = self._ewma_by_symbol.get(symbol)
        if prev_ewma is None:
            base_ask, base_bid, base_skew = eff_ask, eff_bid, eff_skew
        else:
            base_ask, base_bid, base_skew = prev_ewma

        rel_ask = (eff_ask - base_ask) / max(0.035, base_ask)
        rel_bid = (eff_bid - base_bid) / max(0.035, base_bid)
        sweep_innov = max(-2.5, min(2.5, (rel_ask - rel_bid) * 2.2))

        # Update causal baseline AFTER computing current tick innovation (zero self-damping peek)
        alpha = 0.08
        self._ewma_by_symbol[symbol] = (
            (1.0 - alpha) * base_ask + alpha * eff_ask,
            (1.0 - alpha) * base_bid + alpha * eff_bid,
            (1.0 - alpha) * base_skew + alpha * eff_skew,
        )

        # 2. Temperature-calibrated center quote skew o[6] innovation (half-spread units -> z-score)
        skew_z = max(-3.0, min(3.0, (0.65 * (eff_skew - base_skew) + 0.35 * eff_skew) / skew_std))

        # 3. Fuse 65% MicroFM v0.4 sub-second AVX2 readout + 35% 1s macro orderflow/SMC confluence
        macro_logit = math.log(max(1e-5, macro_pred.p_up) / max(1e-5, macro_pred.p_down))
        micro_logit = 0.90 * sweep_innov + 0.65 * skew_z
        fused_logit = 0.65 * micro_logit + 0.35 * macro_logit

        p_up = _sigmoid(fused_logit)
        p_down = 1.0 - p_up
        conf = max(p_up, p_down)

        sigma1s_bp = max(0.5, float(ro.get("sigma1s_bp", 2.0)))
        exp_bps = round((p_up - 0.5) * max(16.0, sigma1s_bp * 8.0), 2)

        rationale = (
            f"OMFMv04 swA={peak_ask:.3f}/swB={peak_bid:.3f} "
            f"skew={skew_now:+.3f} ({ro.get('steps_1s', 0)}st/{ro.get('elapsed_us', 0)}us)"
        )
        return MicroFMPrediction(
            p_up=round(p_up, 4),
            p_down=round(p_down, 4),
            expected_move_bps=exp_bps,
            confidence=round(conf, 4),
            rationale=rationale,
        )
