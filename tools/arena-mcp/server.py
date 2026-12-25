#!/usr/bin/env python3
"""SNIPED Perpetual Arena — System 2 Strategic Commander MCP Server.

Zero-dependency stdio MCP server (Python 3.10+ stdlib only) allowing Gemini Desktop,
Claude Desktop, or Loop Agents to periodically audit Smart Money Concepts (SMC) +
microstructure regime + MFE/MAE round attribution, hot-tune System 1 (MicroFM) tactical
policy parameters, or execute discretionary trades directly.

Environment variables (both ARENA_* and SNIPED_* aliases are supported, with
optional fallback to ~/.config/sniped/agent.json):
  ARENA_API_URL / SNIPED_API_BASE   Base URL of SNIPED API Gateway (default: http://100.77.218.95:8000)
  ARENA_API_KEY / SNIPED_API_KEY    30-day Arena Agent Bearer key (dl_ak_...) minted from the Web HUD
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "sniped-arena-mcp", "version": "0.2.0"}
DEFAULT_API_URL = "http://100.77.218.95:8000"
LOCAL_CONFIG_PATH = Path.home() / ".config" / "sniped" / "agent.json"

MODE_ALIASES: dict[str, str] = {
    "MANUAL": "MANUAL",
    "S1_AUTO": "S1_AUTO",
    "S1_MICROFM": "S1_AUTO",
    "LLM_DIRECT": "LLM_DIRECT",
    "S2_STRATEGIST": "LLM_DIRECT",
    "DUAL": "DUAL",
}

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "arena_get_digest",
        "description": (
            "System 2 Strategic Audit: fetch active MicroFM policy (policy_version), "
            "live Smart Money Concepts (swing/internal BOS & CHoCH, Premium/Discount zone, "
            "nearest Order Blocks & Fair Value Gaps, P1M high/low), orderflow microstructure "
            "(60s VWAP bps, 15s Delta, 15s Volatility regime, CVD & divergence, 4-lamp Fire-Control), "
            "and rolling MFE/MAE round attribution summary with diagnostic tuning hints."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "recent_limit": {
                    "type": "integer",
                    "description": "Number of settled rounds to include in MFE/MAE attribution (1-30).",
                    "default": 12,
                }
            },
        },
    },
    {
        "name": "arena_tune_policy",
        "description": (
            "Hot-reload tactical parameters for the System 1 millisecond MicroFM executor. "
            "Bumps policy_version immediately, broadcasts [S2 · GEMINI] tuning rationale to the "
            "Web Execution Tape, and updates the live WebSocket runner within <250ms."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "Concise strategic rationale shown in the live Execution Tape.",
                },
                "actor": {
                    "type": "string",
                    "default": "S2 · GEMINI",
                },
                "symbol": {
                    "type": "string",
                    "description": "Target perpetual symbol for subsequent rounds (e.g. 'ETH-USDT', 'BTC-USDT', 'SOL-USDT').",
                },
                "directional_bias": {
                    "type": "string",
                    "enum": ["BOTH", "LONG_ONLY", "SHORT_ONLY"],
                },
                "microfm_threshold": {
                    "type": "number",
                    "description": "Minimum directional probability [0.50 - 0.95] required for S1 entry.",
                },
                "min_fire_score": {
                    "type": "integer",
                    "description": "Minimum 4-lamp Fire-Control confluence score (0-4).",
                },
                "smc_zone_gate": {
                    "type": "string",
                    "enum": ["ANY", "DISCOUNT_PREMIUM", "OB_OR_FVG"],
                    "description": "Require SMC Discount/Premium alignment or OB/FVG proximity.",
                },
                "max_vol_bps": {
                    "type": "number",
                    "description": "Maximum 15s volatility in bps allowed for new entries.",
                },
                "combo_max_stacks": {
                    "type": "integer",
                    "description": "Maximum pyramiding combo stacks per round (1-5).",
                },
                "base_leverage": {
                    "type": "integer",
                    "enum": [50, 100, 200],
                },
                "initial_margin": {
                    "type": "integer",
                    "enum": [1, 5, 10],
                },
                "tp_roe_pct": {
                    "type": "number",
                    "description": "Take-profit ROE % threshold (e.g. 35.0 to 95.0).",
                },
                "sl_roe_pct": {
                    "type": "number",
                    "description": "Stop-loss ROE % threshold (negative, e.g. -25.0 to -65.0).",
                },
                "aegis_roe_pct": {
                    "type": "number",
                    "description": "ROE % drawdown trigger to deploy AEGIS // BUNKER (8s liquidation immunity + -65% drawdown shield +6s grace).",
                },
                "lock_arm_roe_pct": {
                    "type": "number",
                    "description": "ROE % profit trigger to arm LOCK // RATCHET (instant 45% hard profit floor + tight 2.5%-5% ratchet trail).",
                },
                "overdrive_on_bos": {
                    "type": "boolean",
                    "description": "Deploy OVERDRIVE (10s 2x asymmetric upside surge +12s hold extension, zero downside amplification) when aligned internal BOS fires in profit.",
                },
                "flip_on_choch": {
                    "type": "boolean",
                    "description": "Deploy FLIP // PIVOT (zero-slippage 1.2x counter-notional stop-&-reverse) on opposite CHoCH + MicroFM reversal.",
                },
                "auto_next_round": {
                    "type": "boolean",
                },
            },
            "required": ["reason"],
        },
    },
    {
        "name": "arena_observe",
        "description": "Inspect live active Arena round state, recent 1s OHLCV+flow candles, and full feature vector.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bars_limit": {
                    "type": "integer",
                    "description": "Number of most-recent 1s candles to return (1-300).",
                    "default": 45,
                }
            },
        },
    },
    {
        "name": "arena_act",
        "description": "Execute a direct discretionary action in the active Perpetual Arena round.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "LONG",
                        "SHORT",
                        "CLOSE",
                        "OVERDRIVE",
                        "AEGIS",
                        "FLIP",
                        "LOCK",
                        "NEXT_ROUND",
                        "HOLD",
                    ],
                },
                "reason": {"type": "string"},
                "confidence": {"type": "number"},
                "ref_price": {"type": "number"},
                "max_slippage_bps": {"type": "number"},
                "actor": {"type": "string", "default": "S2 · GEMINI"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "arena_control",
        "description": "Pause or resume autonomous agent execution or switch operating mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paused": {"type": "boolean"},
                "mode": {
                    "type": "string",
                    "enum": ["MANUAL", "S1_AUTO", "LLM_DIRECT", "DUAL"],
                    "description": "Operating mode: MANUAL (human only), S1_AUTO (MicroFM autonomous), LLM_DIRECT (Gemini direct), or DUAL (MicroFM hot-path + Gemini strategic tuning).",
                },
                "reason": {"type": "string", "default": "S2 operator mode update"},
            },
        },
    },
]


def _load_local_config() -> dict[str, Any]:
    cfg_path = Path(os.environ.get("SNIPED_AGENT_CONFIG", str(LOCAL_CONFIG_PATH)))
    if not cfg_path.is_file():
        return {}
    try:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _resolve_credentials() -> tuple[str, str]:
    local_cfg = _load_local_config()
    base_url = (
        os.environ.get("ARENA_API_URL")
        or os.environ.get("SNIPED_API_BASE")
        or str(local_cfg.get("api_url") or "")
        or DEFAULT_API_URL
    ).strip().rstrip("/")
    api_key = (
        os.environ.get("ARENA_API_KEY")
        or os.environ.get("SNIPED_API_KEY")
        or str(local_cfg.get("api_key") or "")
    ).strip()
    return base_url, api_key


def _api_request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    base_url, api_key = _resolve_credentials()
    if not api_key:
        raise RuntimeError(
            "ARENA_API_KEY / SNIPED_API_KEY is not set. Mint a 30-day dl_ak_... key from MENU -> AI Agent & MCP in SNIPED."
        )
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url=f"{base_url}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Arena API HTTP {err.code}: {detail}") from None
    except urllib.error.URLError as err:
        raise RuntimeError(f"Arena API connection failed ({base_url}): {err.reason}") from None


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "arena_get_digest":
        limit = max(1, min(int(args.get("recent_limit", 12)), 30))
        return _api_request("GET", f"/api/v1/arena/agent/digest?recent_limit={limit}")
    if name == "arena_tune_policy":
        body = {k: v for k, v in args.items() if v is not None}
        if "mode" in body:
            raw_mode = str(body["mode"]).strip().upper()
            body["mode"] = MODE_ALIASES.get(raw_mode, raw_mode)
        body.setdefault("actor", "S2 · GEMINI")
        return _api_request("PUT", "/api/v1/arena/agent/policy", body)
    if name == "arena_observe":
        bars = max(1, min(int(args.get("bars_limit", 45)), 300))
        return _api_request("GET", f"/api/v1/arena/agent/observation?bars_limit={bars}")
    if name == "arena_act":
        body = {k: v for k, v in args.items() if v is not None}
        body.setdefault("actor", "S2 · GEMINI")
        return _api_request("POST", "/api/v1/arena/agent/act?bars_limit=15", body)
    if name == "arena_control":
        body = {k: v for k, v in args.items() if v is not None}
        if "mode" in body:
            raw_mode = str(body["mode"]).strip().upper()
            if raw_mode not in MODE_ALIASES:
                raise ValueError(f"Invalid mode '{raw_mode}'. Expected one of {sorted(set(MODE_ALIASES.values()))}.")
            body["mode"] = MODE_ALIASES[raw_mode]
        body.setdefault("actor", "S2 · GEMINI")
        return _api_request("PUT", "/api/v1/arena/agent/policy", body)
    raise ValueError(f"Unknown tool: {name}")


def _handle_rpc(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if msg_id is None:
        return None

    if method == "initialize":
        client_proto = params.get("protocolVersion") or PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_proto,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS_SCHEMA}}
    if method == "tools/call":
        t_name = str(params.get("name") or "")
        t_args = params.get("arguments") or {}
        try:
            out = _call_tool(t_name, t_args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"ERROR: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    while True:
        first_line = stdin.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        use_content_length = stripped.lower().startswith(b"content-length:")
        if use_content_length:
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            raw_body = stdin.read(length)
        else:
            raw_body = stripped

        try:
            req = json.loads(raw_body.decode("utf-8"))
        except Exception:
            continue

        resp = _handle_rpc(req)
        if resp is None:
            continue
        encoded = json.dumps(resp).encode("utf-8")
        if use_content_length:
            stdout.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded)
        else:
            stdout.write(encoded + b"\n")
        stdout.flush()


if __name__ == "__main__":
    main()
