# SPEC · TRADE FIGHTER M2 内容与手感打磨（聚焦手感）

> 状态：待执行 / 由「M1 收尾 → 读立项文档 §4.3 → 规划」会话产出，供新会话加载执行
> 里程碑：**M2（立项文档 §4.3）—— 聚焦手感先行**
> 前置：M1 已完成（`trade-fighter/` 工程化工程，Vite+TS+Vitest，55 测试全绿）
> 依赖资产：`trade-fighter/`（M1 产物）、`SPEC.md`（M1 SPEC）、`TRADE_FIGHTER_立项文档.docx`、`trade-fighter_9.html`（原型基线）

---

## 0. 一句话目标

在 M1 模块化工程之上，**只加两样东西**：
1. **Web Audio 合成音效**——纯代码合成（振荡器 + 噪声 + 包络），**无任何外部音频文件**，打击/必杀/爆仓/胜利等节点响起，受限环境静默降级，可一键静音。
2. **难度分级**——开局前菜单选「简单 / 普通 / 困难」，调整**庄家出招频率与强度**。

**验收铁律（M2 版）**：**普通档必须与 M1 逐帧一致**（数值 bit-identical）；音效为叠加层，关闭后玩法数值不变；M1 的 55 个测试仍全绿。

> 范围决策（用户规划期显式确认）：M2 只做「音效 + 难度」。**连招系统、新必杀技（定投/金字塔加仓）、新手引导拆到 M2.5**（见 §9 预案），多标的属 M3。

---

## 1. 关键约束（接手必读，违反即返工）

### 1.1 沿用 M1 的四个关键实现要点（不可破坏）

M1 SPEC §1.1 的四点在 M2 继续有效：**顿帧分层**、**特效只走 WAAPI/Canvas**、**实盘 tanh 资金流**、**沙箱降级**。M2 新增第五条降级：

5. **Web Audio 降级**：`AudioContext` 的创建与所有发声调用必须包 try/catch；不支持/被浏览器策略拦截时静默降级为「无声」，绝不报错、绝不阻塞玩法（对齐 §1.1-4 的沙箱降级精神）。

### 1.2 普通档 = M1 逐帧一致（M2 最硬的约束）

难度是**叠加的可选修饰**，不是重写。落地方式：难度 profile 是一组**乘子**，「普通」档所有乘子 = `1.0`。

- 因 `x * 1.0 === x`（IEEE754 精确），普通档下庄家参数与 M1 **bit-identical**。
- 乘子必须**在 `rng()` 调用之后**参与运算，**不新增/不删减任何 `rng()` 调用**，保证随机流不变（对齐 M1 §4 的 RNG 可测化）。
- 现有 55 个测试默认跑「普通」档 → **必须继续全绿，一个都不改**（除非新增难度用例）。

> 反例（禁止）：把乘子塞进 `rng()` 的参数、或用难度改变分支导致 rng 调用次数变化——这会改变随机流，破坏普通档 parity。

### 1.3 音效是叠加层，不改数值

- 音效调用**只读**游戏状态、**不写**任何玩法状态；插入点与现有 `announce`/`fx*` 调用并列，绝不改动其上下文的数值或控制流。
- 关闭音效（静音）后，逐帧行为与开音效时**完全一致**（音频不参与任何判定）。

### 1.4 范围红线

- ❌ 不做连招、不做新必杀技、不做新手引导（→ M2.5，§9 已留设计预案）。
- ❌ 不做多标的切换（→ M3）。
- ❌ 不引入任何运行时依赖（延续 M1；Web Audio 是浏览器原生 API，不算依赖）。
- ❌ 不改核心市场/账户/结算模拟的数值（难度只碰**庄家**参数，且普通档=原值）。
- ✅ 只做：`src/audio/` 音效模块、难度状态+profile+菜单、对应插入点接线、Vitest 测试。
- ✅ 允许的 UI 改动（M2 明确是「加内容」，非 M1 的「不改 UI」）：难度菜单 overlay、静音按钮、难度徽标。**但不重排现有战场布局**。

---

## 2. 现状锚点（基于 M1 真实模块，非臆测）

M2 在以下真实文件上接线。**先读这些文件确认签名，再动手**。

### 2.1 音效插入点（与现有演出调用并列）

| 事件 | 现有触发处（M1 文件:函数） | 建议音效 cue |
|---|---|---|
| 开多 | `src/engine/account.ts` `trade()` 非 silent 分支（`fxRisingFist()` 旁） | `attackLong` |
| 开空 | `src/engine/account.ts` `trade()` 非 silent 分支（`fxKatana()` 旁） | `attackShort` |
| 盈利平仓 | `src/engine/account.ts` `settle()` 胜利分支（`fxSpark(83,…)` 旁） | `win` |
| 会心一击 | `settle()` `r>CRIT_THRESH` 分支（`fxCutIn('会心一击!')` 旁） | `crit` |
| 连击 3/5 | `settle()` `combo===COMBO_ANNOUNCE[0/1]` | `combo` |
| 亏损平仓 | `settle()` 亏损分支（`fxSpark(15,…)` 旁） | `loss` |
| 重创 | `settle()` `r<HEAVY_LOSS_THRESH` 分支 | `heavy` |
| 爆仓强平 | `src/engine/referee.ts` `checkLiq()`（`fxCutIn('致命一击')` 旁） | `liq` |
| 终局胜/负 | `src/engine/referee.ts` `endGame()`（`fxVictory()` 旁） | `victory` / `defeat` |
| 四必杀技发动 | `src/skills/{martin,grid,turtle,shield}.ts`（各 `fxCutIn(...)` 旁） | `skillMartin`/`skillGrid`/`skillTurtle`/`skillShield` |
| 庄家预警 | `src/ui/announcer.ts` `bossWarn()` 或 `src/engine/boss.ts` 各分支 | `bossWarn` |
| 插针落点 | `src/engine/boss.ts` spike setTimeout 内（`fxBolt()` 旁）；`src/live/flow.ts` `spikeCheck` 触发处 | `spike` |
| 重击屏震 | `src/fx/core.ts` `bigHit()`（可选，统一"重"音） | `impact`（可选） |
| UI 点击 | `src/input/bindings.ts` 按钮、`src/input/keyboard.ts`（可选轻音） | `uiClick`（可选） |

> 首个用户手势才能启动 `AudioContext`（浏览器自动播放策略）。在 `src/input/keyboard.ts` / `bindings.ts` / `gamepad.ts` 的首次输入处调用 `initAudio()`（幂等，内部 resume 挂起的 context）。

### 2.2 难度插入点

| 受影响量 | 现有处（M1 文件） | 难度乘子 |
|---|---|---|
| 出招间隔 | `src/engine/boss.ts` `bossAI()`：`game.nextBossMove = market.t + BOSS.MOVE_BASE + rng()*BOSS.MOVE_RAND` | `moveMul`（乘 MOVE_BASE）、`moveRandMul`（乘 MOVE_RAND） |
| 插针幅度 | `bossAI()` spike 分支：`(SIM.SPIKE_MAG_BASE + rng()*SIM.SPIKE_MAG_RAND)` | `spikeMul`（乘整体幅度） |
| 吸血率 | `bossAI()` funding 分支：`Math.abs(pos)*price*BOSS.FUNDING_RATE` | `fundingMul` |
| 招式分布（可选） | `bossAI()`：`roll < BOSS.SPIKE_ROLL` / `< BOSS.JAM_ROLL` | `spikeRollMul`（乘阈值；普通=1.0） |

> 乘子一律作用在 `rng()` **之后**。例：`market.t + BOSS.MOVE_BASE*prof.moveMul + rng()*BOSS.MOVE_RAND*prof.moveRandMul`。rng 调用次数与顺序**不变**。

### 2.3 复位与状态

- `src/engine/referee.ts` `resetGame()` 是唯一批量复位点。**难度选择跨局保留**——`resetGame()` 不重置 difficulty（玩家选了困难，再战一局仍是困难）。
- 静音开关、难度选择是**新的可变状态**，各自单独成域（`src/state/audio.ts`、`src/state/difficulty.ts`），遵循 M1 §1.2「集中 store + 可变」。

---

## 3. 音效系统设计（`src/audio/`）

### 3.1 模块划分（延续 M1「多小文件」）

```
src/audio/
├─ context.ts   # AudioContext 懒加载 + 首手势 resume + 主增益 + 静音；全程 try/catch 降级
├─ synth.ts     # 合成原语：tone(振荡器+ADSR包络) / noise(白噪声爆发) / sweep(扫频) / chord
├─ sfx.ts       # 具名 cue 表：把每个事件映射到一组 synth 原语调用
└─ index.ts     # 对外：initAudio() / sfx(name) / toggleMute() / isMuted()
```

- `context.ts`：`AudioContext` **懒创建**（首个 `initAudio()` 时），挂一个 master `GainNode`（音量来自 config，静音时 gain→0）。`initAudio()` 幂等，若 context 处于 `suspended` 则 `resume()`。全部包 try/catch。
- `synth.ts`：纯 Web Audio 合成，**零音频文件**。原语示例（具体波形/包络在实现期定，SPEC 给方向）：
  - `tone(freq, dur, {type, attack, decay, sustain, release, gain})`
  - `noiseBurst(dur, {filter, gain})`
  - `sweep(f0, f1, dur, {type, gain})`
  - `arp(freqs[], step, {type})`
- `sfx.ts`：每个 cue 是若干原语的组合（听感设计方向，可在 M2 内调）：
  - `attackLong`：明亮上行方波 blip（绿色拳气感）
  - `attackShort`：下行锯齿 + 短噪声（刀光劈落感）
  - `win`：短促上行琶音（叮）
  - `crit`：更亮、加一层高频 + 轻噪
  - `combo`：叠加音高随连击升高（可传 combo 数微调）
  - `loss`：下行小二度、闷
  - `heavy`：低频 + 噪声爆发（重）
  - `liq`：低频扫频下坠 + 长噪声（爆仓的"沉"）
  - `victory`：三音上行小号式 fanfare
  - `defeat`：下行小调三音
  - `skillMartin/Grid/Turtle/Shield`：各一段短特征音（区分四流派）
  - `bossWarn`：低频脉冲预警
  - `spike`：瞬时高频 zap + 噪声
  - `impact`（可选）：短冲击
  - `uiClick`（可选）：极短轻响

### 3.2 主增益与静音

- `src/config.ts` 新增 `AUDIO` 段（**只放主控参数**，各 cue 的合成细节就近放 `sfx.ts`，对齐 M1 §3.7 就近原则）：
  ```
  AUDIO = { MASTER_GAIN: 0.35, ENABLED_DEFAULT: true }
  ```
- 静音状态：`src/state/audio.ts` → `audio = { muted: false }`（默认不静音，`ENABLED_DEFAULT` 决定初值）。
- 静音入口（二选一或都做，实现期定）：
  - 键盘 `M` 键切静音（`src/input/keyboard.ts` 加分支）。
  - HUD 一个小喇叭按钮（`index.html` + `src/ui/` 加一处，靠近 `padstat` 或 `symEl`，**不重排布局**）。
  - 切换时 `announce('音效 ON/OFF', …)`，与现有「震动提醒 ON/OFF」一致的反馈风格。

### 3.3 防破坏约束（呼应 §1.2/§1.3）

- 所有 `sfx(...)` 调用点**只增不改**：在现有 `fx*/announce` 语句旁**加一行**，不改其参数、不改控制流。
- `sfx()` 内部若 context 未初始化或异常，**静默 return**，不抛。
- 音效**不得**引入新的 `setInterval`/长时定时器去驱动逻辑；只是即发即忘的 `AudioBufferSourceNode`/`OscillatorNode`，播完即由 GC 回收。

---

## 4. 难度分级设计

### 4.1 状态与 profile

- 新状态域 `src/state/difficulty.ts`：
  ```
  export type Level = 'easy' | 'normal' | 'hard';
  export const difficulty = { level: 'normal' as Level };
  ```
- `src/config.ts` 新增 `DIFFICULTY` profiles（**普通全 1.0**；简单/困难为**建议起始值**，M2 内可调平衡）：
  ```
  DIFFICULTY = {
    easy:   { moveMul: 1.40, moveRandMul: 1.20, spikeMul: 0.70, fundingMul: 0.60, spikeRollMul: 0.85 },
    normal: { moveMul: 1.00, moveRandMul: 1.00, spikeMul: 1.00, fundingMul: 1.00, spikeRollMul: 1.00 },
    hard:   { moveMul: 0.65, moveRandMul: 0.80, spikeMul: 1.35, fundingMul: 1.60, spikeRollMul: 1.15 },
  }
  ```
  语义：`moveMul<1` = 出招更频繁（更难）；`spikeMul>1` = 插针更狠；`fundingMul>1` = 吸血更快；`spikeRollMul` 调插针出现概率阈值。

### 4.2 `boss.ts` 接线（唯一改动的引擎文件）

`bossAI()` 读取 `DIFFICULTY[difficulty.level]`，把乘子作用在 `rng()` 之后：

```
const prof = DIFFICULTY[difficulty.level];
game.nextBossMove = market.t + BOSS.MOVE_BASE*prof.moveMul + rng()*BOSS.MOVE_RAND*prof.moveRandMul;
const roll = rng();
if (roll < BOSS.SPIKE_ROLL*prof.spikeRollMul && canFake) { ... 
   market.impulse = (rng()<0.5?-1:1) * (SIM.SPIKE_MAG_BASE + rng()*SIM.SPIKE_MAG_RAND) * prof.spikeMul; ... }
else if (roll < BOSS.JAM_ROLL) { ... }        // JAM 分支不受难度影响（保持简单），或可选加乘子
else if (account.pos) { const drain = Math.abs(account.pos)*market.price*BOSS.FUNDING_RATE*prof.fundingMul; ... }
```

**parity 校验**：普通档 `prof` 全 1.0 → 每个表达式 `x*1.0===x`，且 rng 调用次数不变 → 与 M1 bit-identical。

> 注意 JAM 分支阈值用的是 `roll < BOSS.JAM_ROLL`；若给 SPIKE_ROLL 乘了 `spikeRollMul`，两个分支边界会随之移动——这是**期望**的难度效果（插针概率变化），但要在 SPEC/注释里写清，并确保普通档 `spikeRollMul=1.0` 时边界=原值。

### 4.3 难度菜单 UI

- `index.html` 加一个难度选择 overlay（复用 `#overlay` 的样式思路，或新增 `#diffMenu`）：三个按钮「🐢 简单 / ⚔ 普通 / 🔥 困难」+ 简短说明。
- 出现时机：
  - **首次进入**：ROUND 1 之前先出难度菜单（挡住开局的 ROUND1/FIGHT 播报直到选定）。
  - **再战时**：KO 面板「再来一局」旁提供「换难度」入口，或 KO 后回到难度菜单。实现期二选一，SPEC 倾向「KO 面板保留快速再战（沿用当前难度）+ 一个小‘换难度’按钮回菜单」。
- 选定后：写 `difficulty.level` → 触发 `resetGame()` → 正常开局。`resetGame()` **不清难度**。
- HUD 加一个难度徽标（如 `bossState` 旁或 `symEl` 区），显示当前档，**不重排布局**。
- 新绑定放 `src/input/bindings.ts`；难度菜单模块建议 `src/ui/difficultyMenu.ts`。

### 4.4 与音效的协同

难度菜单的首次点击天然是「首个用户手势」——在此调用 `initAudio()` 顺理成章（解决 AudioContext 自动播放限制）。

---

## 5. 目录结构增量（在 M1 基础上）

```
trade-fighter/src/
├─ audio/                 # 新增
│  ├─ context.ts  synth.ts  sfx.ts  index.ts
├─ state/
│  ├─ audio.ts            # 新增：静音状态
│  ├─ difficulty.ts       # 新增：难度状态
│  └─ index.ts            # 桶文件追加导出
├─ ui/
│  └─ difficultyMenu.ts   # 新增：难度菜单
├─ config.ts              # 追加 AUDIO / DIFFICULTY 段
├─ engine/boss.ts         # 改：读难度 profile（唯一改动的引擎文件）
├─ input/{keyboard,bindings,gamepad}.ts  # 改：initAudio() 挂钩 + 静音键/难度绑定
└─ (account/referee/skills/live/boss/ui) # 改：并列插入 sfx(...) 调用（只增行）
trade-fighter/tests/
├─ audio.test.ts          # 新增
├─ difficulty.test.ts     # 新增
└─ (现有 55 用例保持不动，继续全绿)
```

> 单文件仍守 M1 上限：200–400 行为宜、800 上限。`sfx.ts` 若膨胀可再拆 `sfx/` 子目录。

---

## 6. 测试策略（Vitest）

### 6.1 回归护栏（最高优先级）

- **M1 的 55 个用例必须继续全绿，不修改**（普通档=原值的证明）。
- 新增 `difficulty.test.ts`：
  - 普通档下 `bossAI` 产生的 `nextBossMove` 与「不含难度乘子的原公式」**逐位相等**（parity 断言，注入固定 rng）。
  - 简单/困难档下 `nextBossMove`、插针幅度、吸血额按 profile 乘子正确缩放（注入固定 rng，断言精确值）。
  - 断言难度档切换不改变 `rng()` 调用次数（例如用计数包装的 rng 源，验证三档调用次数一致）。

### 6.2 音效测试

- jsdom 无 Web Audio → 在 `tests/helpers.ts` 提供 **AudioContext 假件**（记录 `createOscillator/createGain/start/stop` 调用与频率/时长参数）。
- `audio.test.ts`：
  - `initAudio()` 幂等；`suspended` 时调用 `resume()`。
  - `sfx('attackLong')` 触发预期的振荡器（频率/时长在容差内）。
  - 静音时 master gain→0 / 或 `sfx()` 不产声。
  - **降级**：`AudioContext` 缺失或构造抛错时，`initAudio()`/`sfx()` 静默不抛（对齐 §1.1-5）。
  - 音效调用**不改**任何玩法状态（调 `sfx` 前后 `account/market/skills` 快照相等）。
- 覆盖率：`src/audio/**`、`src/state/difficulty.ts`、`boss.ts` 难度分支纳入统计，纯逻辑部分 ≥80%（合成/DOM 部分可较低，对齐 M1 §4）。

---

## 7. 执行步骤（新会话按序推进，每步验证普通档 parity）

> 每步后跑 `npm run test`：**M1 的 55 用例任何一个变红 = 破坏了普通档 parity，立即回退。**

1. **难度骨架**：建 `state/difficulty.ts` + `config.ts` 的 `DIFFICULTY`（普通全 1.0）。`boss.ts` 接入 profile。跑测试确认 55 全绿（普通=原值）。补 `difficulty.test.ts`（含 parity 断言）。
2. **难度菜单**：`ui/difficultyMenu.ts` + `index.html` overlay + `bindings.ts` 绑定 + `resetGame` 保留难度 + HUD 徽标。浏览器验证三档切换、再战保留难度。
3. **音频引擎**：`audio/context.ts` + `synth.ts`（合成原语）+ `initAudio()`。在首次输入处挂 `initAudio()`。
4. **音效 cue 表**：`audio/sfx.ts` + `index.ts`。补 `audio.test.ts`（含假件 + 降级）。
5. **接线**：按 §2.1 表，在各演出点**并列加一行 `sfx(...)`**（account/referee/skills/boss/live）。每接一处，跑测试确认玩法状态快照不变。
6. **静音开关**：`state/audio.ts` + `M` 键 / 小喇叭按钮 + 反馈播报。
7. **平衡微调**：浏览器实玩三档，调 `DIFFICULTY` 简单/困难乘子与各 cue 听感（普通档乘子恒为 1.0，不动）。
8. **测试与覆盖率**：`npm run test` 全绿（含新用例）；覆盖率达标。
9. **回归验收**（§8）。
10. **代码审查**：并行 parity 审查——重点核对普通档 bit-identical、音效零副作用、rng 流不变。

---

## 8. 验收标准（M2 Done 的定义）

- [ ] `npm run build` 无错、`tsconfig strict` 零类型错误。
- [ ] **普通档逐帧一致**：难度选普通时，玩法/数值/特效/手感与 M1 完全一致；**M1 的 55 个测试不改且全绿**。
- [ ] **音效**：打击/必杀/爆仓/胜利等节点有合成音效，**无任何外部音频文件**；受限环境（无 Web Audio）静默降级不报错；可一键静音，静音后逐帧行为不变。
- [ ] **难度**：开局前菜单可选简单/普通/困难；简单/困难按 profile 正确缩放庄家出招频率与强度；再战保留所选难度；HUD 显示当前档。
- [ ] 五个关键要点（M1 §1.1 四点 + M2 §1.1-5 Web Audio 降级）全部成立。
- [ ] 难度切换不改变 `rng()` 调用次数（随机流不变）。
- [ ] `npm run test` 全绿（55 旧 + 新增）；`src/audio`/`difficulty`/`boss` 难度分支覆盖率达标。
- [ ] 无单文件 >800 行；无 `console.log` 残留。
- [ ] 未触碰 §1.4 红线（无连招/新必杀技/新手引导/多标的/新依赖/核心数值改动）。

---

## 9. M2.5 预案（本次不做，仅记录设计方向，避免重复决策）

> 用户已就必杀技槽位做出决策：**翻页/第二页**。以下留给 M2.5 SPEC 展开。

- **连招系统（连招）**：在一个时间窗内链式使用招式/必杀技给予加成（伤害/播报/音效升级）。需定义窗口、加成曲线、与现有 `combo`（连续盈利平仓）的区分与叠加关系。
- **新必杀技**：
  - **定投（DCA）**：定时/定额分批建仓，摊薄成本；代价是单边行情摊平亏损、占用资金。
  - **金字塔加仓（Pyramid）**：顺势逐级加仓放大盈利；代价是回撤时反噬剧烈。
  - **UI 槽位（已决策：翻页）**：必杀技栏分两页，现有 4 个在第一页，新技能放第二页；手柄用 `RB+键` 或长按切页，键盘 `5-8`。需扩 `refreshSpecials`/`skillbar` 与 `index.html` 的必杀技区，并加翻页状态。
- **新手引导**：前三局强制低杠杆（`setLev` 上限钳制）+ 手把手提示 overlay（分步高亮资金流/开仓/止损）。需引导状态机与「已完成引导」的持久化（localStorage，属 M3 存档范畴的轻量前身，评估是否提前）。

---

## 10. 给新会话的开场指令（可直接粘贴）

```
加载本目录 SPEC-M2.md，在 trade-fighter/（M1 产物）之上执行 M2「聚焦手感」：
Web Audio 合成音效 + 难度分级（开局前菜单）。
严格遵守 §1 约束——尤其「普通档 = M1 逐帧一致（bit-identical）」与「音效零副作用」，
难度乘子一律作用在 rng() 之后、不改随机流；M1 的 55 个测试不得修改且须全绿。
按 §7 步骤逐步推进、每步验证普通档 parity，最终满足 §8 全部验收标准。
连招/新必杀技/新手引导不在本次范围（§9 已留预案）。
M1 产物、M1 SPEC(SPEC.md)、立项文档、原型均在本目录，随时对照。
```

---

## 附：与立项文档的对应

- 立项文档 §4.3「M2 · 内容与手感打磨」原列：音效、难度分级、连招、更多必杀技、新手引导。
- 本 SPEC 按用户决策**将 M2 收窄为「音效 + 难度分级」**（聚焦手感、快速验收），其余项转入 M2.5（§9）。此收窄是执行期显式决策，属里程碑拆分，不改变立项目标。
