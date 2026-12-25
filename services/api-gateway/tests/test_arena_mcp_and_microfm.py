from __future__ import annotations

import json
from pathlib import Path
import sys
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "arena-mcp"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "agent-sdk"))

import server as arena_mcp_server  # noqa: E402
from arena_microfm_runner import decide_hot_path_action, MicroFMPrediction  # noqa: E402
from orion_microfm_adapter import OrionMicroFMHotPathModel, _bar_close_cutoff_ns  # noqa: E402


def test_mcp_resolves_both_arena_and_sniped_env_vars(monkeypatch, tmp_path: Path) -> None:
    empty_cfg = tmp_path / "missing.json"
    monkeypatch.setenv("SNIPED_AGENT_CONFIG", str(empty_cfg))
    monkeypatch.delenv("ARENA_API_URL", raising=False)
    monkeypatch.delenv("ARENA_API_KEY", raising=False)
    monkeypatch.setenv("SNIPED_API_BASE", "http://100.77.218.95:8000/")
    monkeypatch.setenv("SNIPED_API_KEY", "dl_ak_test_sniped_alias")

    url, key = arena_mcp_server._resolve_credentials()
    assert url == "http://100.77.218.95:8000"
    assert key == "dl_ak_test_sniped_alias"

    # Local config fallback when neither env var is set
    monkeypatch.delenv("SNIPED_API_BASE", raising=False)
    monkeypatch.delenv("SNIPED_API_KEY", raising=False)
    cfg_file = tmp_path / "agent.json"
    cfg_file.write_text(json.dumps({"api_url": "http://127.0.0.1:8000", "api_key": "dl_ak_from_local_cfg"}))
    monkeypatch.setenv("SNIPED_AGENT_CONFIG", str(cfg_file))

    url2, key2 = arena_mcp_server._resolve_credentials()
    assert url2 == "http://127.0.0.1:8000"
    assert key2 == "dl_ak_from_local_cfg"


def test_mcp_control_normalizes_legacy_mode_aliases() -> None:
    captured: list[tuple[str, str, dict]] = []

    def fake_req(method: str, path: str, payload: dict | None = None) -> dict:
        captured.append((method, path, payload or {}))
        return {"ok": True}

    with patch.object(arena_mcp_server, "_api_request", side_effect=fake_req):
        arena_mcp_server._call_tool("arena_control", {"mode": "S1_MICROFM", "paused": False})
        arena_mcp_server._call_tool("arena_control", {"mode": "S2_STRATEGIST"})

    assert captured[0][2]["mode"] == "S1_AUTO"
    assert captured[1][2]["mode"] == "LLM_DIRECT"


def test_runner_yields_in_llm_direct_mode() -> None:
    pred = MicroFMPrediction(p_up=0.85, p_down=0.15, expected_move_bps=8.0, confidence=0.85, rationale="test")
    decision = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "FLAT"},
        features={"vol_15s_bps": 10.0, "fire_score": 3, "smc": {}},
        policy={"mode": "LLM_DIRECT", "paused": False, "microfm_threshold": 0.60},
        pred=pred,
    )
    assert decision is None


def test_orion_microfm_adapter_causal_cutoff_and_unbiased_ewma() -> None:
    cutoff = _bar_close_cutoff_ns({"timestamp": "2026-12-23T01:14:30+00:00"})
    assert cutoff == 1797988470 * 1_000_000_000 + 999_999_999

    model = OrionMicroFMHotPathModel(bridge_bin="/nonexistent/bridge")
    stub_ro = {
        "ok": True,
        "ready": True,
        "steps_1s": 18,
        "elapsed_us": 280,
        "sigma1s_bp": 2.4,
        "p_sweep_ask": 0.34,
        "p_sweep_bid": 0.58,
        "max_p_sweep_ask_1s": 0.36,
        "max_p_sweep_bid_1s": 0.60,
        "mean_p_sweep_ask_1s": 0.34,
        "mean_p_sweep_bid_1s": 0.58,
        "quote_skew_hs": 0.0,
        "mean_quote_skew_hs_1s": 0.0,
    }
    bars = [{"timestamp": "2026-12-23T01:14:30+00:00", "close": 1529.0, "flow": 0.0}]
    neutral_feats = {"symbol": "ETH-USDT", "delta_15s": 0.0, "delta_1s": 0.0, "vwap_diff_bps": 0.0, "cvd_above_ema": True, "smc": {}}

    with patch.object(model, "_query_hotpath", return_value=stub_ro):
        p0 = model.predict(bars, neutral_feats)
        # Despite static intercept asymmetry (0.34 vs 0.58), first stationary bar is unbiased (~0.50)
        assert 0.45 <= p0.p_up <= 0.58

    # Upward Ask sweep burst + positive skew produces bullish conviction > 0.65
    burst_ro = {**stub_ro, "max_p_sweep_ask_1s": 0.62, "mean_p_sweep_ask_1s": 0.48, "quote_skew_hs": 0.045, "mean_quote_skew_hs_1s": 0.038}
    with patch.object(model, "_query_hotpath", return_value=burst_ro):
        p1 = model.predict(bars, neutral_feats)
        assert p1.p_up > 0.65
        assert "OMFMv04" in p1.rationale


def test_reverse_sweep_early_exit_banks_pulse_profit() -> None:
    rev_pred = MicroFMPrediction(p_up=0.28, p_down=0.72, expected_move_bps=-4.2, confidence=0.72, rationale="OMFMv04 rev")
    dec = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "LONG", "position_stacks": 1, "skills": []},
        features={"unrealized_roe_pct": 8.5, "delta_1s": -0.35, "smc": {}},
        policy={"mode": "DUAL", "paused": False, "microfm_threshold": 0.62, "tp_roe_pct": 20.0, "sl_roe_pct": -18.0},
        pred=rev_pred,
    )
    assert dec is not None
    assert dec[0] == "CLOSE"
    assert "bank +8.5% ROE" in dec[2]


def test_vol_adaptive_reverse_sweep_and_tight_peak_ratchet_and_choch_flip() -> None:
    rev_pred = MicroFMPrediction(p_up=0.26, p_down=0.74, expected_move_bps=-4.8, confidence=0.74, rationale="OMFMv04 rev")
    base_policy = {
        "mode": "DUAL",
        "paused": False,
        "microfm_threshold": 0.62,
        "tp_roe_pct": 22.0,
        "sl_roe_pct": -18.0,
        "flip_on_choch": True,
    }

    # 1. During active 14 bps wave (floor = 3.2 + 0.45*14 = 9.5%), +5.2% ROE is NOT prematurely clipped
    hold_dec = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "LONG", "position_stacks": 1, "skills": []},
        features={"unrealized_roe_pct": 5.2, "vol_15s_bps": 14.0, "delta_1s": -0.10, "smc": {}},
        policy=base_policy,
        pred=rev_pred,
    )
    assert hold_dec is None

    # 2. At 100x with VIP3 0.0375% close fee (3.75% ROE), 14 bps wave floor = 3.75 + 0.45*14 = 10.05%.
    # +9.2% ROE stays open to avoid clipping near fee floor; +10.8% ROE banks profit cleanly.
    mid_dec = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "LONG", "position_stacks": 1, "base_leverage": 100, "taker_fee_rate": 0.000375, "skills": []},
        features={"unrealized_roe_pct": 9.2, "vol_15s_bps": 14.0, "delta_1s": -0.25, "smc": {}},
        policy=base_policy,
        pred=rev_pred,
    )
    assert mid_dec is None
    bank_dec = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "LONG", "position_stacks": 1, "base_leverage": 100, "taker_fee_rate": 0.000375, "skills": []},
        features={"unrealized_roe_pct": 10.8, "vol_15s_bps": 14.0, "delta_1s": -0.25, "smc": {}},
        policy=base_policy,
        pred=rev_pred,
    )
    assert bank_dec is not None and bank_dec[0] == "CLOSE"

    # 3. Tight local S1 peak-ROE ratchet closes when peak +14.0% pulls back to +10.2% (stop = 14.0 - 3.36 = 10.64%)
    neutral_pred = MicroFMPrediction(p_up=0.52, p_down=0.48, expected_move_bps=0.5, confidence=0.52, rationale="neutral")
    ratchet_dec = decide_hot_path_action(
        round_summary={"status": "RUNNING", "position_side": "LONG", "position_stacks": 1, "skills": []},
        features={"unrealized_roe_pct": 10.2, "vol_15s_bps": 11.0, "delta_1s": 0.0, "smc": {}},
        policy=base_policy,
        pred=neutral_pred,
        peak_roe_pct=14.0,
    )
    assert ratchet_dec is not None
    assert ratchet_dec[0] == "CLOSE"
    assert "S1 ratchet" in ratchet_dec[2]

    # 4. CHoCH_BEAR string from arena_features triggers FLIP // PIVOT when FLIP skill is READY
    flip_dec = decide_hot_path_action(
        round_summary={
            "status": "RUNNING",
            "position_side": "LONG",
            "position_stacks": 1,
            "skills": [{"code": "FLIP", "status": "READY"}],
        },
        features={
            "unrealized_roe_pct": -2.5,
            "vol_15s_bps": 10.0,
            "delta_1s": -0.22,
            "smc": {"last_internal_break": "CHoCH_BEAR", "last_internal_break_bars_ago": 1},
        },
        policy=base_policy,
        pred=rev_pred,
    )
    assert flip_dec is not None
    assert flip_dec[0] == "FLIP"
    assert "1.2x pivot" in flip_dec[2]
