# DEEP//LIQUIDITY — Dual-Speed AI Agent Stack (`S2 MCP` + `S1 MicroFM`)

Architecture for running **Gemini / Claude / Loop** as the macro **System 2 Strategic Commander** alongside **Orion-MicroFM** as the millisecond **System 1 Hot-Path Executor**, while watching or co-piloting live in the Web Terminal.

## 1. Mint Your 30-Day Arena Agent Key (`dl_ak_...`)
1. Open the Arena Web Terminal (`http://100.77.218.95:5173`) and log in.
2. Click **`AGENT // v1 · DUAL`** in the top-right header -> click **`MINT 30D KEY`**.
3. Copy `dl_ak_...` (stateless HS256 Bearer token scoped strictly to `/api/v1/arena/*` & `WS /api/v1/arena/agent/stream`).

## 2. Launch System 1 (`MicroFM` Hot-Path WebSocket Runner)
```bash
ARENA_WS_URL="ws://100.77.218.95:8000/api/v1/arena/agent/stream" \
ARENA_API_KEY="dl_ak_..." \
uv run --directory services/api-gateway python ../../packages/agent-sdk/arena_microfm_runner.py
```

### Plugging Custom `Orion-MicroFM` Weights (`.omfm` / PyTorch Readout)
Implement `predict(bars_1s, features) -> MicroFMPrediction` and pass `--custom-model my_microfm_adapter:OrionMicroFMModel`:
```python
from arena_microfm_runner import MicroFMPrediction

class OrionMicroFMModel:
    def predict(self, bars_1s: list[dict], features: dict) -> MicroFMPrediction:
        # bars_1s: up to 300 continuous 1s candles (open, high, low, close, flow, volume, timestamp)
        # features: precomputed VWAP, 15s Delta, 15s Vol, CVD, 4-Lamp Fire-Control, and LuxAlgo SMC
        ...
        return MicroFMPrediction(p_up=0.74, p_down=0.26, expected_move_bps=6.5, confidence=0.74, rationale="omfm_v04 h2")
```

## 3. Connect System 2 (`Gemini Desktop` / `Claude` / `Loop` MCP Server)
Add `tools/arena-mcp/server.py` (zero external pip dependencies, Python 3.10+ stdlib) to your MCP config:
```json
{
  "mcpServers": {
    "deep-liquidity-arena": {
      "command": "python3",
      "args": ["/Users/tinzleung/github/DEEP_LIQUIDITY/tools/arena-mcp/server.py"],
      "env": {
        "ARENA_API_URL": "http://100.77.218.95:8000",
        "ARENA_API_KEY": "dl_ak_..."
      }
    }
  }
}
```

### Typical System 2 Tuning Cadence (Every 60s - 180s)
1. Call `arena_get_digest` to inspect live **Smart Money Concepts** (`swing_trend`, `internal_trend`, `price_zone`, `nearest_bull_ob`, `nearest_bear_ob`), **Microstructure** (`vwap_diff_bps`, `delta_15s`, `cvd_divergence`), and **MFE/MAE Attribution** (`mfe_giveback_roe_pct`, `diagnostic_hint`).
2. Call `arena_tune_policy` to update `directional_bias`, `microfm_threshold`, `smc_zone_gate`, `tp_roe_pct`, `sl_roe_pct`, `aegis_roe_pct`, `lock_arm_roe_pct`, or `overdrive_on_bos` with a `reason`.
3. Both the Web `EXECUTION TAPE` and the running `MicroFM` WebSocket executor hot-reload `POLICY v#` within `< 250ms`.
