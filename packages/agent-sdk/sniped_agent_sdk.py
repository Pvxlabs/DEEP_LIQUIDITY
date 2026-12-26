"""SNIPED Open Agent SDK — Connect custom trading bots & indicators to SNIPED Arena.

Zero internal dependencies beyond `websockets` (and standard library).
Supports:
- Millisecond WebSocket market + orderflow + SMC stream (/api/v1/arena/agent/stream)
- Seamless Manual <-> Agent coexistence (auto-idles when operator switches to MANUAL or pauses)
- Custom Indicator registration (compute_indicators hook + built-in EMA/SMA/RSI/Bollinger/Donchian helpers)
- Full access to SNIPED 4 Tactical Skills: OVERDRIVE, AEGIS, FLIP, LOCK
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    import websockets
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Install websockets first: pip install websockets") from exc


DEFAULT_CONFIG_PATH = Path.home() / ".config" / "sniped" / "agent.json"
DEFAULT_WS_URL = "ws://127.0.0.1:8000/api/v1/arena/agent/stream"


@dataclass(frozen=True)
class Bar:
    open: float
    high: float
    low: float
    close: float
    volume: float
    flow: float
    timestamp: str
    bid: float | None = None
    ask: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None


@dataclass(frozen=True)
class TickContext:
    round_summary: dict[str, Any]
    features: dict[str, Any]
    policy: dict[str, Any]
    bars: list[Bar]
    custom_indicators: dict[str, float] = field(default_factory=dict)
    peak_roe_pct: float | None = None
    seconds_since_last_close: float = 999.0

    @property
    def symbol(self) -> str:
        return str(self.round_summary.get("symbol", "ETH-USDT"))

    @property
    def status(self) -> str:
        return str(self.round_summary.get("status", "RUNNING"))

    @property
    def side(self) -> str:
        return str(self.round_summary.get("position_side", "FLAT"))

    @property
    def stacks(self) -> int:
        return int(self.round_summary.get("position_stacks") or 0)

    @property
    def mark_price(self) -> float:
        return float(self.round_summary.get("mark_price") or self.features.get("mark_price") or 0.0)

    @property
    def roe_pct(self) -> float:
        return float(self.features.get("unrealized_roe_pct", 0.0))

    @property
    def vol_15s_bps(self) -> float:
        return float(self.features.get("vol_15s_bps", 0.0))

    @property
    def delta_15s(self) -> float:
        return float(self.features.get("delta_15s", 0.0))

    @property
    def delta_1s(self) -> float:
        return float(self.features.get("delta_1s", 0.0))

    @property
    def fire_score(self) -> int:
        return int(self.features.get("fire_score", 0))

    @property
    def smc(self) -> dict[str, Any]:
        return self.features.get("smc") or {}

    @property
    def taker_fee_rate(self) -> float:
        return float(self.round_summary.get("taker_fee_rate") or 0.000375)

    @property
    def effective_leverage(self) -> int:
        return int(
            self.round_summary.get("effective_leverage")
            or self.round_summary.get("base_leverage")
            or self.policy.get("base_leverage", 100)
        )

    @property
    def close_fee_roe_pct(self) -> float:
        """ROE % required to cover the exit taker fee (entry fee is already reflected in roe_pct)."""
        return self.effective_leverage * self.taker_fee_rate * 100.0

    def skill_ready(self, code: str) -> bool:
        for sk in self.round_summary.get("skills") or []:
            if sk.get("code") == code and sk.get("status") == "READY":
                return True
        return False


@dataclass(frozen=True)
class ActionDecision:
    """Action returned by a strategy on a tick."""

    action: str  # LONG | SHORT | CLOSE | OVERDRIVE | AEGIS | FLIP | LOCK | NEXT_ROUND
    confidence: float = 0.75
    reason: str = ""
    max_slippage_bps: float = 12.0


# ---------------------------------------------------------------------------
# Built-in Indicator Helpers (for Player / Developer Custom Indicators)
# ---------------------------------------------------------------------------

def sma(values: list[float], period: int) -> float | None:
    if period <= 0 or len(values) < period:
        return None
    return sum(values[-period:]) / period


def ema(values: list[float], period: int) -> float | None:
    if period <= 0 or not values:
        return None
    alpha = 2.0 / (period + 1.0)
    cur = values[0]
    for v in values[1:]:
        cur = alpha * v + (1.0 - alpha) * cur
    return cur


def rsi(values: list[float], period: int = 14) -> float | None:
    if period <= 0 or len(values) < period + 1:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(len(values) - period, len(values)):
        diff = values[i] - values[i - 1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    if losses <= 1e-12:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - (100.0 / (1.0 + rs))


def bollinger(values: list[float], period: int = 20, mult: float = 2.0) -> tuple[float, float, float] | None:
    if period <= 1 or len(values) < period:
        return None
    window = values[-period:]
    mid = sum(window) / period
    var = sum((v - mid) ** 2 for v in window) / period
    std = math.sqrt(var)
    return (mid + mult * std, mid, mid - mult * std)


def donchian(bars: list[Bar], period: int = 20) -> tuple[float, float] | None:
    if period <= 0 or len(bars) < period:
        return None
    window = bars[-period:]
    return (max(b.high for b in window), min(b.low for b in window))


def vwap_zscore(bars: list[Bar], period: int = 60) -> float | None:
    if period <= 2 or len(bars) < period:
        return None
    window = bars[-period:]
    pv = sum(((b.high + b.low + b.close) / 3.0) * max(b.volume, 1e-6) for b in window)
    vv = sum(max(b.volume, 1e-6) for b in window)
    if vv <= 0:
        return None
    vwap = pv / vv
    diffs = [b.close - vwap for b in window]
    std = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    if std <= 1e-9:
        return 0.0
    return (window[-1].close - vwap) / std


# ---------------------------------------------------------------------------
# Strategy Base Class & Live WebSocket Client
# ---------------------------------------------------------------------------

class SnipedStrategy:
    """Subclass this to build any custom SNIPED trading agent."""

    actor_name: str = "CUSTOM AGENT"

    def __init__(self) -> None:
        self._indicator_fns: dict[str, Callable[[list[Bar]], float | None]] = {}
        self._indicator_meta: dict[str, dict[str, Any]] = {}

    def register_indicator(
        self,
        name: str,
        fn: Callable[[list[Bar]], float | None],
        *,
        color: str | None = None,
        overlay: bool | None = None,
    ) -> None:
        """Register a custom indicator computed on every bar and synced live to the SNIPED chart."""
        self._indicator_fns[name] = fn
        meta: dict[str, Any] = {}
        if color:
            meta["color"] = color
        if overlay is not None:
            meta["overlay"] = bool(overlay)
        if meta:
            self._indicator_meta[name] = meta

    def indicator_meta(self) -> dict[str, dict[str, Any]]:
        return dict(self._indicator_meta)

    def compute_indicators(self, bars: list[Bar]) -> dict[str, float]:
        out: dict[str, float] = {}
        for name, fn in self._indicator_fns.items():
            val = fn(bars)
            if val is not None and math.isfinite(val):
                out[name] = float(val)
        return out

    def on_policy(self, policy: dict[str, Any]) -> None:
        """Optional hook called whenever policy updates."""

    def on_tick(self, ctx: TickContext) -> ActionDecision | None:
        raise NotImplementedError("Implement on_tick(self, ctx) -> ActionDecision | None")


def load_credentials(
    *,
    api_key: str | None = None,
    ws_url: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> tuple[str, str]:
    key = api_key or os.getenv("SNIPED_API_KEY", "").strip()
    url = ws_url or os.getenv("SNIPED_WS_URL", "").strip()
    if config_path.exists():
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            if not key:
                key = str(cfg.get("api_key", "")).strip()
            if not url:
                url = str(cfg.get("ws_url", "")).strip()
        except Exception:
            pass
    if not key:
        raise SystemExit(
            "Missing SNIPED API key. Mint one in SNIPED -> MENU -> AI Agent & MCP, "
            "then pass --api-key or set SNIPED_API_KEY."
        )
    return key, (url or DEFAULT_WS_URL)


class SnipedAgentClient:
    """Async WebSocket runner connecting any SnipedStrategy to SNIPED Arena.

    Speaks the live `/api/v1/arena/agent/stream` protocol (`init` / `tick` / `act_result`),
    maintains a rolling 1s bar buffer, and streams custom indicators to the frontend chart.
    """

    def __init__(
        self,
        strategy: SnipedStrategy,
        *,
        api_key: str | None = None,
        ws_url: str | None = None,
        action_cooldown_sec: float = 0.6,
        indicator_sync_interval_sec: float = 0.35,
        reconnect_delay_sec: float = 1.5,
    ) -> None:
        self.strategy = strategy
        self.api_key, self.ws_url = load_credentials(api_key=api_key, ws_url=ws_url)
        self.action_cooldown_sec = action_cooldown_sec
        self.indicator_sync_interval_sec = indicator_sync_interval_sec
        self.reconnect_delay_sec = reconnect_delay_sec
        self._policy: dict[str, Any] = {}
        self._bars: list[Bar] = []
        self._peak_roe: float | None = None
        self._prev_side: str = "FLAT"
        self._last_close_mono: float = 0.0
        self._last_action_mono: float = 0.0
        self._last_ind_sync_mono: float = 0.0

    @staticmethod
    def _parse_bars(raw_bars: list[dict[str, Any]]) -> list[Bar]:
        return [
            Bar(
                open=float(b.get("open", b.get("price", 0.0))),
                high=float(b.get("high", b.get("price", 0.0))),
                low=float(b.get("low", b.get("price", 0.0))),
                close=float(b.get("close", b.get("price", 0.0))),
                volume=float(b.get("volume", 0.0)),
                flow=float(b.get("flow", 0.0)),
                timestamp=str(b.get("timestamp", "")),
                    bid=float(b["bid"]) if b.get("bid") is not None else None,
                    ask=float(b["ask"]) if b.get("ask") is not None else None,
                    bid_qty=float(b["bid_qty"]) if b.get("bid_qty") is not None else None,
                    ask_qty=float(b["ask_qty"]) if b.get("ask_qty") is not None else None,
            )
            for b in raw_bars
        ]

    def _merge_recent_bars(self, recent: list[Bar]) -> None:
        if not recent:
            return
        if not self._bars:
            self._bars = list(recent[-300:])
            return
        for b in recent:
            if self._bars and self._bars[-1].timestamp == b.timestamp:
                self._bars[-1] = b
            else:
                self._bars.append(b)
        if len(self._bars) > 300:
            self._bars = self._bars[-300:]

    async def run_forever(self) -> None:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        while True:
            try:
                print(f"[{self.strategy.actor_name}] Connecting -> {self.ws_url}", flush=True)
                async with websockets.connect(
                    self.ws_url,
                    additional_headers=headers,
                    ping_interval=15,
                    ping_timeout=15,
                    max_size=2_000_000,
                ) as ws:
                    print(f"[{self.strategy.actor_name}] Connected.", flush=True)
                    async for raw in ws:
                        msg = json.loads(raw)
                        await self._handle_message(ws, msg)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(
                    f"[{self.strategy.actor_name}] Reconnecting in {self.reconnect_delay_sec}s ({exc})",
                    flush=True,
                )
                await asyncio.sleep(self.reconnect_delay_sec)

    async def _handle_message(self, ws: Any, msg: dict[str, Any]) -> None:
        mtype = str(msg.get("type") or "").lower()
        if mtype == "policy_updated":
            if msg.get("policy"):
                self._policy = msg["policy"]
                self.strategy.on_policy(self._policy)
            return

        if mtype == "act_result":
            if msg.get("ok"):
                rs = msg.get("round_summary") or {}
                print(
                    f"[{self.strategy.actor_name}] ACK action={msg.get('action')} "
                    f"side={rs.get('position_side')} mark={rs.get('mark_price')}",
                    flush=True,
                )
            else:
                print(
                    f"[{self.strategy.actor_name}] REJECTED action={msg.get('action')}: {msg.get('error')}",
                    flush=True,
                )
            return

        if mtype not in ("init", "tick", "state"):
            return

        if msg.get("policy"):
            prev_ver = self._policy.get("policy_version")
            self._policy = msg["policy"]
            if self._policy.get("policy_version") != prev_ver:
                self.strategy.on_policy(self._policy)

        if mtype == "init":
            rnd = msg.get("round") or {}
            self._bars = self._parse_bars(rnd.get("history") or [])
        elif mtype == "tick":
            rnd = msg.get("round_summary") or {}
            self._merge_recent_bars(self._parse_bars(msg.get("recent_bars") or []))
        else:
            rnd = msg.get("round") or {}
            self._bars = self._parse_bars(msg.get("bars") or [])

        features = msg.get("features") or {}
        now = time.monotonic()

        # Always compute & sync custom indicators to the live chart (even in MANUAL mode!)
        custom_ind = self.strategy.compute_indicators(self._bars)
        if custom_ind and (now - self._last_ind_sync_mono) >= self.indicator_sync_interval_sec:
            self._last_ind_sync_mono = now
            last_ts = self._bars[-1].timestamp if self._bars else None
            await ws.send(
                json.dumps(
                    {
                        "type": "indicators",
                        "actor": self.strategy.actor_name,
                        "values": custom_ind,
                        "meta": self.strategy.indicator_meta(),
                        "timestamp": last_ts,
                        "ack": False,
                    }
                )
            )

        # Respect operator MANUAL mode or paused state so manual trading is never interrupted
        if self._policy.get("paused") or str(self._policy.get("mode", "DUAL")) == "MANUAL":
            return

        if (now - self._last_action_mono) < self.action_cooldown_sec:
            return

        side = str(rnd.get("position_side", "FLAT"))
        roe = float(features.get("unrealized_roe_pct", 0.0))

        if side in ("LONG", "SHORT"):
            self._peak_roe = roe if self._peak_roe is None else max(self._peak_roe, roe)
        else:
            if self._prev_side in ("LONG", "SHORT"):
                self._last_close_mono = now
            self._peak_roe = None
        self._prev_side = side

        ctx = TickContext(
            round_summary=rnd,
            features=features,
            policy=self._policy,
            bars=list(self._bars),
            custom_indicators=custom_ind,
            peak_roe_pct=self._peak_roe,
            seconds_since_last_close=(now - self._last_close_mono) if self._last_close_mono > 0 else 999.0,
        )
        decision = self.strategy.on_tick(ctx)
        if decision is None:
            return

        self._last_action_mono = now
        await ws.send(
            json.dumps(
                {
                    "type": "act",
                    "action": decision.action,
                    "actor": self.strategy.actor_name,
                    "confidence": round(decision.confidence, 3),
                    "reason": decision.reason[:110],
                    "ref_price": ctx.mark_price if decision.action in ("LONG", "SHORT") else None,
                    "max_slippage_bps": decision.max_slippage_bps if decision.action in ("LONG", "SHORT") else None,
                }
            )
        )
