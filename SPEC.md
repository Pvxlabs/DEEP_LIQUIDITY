# SPEC · TRADE FIGHTER M1 工程化重构

> 状态：待执行 / 本文档由「看项目 → 深读原型 → 规划」会话产出，供新会话加载执行
> 里程碑：**M1（立项文档 §4.3）—— 只做工程化拆分，不加任何新功能**
> 交付资产：`trade-fighter_9.html`（单文件原型，1375 行）、`TRADE_FIGHTER_立项文档.docx`（Project Charter v1.0）

---

## 0. 一句话目标

把 `trade-fighter_9.html` 单文件原型，**在行为、手感、特效 100% 不变**的前提下，拆成 `Vite + TypeScript` 的模块化工程，补全类型护栏，所有可调数值收敛到 `src/config.ts`，并用 Vitest 为纯逻辑模块建立测试。

**验收铁律**：重构后玩法、数值、特效、手感与原型逐帧一致；`npm run build` 通过；`npm run test` 全绿。

---

## 1. 关键约束（接手必读，违反即返工）

### 1.1 四个必须保留的实现要点（立项文档 §3.3）

1. **顿帧（hit-stop）机制**：`freezeUntil` 时间戳冻结 `marketTick` 与主画面渲染（`drawChart/drawFlow/refresh`），但 **FX 特效层（`fxRender`）继续流动**。这是打击感来源，拆分后必须保持「主循环冻结、特效不冻结」的分层。见原型 `marketTick()` 开头的 `if(performance.now()<freezeUntil) return;` 与主循环 L1362-1367 的分支。
2. **特效只用 WAAPI 或 Canvas，禁止回退 CSS 动画**。原型早期因 CSS 动画被系统「减弱动态效果」无障碍设置全局禁用而失效，此坑已填。所有招式演出走 `el.animate()`（WAAPI）或 Canvas 粒子引擎。
3. **实盘资金流算法**：滚动窗口内主动买卖净额，经 `tanh` 按滚动均量归一到 `[-1,1]`（原型 L491-493：`f=Math.tanh(live.tickNet/(avg*1.6))`）。模拟盘资金流**设计成领先价格**（有预测力，`LEAD=30`）；实盘则是真实无保证。这个差异必须在 UI 上诚实呈现（保留原型 symEl / predictEl 的实盘/模拟文案区分）。
4. **沙箱降级**：`getGamepads` 与 `WebSocket` 都必须包 `try/catch`，在受限 iframe/预览环境自动降级不报错（原型 `pollPad` 的 `padBlocked`、`liveConnect` 的 try/catch）。

### 1.2 状态管理策略（已决策）

**采用「集中 store + 可变」**：建一个有类型的单一 `GameState`（外加 `LiveState`、`MarketState` 等分域），模块通过它读写。**保留原型的高频原地可变语义**，确保行为一致、每帧零额外分配、性能无损。

> 说明：这一条**刻意偏离**全局 `coding-style.md` 的 immutability 规则，理由是 M1 的硬约束是「行为逐帧一致 + 实时循环性能无损」，且这是用户在规划阶段的显式决策。全局规则允许「用户指令 > 默认规则」。不可变化重构（若需要）列为 M2+ 的独立议题，不在 M1 范围。
> 落地方式：state 用普通对象 + 明确的读写函数封装边界，**不引入 Zustand 等库**（M1 不加依赖、不加功能）。是否引入轻量 store 库放到 M2 再评估。

### 1.3 范围红线

- ❌ 不加音效、不加难度分级、不加新必杀技、不加多标的切换（那些是 M2/M3）。
- ❌ 不改任何数值平衡（收敛到 config 但**值不变**）。
- ❌ 不改 UI 布局与视觉。
- ✅ 只做：目录拆分、类型补全、魔法数字收敛、测试建立、构建配置。

---

## 2. 现状分析（基于真实代码，非文档臆测）

### 2.1 技术现状

- 单文件 HTML：CSS `~15KB`（L7-225）+ HTML 结构（L227-378）+ JS `~43KB`（L380-1373），零依赖、零构建、双击运行。
- 渲染：3 块独立 Canvas —— `#chart`（K线）、`#flow`（资金流）、动态创建的 FX 粒子 canvas（`fxCanvasInit`）。
- 主循环：`setInterval(marketTick, 100)`（逻辑 tick，10Hz）+ `requestAnimationFrame(loop)`（渲染帧，`pollPad → fxRender → 冻结判断 → drawChart/drawFlow/refresh`）。
- 全局可变状态散落在多个 `let`/`const` 对象（`price/bal/pos/entry/lev/candles/flowHist/grid/turtle/shield/live/stat/...`）。

### 2.2 完整函数地图 → 目标模块（拆分映射表）

| 原型函数 / 状态 | 原型位置 | 目标文件 | 职责 |
|---|---|---|---|
| `window.onerror` 报错横幅 | L390-399 | `src/ui/errorBanner.ts` | 未捕获错误上屏 |
| `flowRaw(x)`、模拟价格推进 | L405-409, L497-504 | `src/engine/market.ts` | 模拟盘资金流 + 价格 |
| `marketTick()` | L484-509 | `src/engine/market.ts` | 每 tick 主推进（调度 boss/specials/checkLiq/checkWin/checkSignal） |
| `candles/cur/t/price/flowHist` 等市场状态 | L402-404 | `src/state/market.ts` | 市场状态域 |
| `live` 对象、`LIVE_SOURCES` | L411-421 | `src/live/sources.ts` | 三源（Binance/OKX/Coinbase）适配器 |
| `liveConnect/liveStop/toggleLive`、断流看门狗 | L422-469 | `src/live/connection.ts` | WS 连接/重连/故障转移 |
| `spikeCheck`、`retWin/spikeCd` | L471-482 | `src/live/flow.ts` | 真实插针检测；实盘 tanh 归一（L491-493 逻辑迁入） |
| `bal/realized/pos/entry/lev/sizeIdx/levAcc`、`atkQty` | L512-513 | `src/state/account.ts` | 账户状态域 |
| `upnl/equity/margin/liqPrice/profit` | L620-624 | `src/engine/account.ts` | 盈亏/保证金/强平价派生量 |
| `trade/closeAll/settle` | L626-678 | `src/engine/account.ts` | 开平仓、结算、手续费、连击 |
| `setLev` | L722 | `src/engine/account.ts` | 杠杆钳制 |
| `checkLiq/checkWin/endGame/resetGame` | L679-721 | `src/engine/referee.ts` | 强平、终局、复位 |
| `nextBossMove/bossAI/checkSignal` | L725-752 | `src/engine/boss.ts` | 庄家 AI 调度、信号提示 |
| `martinMult/lastCloseDir/grid/turtle/shield` 状态 | L531-534 | `src/state/skills.ts` | 必杀技状态域 |
| `skillMartin` | L536-545 | `src/skills/martin.ts` | 马丁反击 |
| `skillGrid` + grid 分支 of `specialsTick` | L546-556, L591-601 | `src/skills/grid.ts` | 网格结界 |
| `skillTurtle` + turtle 分支 | L557-569, L602-609 | `src/skills/turtle.ts` | 海龟冲锋 |
| `skillShield` + shield 分支 | L570-582, L610-617 | `src/skills/shield.ts` | 止损护盾 |
| `cancelSpecials/specialsTick` | L583-618 | `src/skills/index.ts` | 必杀技调度聚合 |
| `freezeUntil/hitStop/anim/shake/bigHit` | L813-830 | `src/fx/core.ts` | 顿帧、WAAPI 封装、屏震 |
| `fxL/fxAdd/fxFlash/fxRing/fxSlashBig/fxSpark/fxCharge/fxWhale/fxBurst/fxLines/fxBolt/fxCutIn/fxVictory` | L831-965 | `src/fx/dom.ts` | DOM/WAAPI 特效 |
| `fxCanvasInit/fxRender/streak` | L968-1011 | `src/fx/engine.ts` | Canvas 粒子引擎、顿帧联动 |
| `fxKatana` | L1013-1063 | `src/fx/katana.ts` | 空头斩（贝塞尔刀光） |
| `fxRisingFist` | L1065-1116 | `src/fx/risingFist.ts` | 多头突刺（昇龙能量柱） |
| `announce/bossWarn/dmgPop/healPop` | L755-810 | `src/ui/announcer.ts` | 播报、伤害/回血飘字 |
| `addLog` | L517-528 | `src/ui/log.ts` | 战报 |
| `stat` 对象 | L516 | `src/state/stats.ts` | 战绩状态域 |
| `prevBtn/padOn/activePad/padBlocked/pollPad/buzz/litMap/drawPad` | L1119-1169 | `src/input/gamepad.ts` | 手柄轮询、震动、手柄图 |
| `keydown` 监听 + 按钮 onclick 绑定 | L1172-1197 | `src/input/keyboard.ts` + `src/input/bindings.ts` | 键盘映射、DOM 事件绑定 |
| `refreshSpecials` | L1198-1210 | `src/ui/skillbar.ts` | 必杀技栏刷新 |
| `cvs/ctx/fcv/fx/fitCanvas/css/drawChart/drawFlow` | L1213-1272 | `src/ui/chart.ts` | K线 + 资金流绘制 |
| `refresh/fmt/$` | L1275-1332 | `src/ui/hud.ts` | HUD/血条/仓位/信号刷新 |
| 海洋氛围（气泡/游鱼）IIFE | L1335-1353 | `src/ui/ambient.ts` | 背景氛围 |
| 主循环装配 | L1356-1372 | `src/main.ts` | 装配与主循环 |
| 全部常量与内嵌魔法数字 | 见 §3 | `src/config.ts` | 集中数值 |

> `fmt`、`$`、`css`、`anim` 这类通用工具建议放 `src/util/`（`format.ts` / `dom.ts` / `waapi.ts`），被多模块共享。

### 2.3 读代码时发现的问题（M1 一并修，均属零行为影响的清理）

1. **L1281 注释过期**：写着 `你的HP=400+P`，实际公式是 `(ROUND_HP+P)*HP_SCALE = (10+P)*10`（基线 100 HP）。迁移时更正注释。
2. **`.shielded` 类无对应 CSS**：`refreshSpecials` L1208 给 `.p1 .hpTrack` toggle `shielded` 类，但 CSS 里没有该规则——要么补一条护盾态样式，要么删掉这行 toggle。**M1 保守处理：保留 toggle 行为不变，仅在注释标注「样式待补/M2」**，不擅自改视觉。
3. **文档 vs 交付物差异**：立项文档 §3 称「所有系统已通过 jsdom 无头测试验证」，但**交付目录中并无任何测试文件**。因此 M1 的测试工作是「**为抽取出的纯逻辑模块新建 Vitest 测试**」，而非「迁移已有测试」。详见 §4。

---

## 3. `src/config.ts` 数值收敛清单

把下列全部数值集中到 `config.ts`（**值保持不变**），按域分组导出。这是 M2 平衡性调整的地基。

### 3.1 对局与账户（原型 L383-387）
```
START_HP=10000, ROUND_HP=10, HP_SCALE=10
TICK_MS=100, TICKS_PER_CANDLE=10, LEAD=30
FEE=0.0005, SIZES=[20,50,100,200,300]
MAXC=120, MAXF=240
杠杆: LEV_MIN=1, LEV_MAX=100, LEV_DEFAULT=10, SIZE_IDX_DEFAULT=2
```
### 3.2 模拟市场（L405-409, L497-504）
```
flowRaw 系数: [.55/.011], [.3/.0047/1.7], [.25/.0023/.6], 噪声±.22, jam额外噪声±1.1
价格: SIM_FLOW_GAIN=4.5, SIM_NOISE=16, IMPULSE_DECAY_TICK=4, IMPULSE_DECAY_MUL=-.55, PRICE_FLOOR=1000
插针脉冲: SPIKE_MAG_BASE=28, SPIKE_MAG_RAND=22, IMPULSE_TICKS=10
```
### 3.3 实盘（L437-497, L465-482）
```
FAIL_TIMEOUT_MS=6000, STALL_MS=8000, WATCHDOG_MS=4000
VOL_WIN=80, TANH_DIV=1.6
retWin: RET_WIN_MAX=300, RET_WIN_MIN=50, SPIKE_FLOOR=.0004, SPIKE_SIGMA_MUL=6, SPIKE_CD=300
```
### 3.4 结算/强平/连击（L657-696）
```
WIN_THRESH=ROUND_HP*.03, LOSS_THRESH=-ROUND_HP*.03
CRIT_THRESH=ROUND_HP*.12, HEAVY_LOSS_THRESH=-ROUND_HP*.25
LIQ_RATIO=.9 (liqPrice: entry*.9/lev; checkLiq: upnl<=-margin*.9)
COMBO_SHOW_AT=2, COMBO_ANNOUNCE=[3,5]
```
### 3.5 必杀技（L536-582, L590-618）
```
martin: MULT_MAX=8, MULT_STEP=2
grid: DURATION=200, CD=650, STEP_RATIO=.0008, UNIT_DIV=3, LEVELS=3
turtle: DURATION=300, CD=800, MIN_SIGNAL=.08, SIZE_MUL=1.5, RETRACE=.0012, SMOOTH_WIN=20
shield: CD=200, DIST_RATIO=.5
```
### 3.6 庄家 AI / 信号（L726-752, L1313-1320）
```
boss: MOVE_BASE=150, MOVE_RAND=250, SPIKE_ROLL=.45, JAM_ROLL=.75
      SPIKE_DELAY_MS=1400, JAM_DURATION=100, FUNDING_RATE=.0004
signal: SIGNAL_THRESH=.45, PREDICT_THRESH=.18
```
### 3.7 FX 视觉时序（可选收敛）
FX 层的动画时长/缓动（`hitStop` 毫秒、各 `anim` duration）**建议保留在各自 fx 模块内就近维护**，或集中到 `src/fx/timing.ts`。不强制进 `config.ts`（config 优先承载**玩法/平衡**数值）。执行时任选其一，保持一致即可。

---

## 4. 测试策略（Vitest）

原型无交付测试文件 → M1 **新建**测试，聚焦「抽取后可纯函数化」的逻辑，不测 DOM/Canvas 渲染。

- 环境：`vitest` + `jsdom`（仅 input/ui 冒烟测试需要 DOM）。
- **优先覆盖（纯逻辑，价值最高）**：
  - `engine/account`：`trade` 加仓均价、反向平仓盈亏、手续费、`upnl/equity/margin/liqPrice/profit`。
  - `engine/referee`：`checkWin`（±ROUND_HP 边界）、`checkLiq`（爆仓阈值）、`resetGame` 复位完整性。
  - `engine/market`：`flowRaw` 归一到 `[-1,1]`、模拟价格推进的确定性（可注入 seeded RNG）。
  - `skills/*`：马丁倍率翻倍/封顶、网格档位换算、海龟信号阈值与移动止盈、护盾止损价计算。
  - `live/flow`：`spikeCheck` 触发条件、tanh 归一。
- **RNG 可测化**：原型直接用 `Math.random()`。M1 抽一个 `src/util/rng.ts`（默认 `Math.random`，测试可注入），让市场/boss 逻辑可确定性测试。**注意**：这是为可测性做的最小接口抽取，运行时默认行为与原型一致。
- 目标覆盖率：全局规则要求 **80%+**；对纯逻辑模块（engine/skills/live）应达到，DOM/Canvas 模块允许较低。
- 建 `npm run test`、`npm run coverage`。

---

## 5. 目标目录结构（在文档 §4.2 基础上按真实代码细化）

```
trade-fighter/
├─ index.html                 # 仅结构 + <div id> 挂载点；样式抽到 css，逻辑由 main.ts 装配
├─ package.json
├─ tsconfig.json
├─ vite.config.ts
├─ vitest.config.ts
├─ src/
│  ├─ main.ts                 # 装配 + 主循环（rAF）+ setInterval(marketTick)
│  ├─ config.ts               # §3 全部数值
│  ├─ state/                  # 集中可变状态域（§1.2 决策）
│  │  ├─ index.ts             # GameState 组合 + 读写边界
│  │  ├─ market.ts  account.ts  skills.ts  stats.ts  live.ts
│  ├─ engine/
│  │  ├─ market.ts  account.ts  referee.ts  boss.ts
│  ├─ skills/
│  │  ├─ index.ts  martin.ts  grid.ts  turtle.ts  shield.ts
│  ├─ live/
│  │  ├─ sources.ts  connection.ts  flow.ts
│  ├─ fx/
│  │  ├─ core.ts  dom.ts  engine.ts  katana.ts  risingFist.ts  timing.ts
│  ├─ input/
│  │  ├─ gamepad.ts  keyboard.ts  bindings.ts
│  ├─ ui/
│  │  ├─ hud.ts  chart.ts  skillbar.ts  log.ts  announcer.ts  ambient.ts  errorBanner.ts
│  ├─ util/
│  │  ├─ format.ts  dom.ts  waapi.ts  rng.ts
│  └─ styles/
│     └─ main.css             # 原型 <style> 全文迁入
└─ tests/                     # 或就近 *.test.ts，二选一保持一致
```

> 遵循全局 `coding-style.md`：单文件 200-400 行为宜、800 上限；高内聚低耦合；按 feature/domain 组织。原型最大的 `fxKatana`/`fxRisingFist` 各自独立成文件正合适。

---

## 6. 推荐技术选型（立项文档 §4.1，M1 采纳）

| 维度 | 选型 | 说明 |
|---|---|---|
| 构建 | Vite | 快、零配置起步 |
| 语言 | TypeScript（`strict: true`） | 为数值/状态上类型护栏 |
| 渲染 | 保留原生 Canvas 2D | M1 不迁 PixiJS（那是扩展期选项，属加功能范畴） |
| 状态 | 自建集中可变 store（不引库） | §1.2 决策 |
| 测试 | Vitest + jsdom | §4 |
| 部署 | 静态托管（后续 M4） | 纯前端 |

---

## 7. 执行步骤（新会话按序推进）

> 每步完成后自测，**任一步破坏了「与原型行为一致」立即回退**。建议用 git 逐步提交（`feat`/`refactor` 前缀，见全局 git-workflow）。

1. **脚手架**：`npm create vite@latest`（vanilla-ts 模板）→ 配 `tsconfig strict`、`vite.config`、`vitest.config`。先让空壳 `npm run dev / build` 跑通。
2. **原样搬运**：把原型 `<style>` → `styles/main.css`；`<body>` 结构 → `index.html`；整段 `<script>` 先原封搬进 `main.ts`（`'use strict'` 下先跑起来），确认功能与原型一致 —— **这是重构的基线快照**。
3. **抽 config**：把 §3 数值提到 `config.ts`，全文替换引用。跑一遍确认数值行为不变。
4. **抽 util 与 state**：`rng/format/dom/waapi` 工具 + `state/*` 状态域，建立读写边界。
5. **按域拆分**：依 §2.2 映射表，逐个迁 `fx → engine → skills → live → input → ui`。每迁一个域，手动验证对应功能 + 补该域 Vitest。顺序建议：先 `fx`（自包含、依赖少）、再 `engine/account+referee`（核心、易测）、再 `skills`、`boss`、`market`、`live`、最后 `input/ui`。
6. **装配 main**：`main.ts` 只负责 import + 装配 + 主循环，验证顿帧分层（§1.1-1）完好。
7. **补类型**：消除隐式 any，为 `Candle/Position/GameState/LiveSource/Skill*` 等建接口。
8. **测试与覆盖率**：`npm run test` 全绿，纯逻辑模块覆盖率 ≥80%。
9. **逐帧回归验收**（§8）。
10. **代码审查**：用 code-reviewer 过一遍（全局 code-review 规则），处理 CRITICAL/HIGH。

---

## 8. 验收标准（M1 Done 的定义）

- [ ] `npm run build` 无错、`npm run dev` 可玩。
- [ ] **行为逐帧一致**：模拟盘对局、四必杀技、庄家三招（插针/震荡/吸血）、爆仓强平、连击、胜负判定，表现与 `trade-fighter_9.html` 一致。
- [ ] **实盘可接入**：点击 symEl 能连 Binance/OKX/Coinbase（三源故障转移、断流看门狗、真实插针检测）均工作；实盘/模拟文案区分保留。
- [ ] **四个关键要点（§1.1）全部保留**：顿帧分层、WAAPI/Canvas 特效不受减弱动效影响、实盘 tanh 资金流、沙箱降级。
- [ ] 手柄 + 键盘双操作、震动、手柄图 SVG 同步正常。
- [ ] 所有数值集中在 `config.ts`，无散落魔法数字。
- [ ] `tsconfig strict` 下零类型错误。
- [ ] `npm run test` 全绿；engine/skills/live 覆盖率 ≥80%。
- [ ] 无单文件 >800 行；无 `console.log` 残留。

---

## 9. 给新会话的开场指令（可直接粘贴）

```
加载本目录 SPEC.md，执行 M1 工程化重构。
严格遵守 §1 约束（尤其四个关键实现要点与「集中 store+可变」状态策略），
按 §7 执行步骤逐步推进、逐步提交，每步验证与原型 trade-fighter_9.html 行为一致，
最终满足 §8 全部验收标准。原型文件与立项文档均在本目录，随时对照。
```

---

## 附：本 SPEC 未决 / 留给执行期的小决策

- `.shielded` 样式：补样式 or 删 toggle（§2.3-2）—— 倾向补一条「护盾态血条描边」的极简样式，但需你在执行时确认是否算「改视觉」。
- FX 时序是否进 config（§3.7）—— 执行时二选一。
- 测试文件布局：集中 `tests/` or 就近 `*.test.ts` —— 二选一。
