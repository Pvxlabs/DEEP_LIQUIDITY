from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .arena_triggers import (
    ArenaConditionalTriggers,
    FormulaSyntaxError,
    build_formula_env,
    eval_formula_latest,
    validate_triggers,
)


class ArenaActionType(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    CLOSE = "CLOSE"
    OVERDRIVE = "OVERDRIVE"
    AEGIS = "AEGIS"
    FLIP = "FLIP"
    LOCK = "LOCK"


class ArenaRoundStatus(StrEnum):
    RUNNING = "RUNNING"
    WIN = "WIN"
    LOSS = "LOSS"


class ArenaEndReason(StrEnum):
    TARGET_HIT = "TARGET_HIT"
    LIQUIDATED = "LIQUIDATED"
    TIME_UP = "TIME_UP"


class ArenaPositionSide(StrEnum):
    FLAT = "FLAT"
    LONG = "LONG"
    SHORT = "SHORT"


class ArenaSkillState(StrEnum):
    READY = "READY"
    ACTIVE = "ACTIVE"
    USED = "USED"


class ArenaSkillSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    hotkey: str
    description: str
    status: ArenaSkillState
    remaining_seconds: float = 0.0


class ArenaTickPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: float
    open: float
    high: float
    low: float
    close: float
    flow: float
    volume: float = 0.0
    bid: float | None = None
    ask: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None
    timestamp: str


class ArenaEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    timestamp: str
    message: str
    tone: str


class ArenaPlayerStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rounds_played: int
    wins: int
    losses: int
    win_streak: int
    cumulative_pnl: float
    cumulative_fees: float = 0.0


class ArenaMarketDimensions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trend: str
    volatility: str
    condition: str
    regime: str
    pressure: str


class ArenaAgentIndicatorPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timestamp: str
    value: float


class ArenaAgentIndicatorSeries(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    actor: str
    color: str
    overlay: bool = True
    latest: float
    points: list[ArenaAgentIndicatorPoint]


class ArenaRoundSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    round_id: UUID
    round_number: int
    symbol: str
    status: ArenaRoundStatus
    end_reason: ArenaEndReason | None
    initial_margin: float
    target_profit: float
    base_leverage: int
    effective_leverage: int
    duration_seconds: float
    remaining_seconds: float
    timer_active: bool = False
    balance: float
    unrealized_pnl: float
    equity: float
    net_pnl: float
    peak_pnl: float
    fee_group: str = "A"
    taker_fee_rate: float = 0.00015
    fees_paid: float = 0.0
    trade_count: int
    position_side: ArenaPositionSide
    position_stacks: int = 0
    entry_price: float | None
    liquidation_price: float | None
    target_price: float | None
    mark_price: float
    flow: float
    market_dimensions: ArenaMarketDimensions
    trailing_lock_armed: bool
    trailing_peak_pnl: float | None
    skills: list[ArenaSkillSnapshot]
    history: list[ArenaTickPoint]
    events: list[ArenaEventItem]
    stats: ArenaPlayerStats
    agent_indicators: list[ArenaAgentIndicatorSeries] = Field(default_factory=list)


class ArenaRoundNotFoundError(LookupError):
    """Raised when an arena round does not exist or belongs to another user."""



class ArenaAgentMode(StrEnum):
    MANUAL = "MANUAL"
    S1_AUTO = "S1_AUTO"
    LLM_DIRECT = "LLM_DIRECT"
    DUAL = "DUAL"


class ArenaAgentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_version: int = 1
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_by: str = "SYSTEM"
    note: str = "Default dual-speed sniper policy"
    mode: ArenaAgentMode = ArenaAgentMode.DUAL
    paused: bool = False
    symbol: str = "ETH-USDT"
    initial_margin: Literal[1, 5, 10] = 10
    base_leverage: Literal[50, 100, 200] = 100
    directional_bias: Literal["BOTH", "LONG_ONLY", "SHORT_ONLY"] = "BOTH"
    microfm_threshold: float = Field(default=0.60, ge=0.0, le=1.0)
    min_fire_score: int = Field(default=2, ge=0, le=4)
    smc_zone_gate: Literal["ANY", "DISCOUNT_PREMIUM", "OB_OR_FVG"] = "ANY"
    max_vol_bps: float = Field(default=35.0, ge=1.0, le=500.0)
    combo_max_stacks: int = Field(default=2, ge=1, le=5)
    tp_roe_pct: float = Field(default=45.0, ge=2.0, le=200.0)
    sl_roe_pct: float = Field(default=-35.0, ge=-100.0, le=-2.0)
    aegis_roe_pct: float = Field(default=-60.0, ge=-98.0, le=-5.0)
    lock_arm_roe_pct: float = Field(default=30.0, ge=5.0, le=150.0)
    overdrive_on_bos: bool = True
    flip_on_choch: bool = False
    auto_next_round: bool = True


class ArenaAgentPolicyPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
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


class ArenaRoundAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    round_number: int
    symbol: str
    outcome: str
    end_reason: str
    initial_margin: float
    base_leverage: int
    net_pnl: float
    net_roe_pct: float
    mfe_roe_pct: float
    mae_roe_pct: float
    trade_count: int
    hold_seconds: float
    actor: str
    policy_version: int
    settled_at: str


class ArenaSlippageExceededError(ValueError):
    """Raised when live mark_price moved beyond max_slippage_bps relative to ref_price."""


class ArenaAgentPausedError(ValueError):
    """Raised when an automated agent submits an action while policy.paused is True."""


class ArenaRoundFinishedError(ValueError):
    """Raised when an action is submitted to an already settled round."""


ALLOWED_MARGINS = (1.0, 5.0, 10.0)
ALLOWED_LEVERAGES = (50, 100, 200)
DEFAULT_MARGIN_USDT = 10.0
DEFAULT_LEVERAGE = 100
MAX_HOLD_SECONDS = 60.0
MAX_COMBO_STACKS = 5
MAX_EXCHANGE_LEVERAGE = 200
GROUP_A_SYMBOLS = frozenset({"BTC-USDT", "ETH-USDT", "SOL-USDT"})
GROUP_C_SYMBOLS = frozenset({
    "NVDA-USDT", "TSLA-USDT", "MSTR-USDT", "MU-USDT",
    "SKHY-USDT", "SKHYNIX-USDT", "ANT-USDT", "AAPL-USDT",
    "MSFT-USDT", "AMZN-USDT", "GOOGL-USDT", "META-USDT",
    "AMD-USDT", "COIN-USDT", "SPY-USDT", "QQQ-USDT", "GLD-USDT",
})
FEE_GROUP_TAKER_RATES: dict[str, float] = {
    "A": 0.00015,   # 1.5 bps/side (3.0 bps RT) — Bitget top-tier Group A
    "B": 0.00020,   # 2.0 bps/side (4.0 bps RT) — Bitget top-tier Group B
    "C": 0.000065,  # 0.65 bps/side (1.30 bps RT) — Bitget top-tier Group C (RWA)
}


def resolve_fee_group(symbol: str) -> tuple[str, float]:
    sym = symbol.upper().strip()
    if sym in GROUP_A_SYMBOLS:
        return "A", FEE_GROUP_TAKER_RATES["A"]
    if sym in GROUP_C_SYMBOLS:
        return "C", FEE_GROUP_TAKER_RATES["C"]
    return "B", FEE_GROUP_TAKER_RATES["B"]


TAKER_FEE_RATE = FEE_GROUP_TAKER_RATES["A"]  # 0.015% (1.5 bps) Group A top-tier default
OVERDRIVE_200X_GAIN_MULT = 1.5
OVERDRIVE_DURATION_SECONDS = 10.0
OVERDRIVE_HOLD_EXTENSION_SECONDS = 12.0
AEGIS_DURATION_SECONDS = 8.0
AEGIS_LOSS_MULT = 0.35
AEGIS_HOLD_GRACE_SECONDS = 6.0
FLIP_COUNTER_BOOST = 1.20
TRAILING_MIN_PROFIT_RATIO = 0.06
TRAILING_PULLBACK_MIN_RATIO = 0.025
TRAILING_PULLBACK_MAX_RATIO = 0.050
TRAILING_PEAK_GIVEBACK_FRAC = 0.25
LOCK_INSTANT_FLOOR_FRAC = 0.45


@dataclass
class _PlayerStatsRecord:
    rounds_started: int = 0
    rounds_played: int = 0
    wins: int = 0
    losses: int = 0
    win_streak: int = 0
    cumulative_pnl: float = 0.0
    cumulative_fees: float = 0.0


@dataclass
class _ArenaRoundRecord:
    round_id: UUID
    user_id: UUID
    round_number: int
    symbol: str
    started_mono: float
    status: ArenaRoundStatus = ArenaRoundStatus.RUNNING
    end_reason: ArenaEndReason | None = None
    finished_remaining_seconds: float | None = None
    clip_margin: float = DEFAULT_MARGIN_USDT
    initial_margin: float = DEFAULT_MARGIN_USDT
    target_profit: float = DEFAULT_MARGIN_USDT
    base_leverage: int = DEFAULT_LEVERAGE
    balance: float = DEFAULT_MARGIN_USDT
    hold_elapsed_seconds: float = 0.0
    position_opened_mono: float | None = None
    position_side: ArenaPositionSide = ArenaPositionSide.FLAT
    position_stacks: int = 0
    entry_price: float | None = None
    entry_notional: float = 0.0
    peak_pnl: float = 0.0
    fees_paid: float = 0.0
    trade_count: int = 0
    last_price: float = 0.0
    last_flow: float = 0.0
    dimensions: ArenaMarketDimensions = field(
        default_factory=lambda: ArenaMarketDimensions(
            trend="FLAT", volatility="LOW", condition="NORMAL", regime="RANGE", pressure="LOW"
        )
    )
    overdrive_used: bool = False
    overdrive_until: float = 0.0
    aegis_used: bool = False
    aegis_until: float = 0.0
    flip_used: bool = False
    lock_used: bool = False
    trailing_lock_armed: bool = False
    trailing_peak_pnl: float | None = None
    trailing_floor_pnl: float | None = None
    history: list[ArenaTickPoint] = field(default_factory=list)
    last_bar_ts_ns: int | None = None
    last_tick_sec: int | None = None
    mfe_roe_pct: float = 0.0
    mae_roe_pct: float = 0.0
    last_actor: str = "HUMAN"
    policy_version_at_entry: int = 1
    events: list[ArenaEventItem] = field(default_factory=list)
    settled_in_stats: bool = False


AGENT_INDICATOR_PALETTE = (
    "#38bdf8",
    "#f472b6",
    "#a78bfa",
    "#f5b942",
    "#2dd4bf",
    "#fb7185",
    "#c6ff2e",
    "#fb923c",
)
AGENT_INDICATOR_MAX_SERIES = 12
AGENT_INDICATOR_MAX_POINTS = 120
AGENT_INDICATOR_TTL_SECONDS = 60.0


@dataclass
class _AgentIndicatorBuffer:
    name: str
    actor: str
    color: str
    overlay: bool
    updated_mono: float
    points: list[ArenaAgentIndicatorPoint] = field(default_factory=list)


class PerpetualArenaEngine:
    """Server-authoritative 1-minute · 10 USDT · 50x perpetual trading round engine."""

    def __init__(self, *, monotonic_clock=None) -> None:
        self._mono = monotonic_clock or time.monotonic
        self._lock = threading.Lock()
        self._rounds: dict[UUID, _ArenaRoundRecord] = {}
        self._active_round_by_user: dict[UUID, UUID] = {}
        self._policy_by_user: dict[UUID, ArenaAgentPolicy] = {}
        self._attribution_by_user: dict[UUID, list[ArenaRoundAttribution]] = {}
        self._stats_by_user: dict[UUID, _PlayerStatsRecord] = {}
        self._agent_indicators_by_user: dict[UUID, dict[str, _AgentIndicatorBuffer]] = {}
        self._triggers_by_user: dict[UUID, ArenaConditionalTriggers] = {}
        self._trigger_last_fired_mono: dict[UUID, float] = {}
        self._trigger_last_close_mono: dict[UUID, float] = {}
        self._trigger_prev_side: dict[UUID, str] = {}
        self._evaluating_triggers_users: set[UUID] = set()

    def get_stats(self, user_id: UUID) -> ArenaPlayerStats:
        with self._lock:
            rec = self._stats_by_user.get(user_id) or _PlayerStatsRecord()
            return self._to_stats(rec)

    def start_round(
        self,
        *,
        user_id: UUID,
        symbol: str,
        market_provider: Any,
        initial_margin: float = DEFAULT_MARGIN_USDT,
        base_leverage: int = DEFAULT_LEVERAGE,
        actor: str | None = None,
    ) -> ArenaRoundSnapshot:
        normalized_symbol = symbol.strip().upper()
        margin = float(initial_margin) if float(initial_margin) in ALLOWED_MARGINS else DEFAULT_MARGIN_USDT
        leverage = int(base_leverage) if int(base_leverage) in ALLOWED_LEVERAGES else DEFAULT_LEVERAGE
        price, flow, dims = self._sample_market(market_provider, normalized_symbol)
        now_mono = self._mono()
        now_iso = datetime.now(UTC).isoformat()

        history: list[ArenaTickPoint] = []
        last_bar_ts_ns: int | None = None
        get_recent_candles = getattr(market_provider, "get_recent_candles", None)
        if callable(get_recent_candles):
            try:
                recent = list(get_recent_candles(normalized_symbol, count=300))
                for c in recent:
                    cl = float(c["close"])
                    c_ts_ns = c.get("ts_ns")
                    if c_ts_ns is not None:
                        last_bar_ts_ns = int(c_ts_ns)
                    history.append(
                        ArenaTickPoint(
                            price=cl,
                            open=float(c["open"]),
                            high=float(c["high"]),
                            low=float(c["low"]),
                            close=cl,
                            flow=float(c["flow"]),
                            volume=float(c.get("volume", 0.0)),
                            bid=float(c["bid"]) if c.get("bid") is not None else None,
                            ask=float(c["ask"]) if c.get("ask") is not None else None,
                            bid_qty=float(c["bid_qty"]) if c.get("bid_qty") is not None else None,
                            ask_qty=float(c["ask_qty"]) if c.get("ask_qty") is not None else None,
                            timestamp=str(c.get("timestamp") or now_iso),
                        )
                    )
            except Exception:
                history = []
                last_bar_ts_ns = None
        if not history:
            get_recent_bars = getattr(market_provider, "get_recent_bars", None)
            if callable(get_recent_bars):
                try:
                    prev_p: float | None = None
                    for p_val, fl in get_recent_bars(normalized_symbol, count=300):
                        op = prev_p if prev_p is not None else p_val
                        history.append(
                            ArenaTickPoint(
                                price=p_val,
                                open=op,
                                high=max(op, p_val),
                                low=min(op, p_val),
                                close=p_val,
                                flow=fl,
                                volume=0.0,
                                timestamp=now_iso,
                            )
                        )
                        prev_p = p_val
                except Exception:
                    history = []
        if not history:
            history.append(
                ArenaTickPoint(
                    price=price,
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    flow=flow,
                    volume=0.0,
                    timestamp=now_iso,
                )
            )
        else:
            price = history[-1].price
            flow = history[-1].flow

        with self._lock:
            stats = self._stats_by_user.setdefault(user_id, _PlayerStatsRecord())
            stats.rounds_started = max(stats.rounds_started + 1, stats.rounds_played + 1)
            round_number = stats.rounds_started
            record = _ArenaRoundRecord(
                round_id=uuid4(),
                user_id=user_id,
                round_number=round_number,
                symbol=normalized_symbol,
                started_mono=now_mono,
                clip_margin=margin,
                initial_margin=margin,
                target_profit=margin,
                base_leverage=leverage,
                balance=margin,
                last_price=price,
                last_flow=flow,
                dimensions=dims,
                history=history[-300:],
                last_bar_ts_ns=last_bar_ts_ns,
                last_tick_sec=int(now_mono),
            )
            actor_tag = f"[{actor}] " if actor else ""
            pol = self._policy_by_user.setdefault(user_id, ArenaAgentPolicy())
            record.policy_version_at_entry = pol.policy_version
            if actor:
                record.last_actor = actor
            self._append_event(
                record,
                f"{actor_tag}ROUND #{round_number:02d} READY · {normalized_symbol} · ${margin:.0f} MARGIN · {leverage}x · WAIT ENTRY",
                "cyan",
            )
            self._rounds[record.round_id] = record
            self._active_round_by_user[user_id] = record.round_id
            return self._snapshot(record, stats, now_mono)

    def get_round(self, *, user_id: UUID, round_id: UUID, market_provider: Any) -> ArenaRoundSnapshot:
        with self._lock:
            record = self._get_owned_round(user_id, round_id)
            stats = self._stats_by_user.setdefault(user_id, _PlayerStatsRecord())
            now_mono = self._mono()
            if record.status is ArenaRoundStatus.RUNNING:
                self._tick_locked(record, stats, market_provider, now_mono)
            snap = self._snapshot(record, stats, now_mono)
        return self._maybe_evaluate_triggers(user_id=user_id, snap=snap, market_provider=market_provider)

    def get_active_round(
        self,
        *,
        user_id: UUID,
        market_provider: Any,
        auto_create: bool = False,
    ) -> ArenaRoundSnapshot | None:
        with self._lock:
            active_id = self._active_round_by_user.get(user_id)
            if active_id is not None and active_id in self._rounds:
                record = self._rounds[active_id]
                stats = self._stats_by_user.setdefault(user_id, _PlayerStatsRecord())
                now_mono = self._mono()
                if record.status is ArenaRoundStatus.RUNNING:
                    self._tick_locked(record, stats, market_provider, now_mono)
                snap = self._snapshot(record, stats, now_mono)
                active_snap = snap
            else:
                active_snap = None
        if active_snap is not None:
            return self._maybe_evaluate_triggers(
                user_id=user_id,
                snap=active_snap,
                market_provider=market_provider,
            )
        if auto_create:
            pol = self.get_policy(user_id)
            return self.start_round(
                user_id=user_id,
                symbol=pol.symbol,
                initial_margin=float(pol.initial_margin),
                base_leverage=int(pol.base_leverage),
                market_provider=market_provider,
                actor="AGENT",
            )
        return None

    def get_policy(self, user_id: UUID) -> ArenaAgentPolicy:
        with self._lock:
            return self._policy_by_user.setdefault(user_id, ArenaAgentPolicy()).model_copy(deep=True)

    def update_policy(
        self,
        *,
        user_id: UUID,
        patch: ArenaAgentPolicyPatch,
        actor: str = "S2 · GEMINI",
        reason: str | None = None,
    ) -> ArenaAgentPolicy:
        with self._lock:
            current = self._policy_by_user.setdefault(user_id, ArenaAgentPolicy())
            updates = patch.model_dump(exclude_none=True)
            next_version = current.policy_version + (1 if updates or reason else 0)
            merged = current.model_dump()
            merged.update(updates)
            merged["policy_version"] = next_version
            merged["updated_at"] = datetime.now(UTC).isoformat()
            merged["updated_by"] = actor
            if reason:
                merged["note"] = reason[:200]
            updated = ArenaAgentPolicy(**merged)
            self._policy_by_user[user_id] = updated

            active_id = self._active_round_by_user.get(user_id)
            if active_id is not None and active_id in self._rounds:
                rec = self._rounds[active_id]
                summary_parts = [f"{k}={v}" for k, v in updates.items() if k not in ("symbol",)]
                diff_str = ", ".join(summary_parts[:5]) if summary_parts else f"MODE={updated.mode.value}"
                note_sfx = f" · {reason[:120]}" if reason else ""
                self._append_event(
                    rec,
                    f"[{actor}] POLICY v{updated.policy_version} -> {diff_str}{note_sfx}",
                    "warning",
                )
            return updated.model_copy(deep=True)

    def get_triggers(self, user_id: UUID) -> ArenaConditionalTriggers:
        with self._lock:
            return self._triggers_by_user.setdefault(user_id, ArenaConditionalTriggers()).model_copy(deep=True)

    def set_triggers(
        self,
        *,
        user_id: UUID,
        triggers: ArenaConditionalTriggers,
    ) -> ArenaConditionalTriggers:
        validate_triggers(triggers)
        with self._lock:
            prev = self._triggers_by_user.get(user_id)
            next_version = (prev.version if prev else 0) + 1
            stored = triggers.model_copy(
                update={
                    "version": next_version,
                    "updated_at": datetime.now(UTC).isoformat(),
                    "last_fired_action": prev.last_fired_action if prev else None,
                    "last_fired_at": prev.last_fired_at if prev else None,
                }
            )
            self._triggers_by_user[user_id] = stored
            active_id = self._active_round_by_user.get(user_id)
            if active_id is not None and active_id in self._rounds:
                rec = self._rounds[active_id]
                state_lbl = "ARMED" if stored.enabled else "DISARMED"
                self._append_event(
                    rec,
                    f"[{stored.actor}] TRIGGERS v{stored.version} {state_lbl}"
                    + (f" · {stored.note[:90]}" if stored.note else ""),
                    "warning",
                )
            return stored.model_copy(deep=True)

    def clear_triggers(self, *, user_id: UUID, actor: str = "HUMAN") -> ArenaConditionalTriggers:
        with self._lock:
            prev = self._triggers_by_user.get(user_id)
            next_version = (prev.version if prev else 0) + 1
            cleared = ArenaConditionalTriggers(
                enabled=False,
                actor=actor,
                note="Cleared by operator",
                version=next_version,
                updated_at=datetime.now(UTC).isoformat(),
            )
            self._triggers_by_user[user_id] = cleared
            active_id = self._active_round_by_user.get(user_id)
            if active_id is not None and active_id in self._rounds:
                self._append_event(
                    self._rounds[active_id],
                    f"[{actor}] CONDITIONAL TRIGGERS CLEARED",
                    "info",
                )
            return cleared.model_copy(deep=True)

    def _maybe_evaluate_triggers(
        self,
        *,
        user_id: UUID,
        snap: ArenaRoundSnapshot,
        market_provider: Any,
    ) -> ArenaRoundSnapshot:
        with self._lock:
            triggers = self._triggers_by_user.get(user_id)
            if triggers is None or not triggers.enabled:
                return snap
            if user_id in self._evaluating_triggers_users:
                return snap
            self._evaluating_triggers_users.add(user_id)
            triggers_copy = triggers.model_copy(deep=True)

        try:
            from .arena_features import compute_arena_features

            features = compute_arena_features(snap)
            env, n = build_formula_env(
                snap.history,
                delta_15s=features.delta_15s,
                delta_1s=features.delta_1s,
                vol_15s_bps=features.vol_15s_bps,
                vwap_diff_bps=features.vwap_diff_bps,
                fire_score=features.fire_score,
                roe_pct=features.unrealized_roe_pct,
                remaining_seconds=snap.remaining_seconds,
                position_side=snap.position_side.value,
                stacks=snap.position_stacks,
            )

            # Always evaluate & publish AI indicator formulas to the chart (even in MANUAL mode)
            if triggers_copy.indicator_formulas and n > 0:
                ind_values: dict[str, float] = {}
                for ind_name, ind_expr in triggers_copy.indicator_formulas.items():
                    try:
                        val = eval_formula_latest(ind_expr, env, n)
                    except FormulaSyntaxError:
                        val = None
                    if val is not None:
                        ind_values[ind_name] = val
                if ind_values:
                    ts = snap.history[-1].timestamp if snap.history else None
                    series = self.publish_agent_indicators(
                        user_id=user_id,
                        values=ind_values,
                        actor=triggers_copy.actor,
                        timestamp=ts,
                    )
                    snap = snap.model_copy(update={"agent_indicators": series})

            policy = self.get_policy(user_id)
            if policy.paused or policy.mode is ArenaAgentMode.MANUAL:
                return snap

            now_mono = self._mono()
            side = snap.position_side.value
            prev_side = self._trigger_prev_side.get(user_id, "FLAT")
            if prev_side in ("LONG", "SHORT") and side == "FLAT":
                self._trigger_last_close_mono[user_id] = now_mono
            self._trigger_prev_side[user_id] = side

            last_fired = self._trigger_last_fired_mono.get(user_id, 0.0)

            # Auto-start next round if settled and opted in
            if snap.status is not ArenaRoundStatus.RUNNING:
                if triggers_copy.auto_next_round and (now_mono - last_fired) >= 1.5:
                    self._trigger_last_fired_mono[user_id] = now_mono
                    new_snap = self.start_round(
                        user_id=user_id,
                        symbol=policy.symbol,
                        initial_margin=float(policy.initial_margin),
                        base_leverage=int(policy.base_leverage),
                        market_provider=market_provider,
                        actor=triggers_copy.actor,
                    )
                    with self._lock:
                        cur = self._triggers_by_user.get(user_id)
                        if cur is not None:
                            cur.last_fired_action = "NEXT_ROUND"
                            cur.last_fired_at = datetime.now(UTC).isoformat()
                    return new_snap
                return snap

            if (now_mono - last_fired) < 0.6 or n == 0:
                return snap

            roe = features.unrealized_roe_pct
            ready_skills = {sk.code for sk in snap.skills if sk.status == "READY"}
            chosen_action: ArenaActionType | None = None
            chosen_reason = ""

            if side in ("LONG", "SHORT"):
                if (
                    triggers_copy.overdrive_roe_pct is not None
                    and roe >= triggers_copy.overdrive_roe_pct
                    and "OVERDRIVE" in ready_skills
                ):
                    chosen_action = ArenaActionType.OVERDRIVE
                    chosen_reason = f"Trigger OVERDRIVE @ {roe:+.1f}% >= {triggers_copy.overdrive_roe_pct:+.1f}%"
                elif (
                    triggers_copy.lock_roe_pct is not None
                    and roe >= triggers_copy.lock_roe_pct
                    and "LOCK" in ready_skills
                ):
                    chosen_action = ArenaActionType.LOCK
                    chosen_reason = f"Trigger LOCK @ {roe:+.1f}% >= {triggers_copy.lock_roe_pct:+.1f}%"
                elif (
                    triggers_copy.aegis_roe_pct is not None
                    and roe <= triggers_copy.aegis_roe_pct
                    and "AEGIS" in ready_skills
                ):
                    chosen_action = ArenaActionType.AEGIS
                    chosen_reason = f"Trigger AEGIS @ {roe:+.1f}% <= {triggers_copy.aegis_roe_pct:+.1f}%"
                elif triggers_copy.flip_when and "FLIP" in ready_skills:
                    val = eval_formula_latest(triggers_copy.flip_when, env, n)
                    if val is not None and val != 0.0:
                        chosen_action = ArenaActionType.FLIP
                        chosen_reason = f"Trigger FLIP ({triggers_copy.flip_when[:60]})"
                if chosen_action is None and triggers_copy.close_when:
                    val = eval_formula_latest(triggers_copy.close_when, env, n)
                    if val is not None and val != 0.0:
                        chosen_action = ArenaActionType.CLOSE
                        chosen_reason = f"Trigger CLOSE ({triggers_copy.close_when[:60]})"
                if (
                    chosen_action is None
                    and triggers_copy.tp_roe_pct is not None
                    and roe >= triggers_copy.tp_roe_pct
                ):
                    chosen_action = ArenaActionType.CLOSE
                    chosen_reason = f"Trigger TP @ {roe:+.1f}% >= {triggers_copy.tp_roe_pct:+.1f}%"
                elif (
                    chosen_action is None
                    and triggers_copy.sl_roe_pct is not None
                    and roe <= triggers_copy.sl_roe_pct
                ):
                    chosen_action = ArenaActionType.CLOSE
                    chosen_reason = f"Trigger SL @ {roe:+.1f}% <= {triggers_copy.sl_roe_pct:+.1f}%"
            else:
                last_close = self._trigger_last_close_mono.get(user_id, 0.0)
                cooldown_ok = (last_close == 0.0) or ((now_mono - last_close) >= triggers_copy.cooldown_sec)
                if snap.remaining_seconds >= triggers_copy.min_remaining_sec and cooldown_ok:
                    if triggers_copy.long_when:
                        val = eval_formula_latest(triggers_copy.long_when, env, n)
                        if val is not None and val != 0.0:
                            chosen_action = ArenaActionType.LONG
                            chosen_reason = f"Trigger LONG ({triggers_copy.long_when[:60]})"
                    if chosen_action is None and triggers_copy.short_when:
                        val = eval_formula_latest(triggers_copy.short_when, env, n)
                        if val is not None and val != 0.0:
                            chosen_action = ArenaActionType.SHORT
                            chosen_reason = f"Trigger SHORT ({triggers_copy.short_when[:60]})"

            if chosen_action is None:
                return snap

            self._trigger_last_fired_mono[user_id] = now_mono
            updated_snap = self.execute_action(
                user_id=user_id,
                round_id=snap.round_id,
                action_type=chosen_action,
                market_provider=market_provider,
                actor=triggers_copy.actor,
                reason=chosen_reason,
            )
            with self._lock:
                cur = self._triggers_by_user.get(user_id)
                if cur is not None:
                    cur.last_fired_action = chosen_action.value
                    cur.last_fired_at = datetime.now(UTC).isoformat()
            return updated_snap
        except Exception:
            return snap
        finally:
            with self._lock:
                self._evaluating_triggers_users.discard(user_id)

    def get_recent_attributions(self, user_id: UUID, limit: int = 15) -> list[ArenaRoundAttribution]:
        with self._lock:
            items = self._attribution_by_user.get(user_id, [])
            return list(items[: max(1, limit)])

    def publish_agent_indicators(
        self,
        *,
        user_id: UUID,
        values: dict[str, float],
        actor: str = "CUSTOM AGENT",
        meta: dict[str, dict[str, Any]] | None = None,
        timestamp: str | None = None,
    ) -> list[ArenaAgentIndicatorSeries]:
        import math

        now_mono = self._mono()
        ts_iso = timestamp or datetime.now(UTC).isoformat()
        clean_actor = str(actor or "CUSTOM AGENT").strip()[:40] or "CUSTOM AGENT"
        meta_map = meta if isinstance(meta, dict) else {}

        with self._lock:
            bucket = self._agent_indicators_by_user.setdefault(user_id, {})
            expired = [
                k
                for k, buf in bucket.items()
                if (now_mono - buf.updated_mono) > AGENT_INDICATOR_TTL_SECONDS
            ]
            for k in expired:
                bucket.pop(k, None)

            ref_price = 0.0
            active_id = self._active_round_by_user.get(user_id)
            if active_id is not None and active_id in self._rounds:
                ref_price = self._rounds[active_id].last_price

            for raw_name, raw_val in list(values.items())[:AGENT_INDICATOR_MAX_SERIES]:
                name = str(raw_name).strip()[:32]
                if not name:
                    continue
                try:
                    val = float(raw_val)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(val):
                    continue

                m = meta_map.get(raw_name) or meta_map.get(name) or {}
                explicit_color = str(m.get("color", "")).strip() if isinstance(m, dict) else ""
                explicit_overlay = m.get("overlay") if isinstance(m, dict) else None

                if isinstance(explicit_overlay, bool):
                    is_overlay = explicit_overlay
                elif ref_price > 0:
                    is_overlay = (ref_price * 0.5) <= val <= (ref_price * 1.5)
                else:
                    is_overlay = abs(val) > 100.0

                buf = bucket.get(name)
                if buf is None:
                    if len(bucket) >= AGENT_INDICATOR_MAX_SERIES:
                        oldest_key = min(bucket, key=lambda k: bucket[k].updated_mono)
                        bucket.pop(oldest_key, None)
                    color = (
                        explicit_color
                        if explicit_color.startswith("#") and len(explicit_color) in (4, 7)
                        else AGENT_INDICATOR_PALETTE[len(bucket) % len(AGENT_INDICATOR_PALETTE)]
                    )
                    buf = _AgentIndicatorBuffer(
                        name=name,
                        actor=clean_actor,
                        color=color,
                        overlay=is_overlay,
                        updated_mono=now_mono,
                    )
                    bucket[name] = buf
                else:
                    buf.actor = clean_actor
                    buf.updated_mono = now_mono
                    buf.overlay = is_overlay
                    if explicit_color.startswith("#") and len(explicit_color) in (4, 7):
                        buf.color = explicit_color

                pt = ArenaAgentIndicatorPoint(timestamp=ts_iso, value=round(val, 6))
                if buf.points and buf.points[-1].timestamp == ts_iso:
                    buf.points[-1] = pt
                else:
                    buf.points.append(pt)
                if len(buf.points) > AGENT_INDICATOR_MAX_POINTS:
                    buf.points = buf.points[-AGENT_INDICATOR_MAX_POINTS:]

            return self._build_agent_indicators_locked(user_id, now_mono)

    def _build_agent_indicators_locked(
        self,
        user_id: UUID,
        now_mono: float,
    ) -> list[ArenaAgentIndicatorSeries]:
        bucket = self._agent_indicators_by_user.get(user_id)
        if not bucket:
            return []
        out: list[ArenaAgentIndicatorSeries] = []
        expired: list[str] = []
        for k, buf in bucket.items():
            if (now_mono - buf.updated_mono) > AGENT_INDICATOR_TTL_SECONDS or not buf.points:
                expired.append(k)
                continue
            out.append(
                ArenaAgentIndicatorSeries(
                    name=buf.name,
                    actor=buf.actor,
                    color=buf.color,
                    overlay=buf.overlay,
                    latest=buf.points[-1].value,
                    points=list(buf.points),
                )
            )
        for k in expired:
            bucket.pop(k, None)
        return out

    def execute_action(
        self,
        *,
        user_id: UUID,
        round_id: UUID,
        action_type: ArenaActionType,
        market_provider: Any,
        actor: str | None = None,
        confidence: float | None = None,
        reason: str | None = None,
        ref_price: float | None = None,
        max_slippage_bps: float | None = None,
    ) -> ArenaRoundSnapshot:
        with self._lock:
            record = self._get_owned_round(user_id, round_id)
            stats = self._stats_by_user.setdefault(user_id, _PlayerStatsRecord())
            pol = self._policy_by_user.setdefault(user_id, ArenaAgentPolicy())
            now_mono = self._mono()

            if actor and actor.upper() != "HUMAN" and pol.paused:
                raise ArenaAgentPausedError("Agent execution is paused by operator.")

            if record.status is ArenaRoundStatus.RUNNING:
                self._tick_locked(record, stats, market_provider, now_mono)
            if record.status is not ArenaRoundStatus.RUNNING:
                raise ArenaRoundFinishedError("Round has already settled.")

            price = record.last_price
            if (
                ref_price is not None
                and ref_price > 0
                and max_slippage_bps is not None
                and action_type in (ArenaActionType.LONG, ArenaActionType.SHORT)
            ):
                adverse_diff = (price - ref_price) if action_type is ArenaActionType.LONG else (ref_price - price)
                adverse_bps = (adverse_diff / ref_price) * 10000.0
                if adverse_bps > max_slippage_bps:
                    self._append_event(
                        record,
                        f"[{actor or 'AGENT'} SLIPPAGE GUARD] REJECTED {action_type.value} ({adverse_bps:.1f}bp > {max_slippage_bps:.1f}bp)",
                        "warning",
                    )
                    raise ArenaSlippageExceededError(
                        f"Adverse slippage {adverse_bps:.2f} bps exceeded max_slippage_bps {max_slippage_bps:.2f}."
                    )

            actor_label = ""
            if actor:
                record.last_actor = actor
                record.policy_version_at_entry = pol.policy_version
                conf_txt = f" {confidence * 100:.0f}%" if confidence is not None else ""
                actor_label = f"[{actor}{conf_txt}] "
            reason_sfx = f" · {reason[:110]}" if reason else ""

            if action_type is ArenaActionType.LONG:
                self._enter_direction(record, ArenaPositionSide.LONG, price, now_mono, prefix=actor_label, suffix=reason_sfx)
            elif action_type is ArenaActionType.SHORT:
                self._enter_direction(record, ArenaPositionSide.SHORT, price, now_mono, prefix=actor_label, suffix=reason_sfx)
            elif action_type is ArenaActionType.CLOSE:
                if record.position_side is not ArenaPositionSide.FLAT:
                    close_tag = f"{actor_label}CLOSE" if actor else "MANUAL CLOSE"
                    pre_margin = record.initial_margin
                    pre_lev = record.base_leverage
                    pre_trades = record.trade_count
                    pre_mfe = record.mfe_roe_pct
                    pre_mae = record.mae_roe_pct
                    self._close_position(record, price, now_mono, reason=close_tag, suffix=reason_sfx)
                    realized_net = round(record.balance - pre_margin, 4)
                    roe_pct = round((realized_net / pre_margin) * 100.0, 2) if pre_margin > 0 else 0.0
                    self._record_attribution_locked(
                        user_id=user_id,
                        round_number=record.round_number,
                        symbol=record.symbol,
                        outcome="WIN" if realized_net >= 0.0 else "LOSS",
                        end_reason="AGENT_CLOSE" if actor else "MANUAL_CLOSE",
                        initial_margin=pre_margin,
                        base_leverage=pre_lev,
                        net_pnl=round(realized_net, 2),
                        net_roe_pct=roe_pct,
                        mfe_roe_pct=round(max(pre_mfe, roe_pct), 2),
                        mae_roe_pct=round(min(pre_mae, roe_pct), 2),
                        trade_count=pre_trades,
                        hold_seconds=round(record.hold_elapsed_seconds, 1),
                        actor=record.last_actor,
                        policy_version=record.policy_version_at_entry,
                    )
                    stats.rounds_played += 1
                    stats.cumulative_pnl = round(stats.cumulative_pnl + realized_net, 2)
                    stats.cumulative_fees = round(stats.cumulative_fees + record.fees_paid, 2)
                    if realized_net >= 0.0:
                        stats.wins += 1
                        stats.win_streak += 1
                    else:
                        stats.losses += 1
                        stats.win_streak = 0
                    record.round_number += 1
                    record.initial_margin = record.clip_margin
                    record.target_profit = record.clip_margin
                    record.balance = record.clip_margin
                    record.peak_pnl = 0.0
                    record.mfe_roe_pct = 0.0
                    record.mae_roe_pct = 0.0
                    record.fees_paid = 0.0
                    record.trade_count = 0
                    record.hold_elapsed_seconds = 0.0
                    record.position_opened_mono = None
                    record.overdrive_used = False
                    record.overdrive_until = 0.0
                    record.aegis_used = False
                    record.aegis_until = 0.0
                    record.flip_used = False
                    record.lock_used = False
                    record.trailing_lock_armed = False
                    record.trailing_peak_pnl = None
                    record.trailing_floor_pnl = None
            elif action_type is ArenaActionType.OVERDRIVE:
                if not record.overdrive_used:
                    record.overdrive_used = True
                    record.overdrive_until = now_mono + OVERDRIVE_DURATION_SECONDS
                    if record.position_side is not ArenaPositionSide.FLAT:
                        # Extend remaining hold clock by up to +12s (clamped to 60s max) without amplifying downside leverage
                        active_span = max(0.0, now_mono - record.position_opened_mono) if record.position_opened_mono is not None else 0.0
                        total_elapsed = max(0.0, (record.hold_elapsed_seconds + active_span) - OVERDRIVE_HOLD_EXTENSION_SECONDS)
                        record.hold_elapsed_seconds = total_elapsed
                        if record.position_opened_mono is not None:
                            record.position_opened_mono = now_mono
                    boosted_lev = min(MAX_EXCHANGE_LEVERAGE, record.base_leverage * 2)
                    od_msg = (
                        f"OVERDRIVE SURGE · {boosted_lev}x UPSIDE BOOST +12s HOLD (10s)"
                        if record.base_leverage < MAX_EXCHANGE_LEVERAGE
                        else f"OVERDRIVE CRIT · {MAX_EXCHANGE_LEVERAGE}x + 1.5x UPSIDE SURGE +12s (10s)"
                    )
                    self._append_event(record, f"{actor_label}{od_msg}{reason_sfx}", "warning")
            elif action_type is ArenaActionType.AEGIS:
                if not record.aegis_used:
                    record.aegis_used = True
                    record.aegis_until = now_mono + AEGIS_DURATION_SECONDS
                    if record.position_side is not ArenaPositionSide.FLAT and self._remaining_hold_seconds(record, now_mono) < 12.0:
                        active_span = max(0.0, now_mono - record.position_opened_mono) if record.position_opened_mono is not None else 0.0
                        record.hold_elapsed_seconds = max(0.0, (record.hold_elapsed_seconds + active_span) - AEGIS_HOLD_GRACE_SECONDS)
                        if record.position_opened_mono is not None:
                            record.position_opened_mono = now_mono
                    self._append_event(record, f"{actor_label}AEGIS BUNKER ACTIVE · -65% DD SHIELD / LIQ IMMUNE (8s){reason_sfx}", "cyan")
            elif action_type is ArenaActionType.FLIP:
                if not record.flip_used:
                    record.flip_used = True
                    if record.position_side is ArenaPositionSide.LONG:
                        target = ArenaPositionSide.SHORT
                    elif record.position_side is ArenaPositionSide.SHORT:
                        target = ArenaPositionSide.LONG
                    else:
                        target = ArenaPositionSide.LONG if record.last_flow >= 0 else ArenaPositionSide.SHORT
                    record.trailing_lock_armed = False
                    record.trailing_peak_pnl = None
                    record.trailing_floor_pnl = None
                    self._enter_direction(
                        record,
                        target,
                        price,
                        now_mono,
                        prefix=f"{actor_label}FLIP 1.2x -> ",
                        suffix=reason_sfx,
                        notional_mult=FLIP_COUNTER_BOOST,
                    )
            elif action_type is ArenaActionType.LOCK:
                if not record.lock_used:
                    record.lock_used = True
                    record.trailing_lock_armed = True
                    cur_upnl = self._compute_unrealized_pnl(record, price, now_mono)
                    record.trailing_peak_pnl = max(0.0, cur_upnl)
                    _, fee_rate = resolve_fee_group(record.symbol)
                    est_round_fee = record.entry_notional * fee_rate * 2.0
                    min_lock_floor = max(record.initial_margin * 0.015, round(est_round_fee * 1.25, 4))
                    if cur_upnl >= max(record.initial_margin * 0.02, min_lock_floor):
                        record.trailing_floor_pnl = max(min_lock_floor, cur_upnl * LOCK_INSTANT_FLOOR_FRAC)
                        floor_txt = f"FLOOR +${record.trailing_floor_pnl:.2f} · "
                    else:
                        record.trailing_floor_pnl = None
                        floor_txt = ""
                    self._append_event(
                        record,
                        f"{actor_label}RATCHET LOCK ARMED · {floor_txt}TIGHT 25% TRAIL{reason_sfx}",
                        "protocol",
                    )

            self._evaluate_settlement(record, stats, now_mono)
            return self._snapshot(record, stats, now_mono)

    def _get_owned_round(self, user_id: UUID, round_id: UUID) -> _ArenaRoundRecord:
        record = self._rounds.get(round_id)
        if record is None or record.user_id != user_id:
            raise ArenaRoundNotFoundError("Arena round not found.")
        return record

    def _sample_market(self, market_provider: Any, symbol: str) -> tuple[float, float, ArenaMarketDimensions]:
        price, flow = 1500.0, 0.0
        dims = ArenaMarketDimensions(trend="FLAT", volatility="LOW", condition="NORMAL", regime="RANGE", pressure="LOW")
        if market_provider is None:
            return price, flow, dims
        get_ticker = getattr(market_provider, "get_ticker", None)
        if callable(get_ticker):
            td = getattr(get_ticker(symbol), "data", None)
            if td is not None:
                price = float(td.price)
        get_flow = getattr(market_provider, "get_flow", None)
        if callable(get_flow):
            fd = getattr(get_flow(symbol), "data", None)
            if fd is not None:
                flow = float(fd.flow)
        get_state = getattr(market_provider, "get_market_state", None)
        if callable(get_state):
            try:
                ms = get_state(symbol)
                if ms is not None:
                    dims = ArenaMarketDimensions(
                        trend=str(ms.trend.value),
                        volatility=str(ms.volatility.value),
                        condition=str(ms.condition.value),
                        regime=str(ms.regime.value),
                        pressure=str(ms.pressure.value),
                    )
            except Exception:
                pass
        return price, flow, dims

    def _effective_leverage(self, record: _ArenaRoundRecord, now_mono: float) -> int:
        if now_mono < record.overdrive_until:
            return min(MAX_EXCHANGE_LEVERAGE, record.base_leverage * 2)
        return min(MAX_EXCHANGE_LEVERAGE, record.base_leverage)

    def _remaining_hold_seconds(self, record: _ArenaRoundRecord, now_mono: float) -> float:
        if record.finished_remaining_seconds is not None:
            return record.finished_remaining_seconds
        active_span = 0.0
        if record.position_side is not ArenaPositionSide.FLAT and record.position_opened_mono is not None:
            active_span = max(0.0, now_mono - record.position_opened_mono)
        return max(0.0, MAX_HOLD_SECONDS - (record.hold_elapsed_seconds + active_span))

    def _compute_unrealized_pnl(self, record: _ArenaRoundRecord, mark_price: float, now_mono: float) -> float:
        if record.position_side is ArenaPositionSide.FLAT or record.entry_price is None or record.entry_price <= 0:
            return 0.0
        direction = 1.0 if record.position_side is ArenaPositionSide.LONG else -1.0
        pnl = record.entry_notional * (((mark_price - record.entry_price) / record.entry_price) * direction)
        if now_mono < record.overdrive_until and pnl > 0.0:
            boosted_lev = min(MAX_EXCHANGE_LEVERAGE, record.base_leverage * 2)
            upside_mult = (
                (boosted_lev / max(1, record.base_leverage))
                if record.base_leverage < MAX_EXCHANGE_LEVERAGE
                else OVERDRIVE_200X_GAIN_MULT
            )
            pnl *= upside_mult
        if now_mono < record.aegis_until and pnl < 0.0:
            pnl *= AEGIS_LOSS_MULT
        return pnl

    def _enter_direction(self, record: _ArenaRoundRecord, side: ArenaPositionSide, price: float, now_mono: float, *, prefix: str = "", suffix: str = "", notional_mult: float = 1.0) -> None:
        lev = record.base_leverage
        disp_lev = self._effective_leverage(record, now_mono)
        tone = "long" if side is ArenaPositionSide.LONG else "short"

        # Same-direction shot -> Combo Pyramid Add-On + refresh 60s hold timer
        if record.position_side is side and record.entry_price is not None and record.entry_notional > 0:
            record.hold_elapsed_seconds = 0.0
            record.position_opened_mono = now_mono
            if record.position_stacks < MAX_COMBO_STACKS:
                add_margin = record.clip_margin
                add_notional = max(0.01, add_margin) * lev
                old_qty = record.entry_notional / record.entry_price
                add_qty = add_notional / price
                new_notional = record.entry_notional + add_notional
                new_entry = new_notional / (old_qty + add_qty)
                add_fee = self._charge_taker_fee(record, add_notional)
                record.initial_margin = round(record.initial_margin + add_margin, 2)
                record.target_profit = round(record.target_profit + add_margin, 2)
                record.balance = max(0.0, round(record.balance + add_margin - add_fee, 4))
                record.entry_notional = new_notional
                record.entry_price = new_entry
                record.position_stacks += 1
                record.trade_count += 1
                self._append_event(
                    record,
                    f"{prefix}COMBO x{record.position_stacks} · +${add_margin:.0f} {side.value} {lev}x @ ${price:,.2f} (TOTAL ${record.initial_margin:.0f} · AVG ${new_entry:,.2f} · FEE -${add_fee:.2f}){suffix}",
                    tone,
                )
            else:
                self._append_event(
                    record,
                    f"MAX COMBO x{MAX_COMBO_STACKS} · HOLD TIMER RESET 60.0s",
                    tone,
                )
            return

        if record.position_side is not ArenaPositionSide.FLAT:
            self._close_position(record, price, now_mono, reason="REVERSE")
        open_notional = max(0.01, record.balance) * lev * max(0.1, notional_mult)
        open_fee = self._charge_taker_fee(record, open_notional)
        record.balance = max(0.0, round(record.balance - open_fee, 4))
        record.position_side = side
        record.position_stacks = 1
        record.entry_price = price
        record.entry_notional = open_notional
        record.hold_elapsed_seconds = 0.0
        record.position_opened_mono = now_mono
        record.trade_count += 1
        if record.trailing_lock_armed:
            record.trailing_peak_pnl = 0.0
        self._append_event(record, f"{prefix}SNIPED {side.value} {disp_lev}x @ ${price:,.2f} (${record.entry_notional:,.0f} · FEE -${open_fee:.2f}){suffix}", tone)

    def _reanchor_notional(self, record: _ArenaRoundRecord, price: float, now_mono: float) -> None:
        upnl = self._compute_unrealized_pnl(record, price, now_mono)
        record.balance = max(0.0, record.balance + upnl)
        record.entry_price = price
        record.entry_notional = max(0.01, record.balance) * self._effective_leverage(record, now_mono)

    def _charge_taker_fee(self, record: _ArenaRoundRecord, notional: float) -> float:
        _, fee_rate = resolve_fee_group(record.symbol)
        fee = round(max(0.0, notional) * fee_rate, 4)
        record.fees_paid = round(record.fees_paid + fee, 4)
        return fee

    def _close_position(self, record: _ArenaRoundRecord, price: float, now_mono: float, *, reason: str, suffix: str = "") -> None:
        if record.position_side is ArenaPositionSide.FLAT:
            return
        upnl = self._compute_unrealized_pnl(record, price, now_mono)
        old_side = record.position_side.value
        exit_notional = (
            record.entry_notional * (price / record.entry_price)
            if record.entry_price is not None and record.entry_price > 0
            else record.entry_notional
        )
        close_fee = self._charge_taker_fee(record, exit_notional)
        net_close = upnl - close_fee
        record.balance = max(0.0, round(record.balance + net_close, 4))
        if record.position_opened_mono is not None:
            record.hold_elapsed_seconds += max(0.0, now_mono - record.position_opened_mono)
            record.position_opened_mono = None
        record.position_side = ArenaPositionSide.FLAT
        record.position_stacks = 0
        record.entry_price = None
        record.entry_notional = 0.0
        record.trailing_lock_armed = False
        record.trailing_peak_pnl = None
        record.trailing_floor_pnl = None
        sign = "+" if net_close >= 0 else ""
        self._append_event(record, f"{reason} {old_side} @ ${price:,.2f} · LOCKED {sign}${net_close:.2f} (FEE -${close_fee:.2f}){suffix}", "long" if net_close >= 0 else "short")

    def _tick_locked(self, record: _ArenaRoundRecord, stats: _PlayerStatsRecord, market_provider: Any, now_mono: float) -> None:
        price, flow, dims = self._sample_market(market_provider, record.symbol)
        record.last_price = price
        record.last_flow = flow
        record.dimensions = dims
        now_iso = datetime.now(UTC).isoformat()
        candle = None
        get_latest_candle = getattr(market_provider, "get_latest_candle", None)
        if callable(get_latest_candle):
            try:
                candle = get_latest_candle(record.symbol)
            except Exception:
                candle = None
        tick_sec = int(now_mono)
        def _candle_to_point(c: dict[str, Any]) -> ArenaTickPoint:
            c_close = float(c["close"])
            return ArenaTickPoint(
                price=c_close,
                open=float(c["open"]),
                high=float(c["high"]),
                low=float(c["low"]),
                close=c_close,
                flow=float(c["flow"]),
                volume=float(c.get("volume", 0.0)),
                bid=float(c["bid"]) if c.get("bid") is not None else None,
                ask=float(c["ask"]) if c.get("ask") is not None else None,
                bid_qty=float(c["bid_qty"]) if c.get("bid_qty") is not None else None,
                ask_qty=float(c["ask_qty"]) if c.get("ask_qty") is not None else None,
                timestamp=str(c.get("timestamp") or now_iso),
            )

        if candle is not None:
            bar_ts_ns_raw = candle.get("ts_ns")
            bar_ts_ns = int(bar_ts_ns_raw) if bar_ts_ns_raw is not None else None
            point = _candle_to_point(candle)
            if bar_ts_ns is not None and record.history and record.last_bar_ts_ns == bar_ts_ns:
                record.history[-1] = point
            else:
                synced_from_recent = False
                get_recent_candles = getattr(market_provider, "get_recent_candles", None)
                if (
                    callable(get_recent_candles)
                    and bar_ts_ns is not None
                    and record.last_bar_ts_ns is not None
                    and bar_ts_ns > record.last_bar_ts_ns
                ):
                    gap_sec = max(1, int((bar_ts_ns - record.last_bar_ts_ns) // 1_000_000_000))
                    fetch_count = 300 if gap_sec > 60 else min(300, gap_sec + 3)
                    try:
                        recent = list(get_recent_candles(record.symbol, count=fetch_count))
                    except Exception:
                        recent = []
                    recent_with_ts = [
                        (int(c["ts_ns"]), c)
                        for c in recent
                        if isinstance(c, dict) and c.get("ts_ns") is not None
                    ]
                    if recent_with_ts and recent_with_ts[-1][0] >= bar_ts_ns:
                        if gap_sec > 60:
                            # After a long pause / background tab sleep, snap cleanly to the
                            # continuous recent 1s window instead of gluing stale bars to live ticks.
                            record.history = [_candle_to_point(c) for _, c in recent_with_ts[-300:]]
                        else:
                            # Finalize the previous 1s bar (which may have updated after last poll)
                            # and backfill every intermediate second so bars never have gaps.
                            for c_ts_ns, c in recent_with_ts:
                                if c_ts_ns == record.last_bar_ts_ns and record.history:
                                    record.history[-1] = _candle_to_point(c)
                                elif c_ts_ns > record.last_bar_ts_ns:
                                    record.history.append(_candle_to_point(c))
                        record.last_bar_ts_ns = recent_with_ts[-1][0]
                        record.last_tick_sec = tick_sec
                        synced_from_recent = True
                if not synced_from_recent:
                    record.history.append(point)
                    record.last_bar_ts_ns = bar_ts_ns
                    record.last_tick_sec = tick_sec
        else:
            if record.history and record.last_tick_sec == tick_sec:
                prev = record.history[-1]
                record.history[-1] = ArenaTickPoint(
                    price=price,
                    open=prev.open,
                    high=max(prev.high, price),
                    low=min(prev.low, price),
                    close=price,
                    flow=flow,
                    volume=prev.volume,
                    timestamp=prev.timestamp,
                )
            else:
                prev_close = record.history[-1].close if record.history else price
                record.history.append(
                    ArenaTickPoint(
                        price=price,
                        open=prev_close,
                        high=max(prev_close, price),
                        low=min(prev_close, price),
                        close=price,
                        flow=flow,
                        volume=0.0,
                        timestamp=now_iso,
                    )
                )
                record.last_tick_sec = tick_sec
        if len(record.history) > 300:
            record.history = record.history[-300:]

        if record.trailing_lock_armed and record.position_side is not ArenaPositionSide.FLAT:
            upnl = self._compute_unrealized_pnl(record, price, now_mono)
            peak = max(record.trailing_peak_pnl or 0.0, upnl)
            record.trailing_peak_pnl = peak
            min_profit = record.initial_margin * TRAILING_MIN_PROFIT_RATIO
            dyn_pullback = min(
                record.initial_margin * TRAILING_PULLBACK_MAX_RATIO,
                max(record.initial_margin * TRAILING_PULLBACK_MIN_RATIO, peak * TRAILING_PEAK_GIVEBACK_FRAC),
            )
            floor_hit = record.trailing_floor_pnl is not None and upnl <= record.trailing_floor_pnl
            ratchet_hit = peak >= min_profit and (peak - upnl) >= dyn_pullback
            if floor_hit or ratchet_hit:
                self._close_position(record, price, now_mono, reason="RATCHET LOCK")

        self._evaluate_settlement(record, stats, now_mono)

    def _evaluate_settlement(self, record: _ArenaRoundRecord, stats: _PlayerStatsRecord, now_mono: float) -> None:
        if record.status is not ArenaRoundStatus.RUNNING:
            return
        upnl = self._compute_unrealized_pnl(record, record.last_price, now_mono)
        equity = record.balance + upnl
        net_pnl = equity - record.initial_margin
        if net_pnl > record.peak_pnl:
            record.peak_pnl = net_pnl
        if record.position_side is not ArenaPositionSide.FLAT and record.initial_margin > 0:
            roe_now = (net_pnl / record.initial_margin) * 100.0
            if roe_now > record.mfe_roe_pct:
                record.mfe_roe_pct = roe_now
            if roe_now < record.mae_roe_pct:
                record.mae_roe_pct = roe_now

        remaining = self._remaining_hold_seconds(record, now_mono)
        aegis_active = now_mono < record.aegis_until
        target_equity = record.initial_margin + record.target_profit

        if equity >= target_equity:
            if record.position_side is not ArenaPositionSide.FLAT:
                self._close_position(record, record.last_price, now_mono, reason="TARGET HIT")
            self._finalize(record, stats, ArenaRoundStatus.WIN, ArenaEndReason.TARGET_HIT, remaining)
            return

        if equity <= 0.0 and not aegis_active:
            if record.position_opened_mono is not None:
                record.hold_elapsed_seconds += max(0.0, now_mono - record.position_opened_mono)
                record.position_opened_mono = None
            record.balance = 0.0
            record.position_side = ArenaPositionSide.FLAT
            record.entry_price = None
            record.entry_notional = 0.0
            self._finalize(record, stats, ArenaRoundStatus.LOSS, ArenaEndReason.LIQUIDATED, remaining)
            return

        if remaining <= 0.0:
            if record.position_side is not ArenaPositionSide.FLAT:
                self._close_position(record, record.last_price, now_mono, reason="MAX HOLD 60s")
            outcome = ArenaRoundStatus.WIN if (record.balance - record.initial_margin) > 0.0 else ArenaRoundStatus.LOSS
            self._finalize(record, stats, outcome, ArenaEndReason.TIME_UP, 0.0)

    def _finalize(self, record: _ArenaRoundRecord, stats: _PlayerStatsRecord, status: ArenaRoundStatus, reason: ArenaEndReason, remaining: float) -> None:
        record.status = status
        record.end_reason = reason
        record.finished_remaining_seconds = round(remaining, 1)
        net_pnl = record.balance - record.initial_margin
        sign = "+" if net_pnl >= 0 else ""
        self._append_event(
            record,
            f"ROUND #{record.round_number:02d} {status.value} ({reason.value}) · NET {sign}${net_pnl:.2f}",
            "long" if status is ArenaRoundStatus.WIN else "short",
        )
        if not record.settled_in_stats:
            record.settled_in_stats = True
            roe_final = round((net_pnl / record.initial_margin) * 100.0, 2) if record.initial_margin > 0 else 0.0
            self._record_attribution_locked(
                user_id=record.user_id,
                round_number=record.round_number,
                symbol=record.symbol,
                outcome=status.value,
                end_reason=reason.value,
                initial_margin=record.initial_margin,
                base_leverage=record.base_leverage,
                net_pnl=round(net_pnl, 2),
                net_roe_pct=roe_final,
                mfe_roe_pct=round(max(record.mfe_roe_pct, roe_final), 2),
                mae_roe_pct=round(min(record.mae_roe_pct, roe_final), 2),
                trade_count=record.trade_count,
                hold_seconds=round(max(0.0, MAX_HOLD_SECONDS - remaining), 1),
                actor=record.last_actor,
                policy_version=record.policy_version_at_entry,
            )
            stats.rounds_played += 1
            stats.cumulative_pnl = round(stats.cumulative_pnl + net_pnl, 2)
            stats.cumulative_fees = round(stats.cumulative_fees + record.fees_paid, 2)
            if status is ArenaRoundStatus.WIN:
                stats.wins += 1
                stats.win_streak += 1
            else:
                stats.losses += 1
                stats.win_streak = 0


    def _record_attribution_locked(
        self,
        *,
        user_id: UUID,
        round_number: int,
        symbol: str,
        outcome: str,
        end_reason: str,
        initial_margin: float,
        base_leverage: int,
        net_pnl: float,
        net_roe_pct: float,
        mfe_roe_pct: float,
        mae_roe_pct: float,
        trade_count: int,
        hold_seconds: float,
        actor: str,
        policy_version: int,
    ) -> None:
        bucket = self._attribution_by_user.setdefault(user_id, [])
        bucket.insert(
            0,
            ArenaRoundAttribution(
                round_number=round_number,
                symbol=symbol,
                outcome=outcome,
                end_reason=end_reason,
                initial_margin=initial_margin,
                base_leverage=base_leverage,
                net_pnl=net_pnl,
                net_roe_pct=net_roe_pct,
                mfe_roe_pct=mfe_roe_pct,
                mae_roe_pct=mae_roe_pct,
                trade_count=trade_count,
                hold_seconds=hold_seconds,
                actor=actor,
                policy_version=policy_version,
                settled_at=datetime.now(UTC).isoformat(),
            ),
        )
        if len(bucket) > 30:
            del bucket[30:]

    def _append_event(self, record: _ArenaRoundRecord, message: str, tone: str) -> None:
        record.events.append(ArenaEventItem(id=str(uuid4()), timestamp=datetime.now(UTC).isoformat(), message=message, tone=tone))
        if len(record.events) > 25:
            record.events = record.events[-25:]

    def _compute_reference_prices(self, record: _ArenaRoundRecord) -> tuple[float | None, float | None]:
        if record.position_side is ArenaPositionSide.FLAT or record.entry_price is None or record.entry_notional <= 0:
            return None, None
        direction = 1.0 if record.position_side is ArenaPositionSide.LONG else -1.0
        liq_price = max(0.01, record.entry_price * (1.0 + direction * (-record.balance / record.entry_notional)))
        tp_price = max(0.01, record.entry_price * (1.0 + direction * (((record.initial_margin + record.target_profit) - record.balance) / record.entry_notional)))
        return round(liq_price, 4), round(tp_price, 4)

    def _build_skills(self, record: _ArenaRoundRecord, now_mono: float) -> list[ArenaSkillSnapshot]:
        od_rem = max(0.0, record.overdrive_until - now_mono)
        ag_rem = max(0.0, record.aegis_until - now_mono)
        boosted_lev = min(MAX_EXCHANGE_LEVERAGE, record.base_leverage * 2)
        return [
            ArenaSkillSnapshot(
                code="OVERDRIVE",
                name=f"OVERDRIVE // {boosted_lev}x" if record.base_leverage < MAX_EXCHANGE_LEVERAGE else f"OVERDRIVE // {MAX_EXCHANGE_LEVERAGE}x CRIT",
                hotkey="1",
                description=f"10s · {boosted_lev}x SURGE +12s" if record.base_leverage < MAX_EXCHANGE_LEVERAGE else "10s · 1.5x SURGE +12s",
                status=ArenaSkillState.ACTIVE if od_rem > 0 else (ArenaSkillState.USED if record.overdrive_used else ArenaSkillState.READY),
                remaining_seconds=round(od_rem, 1),
            ),
            ArenaSkillSnapshot(
                code="AEGIS",
                name="AEGIS // BUNKER",
                hotkey="2",
                description="8s · -65% DD · NO LIQ",
                status=ArenaSkillState.ACTIVE if ag_rem > 0 else (ArenaSkillState.USED if record.aegis_used else ArenaSkillState.READY),
                remaining_seconds=round(ag_rem, 1),
            ),
            ArenaSkillSnapshot(
                code="FLIP",
                name="FLIP // PIVOT",
                hotkey="3",
                description="1.2x STOP & REVERSE",
                status=ArenaSkillState.USED if record.flip_used else ArenaSkillState.READY,
                remaining_seconds=0.0,
            ),
            ArenaSkillSnapshot(
                code="LOCK",
                name="LOCK // RATCHET",
                hotkey="4",
                description="45% FLOOR · 3% TRAIL",
                status=ArenaSkillState.ACTIVE if record.trailing_lock_armed else (ArenaSkillState.USED if record.lock_used else ArenaSkillState.READY),
                remaining_seconds=0.0,
            ),
        ]

    def _to_stats(self, rec: _PlayerStatsRecord) -> ArenaPlayerStats:
        return ArenaPlayerStats(rounds_played=rec.rounds_played, wins=rec.wins, losses=rec.losses, win_streak=rec.win_streak, cumulative_pnl=round(rec.cumulative_pnl, 2), cumulative_fees=round(rec.cumulative_fees, 2))

    def _snapshot(self, record: _ArenaRoundRecord, stats: _PlayerStatsRecord, now_mono: float) -> ArenaRoundSnapshot:
        upnl = self._compute_unrealized_pnl(record, record.last_price, now_mono) if record.status is ArenaRoundStatus.RUNNING else 0.0
        equity = max(0.0, record.balance + upnl)
        net_pnl = equity - record.initial_margin
        remaining = self._remaining_hold_seconds(record, now_mono)
        timer_active = record.status is ArenaRoundStatus.RUNNING and record.position_side is not ArenaPositionSide.FLAT
        liq_price, tp_price = self._compute_reference_prices(record)
        return ArenaRoundSnapshot(
            round_id=record.round_id,
            round_number=record.round_number,
            symbol=record.symbol,
            status=record.status,
            end_reason=record.end_reason,
            initial_margin=record.initial_margin,
            target_profit=record.target_profit,
            base_leverage=record.base_leverage,
            effective_leverage=self._effective_leverage(record, now_mono),
            duration_seconds=MAX_HOLD_SECONDS,
            remaining_seconds=round(remaining, 1),
            timer_active=timer_active,
            balance=round(record.balance, 2),
            unrealized_pnl=round(upnl, 2),
            equity=round(equity, 2),
            net_pnl=round(net_pnl, 2),
            peak_pnl=round(record.peak_pnl, 2),
            fee_group=resolve_fee_group(record.symbol)[0],
            taker_fee_rate=resolve_fee_group(record.symbol)[1],
            fees_paid=round(record.fees_paid, 2),
            trade_count=record.trade_count,
            position_side=record.position_side,
            position_stacks=record.position_stacks,
            entry_price=round(record.entry_price, 4) if record.entry_price is not None else None,
            liquidation_price=liq_price,
            target_price=tp_price,
            mark_price=round(record.last_price, 4),
            flow=round(record.last_flow, 4),
            market_dimensions=record.dimensions,
            trailing_lock_armed=record.trailing_lock_armed,
            trailing_peak_pnl=round(record.trailing_peak_pnl, 2) if record.trailing_peak_pnl is not None else None,
            skills=self._build_skills(record, now_mono),
            history=list(record.history),
            events=list(reversed(record.events)),
            stats=self._to_stats(stats),
            agent_indicators=self._build_agent_indicators_locked(record.user_id, now_mono),
        )
