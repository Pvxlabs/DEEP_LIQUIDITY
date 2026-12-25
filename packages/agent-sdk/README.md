# SNIPED Open Agent SDK

Build your own trading bot, plug in custom indicators, or connect any LLM Agent (Claude / Gemini / OpenAI via MCP) to **SNIPED** — while keeping full manual control at any time.

## 1. Quickstart (30 seconds)

1. Open SNIPED -> **MENU -> AI Agent & MCP** -> click **Mint 30-Day API Key** (`sk_arena_...`).
2. Install the single dependency:
   ```bash
   pip install websockets
   ```
3. Run one of the official open-source examples:
   ```bash
   # Pure Orderflow Breakout + 4-Skill Convexity Agent (zero ML deps)
   SNIPED_API_KEY="sk_arena_..." python3 packages/agent-sdk/examples/orderflow_breakout_agent.py

   # Custom Indicator Agent (EMA Ribbon + RSI + VWAP Z-Score)
   SNIPED_API_KEY="sk_arena_..." python3 packages/agent-sdk/examples/custom_indicator_agent.py
   ```

> **Manual <-> Agent Coexistence:** Switch to **MANUAL** or toggle **Pause** in SNIPED settings at any time. The SDK automatically idles when paused/manual so you can snipe manually without conflict.

## 2. Writing Your Own Strategy + Custom Indicators

Subclass `SnipedStrategy`, register any custom indicators on the live 1-second `bars` stream, and return an `ActionDecision`:

```python
from sniped_agent_sdk import (
    ActionDecision, SnipedAgentClient, SnipedStrategy, TickContext, ema, rsi
)

class MySniperBot(SnipedStrategy):
    actor_name = "MY BOT"

    def __init__(self):
        super().__init__()
        self.register_indicator("ema_9", lambda bars: ema([b.close for b in bars], 9))
        self.register_indicator("rsi_14", lambda bars: rsi([b.close for b in bars], 14))

    def on_tick(self, ctx: TickContext) -> ActionDecision | None:
        if ctx.side == "FLAT" and ctx.vol_15s_bps >= 10.0:
            if ctx.custom_indicators.get("rsi_14", 50) < 30:
                return ActionDecision("LONG", 0.80, "Oversold bounce")
        if ctx.side != "FLAT" and ctx.roe_pct >= 18.0 and ctx.skill_ready("LOCK"):
            return ActionDecision("LOCK", 0.85, "Lock 45% floor")
        return None
```

## 3. Available Actions & 4 Tactical Skills

| Action | Effect |
| :--- | :--- |
| `LONG` / `SHORT` | Open market position (or Combo pyramid add if already in same direction) |
| `CLOSE` | Close active position flat and settle round (VIP3 `0.0375%` taker fee) |
| `OVERDRIVE` | 10s asymmetric 2x upside / 1x downside surge +12s hold extension |
| `AEGIS` | 8s bunker: `-65%` drawdown absorption + liquidation immunity |
| `FLIP` | Instant stop-and-reverse with `1.2x` counter notional |
| `LOCK` | Arms `45%` hard profit floor + tight `25%` trailing ratchet |
| `NEXT_ROUND` | Start the next round after `WIN` / `LOSS` settlement |

## 4. Built-In Indicator Helpers

- `sma(values, period)` / `ema(values, period)`
- `rsi(values, period=14)`
- `bollinger(values, period=20, mult=2.0) -> (upper, mid, lower)`
- `donchian(bars, period=20) -> (high, low)`
- `vwap_zscore(bars, period=60)`

## 5. Connecting LLM Agents via MCP

SNIPED also ships a native MCP server (`tools/arena-mcp/server.py`) exposing `arena_observe`, `arena_get_digest`, `arena_act`, `arena_tune_policy`, and `arena_control` for Gemini, Claude, or any MCP-compatible agent.

## Live Chart Indicator Sync (Agent -> Frontend)

Any indicator registered via `self.register_indicator(name, fn, color="#38bdf8", overlay=True)` is automatically streamed over WebSocket (`type: "indicators"`) to the live SNIPED chart — **even when the player is in `MANUAL` mode**:

- `overlay=True`: drawn directly on the main candlestick SVG chart (dashed neon curve + live dot) and shown in the HUD pill bar.
- `overlay=False`: displayed in the live `AGENT` HUD telemetry bar (ideal for RSI, Z-score, alpha scores, or ML probabilities).
- REST / MCP agents can also push indicators directly via `POST /api/v1/arena/agent/indicators`.

## In-Chart Formula Expression Editor

Players can also write custom indicator formulas directly inside **`INDICATORS -> CUSTOM INDICATORS -> FORMULA`** (sandboxed zero-`eval` parser):

- **Variables**: `close` (`c`), `open` (`o`), `high` (`h`), `low` (`l`), `volume` (`v`), `flow`, `hl2`, `hlc3`, `ohlc4`, `vwap`
- **Functions**: `ema(x, n)`, `sma(x, n)`, `rsi(x, n)`, `stdev(x, n)`, `highest(x, n)`, `lowest(x, n)`, `shift(x, n)`, `abs(x)`, `min(a, b)`, `max(a, b)`, `clamp(x, lo, hi)`
- **Examples**:
  - `(ema(close, 9) + ema(close, 21)) / 2` (auto-plotted on main chart)
  - `ema(hlc3, 14) + 1.5 * stdev(close, 20)` (custom Keltner upper band)
  - `(ema(close, 9) - ema(close, 21)) / close * 10000` (auto-routed to HUD oscillator pill)
