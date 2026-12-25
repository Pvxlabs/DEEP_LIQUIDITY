# SNIPED — Dual-Speed AI Agent Stack (`S2 MCP` + `S1 Orion-MicroFM v0.4`)

Architecture for running **Gemini Desktop / Claude / Loop** as the macro **System 2 Strategic Commander** alongside **Orion-MicroFM v0.4 (`best_hotpath_v04.omfm`, AVX2 8-channel readout)** as the sub-millisecond **System 1 Hot-Path Executor** on P620, while monitoring or co-piloting live in the Web Terminal from iMac or MacBook Air.

## 1. Mint Your 30-Day Arena Agent Key (`dl_ak_...`)
1. Open the SNIPED Web Terminal (`http://100.77.218.95:5173`) and log in.
2. Click **`MENU`** (top-right hamburger) -> **`AI Agent & MCP`** -> **`MINT 30D KEY`**.
3. Copy `dl_ak_...` (or store in `~/.config/sniped/agent.json` with `chmod 600`; both `server.py` and `arena_microfm_runner.py` auto-discover `~/.config/sniped/agent.json`, `ARENA_*`, and `SNIPED_*` env vars).

## 2. Build & Launch System 1 (`Orion-MicroFM v0.4` Hot-Path Runner on P620)
1. Compile the zero-unsafe Rust AVX2 bridge (`sniped-microfm-bridge`, linking `hft-microfm` + `hft-backtest` over `/hot/orion-data/canonical`):
```bash
cd /home/pvxlabs/dev/SNIPED/tools/microfm-bridge
CARGO_TARGET_DIR=/lab/cache/sniped-microfm-target RUSTC_WRAPPER="" cargo build --release
```
2. Start the System 1 WebSocket executor directly on P620 (`<0.4ms` incremental 1s AVX2 inference):
```bash
cd /home/pvxlabs/dev/SNIPED
ARENA_WS_URL="ws://127.0.0.1:8000/api/v1/arena/agent/stream" \
ARENA_API_KEY="dl_ak_..." \
uv run --directory services/api-gateway python ../../packages/agent-sdk/arena_microfm_runner.py \
  --custom-model orion_microfm_adapter:OrionMicroFMHotPathModel
```

## 3. Connect System 2 (`Gemini Desktop` / `Claude` / `Loop` MCP Server)
Add `tools/arena-mcp/server.py` (zero external pip dependencies, Python 3.10+ stdlib; accepts `ARENA_API_URL` / `SNIPED_API_BASE` and `ARENA_API_KEY` / `SNIPED_API_KEY`, or `~/.config/sniped/agent.json`):
```json
{
  "mcpServers": {
    "sniped-arena-mcp": {
      "command": "python3",
      "args": ["/Users/tinzleung/github/SNIPED/tools/arena-mcp/server.py"],
      "env": {
        "ARENA_API_URL": "http://100.77.218.95:8000",
        "ARENA_API_KEY": "dl_ak_..."
      }
    }
  }
}
```

### Exposed MCP Tools
- `arena_get_digest`: Fetch active `POLICY v#`, live LuxAlgo SMC (BOS/CHoCH, Premium/Discount, OB/FVG), orderflow microstructure, and rolling MFE/MAE attribution summary.
- `arena_tune_policy`: Hot-reload `symbol`, `directional_bias`, `microfm_threshold`, `smc_zone_gate`, `tp_roe_pct`, `sl_roe_pct`, `aegis_roe_pct`, `lock_arm_roe_pct`, `overdrive_on_bos`, `flip_on_choch` (`<250ms` live broadcast).
- `arena_observe`: Inspect live active Arena round state, recent 1s candles, and full feature vector.
- `arena_act`: Execute discretionary actions (`LONG`, `SHORT`, `CLOSE`, `OVERDRIVE`, `AEGIS`, `FLIP`, `LOCK`, `NEXT_ROUND`, `HOLD`).
- `arena_control`: Pause/resume execution or switch mode (`MANUAL`, `S1_AUTO`, `LLM_DIRECT`, `DUAL`).
