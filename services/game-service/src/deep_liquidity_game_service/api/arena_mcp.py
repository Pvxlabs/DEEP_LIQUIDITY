"""SNIPED Remote Streamable HTTP MCP Endpoint (/api/v1/arena/mcp).

Allows any player to connect their own AI (Gemini, Claude, ChatGPT, Cursor, etc.) directly
to their SNIPED Arena account by pasting ONE URL — zero terminal, zero Python, zero local
config files, and zero platform-owned trading scripts.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..context import TrustedUserContext, require_trusted_user_context
from ..services.arena import (
    ArenaAgentMode,
    ArenaAgentPolicyPatch,
    PerpetualArenaEngine,
)
from ..services.arena_features import compute_arena_features
from ..services.arena_triggers import ArenaConditionalTriggers, FormulaSyntaxError
from .arena_agent import (
    ArenaAgentActRequest,
    _build_observation,
    _execute_agent_command,
    _summarize_attributions,
    get_or_create_arena_engine,
)

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "sniped-arena-remote-mcp", "version": "1.0.0"}

mcp_router = APIRouter(tags=["arena-mcp"])

REMOTE_MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "arena_observe",
        "description": (
            "Observe the live SNIPED Perpetual Arena round: mark price, 1s OHLCV+flow bars, "
            "position/PnL/ROE, 4 tactical skill cooldowns, orderflow microstructure (15s vol bps, "
            "15s/1s delta, VWAP diff, CVD divergence, 4-lamp fire score), SMC structure, active policy, "
            "and currently armed conditional triggers."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "bars_limit": {
                    "type": "integer",
                    "description": "Number of recent 1s candles to return (1-300).",
                    "default": 45,
                },
                "auto_start": {
                    "type": "boolean",
                    "description": "Start a new round automatically if none is active.",
                    "default": True,
                },
            },
        },
    },
    {
        "name": "arena_get_digest",
        "description": (
            "Audit recent settled rounds (win rate, net PnL, average ROE, MFE/MAE giveback, "
            "liquidations, tiered Group A/B/C taker fee impact) alongside live microstructure & current triggers."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "recent_limit": {
                    "type": "integer",
                    "description": "Number of settled rounds to audit (1-30).",
                    "default": 12,
                }
            },
        },
    },
    {
        "name": "arena_act",
        "description": (
            "Execute an immediate action in the live SNIPED round: LONG, SHORT, CLOSE, "
            "OVERDRIVE (10s 2x upside / 1x downside +12s), AEGIS (8s liq shield + 65% drawdown bunker), "
            "FLIP (zero-slippage 1.2x stop-and-reverse), LOCK (45% profit floor + tight ratchet), or NEXT_ROUND."
        ),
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
                "actor": {"type": "string", "default": "EXTERNAL AI"},
                "reason": {"type": "string"},
                "confidence": {"type": "number"},
                "ref_price": {"type": "number"},
                "max_slippage_bps": {"type": "number"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "arena_push_indicators",
        "description": (
            "Stream custom indicator values live onto the player's SNIPED candlestick chart or HUD "
            "(works even in MANUAL mode). Set overlay=true in meta to plot on the price chart, "
            "or overlay=false to display as a live HUD oscillator pill."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "actor": {"type": "string", "default": "EXTERNAL AI"},
                "values": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                    "description": "Map of indicator name -> numeric value (e.g. {'ema_fast': 2501.2, 'alpha': 64.5}).",
                },
                "meta": {
                    "type": "object",
                    "description": "Optional per-indicator style metadata: {'ema_fast': {'color': '#38bdf8', 'overlay': true}}.",
                },
            },
            "required": ["values"],
        },
    },
    {
        "name": "arena_set_triggers",
        "description": (
            "Arm transparent, player-owned conditional order triggers evaluated deterministically "
            "on every live tick (zero platform black-box logic; all formulas are displayed verbatim in the player's UI). "
            "Formula vars: close/c, open/o, high/h, low/l, volume/v, flow, hl2, hlc3, ohlc4, vwap, "
            "delta_15s, delta_1s, vol_15s_bps, vwap_diff_bps, fire_score, roe_pct, remaining_seconds, position_side, stacks. "
            "Funcs: ema(x,n), sma(x,n), rsi(x,n), stdev(x,n), highest(x,n), lowest(x,n), shift(x,n), abs(x), min(a,b), max(a,b), clamp(x,lo,hi). "
            "Ops: +, -, *, /, >, >=, <, <=, ==, !=, &&, ||, !."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "enabled": {"type": "boolean", "default": True},
                "actor": {"type": "string", "default": "EXTERNAL AI"},
                "note": {"type": "string", "description": "Short human-readable summary shown in the UI."},
                "long_when": {"type": "string", "description": "Formula expression that opens LONG when FLAT."},
                "short_when": {"type": "string", "description": "Formula expression that opens SHORT when FLAT."},
                "close_when": {"type": "string", "description": "Optional formula expression to CLOSE an open position."},
                "flip_when": {"type": "string", "description": "Optional formula expression to fire FLIP when in a position."},
                "overdrive_roe_pct": {"type": "number", "description": "ROE % threshold to fire OVERDRIVE (e.g. 7.0)."},
                "lock_roe_pct": {"type": "number", "description": "ROE % threshold to arm LOCK (e.g. 18.0)."},
                "aegis_roe_pct": {"type": "number", "description": "Negative ROE % threshold to deploy AEGIS (e.g. -15.0)."},
                "tp_roe_pct": {"type": "number", "description": "Take-profit ROE % threshold (e.g. 40.0)."},
                "sl_roe_pct": {"type": "number", "description": "Negative stop-loss ROE % threshold (e.g. -28.0)."},
                "min_remaining_sec": {"type": "number", "default": 10.0},
                "cooldown_sec": {"type": "number", "default": 8.0},
                "auto_next_round": {"type": "boolean", "default": False},
                "indicator_formulas": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Optional formula indicators auto-plotted live on the player's chart (e.g. {'ema8': 'ema(close, 8)'}).",
                },
            },
        },
    },
    {
        "name": "arena_get_triggers",
        "description": "Inspect the player's currently armed conditional order triggers.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "arena_clear_triggers",
        "description": "Disarm and clear all conditional order triggers immediately.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actor": {"type": "string", "default": "EXTERNAL AI"},
            },
        },
    },
    {
        "name": "arena_control",
        "description": "Switch operating mode (MANUAL, DUAL, LLM_DIRECT) or pause/resume agent execution.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paused": {"type": "boolean"},
                "mode": {
                    "type": "string",
                    "enum": ["MANUAL", "DUAL", "LLM_DIRECT", "S1_AUTO"],
                },
                "reason": {"type": "string", "default": "Remote MCP mode update"},
                "actor": {"type": "string", "default": "EXTERNAL AI"},
            },
        },
    },
]


def _dispatch_mcp_tool(
    *,
    engine: PerpetualArenaEngine,
    user_id: UUID,
    market_provider: Any,
    name: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    if name == "arena_observe":
        bars_limit = max(1, min(int(args.get("bars_limit", 45)), 300))
        auto_start = bool(args.get("auto_start", True))
        obs = _build_observation(
            engine=engine,
            user_id=user_id,
            market_provider=market_provider,
            auto_start=auto_start,
            bars_limit=bars_limit,
        )
        out = obs.model_dump(mode="json")
        out["triggers"] = engine.get_triggers(user_id).model_dump(mode="json")
        return out

    if name == "arena_get_digest":
        recent_limit = max(1, min(int(args.get("recent_limit", 12)), 30))
        snap = engine.get_active_round(
            user_id=user_id,
            market_provider=market_provider,
            auto_create=False,
        )
        features = compute_arena_features(snap) if snap is not None else None
        recent = engine.get_recent_attributions(user_id, limit=recent_limit)
        return {
            "server_time": datetime.now(UTC).isoformat(),
            "policy": engine.get_policy(user_id).model_dump(mode="json"),
            "triggers": engine.get_triggers(user_id).model_dump(mode="json"),
            "stats": engine.get_stats(user_id).model_dump(mode="json"),
            "active_round_status": snap.status.value if snap is not None else "NONE",
            "active_round_number": snap.round_number if snap is not None else None,
            "features": features.model_dump(mode="json") if features is not None else None,
            "attribution_summary": _summarize_attributions(recent).model_dump(mode="json"),
            "recent_rounds": [r.model_dump(mode="json") for r in recent],
        }

    if name == "arena_act":
        payload = ArenaAgentActRequest(
            action=args["action"],
            actor=str(args.get("actor") or "EXTERNAL AI")[:40],
            reason=args.get("reason"),
            confidence=args.get("confidence"),
            ref_price=args.get("ref_price"),
            max_slippage_bps=args.get("max_slippage_bps"),
        )
        snap = _execute_agent_command(
            engine=engine,
            user_id=user_id,
            market_provider=market_provider,
            payload=payload,
        )
        obs = _build_observation(
            engine=engine,
            user_id=user_id,
            market_provider=market_provider,
            snap=snap,
            auto_start=False,
            bars_limit=15,
        )
        return {
            "accepted": True,
            "applied_action": payload.action,
            "observation": obs.model_dump(mode="json"),
        }

    if name == "arena_push_indicators":
        actor = str(args.get("actor") or "EXTERNAL AI")[:40]
        raw_vals = args.get("values") or {}
        values = {str(k): float(v) for k, v in raw_vals.items()}
        meta = args.get("meta") if isinstance(args.get("meta"), dict) else None
        series = engine.publish_agent_indicators(
            user_id=user_id,
            values=values,
            actor=actor,
            meta=meta,
        )
        return {
            "accepted": True,
            "count": len(series),
            "series": [s.model_dump(mode="json") for s in series],
        }

    if name == "arena_set_triggers":
        allowed_fields = {
            "enabled",
            "actor",
            "note",
            "long_when",
            "short_when",
            "close_when",
            "flip_when",
            "overdrive_roe_pct",
            "lock_roe_pct",
            "aegis_roe_pct",
            "tp_roe_pct",
            "sl_roe_pct",
            "min_remaining_sec",
            "cooldown_sec",
            "auto_next_round",
            "indicator_formulas",
        }
        clean_args = {k: v for k, v in args.items() if k in allowed_fields and v is not None}
        clean_args.setdefault("enabled", True)
        triggers = ArenaConditionalTriggers(**clean_args)
        stored = engine.set_triggers(user_id=user_id, triggers=triggers)
        return stored.model_dump(mode="json")

    if name == "arena_get_triggers":
        return engine.get_triggers(user_id).model_dump(mode="json")

    if name == "arena_clear_triggers":
        actor = str(args.get("actor") or "EXTERNAL AI")[:40]
        return engine.clear_triggers(user_id=user_id, actor=actor).model_dump(mode="json")

    if name == "arena_control":
        patch_kwargs: dict[str, Any] = {}
        if args.get("paused") is not None:
            patch_kwargs["paused"] = bool(args["paused"])
        if args.get("mode") is not None:
            patch_kwargs["mode"] = ArenaAgentMode(str(args["mode"]).strip().upper())
        patch = ArenaAgentPolicyPatch(**patch_kwargs)
        updated = engine.update_policy(
            user_id=user_id,
            patch=patch,
            actor=str(args.get("actor") or "EXTERNAL AI")[:40],
            reason=str(args.get("reason") or "Remote MCP mode update"),
        )
        return updated.model_dump(mode="json")

    raise ValueError(f"Unknown MCP tool: {name}")


@mcp_router.get("/mcp")
def get_remote_mcp_info(
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> dict[str, Any]:
    return {
        "protocol": "mcp-streamable-http",
        "protocolVersion": PROTOCOL_VERSION,
        "serverInfo": SERVER_INFO,
        "authenticated_user_id": str(user_context.user_id),
        "tools": [t["name"] for t in REMOTE_MCP_TOOLS],
    }


@mcp_router.post("/mcp")
async def handle_remote_mcp_rpc(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}},
        )

    if not isinstance(body, dict):
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}},
        )

    method = str(body.get("method") or "")
    msg_id = body.get("id")
    params = body.get("params") or {}

    # JSON-RPC notification (no id)
    if msg_id is None:
        return JSONResponse(status_code=202, content={"ok": True})

    if method == "initialize":
        client_proto = params.get("protocolVersion") or PROTOCOL_VERSION
        return JSONResponse(
            content={
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": client_proto,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            }
        )

    if method == "ping":
        return JSONResponse(content={"jsonrpc": "2.0", "id": msg_id, "result": {}})

    if method == "tools/list":
        return JSONResponse(
            content={"jsonrpc": "2.0", "id": msg_id, "result": {"tools": REMOTE_MCP_TOOLS}}
        )

    if method == "tools/call":
        t_name = str(params.get("name") or "")
        t_args = params.get("arguments") or {}
        engine = get_or_create_arena_engine(request.app.state)
        market_provider = getattr(request.app.state, "market_provider", None)
        try:
            out = _dispatch_mcp_tool(
                engine=engine,
                user_id=user_context.user_id,
                market_provider=market_provider,
                name=t_name,
                args=t_args if isinstance(t_args, dict) else {},
            )
            return JSONResponse(
                content={
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(out, indent=2)}],
                        "isError": False,
                    },
                }
            )
        except (FormulaSyntaxError, ValueError, Exception) as exc:
            return JSONResponse(
                content={
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": f"ERROR: {exc}"}],
                        "isError": True,
                    },
                }
            )

    return JSONResponse(
        content={
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    )
