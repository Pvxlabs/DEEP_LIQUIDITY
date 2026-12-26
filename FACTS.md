## Core Modules & Entry Points
- 前端页面入口为 `apps/game/src/arena/PerpetualArena.tsx`，它组合并驱动 `OpenMarketChart.tsx` 图表组件。
- `apps/game/src/arena/OpenMarketChart.tsx` 负责 K 线渲染与交互，包括缩放、拖动、十字光标、OHLC 联动、LIVE 或双击回到实时，以及价格轴缩放。
- `apps/game/src/arena/chart-viewport.ts` 是纯函数式视口计算模块，处理以锚点为中心缩放、平移、手动浏览状态，并保证短历史不留下左侧空白。
- `apps/game/src/api/arena-client.ts` 负责请求 `/api/v1/arena/candles`（tf、limit）与实时 ticker 数据。
- 后端行情切片位于 `packages/market-provider/src/deep_liquidity_market/hot_perp.py`，核心函数为 `_window_bars` 与 `_current_index`。
- 服务端 K 线路由 `services/game-service/src/deep_liquidity_game_service/api/arena.py` 提供 `/api/v1/arena/candles`。
- 样式集中在 `apps/game/src/arena/openmarket-arena.css` 与 `apps/game/src/styles.css`。

## Environment & Data Paths
- 运行环境保留 `GAME_SERVICE_MARKET_SOURCE=hot_perp`、`DEEP_HOT_PARQUET_DATE=2026-12-23`，且 `CORS_ALLOWED_ORIGINS` 含 `http://100.77.218.95:5173`。
- `max_fill_gap` 默认值为 30s，可通过环境变量 `DEEP_HOT_PARQUET_MAX_FILL_GAP` 覆盖。
- 数据库集成测试依赖 `TEST_DATABASE_URL`，未设置时相关用例默认跳过。
- 网关日志写入 `/tmp/deep-liquidity-stack/gateway.log`，`api-gateway` 以 `nohup setsid ... </dev/null` 方式启动，并脱离当前进程组。

## Current Version & Runtime State
- 当前提交 `0f20aa3`（`fix(arena): 修复1M K线回绕泄漏并升级图表交互`）已推送至 `origin/main`。
- `api-gateway` 运行中 PID 为 943955，`PGID=SID=943955`，父进程为 `systemd --user`，因此已彻底脱离 Loop 进程组。
- CORS 预检返回 200，实测 `/api/v1/arena/candles?tf=1m&limit=120` 返回 MSTR-USDT 62 根、BTC-USDT 63 根，时间严格单调。
- 实测最后收盘价为 MSTR-USDT 62.79、BTC-USDT 47333.8，且与 1s 接口及实时 ticker 一致。
- 实验数据校验：`DEEP_HOT_PARQUET_DATE=2026-12-23` 下 MSTR-USDT 连续 15187 根、BTC-USDT 连续 26940 根，且严格单调递增。
- 测试状态：后端各组件 pytest 全通过（数据库用例默认跳过），前端 `tsc --noEmit`、`vitest run`（15 文件 60 用例）与 `npm run build` 全部通过。

## Key Decisions & Conclusions
- `_window_bars` 在起点为负时不再从数组尾部回绕取数，从而修复 1M K 线回绕泄漏问题。
- `_current_index` 将 `base_offset` 提高到 3600，避免 1M 时间窗索引回绕。
- `arena.py` 将 `limit` 上限设为 300，聚合前先按时间排序并按实时 tick 截断，保证 `ts_ns` 严格单调，且末根收盘价与实时 tick 对齐。
- 图表采用以鼠标所在时间位置为锚点的滚轮缩放、左键拖动平移、手动浏览状态，并提供 `LIVE ⇥` 按钮与双击回到实时。
- 拖动价格轴可缩放纵轴并支持双击恢复自动适配，短历史不保留左侧空白，右下角按时间框架动态显示 `1s` 或 `1m`。
- 十字光标与顶部 OHLC 联动，`TARGET` 按钮组排版优化并完整显示 `(+15%/-15%)` 与 `(+30%/-20%)`。
- 新增 `chart-viewport.test.ts`、`open-market-chart-interactions.test.tsx`，并扩充 `test_hot_perp.py` 与 `test_arena_agent_dual_speed.py` 覆盖上述行为。
