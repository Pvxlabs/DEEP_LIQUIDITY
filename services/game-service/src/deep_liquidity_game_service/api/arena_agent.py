from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, WebSocketException, status
from pydantic import BaseModel, ConfigDict, Field

from ..context import (
    TrustedUserContext,
    require_trusted_user_context,
    require_trusted_websocket_user_context,
)
from ..services.arena import (
    ArenaActionType,
    ArenaAgentIndicatorSeries,
    ArenaAgentMode,
    ArenaAgentPausedError,
    ArenaAgentPolicy,
    ArenaAgentPolicyPatch,
    ArenaPlayerStats,
    ArenaRoundAttribution,
    ArenaRoundFinishedError,
    ArenaRoundNotFoundError,
    ArenaRoundSnapshot,
    ArenaSlippageExceededError,
    PerpetualArenaEngine,
)
from ..services.arena_features import ArenaFeatureVector, compute_arena_features
from ..services.arena_triggers import ArenaConditionalTriggers, FormulaSyntaxError

agent_router = APIRouter(prefix="/agent", tags=["arena-agent"])

AgentCommandAction = Literal[
    "LONG",
    "SHORT",
    "CLOSE",
    "OVERDRIVE",
    "AEGIS",
    "FLIP",
    "LOCK",
    "NEXT_ROUND",
    "HOLD",
]


class ArenaActiveRoundResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    round: ArenaRoundSnapshot | None
    policy: ArenaAgentPolicy
    triggers: ArenaConditionalTriggers = Field(default_factory=ArenaConditionalTriggers)


class ArenaAgentObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_time: str
    round: ArenaRoundSnapshot | None
    features: ArenaFeatureVector | None
    policy: ArenaAgentPolicy


class ArenaAttributionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_rounds: int
    win_rate_pct: float
    net_pnl: float
    avg_roe_pct: float
    avg_mfe_roe_pct: float
    avg_mae_roe_pct: float
    mfe_giveback_roe_pct: float
    liquidations: int
    time_ups: int
    target_hits: int
    diagnostic_hint: str


class ArenaAgentStrategicDigest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_time: str
    policy: ArenaAgentPolicy
    stats: ArenaPlayerStats
    active_round_status: str
    active_round_number: int | None
    features: ArenaFeatureVector | None
    attribution_summary: ArenaAttributionSummary
    recent_rounds: list[ArenaRoundAttribution]


class ArenaTunePolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str = Field(default="S2 · GEMINI", min_length=1, max_length=40)
    reason: str | None = Field(default=None, max_length=200)
    mode: ArenaAgentMode | None = None
    paused: bool | None = None
    symbol: str | None = None
    initial_margin: Literal[1, 5, 10] | None = None
    base_leverage: Literal[50, 100, 200] | None = None
    directional_bias: Literal["BOTH", "LONG_ONLY", "SHORT_ONLY"] | None = None
    microfm_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    min_fire_score: int | None = Field(default=None, ge=0, le=4)
    smc_zone_gate: Literal["ANY", "DISCOUNT_PREMIUM", "OB_OR_FVG"] | None = None
    max_vol_bps: float | None = Field(default=None, ge=1.0, le=500.0)
    combo_max_stacks: int | None = Field(default=None, ge=1, le=5)
    tp_roe_pct: float | None = Field(default=None, ge=2.0, le=200.0)
    sl_roe_pct: float | None = Field(default=None, ge=-100.0, le=-2.0)
    aegis_roe_pct: float | None = Field(default=None, ge=-98.0, le=-5.0)
    lock_arm_roe_pct: float | None = Field(default=None, ge=5.0, le=150.0)
    overdrive_on_bos: bool | None = None
    flip_on_choch: bool | None = None
    auto_next_round: bool | None = None


class ArenaAgentActRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: AgentCommandAction
    round_id: UUID | None = None
    actor: str = Field(default="S1 · MICROFM", min_length=1, max_length=40)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    reason: str | None = Field(default=None, max_length=160)
    ref_price: float | None = Field(default=None, gt=0.0)
    max_slippage_bps: float | None = Field(default=None, ge=0.1, le=500.0)


class ArenaAgentActResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    applied_action: str
    observation: ArenaAgentObservation


class ArenaPublishIndicatorsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str = Field(default="CUSTOM AGENT", min_length=1, max_length=40)
    values: dict[str, float] = Field(default_factory=dict)
    meta: dict[str, dict[str, Any]] | None = None
    timestamp: str | None = None


class ArenaPublishIndicatorsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool = True
    count: int
    series: list[ArenaAgentIndicatorSeries]


def get_or_create_arena_engine(app_state: Any) -> PerpetualArenaEngine:
    engine = getattr(app_state, "arena_engine", None)
    if engine is None:
        engine = PerpetualArenaEngine()
        app_state.arena_engine = engine
    return engine


def _trim_round_bars(snap: ArenaRoundSnapshot | None, bars_limit: int) -> ArenaRoundSnapshot | None:
    if snap is None or len(snap.history) <= bars_limit:
        return snap
    return snap.model_copy(update={"history": snap.history[-bars_limit:]})


def _build_observation(
    *,
    engine: PerpetualArenaEngine,
    user_id: UUID,
    market_provider: Any,
    snap: ArenaRoundSnapshot | None = None,
    auto_start: bool = True,
    bars_limit: int = 120,
) -> ArenaAgentObservation:
    if snap is None:
        snap = engine.get_active_round(
            user_id=user_id,
            market_provider=market_provider,
            auto_create=auto_start,
        )
    features = compute_arena_features(snap) if snap is not None else None
    policy = engine.get_policy(user_id)
    return ArenaAgentObservation(
        server_time=datetime.now(UTC).isoformat(),
        round=_trim_round_bars(snap, bars_limit),
        features=features,
        policy=policy,
    )


def _summarize_attributions(items: list[ArenaRoundAttribution]) -> ArenaAttributionSummary:
    if not items:
        return ArenaAttributionSummary(
            sample_rounds=0,
            win_rate_pct=0.0,
            net_pnl=0.0,
            avg_roe_pct=0.0,
            avg_mfe_roe_pct=0.0,
            avg_mae_roe_pct=0.0,
            mfe_giveback_roe_pct=0.0,
            liquidations=0,
            time_ups=0,
            target_hits=0,
            diagnostic_hint="NO_SAMPLE_YET: evaluate live SMC structure and microstructure flow before tuning.",
        )

    n = len(items)
    wins = sum(1 for item in items if item.outcome == "WIN")
    net_pnl = round(sum(item.net_pnl for item in items), 2)
    avg_roe = round(sum(item.net_roe_pct for item in items) / n, 2)
    avg_mfe = round(sum(item.mfe_roe_pct for item in items) / n, 2)
    avg_mae = round(sum(item.mae_roe_pct for item in items) / n, 2)
    giveback = round(max(0.0, avg_mfe - avg_roe), 2)
    liqs = sum(1 for item in items if item.end_reason == "LIQUIDATED")
    time_ups = sum(1 for item in items if item.end_reason == "TIME_UP")
    target_hits = sum(1 for item in items if item.end_reason == "TARGET_HIT")

    if liqs >= max(1, n // 3):
        hint = "HIGH_LIQUIDATION_RATE: lower base_leverage, raise microfm_threshold, or trigger aegis_roe_pct earlier."
    elif giveback >= 25.0 and avg_mfe >= 25.0:
        hint = "HIGH_MFE_GIVEBACK: entries capture alpha but exit late; tighten tp_roe_pct or lower lock_arm_roe_pct."
    elif avg_mae <= -40.0 and wins / n < 0.5:
        hint = "DEEP_ADVERSE_EXCURSION: entries suffer adverse selection; enable smc_zone_gate or align directional_bias."
    elif time_ups >= max(2, n // 2) and abs(avg_roe) < 10.0:
        hint = "LOW_VOL_CHOP: rounds expiring flat; wait for fire_score >= 3 or use higher leverage only on BOS."
    else:
        hint = "BALANCED_EXECUTION: maintain current risk envelope and align directional_bias with swing/internal SMC trend."

    return ArenaAttributionSummary(
        sample_rounds=n,
        win_rate_pct=round((wins / n) * 100.0, 1),
        net_pnl=net_pnl,
        avg_roe_pct=avg_roe,
        avg_mfe_roe_pct=avg_mfe,
        avg_mae_roe_pct=avg_mae,
        mfe_giveback_roe_pct=giveback,
        liquidations=liqs,
        time_ups=time_ups,
        target_hits=target_hits,
        diagnostic_hint=hint,
    )


def _execute_agent_command(
    *,
    engine: PerpetualArenaEngine,
    user_id: UUID,
    market_provider: Any,
    payload: ArenaAgentActRequest,
) -> ArenaRoundSnapshot:
    policy = engine.get_policy(user_id)
    if policy.paused and payload.actor.upper() != "HUMAN":
        raise ArenaAgentPausedError("Agent execution is paused by operator.")

    if payload.action == "NEXT_ROUND":
        cur = engine.get_active_round(
            user_id=user_id,
            market_provider=market_provider,
            auto_create=False,
        )
        if cur is not None and cur.status.value == "RUNNING":
            if cur.position_side.value != "FLAT":
                raise ArenaRoundFinishedError(
                    "Cannot start NEXT_ROUND while an active position is open; CLOSE first or wait for settlement."
                )
            if cur.trade_count > 0:
                raise ArenaRoundFinishedError(
                    "Round is still RUNNING with realized PnL; trade until TARGET_HIT, LIQUIDATED, or TIME_UP."
                )
        return engine.start_round(
            user_id=user_id,
            symbol=policy.symbol,
            initial_margin=float(policy.initial_margin),
            base_leverage=int(policy.base_leverage),
            market_provider=market_provider,
            actor=payload.actor,
        )

    snap = None
    if payload.round_id is not None:
        snap = engine.get_round(
            user_id=user_id,
            round_id=payload.round_id,
            market_provider=market_provider,
        )
    else:
        snap = engine.get_active_round(
            user_id=user_id,
            market_provider=market_provider,
            auto_create=True,
        )
    assert snap is not None

    if payload.action == "HOLD":
        return snap

    if snap.status.value != "RUNNING" and payload.round_id is None and policy.auto_next_round:
        snap = engine.start_round(
            user_id=user_id,
            symbol=policy.symbol,
            initial_margin=float(policy.initial_margin),
            base_leverage=int(policy.base_leverage),
            market_provider=market_provider,
            actor=payload.actor,
        )

    return engine.execute_action(
        user_id=user_id,
        round_id=snap.round_id,
        action_type=ArenaActionType(payload.action),
        market_provider=market_provider,
        actor=payload.actor,
        confidence=payload.confidence,
        reason=payload.reason,
        ref_price=payload.ref_price,
        max_slippage_bps=payload.max_slippage_bps,
    )


def _compact_round_summary(snap: ArenaRoundSnapshot) -> dict[str, Any]:
    data = snap.model_dump(mode="json")
    data.pop("history", None)
    data["events"] = data.get("events", [])[:8]
    return data


@agent_router.get("/observation", response_model=ArenaAgentObservation)
def get_agent_observation(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    auto_start: bool = Query(default=True),
    bars_limit: int = Query(default=120, ge=1, le=300),
) -> ArenaAgentObservation:
    engine = get_or_create_arena_engine(request.app.state)
    market_provider = getattr(request.app.state, "market_provider", None)
    return _build_observation(
        engine=engine,
        user_id=user_context.user_id,
        market_provider=market_provider,
        auto_start=auto_start,
        bars_limit=bars_limit,
    )


@agent_router.get("/digest", response_model=ArenaAgentStrategicDigest)
def get_agent_strategic_digest(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    recent_limit: int = Query(default=12, ge=1, le=30),
    auto_start: bool = Query(default=True),
) -> ArenaAgentStrategicDigest:
    engine = get_or_create_arena_engine(request.app.state)
    market_provider = getattr(request.app.state, "market_provider", None)
    user_id = user_context.user_id
    snap = engine.get_active_round(
        user_id=user_id,
        market_provider=market_provider,
        auto_create=auto_start,
    )
    features = compute_arena_features(snap) if snap is not None else None
    recent = engine.get_recent_attributions(user_id, limit=recent_limit)
    return ArenaAgentStrategicDigest(
        server_time=datetime.now(UTC).isoformat(),
        policy=engine.get_policy(user_id),
        stats=engine.get_stats(user_id),
        active_round_status=snap.status.value if snap is not None else "NONE",
        active_round_number=snap.round_number if snap is not None else None,
        features=features,
        attribution_summary=_summarize_attributions(recent),
        recent_rounds=recent,
    )


@agent_router.get("/policy", response_model=ArenaAgentPolicy)
def get_agent_policy(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaAgentPolicy:
    return get_or_create_arena_engine(request.app.state).get_policy(user_context.user_id)


@agent_router.put("/policy", response_model=ArenaAgentPolicy)
def tune_agent_policy(
    payload: ArenaTunePolicyRequest,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaAgentPolicy:
    patch_data = payload.model_dump(exclude={"actor", "reason"}, exclude_none=True)
    patch = ArenaAgentPolicyPatch(**patch_data)
    return get_or_create_arena_engine(request.app.state).update_policy(
        user_id=user_context.user_id,
        patch=patch,
        actor=payload.actor,
        reason=payload.reason,
    )


@agent_router.post("/act", response_model=ArenaAgentActResponse)
def submit_agent_action(
    payload: ArenaAgentActRequest,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    bars_limit: int = Query(default=60, ge=1, le=300),
) -> ArenaAgentActResponse:
    engine = get_or_create_arena_engine(request.app.state)
    market_provider = getattr(request.app.state, "market_provider", None)
    try:
        snap = _execute_agent_command(
            engine=engine,
            user_id=user_context.user_id,
            market_provider=market_provider,
            payload=payload,
        )
    except ArenaRoundNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arena round not found.") from None
    except (ArenaAgentPausedError, ArenaSlippageExceededError, ArenaRoundFinishedError) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None

    observation = _build_observation(
        engine=engine,
        user_id=user_context.user_id,
        market_provider=market_provider,
        snap=snap,
        auto_start=False,
        bars_limit=bars_limit,
    )
    return ArenaAgentActResponse(
        accepted=True,
        applied_action=payload.action,
        observation=observation,
    )


@agent_router.post("/indicators", response_model=ArenaPublishIndicatorsResponse)
def publish_agent_indicators(
    payload: ArenaPublishIndicatorsRequest,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaPublishIndicatorsResponse:
    engine = get_or_create_arena_engine(request.app.state)
    series = engine.publish_agent_indicators(
        user_id=user_context.user_id,
        values=payload.values,
        actor=payload.actor,
        meta=payload.meta,
        timestamp=payload.timestamp,
    )
    return ArenaPublishIndicatorsResponse(accepted=True, count=len(series), series=series)


@agent_router.get("/triggers", response_model=ArenaConditionalTriggers)
def get_agent_triggers(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaConditionalTriggers:
    return get_or_create_arena_engine(request.app.state).get_triggers(user_context.user_id)


@agent_router.put("/triggers", response_model=ArenaConditionalTriggers)
def set_agent_triggers(
    payload: ArenaConditionalTriggers,
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaConditionalTriggers:
    engine = get_or_create_arena_engine(request.app.state)
    try:
        return engine.set_triggers(user_id=user_context.user_id, triggers=payload)
    except FormulaSyntaxError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@agent_router.delete("/triggers", response_model=ArenaConditionalTriggers)
def clear_agent_triggers(
    request: Request,
    user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
) -> ArenaConditionalTriggers:
    return get_or_create_arena_engine(request.app.state).clear_triggers(
        user_id=user_context.user_id,
        actor="HUMAN",
    )


async def stream_arena_agent(websocket: WebSocket) -> None:
    """Bidirectional <2ms hot-path WebSocket stream for System 1 (MicroFM) & live spectators."""

    try:
        user_context = require_trusted_websocket_user_context(websocket)
    except WebSocketException as error:
        await websocket.close(code=error.code, reason=error.reason)
        return

    await websocket.accept()
    engine = get_or_create_arena_engine(websocket.app.state)
    market_provider = getattr(websocket.app.state, "market_provider", None)
    user_id = user_context.user_id

    snap = engine.get_active_round(
        user_id=user_id,
        market_provider=market_provider,
        auto_create=True,
    )
    assert snap is not None
    last_round_id = snap.round_id
    await websocket.send_json(
        {
            "type": "init",
            "server_time": datetime.now(UTC).isoformat(),
            "policy": engine.get_policy(user_id).model_dump(mode="json"),
            "round": snap.model_dump(mode="json"),
            "features": compute_arena_features(snap).model_dump(mode="json"),
        }
    )

    try:
        while True:
            try:
                incoming = await asyncio.wait_for(websocket.receive_json(), timeout=0.25)
            except TimeoutError:
                cur = engine.get_active_round(
                    user_id=user_id,
                    market_provider=market_provider,
                    auto_create=True,
                )
                if cur is None:
                    continue
                feats = compute_arena_features(cur).model_dump(mode="json")
                pol = engine.get_policy(user_id).model_dump(mode="json")
                if cur.round_id != last_round_id:
                    last_round_id = cur.round_id
                    await websocket.send_json(
                        {
                            "type": "init",
                            "server_time": datetime.now(UTC).isoformat(),
                            "policy": pol,
                            "round": cur.model_dump(mode="json"),
                            "features": feats,
                        }
                    )
                else:
                    await websocket.send_json(
                        {
                            "type": "tick",
                            "server_time": datetime.now(UTC).isoformat(),
                            "policy": pol,
                            "round_summary": _compact_round_summary(cur),
                            "recent_bars": [b.model_dump(mode="json") for b in cur.history[-3:]],
                            "features": feats,
                        }
                    )
                continue

            if not isinstance(incoming, dict):
                continue
            msg_type = str(incoming.get("type") or "").strip().lower()
            req_id = incoming.get("req_id")

            if msg_type == "ping":
                await websocket.send_json(
                    {
                        "type": "pong",
                        "req_id": req_id,
                        "server_time": datetime.now(UTC).isoformat(),
                    }
                )
            elif msg_type == "snapshot":
                cur = engine.get_active_round(
                    user_id=user_id,
                    market_provider=market_provider,
                    auto_create=True,
                )
                if cur is not None:
                    last_round_id = cur.round_id
                    await websocket.send_json(
                        {
                            "type": "init",
                            "req_id": req_id,
                            "server_time": datetime.now(UTC).isoformat(),
                            "policy": engine.get_policy(user_id).model_dump(mode="json"),
                            "round": cur.model_dump(mode="json"),
                            "features": compute_arena_features(cur).model_dump(mode="json"),
                        }
                    )
            elif msg_type == "tune_policy":
                try:
                    raw_patch = incoming.get("patch") if isinstance(incoming.get("patch"), dict) else {}
                    patch = ArenaAgentPolicyPatch(**raw_patch)
                    updated_pol = engine.update_policy(
                        user_id=user_id,
                        patch=patch,
                        actor=str(incoming.get("actor") or "S2 · GEMINI")[:40],
                        reason=str(incoming.get("reason"))[:200] if incoming.get("reason") else None,
                    )
                    await websocket.send_json(
                        {
                            "type": "policy_updated",
                            "req_id": req_id,
                            "ok": True,
                            "policy": updated_pol.model_dump(mode="json"),
                        }
                    )
                except Exception as exc:
                    await websocket.send_json(
                        {
                            "type": "policy_updated",
                            "req_id": req_id,
                            "ok": False,
                            "error": str(exc),
                        }
                    )
            elif msg_type == "act":
                try:
                    cmd = ArenaAgentActRequest(
                        action=incoming["action"],
                        round_id=incoming.get("round_id"),
                        actor=str(incoming.get("actor") or "S1 · MICROFM")[:40],
                        confidence=incoming.get("confidence"),
                        reason=incoming.get("reason"),
                        ref_price=incoming.get("ref_price"),
                        max_slippage_bps=incoming.get("max_slippage_bps"),
                    )
                    updated_snap = _execute_agent_command(
                        engine=engine,
                        user_id=user_id,
                        market_provider=market_provider,
                        payload=cmd,
                    )
                    is_new_round = updated_snap.round_id != last_round_id
                    last_round_id = updated_snap.round_id
                    await websocket.send_json(
                        {
                            "type": "act_result",
                            "req_id": req_id,
                            "ok": True,
                            "action": cmd.action,
                            "error": None,
                            "policy": engine.get_policy(user_id).model_dump(mode="json"),
                            "round_summary": _compact_round_summary(updated_snap),
                            "round": updated_snap.model_dump(mode="json") if is_new_round else None,
                            "recent_bars": [b.model_dump(mode="json") for b in updated_snap.history[-3:]],
                            "features": compute_arena_features(updated_snap).model_dump(mode="json"),
                        }
                    )
                except Exception as exc:
                    await websocket.send_json(
                        {
                            "type": "act_result",
                            "req_id": req_id,
                            "ok": False,
                            "action": incoming.get("action"),
                            "error": str(exc),
                        }
                    )
            elif msg_type == "indicators":
                try:
                    raw_vals = incoming.get("values")
                    if isinstance(raw_vals, dict) and raw_vals:
                        series = engine.publish_agent_indicators(
                            user_id=user_id,
                            values=raw_vals,
                            actor=str(incoming.get("actor") or "CUSTOM AGENT")[:40],
                            meta=incoming.get("meta") if isinstance(incoming.get("meta"), dict) else None,
                            timestamp=str(incoming.get("timestamp")) if incoming.get("timestamp") else None,
                        )
                        if incoming.get("ack", True):
                            await websocket.send_json(
                                {
                                    "type": "indicators_ack",
                                    "req_id": req_id,
                                    "ok": True,
                                    "count": len(series),
                                }
                            )
                except Exception as exc:
                    if incoming.get("ack", True):
                        await websocket.send_json(
                            {
                                "type": "indicators_ack",
                                "req_id": req_id,
                                "ok": False,
                                "error": str(exc),
                            }
                        )
    except WebSocketDisconnect:
        return
