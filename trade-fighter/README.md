# TRADE FIGHTER · 深海交易格斗（M1 工程化重构）

把单文件原型 `../trade-fighter_9.html` 在**行为/手感/特效 100% 不变**的前提下，
拆成 Vite + TypeScript 的模块化工程，补类型护栏，数值收敛到 `src/config.ts`，
并用 Vitest 为纯逻辑建立测试。对应 `../SPEC.md` 的 M1 里程碑。

## 运行

```bash
npm install
npm run dev        # 本地开发（默认端口 5173）
npm run build      # tsc --noEmit + vite build，产物在 dist/
npm run test       # Vitest 全量
npm run coverage   # 覆盖率报告
```

## 目录（依 SPEC §5 / §2.2 映射表）

```
src/
├─ main.ts            装配 + 主循环（rAF + setInterval(marketTick)）
├─ config.ts          全部玩法/平衡数值（SPEC §3）
├─ state/             集中可变状态域（SPEC §1.2）：market/account/skills/stats/live/game
├─ engine/            market（推进）/account（开平仓·派生量）/referee（强平·胜负·复位）/boss（庄家AI）
├─ skills/            martin/grid/turtle/shield + index（调度）
├─ live/              sources（三源）/connection（重连·看门狗）/flow（真实插针检测）
├─ fx/                core（顿帧·屏震）/dom（WAAPI特效）/engine（Canvas粒子）/katana/risingFist
├─ input/             gamepad/keyboard/bindings
├─ ui/                hud/chart/skillbar/log/announcer/ambient/errorBanner
├─ util/              format/dom/waapi/rng
└─ styles/main.css    原型 <style> 全文迁入
tests/                Vitest（engine/skills/live 纯逻辑）
```

## 保留的四个关键实现要点（SPEC §1.1，验收铁律）

1. **顿帧分层**：`fx/core.ts` 的 `freezeUntil` 冻结 `marketTick` 与主画面渲染，
   但 `fx/engine.ts::fxRender` 在主循环里始终被调用，特效不冻结。见 `main.ts` 主循环。
2. **特效只走 WAAPI / Canvas**：`util/waapi.ts::anim` 封装 `el.animate`，全程无 CSS 动画，
   不受系统「减弱动态效果」影响。
3. **实盘 tanh 资金流**：`engine/market.ts` 的 marketTick 实盘分支按滚动均量 `tanh` 归一到
   `[-1,1]`；模拟盘资金流领先价格 `LEAD` 个 tick（有预测力）。UI 诚实区分实盘/模拟。
4. **沙箱降级**：`getGamepads`（`input/gamepad.ts`）与 `WebSocket`（`live/connection.ts`）
   均包 try/catch，受限环境自动降级不报错。

## 状态策略（SPEC §1.2）

采用「集中 store + 可变」：`state/*` 为普通可变对象，模块原地读写，保留原型高频写语义，
确保逐帧一致、每帧零额外分配。**刻意偏离**全局 immutability 规则，理由见 SPEC §1.2
（用户规划期显式决策；不可变化重构列为 M2+）。唯一批量重置多域的写入点是
`engine/referee.ts::resetGame`。

## 执行期落定的三个小决策（SPEC §附）

- **`.shielded` 样式**：保留原型 toggle 行为不变，护盾态血条描边样式待 M2 补齐
  （`ui/skillbar.ts` 有 `NOTE(M2)` 标注）。M1 不擅改视觉。
- **FX 视觉时序**：各动画 duration/easing 就近保留在对应 fx 模块内，不进 `config.ts`
  （config 优先承载玩法/平衡数值，SPEC §3.7 许可）。
- **测试布局**：集中在 `tests/` 目录（非就近 `*.test.ts`）。

## 顺带修正（零行为影响，SPEC §2.3）

- 更正原型 L1281 过期注释「你的HP=400+P」→ 实际 `(ROUND_HP+P)*HP_SCALE`（`ui/hud.ts`）。
- `fxSlashBig` 原型未被调用，M1 原样保留（`fx/dom.ts`，标注）。

## 验收状态（SPEC §8）

- ✅ `npm run build` 通过；`tsconfig strict` 零类型错误。
- ✅ `npm run test` 全绿（55 用例）；engine/skills/live 覆盖率 ≥80%（整体 ~90%）。
- ✅ 无单文件 >800 行；无 `console.log` 残留。
- ✅ 浏览器实测：模拟盘对局、开/平仓、派生量（均价/强平价/浮盈）、必杀技、顿帧分层
  与原型一致。
