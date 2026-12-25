"""Tests for SNIPED Remote Streamable HTTP MCP (/api/v1/arena/mcp) and transparent conditional triggers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from deep_liquidity_api_gateway.authentication import issue_arena_agent_key
from deep_liquidity_api_gateway.main import create_app
from deep_liquidity_game_service.services.arena import (
    ArenaAgentMode,
    ArenaAgentPolicyPatch,
    PerpetualArenaEngine,
)
from deep_liquidity_game_service.services.arena_triggers import (
    ArenaConditionalTriggers,
    FormulaSyntaxError,
    build_formula_env,
    eval_formula_latest,
    validate_triggers,
)


@dataclass
class _DummyBar:
    open: float
    high: float
    low: float
    close: float
    volume: float
    flow: float
    timestamp: str


def test_formula_parser_and_evaluator_zero_eval() -> None:
    bars = [
        _DummyBar(
            open=2500.0 + i * 0.5,
            high=2501.0 + i * 0.5,
            low=2499.5 + i * 0.5,
            close=2500.5 + i * 0.5,
            volume=10.0,
            flow=0.4,
            timestamp=f"2026-12-26T00:00:{i % 60:02d}Z",
        )
        for i in range(30)
    ]
    env, n = build_formula_env(
        bars,
        delta_15s=0.55,
        delta_1s=0.25,
        vol_15s_bps=14.0,
        roe_pct=9.5,
        remaining_seconds=45.0,
    )
    assert eval_formula_latest("vol_15s_bps >= 11 && ema(close, 8) > ema(close, 21) && delta_15s > 0.3", env, n) == 1.0
    assert eval_formula_latest("vol_15s_bps >= 20 || delta_15s < 0", env, n) == 0.0
    ema8 = eval_formula_latest("ema(close, 8)", env, n)
    assert ema8 is not None and 2500.0 < ema8 < 2520.0

    # Reject unknown identifiers / code injection attempts
    with pytest.raises(FormulaSyntaxError):
        validate_triggers(ArenaConditionalTriggers(enabled=True, long_when="__import__('os').system('ls')"))


def test_engine_triggers_respect_manual_mode_and_fire_in_dual() -> None:
    now = [1000.0]
    engine = PerpetualArenaEngine(monotonic_clock=lambda: now[0])
    uid = uuid4()

    snap = engine.start_round(user_id=uid, symbol="ETH-USDT", initial_margin=10.0, base_leverage=100, market_provider=None)
    assert snap.position_side.value == "FLAT"

    # Arm transparent conditional trigger with an indicator formula
    armed = engine.set_triggers(
        user_id=uid,
        triggers=ArenaConditionalTriggers(
            enabled=True,
            actor="GEMINI · USER",
            note="Test transparent rule",
            long_when="close > 0",
            overdrive_roe_pct=5.0,
            indicator_formulas={"ema_fast": "ema(close, 5)"},
        ),
    )
    assert armed.enabled is True
    assert armed.version == 1

    # In MANUAL mode: indicator_formulas still stream onto chart, but NO trade fires
    engine.update_policy(user_id=uid, patch=ArenaAgentPolicyPatch(mode=ArenaAgentMode.MANUAL, paused=False))
    now[0] += 1.0
    snap_manual = engine.get_active_round(user_id=uid, market_provider=None, auto_create=False)
    assert snap_manual is not None
    assert snap_manual.position_side.value == "FLAT"
    assert any(s.name == "ema_fast" for s in snap_manual.agent_indicators)

    # In DUAL mode: LONG trigger fires deterministically
    engine.update_policy(user_id=uid, patch=ArenaAgentPolicyPatch(mode=ArenaAgentMode.DUAL, paused=False))
    now[0] += 1.0
    snap_dual = engine.get_active_round(user_id=uid, market_provider=None, auto_create=False)
    assert snap_dual is not None
    assert snap_dual.position_side.value == "LONG"
    assert engine.get_triggers(uid).last_fired_action == "LONG"

    # Clear triggers disarms cleanly
    cleared = engine.clear_triggers(user_id=uid, actor="HUMAN")
    assert cleared.enabled is False
    assert cleared.long_when is None


def test_remote_mcp_streamable_http_and_query_key_auth() -> None:
    app = create_app()
    with TestClient(app) as client:
        # Register a fresh user so verify_active_gateway_session finds an active DB user
        uid_hex = uuid4().hex[:10]
        email = f"mcp_{uid_hex}@sniped.gg"
        reg = client.post(
            "/auth/register",
            json={"email": email, "password": "StrongPassword123!", "username": f"mcp_{uid_hex}"},
        )
        assert reg.status_code in (200, 201), reg.text
        reg_data = reg.json()
        user_id = reg_data.get("user_id") or reg_data.get("id") or reg_data["user"]["id"]

        key, _ = issue_arena_agent_key(
            user_id=user_id,
            settings=app.state.settings,
            label="REMOTE_MCP_TEST",
        )

        # 1. GET /api/v1/arena/mcp using ?api_key=... (zero-header URL paste!)
        info = client.get(f"/api/v1/arena/mcp?api_key={key}")
        assert info.status_code == 200, info.text
        data = info.json()
        assert data["protocol"] == "mcp-streamable-http"
        assert "arena_set_triggers" in data["tools"]
        assert "arena_push_indicators" in data["tools"]

        # 2. POST initialize + tools/list via ?api_key=...
        init_resp = client.post(
            f"/api/v1/arena/mcp?api_key={key}",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        )
        assert init_resp.status_code == 200
        assert init_resp.json()["result"]["serverInfo"]["name"] == "sniped-arena-remote-mcp"

        list_resp = client.post(
            "/api/v1/arena/mcp",
            headers={"Authorization": f"Bearer {key}"},
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_resp.status_code == 200
        tool_names = [t["name"] for t in list_resp.json()["result"]["tools"]]
        assert set(["arena_observe", "arena_act", "arena_push_indicators", "arena_set_triggers", "arena_clear_triggers"]).issubset(tool_names)

        # 3. Call arena_set_triggers via Remote MCP
        set_resp = client.post(
            f"/api/v1/arena/mcp?api_key={key}",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "arena_set_triggers",
                    "arguments": {
                        "actor": "CLAUDE · USER",
                        "note": "EMA8 > EMA21 breakout",
                        "long_when": "ema(close, 8) > ema(close, 21) && vol_15s_bps >= 11",
                        "overdrive_roe_pct": 8.0,
                        "lock_roe_pct": 18.0,
                        "indicator_formulas": {"ema8": "ema(close, 8)"},
                    },
                },
            },
        )
        assert set_resp.status_code == 200
        rpc_res = set_resp.json()["result"]
        assert rpc_res["isError"] is False
        parsed = json.loads(rpc_res["content"][0]["text"])
        assert parsed["enabled"] is True
        assert parsed["actor"] == "CLAUDE · USER"
        assert parsed["overdrive_roe_pct"] == 8.0

        # 4. Verify UI /rounds/active returns the exact transparent triggers
        active = client.get("/api/v1/arena/rounds/active?auto_start=true", headers={"Authorization": f"Bearer {key}"})
        assert active.status_code == 200
        assert active.json()["triggers"]["long_when"] == "ema(close, 8) > ema(close, 21) && vol_15s_bps >= 11"

        # 5. Clear triggers via REST DELETE /api/v1/arena/agent/triggers (UI 1-click disarm)
        clr = client.delete("/api/v1/arena/agent/triggers", headers={"Authorization": f"Bearer {key}"})
        assert clr.status_code == 200
        assert clr.json()["enabled"] is False
