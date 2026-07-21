# DEEP//LIQUIDITY v1.2
## 行情辅助观察、Boss 意图与回合复盘系统——Codex 完整实施说明

---

## 0. 本文档的用途

本文档用于指导 Codex 在现有 `DEEP_LIQUIDITY_demo(1).html` 基础上继续开发。

这不是一次 UI 重做，也不是把游戏改造成专业交易终端。开发目标是：

> 在完全保留现有游戏界面、视觉、操作和 10U 轻娱乐对局的基础上，增加一层容易理解的行情观察信息，帮助玩家更准确地选择出击时机，并在平仓和回合结束后解释为什么赢、为什么输。

参考实现文件：

```text
DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html
```

Codex 应当把该参考实现视为功能和交互样例，而不是另起炉灶重新设计。

---

# 1. 产品定位

## 1.1 游戏核心

- 单局目标时长：约 1 分钟。
- 单局胜负筹码：`±10U`。
- 玩家身份：`DIVER-01`。
- Boss：`MAKER-Ω`。
- 操作流程：观察行情 → 做多/做空 → 管理风险 → 平仓 → 复盘。
- 定位：轻量、爽快、可重复游玩的交易格斗游戏。
- 辅助信息只用于帮助判断，不自动代替玩家下单。

## 1.2 必须保留的体验

必须完整保留：

1. 当前 DEEP//LIQUIDITY 的视觉风格。
2. 顶部品牌栏、双方 HP、K 线、资金流、命令栈、协议技能、账户信息、统计栏和特效。
3. `ASCEND//COMMIT`、`DESCEND//COMMIT`、`EXFIL//POSITION` 三个主操作。
4. 10U 胜负条件。
5. 模拟行情。
6. Binance、OKX、Coinbase 公共 WebSocket 行情读取。
7. 明确显示实时模式不执行真实订单。
8. 杠杆、保证金、强平、Boss AI、四种协议、键盘和手柄控制。
9. 原有 DOM id、函数名和事件绑定，除非新增功能确实需要扩展。
10. 单文件 HTML 交付方式。

---

# 2. 不可违反的开发约束

## 2.1 不允许发生的事情

Codex 不得：

- 删除或替换现有界面。
- 改变主色、字体、按钮造型、面板构图或动画风格。
- 把右侧命令栈替换成指标终端。
- 删除现有技能、账户数据、战报或统计。
- 改写 10U 胜负规则。
- 增加复杂的参数设置页面。
- 让玩家必须理解 RSI、MACD、布林带等专业术语才能游戏。
- 使用随机数字伪装成真实概率。
- 把辅助分数称为“胜率”，除非未来完成历史样本校准。
- 自动执行真实交易。
- 因为辅助系统而阻止玩家手动做多、做空或平仓。

## 2.2 正确的开发方式

所有新增内容应当满足：

- **加法式开发**：旧功能不动，只叠加新层。
- **信息压缩**：玩家一眼可理解，不堆满屏幕。
- **游戏化表达**：使用 MARKET STATE、VECTOR、SETUP、WINDOW、TARGET、INVALIDATE、BOSS INTENT。
- **可解释**：每个提示都能从现有价格、K 线和资金流计算得到。
- **玩家最终决策**：提示只是辅助，不代替按钮输入。

---

# 3. 新增功能总览

本次增加四个系统：

## 3.1 TACTICAL ASSIST 信息轨

在现有 HUD 与主战场之间增加一条紧凑信息轨，显示：

1. `MARKET STATE`
2. `FLOW VECTOR`
3. `SETUP`
4. `ATTACK WINDOW`
5. `TARGET / INVALIDATE`
6. `MAKER-Ω INTENT`

## 3.2 市场状态与出击窗口

从现有数据计算：

- 当前市场状态。
- 多周期资金流方向。
- 当前机会形态。
- 出击窗口是否形成、锁定、开放或衰减。
- 目标位、失效位和收益风险比。

## 3.3 Boss 意图前摇

Boss 不再只在攻击发生时突然提示。每次攻击前，信息轨先显示意图和倒计时，让玩家有机会减仓、平仓或停止追击。

## 3.4 AFTER ACTION REPORT

每次平仓在战报中增加诊断；每局结束在原有胜负弹层内增加：

- 战术等级。
- 资金流一致率。
- 攻击窗口使用率。
- 杠杆纪律。
- 最近一次交易的三条主要原因。

---

# 4. UI 实施规范

## 4.1 TACTICAL ASSIST 的位置

插入位置：

```text
现有 #hud 之后
现有 <main> 之前
```

不允许替换任何旧区域。

建议 DOM：

```html
<section id="assistRail">
  <div class="assistInner">
    <div class="assistIntro">...</div>
    <div id="marketStateCell">...</div>
    <div id="vectorCell">...</div>
    <div id="setupCell">...</div>
    <div id="attackWindowCell">...</div>
    <div id="levelsCell">...</div>
    <div id="bossIntentCell">...</div>
  </div>
</section>
```

必须存在以下 id：

```text
assistPhaseEl
marketStateCell
marketStateEl
marketStateMeta
vectorCell
vectorEl
vectorMeta
setupCell
setupEl
setupMeta
attackWindowCell
attackWindowEl
edgeQualityEl
levelsCell
targetEl
invalidEl
payoffEl
bossIntentCell
bossIntentEl
bossIntentMeta
```

## 4.2 桌面端布局

- 高度约 50–54px。
- 与主界面同宽，最大宽度沿用 `1450px`。
- 不改变右侧命令栈宽度。
- 不减少任何原有按钮。
- 每个状态只使用现有项目色彩。

颜色规则：

```text
ASCEND / 正向窗口     #C8FF3D
DESCEND / 负向窗口    #FF5D45
警告 / 衰减           #FFD74A
污染 / 干扰           #A86BFF
扫描 / 中性信息       #57E3D2
```

## 4.3 移动端布局

宽度小于 680px 时：

- 隐藏辅助轨左侧的说明块。
- 六个信息单元使用 `3列 × 2行`。
- 不使用横向滚动作为主要交互。
- 原有三个固定底部操作按钮必须保持可见。
- 不覆盖 K 线或平仓按钮。

## 4.4 回合复盘位置

在现有 `#overlay` 内：

```text
#koText
#koSub
新增 #afterActionReport
#koBtn
```

新增 id：

```text
afterActionReport
aarGradeBlock
aarGrade
aarTitle
aarFlow
aarWindow
aarPressure
aarReasons
```

不得新建第二个独立结算弹窗。

---

# 5. 数据来源

本阶段不接入新 API。

所有辅助信息只使用现有数据：

```text
price
flowHist
candles
cur
jamUntil
live.ready
live.lastMsg
pos
entry
lev
SIZES[sizeIdx]
```

优点：

- 不增加网络失败点。
- 模拟盘与实时盘都能使用。
- 不依赖账户 API 或私钥。
- 可在单文件 HTML 中运行。

---

# 6. TACTICAL ASSIST 数据模型

建议新增：

```js
const tactical = {
  regime: 'SCANNING',
  regimeMeta: 'CALIBRATING',
  regimeConfidence: 0,

  fastFlow: 0,
  tacticalFlow: 0,
  structuralFlow: 0,
  flowAcceleration: 0,
  persistence: 0,

  vectorScore: 0,
  vectorDir: 0,
  attackDir: 0,

  setup: 'NO CLEAN SETUP',
  setupProgress: 0,
  setupTrigger: false,

  windowState: 'CLOSED',
  windowUntil: 0,
  decayUntil: 0,
  windowArmed: true,
  lastWindowDir: 0,

  edgeScore: 0,
  target: 0,
  invalid: 0,
  payoff: 0,
  atr: 0,
  lastUpdatedTick: -1
};
```

该对象只负责观察和解释，不直接执行交易。

---

# 7. 多周期资金流

现有 `flowHist` 已包含归一化资金流。

计算三个时间尺度：

```js
fastFlow       = mean(flowHist.slice(-6));
tacticalFlow   = mean(flowHist.slice(-20));
structuralFlow = mean(flowHist.slice(-60));
```

以 100ms tick 计算，大致代表：

```text
FAST        约 0.6 秒
TACTICAL    约 2 秒
STRUCTURAL  约 6 秒
```

资金流加速度：

```js
flowAcceleration = fastFlow - tacticalFlow;
```

持续性：

```text
最近 20 个样本中，与当前方向相同的样本比例。
```

显示：

```text
FLOW VECTOR
ASCEND +62
FAST +51% / SLOW +38%
```

或：

```text
DESCEND -57
FAST -43% / SLOW -31%
```

---

# 8. 方向分数

方向分数范围：

```text
-100 到 +100
```

推荐计算：

```js
flowComposite =
  0.46 * fastFlow +
  0.34 * tacticalFlow +
  0.20 * structuralFlow;

momentum = (当前价格 - 约5秒前价格) / 约5秒前价格;

momentumNormalized = clamp(
  momentum / max(longVol * 4.2, 0.00055),
  -1,
  1
);

vectorScore = round(
  100 * clamp(
    0.74 * flowComposite +
    0.26 * momentumNormalized,
    -1,
    1
  )
);
```

显示规则：

```text
vectorScore > 0   ASCEND +N
vectorScore < 0   DESCEND -N
绝对值过低        NEUTRAL
```

该数值必须称为 `VECTOR` 或 `SIGNAL STRENGTH`，不能称为胜率。

---

# 9. MARKET STATE

需要识别六种状态：

## 9.1 CONTAMINATED

条件：

```js
t < jamUntil
```

显示：

```text
CONTAMINATED
信号污染 / 暂停追击
```

## 9.2 SHOCK

条件：

```text
最新价格变化显著超过近期波动基线。
```

显示：

```text
SHOCK
瞬时冲击 / 降低压强
```

## 9.3 COMPRESSION

条件：

```text
短周期波动显著低于长周期波动，并且近期价格区间较窄。
```

显示：

```text
COMPRESSION
波动压缩 / 等待释放
```

## 9.4 EXPANSION

条件：

```text
短周期波动显著放大，或价格突破近期结构区间。
```

显示：

```text
EXPANSION
波动扩张 / 防止追晚
```

## 9.5 TREND

条件：

```text
价格动量与资金流方向一致，且资金流持续性较高。
```

显示：

```text
TREND
趋势推进 / 优先顺流
```

## 9.6 RANGE

其他正常情况：

```text
RANGE
区间震荡 / 追单风险
```

市场状态是场景判断，不应直接触发下单。

---

# 10. SETUP 机会形态

第一版识别四种形态。

## 10.1 BREAKOUT//DRIVE

条件：

- 当前价格突破最近结构高点或低点。
- 资金流方向与突破方向一致。
- 当前不是污染或冲击状态。

方向：突破方向。

## 10.2 PULLBACK//RELOAD

条件：

- 当前为 TREND。
- 价格回到短期均衡范围。
- FAST 与 STRUCTURAL 资金流重新同向。
- 资金流加速度重新增强。

方向：原趋势方向。

## 10.3 SWEEP//RECLAIM

条件：

- 当前 K 线短暂刺破前高或前低。
- 收盘或当前价格重新回到原结构范围。
- 资金流开始向收复方向转移。

方向：扫损的反方向。

## 10.4 ABSORPTION//REVERSAL

条件：

- 主动资金流明显单边。
- 价格响应不足。
- FAST 资金流开始与原方向相反。

方向：原主动流的反方向。

## 10.5 SETUP FORMING

方向已经形成，但结构条件未闭合：

```text
SETUP FORMING
3/5 CONDITIONS
```

## 10.6 NO CLEAN SETUP

没有清晰机会：

```text
NO CLEAN SETUP
0/5 CONDITIONS
```

---

# 11. ATTACK WINDOW 状态机

必须使用状态机，不能每次刷新随机生成倒计时。

状态：

```text
CLOSED
FORMING
LOCKED
OPEN
DECAY
```

## 11.1 CLOSED

- 无方向。
- 数据污染。
- 冲击状态。
- Edge 过低。

## 11.2 FORMING

- 有方向。
- 部分条件成立。
- 不建议立即攻击。

## 11.3 LOCKED

- 方向和环境较清晰。
- 仍然等待最后结构触发。

## 11.4 OPEN

建议条件：

```text
SETUP 已触发
Edge >= 68
非 SHOCK
非 CONTAMINATED
有明确 attackDir
```

窗口持续约：

```text
1.8–3.0 秒
```

显示：

```text
OPEN 2.1s
EDGE 76
```

## 11.5 DECAY

以下情况进入衰减：

- 窗口时间结束。
- Edge 明显下降。
- Setup 方向发生变化。

显示：

```text
EDGE DECAY
EDGE 54
```

必须设置重新武装条件，避免同一信号每一帧重复开启窗口。

推荐：

```text
Edge 跌回 55 以下后，下一次重新越过阈值才能重新开启。
```

---

# 12. Edge 分数

Edge 范围：

```text
0–100
```

仅表示当前机会质量，不表示真实胜率。

推荐组合：

```js
edgeScore =
  abs(vectorScore) * 0.48 +
  persistence * 20 +
  min(abs(flowAcceleration) * 110, 16) +
  setupProgress * 4 +
  regimeBonus;
```

推荐 regimeBonus：

```text
TREND          +10
EXPANSION      +12
COMPRESSION     +3
RANGE           +1
SHOCK          -30
CONTAMINATED   -45
```

最终限制在 0–100。

---

# 13. TARGET / INVALIDATE

使用现有 K 线计算简化 ATR。

```js
stopDistance = max(
  ATR * 0.72,
  price * 最小距离
);
```

模拟盘最小距离可使用：

```text
0.062%
```

实时盘最小距离可使用：

```text
0.038%
```

默认收益风险比：

```text
1.8R
```

高质量机会可提高至：

```text
2.1R
```

计算：

```js
invalid = price - attackDir * stopDistance;
target  = price + attackDir * stopDistance * payoff;
```

重要规则：

- 玩家未持仓：显示当前机会的动态目标和失效位。
- 玩家已持仓：固定显示开仓时保存的目标和失效位，不随每个 tick 漂移。
- 不自动触发止盈止损。
- 原有 `FAILSAFE//AEGIS` 逻辑保持不变。

---

# 14. 辅助阶段文字

辅助轨左侧阶段：

```text
OBSERVE  无机会
TRACK    机会形成中
LOCK     条件接近闭合
COMMIT   攻击窗口开放
MANAGE   已持仓，管理退出
```

移动端可隐藏该说明块，以节省空间。

---

# 15. Boss 意图系统

## 15.1 目标

Boss 攻击不能完全随机且无前兆。玩家应该能从信息中提前采取动作。

## 15.2 状态机

```text
IDLE
TELEGRAPH
EXECUTE
RECOVERY
IDLE
```

建议对象：

```js
const bossIntent = {
  stage: 'IDLE',
  type: 'OBSERVE',
  executeAt: 0,
  recoverUntil: 0,
  dir: 0,
  label: 'OBSERVING',
  meta: 'NO ACTIVE LOCK'
};
```

## 15.3 LIQUIDITY SPIKE

前摇：约 2.2 秒。

第一阶段：

```text
DEPTH COLLAPSE
LIQUIDITY SPIKE CHARGING
```

距离冲击小于 0.9 秒时显示方向：

```text
ASCEND IMPACT 0.7s
```

或：

```text
DESCEND IMPACT 0.7s
```

到时执行原有插针、闪光、MAKER 出场和 hit-stop。

实时行情模式不能篡改真实价格，因此实时模式下不计划模拟插针。

## 15.4 SIGNAL CONTAMINATION

前摇：约 1.8 秒。

```text
TRAP FORMING
SIGNAL NOISE BUILDING · 1.5s
```

执行后保留原有 10 秒污染机制。

## 15.5 CARRY DRAIN

只有玩家持仓时出现。

前摇：约 2 秒。

```text
POSITION TRACKED
CARRY DRAIN LOCKING · 1.6s
```

执行时保留原资金费率抽离效果。

## 15.6 RECOVERY

攻击后显示：

```text
RECOVERING
THREAT LOW
```

持续约 1.6 秒。

## 15.7 无主动攻击时

可以根据当前市场状态显示被动信息：

```text
COMPRESSION:
LIQUIDITY BUILDING
POTENTIAL IMPACT PREP
```

```text
玩家持仓:
POSITION TRACKED
MAKER WATCHING EXPOSURE
```

```text
普通空闲:
OBSERVING
NO ACTIVE LOCK
```

---

# 16. 开仓快照

每当仓位从 `FLAT` 变为非零时，保存开仓时的辅助状态：

```js
activeTradeContext = {
  dir,
  source,
  entryTick,
  entryPrice,
  leverage,
  marginLoad,
  regime,
  vectorScore,
  vectorDir,
  setup,
  windowState,
  edgeScore,
  target,
  invalid,
  payoff
};
```

用途：

- 平仓后判断玩家是否顺流。
- 判断是否在有效窗口入场。
- 判断是否高杠杆。
- 固定持仓期间的目标和失效位。
- 生成回合复盘。

不能用平仓时的信号反推开仓质量，必须保存开仓快照。

---

# 17. 单笔交易诊断

建议诊断类型：

## 17.1 TACTICAL HIT

```text
盈利
方向与资金流一致
在 OPEN 窗口入场
```

## 17.2 LUCKY HIT

```text
盈利
但方向不一致，或没有等待攻击窗口
```

赚钱不代表执行正确。

## 17.3 GOOD LOSS

```text
亏损
但方向、窗口和杠杆纪律正确
```

用于奖励正确执行，不让玩家只根据单笔盈亏学习。

## 17.4 COUNTER-FLOW COMMIT

```text
亏损
开仓方向与辅助方向相反
```

## 17.5 LATE COMMIT

```text
方向可能正确
但在 CLOSED 或 DECAY 阶段入场
```

## 17.6 OVERPRESSURE

```text
亏损
且开仓杠杆 >= 50×
```

## 17.7 FALSE BREAK

```text
BREAKOUT//DRIVE 入场
随后结构失败并亏损
```

## 17.8 HULL BREACH

```text
发生强平
```

## 17.9 SCRATCH EXIT

```text
盈亏很小或接近零
```

---

# 18. 平仓战报

原有 `AFTER-ACTION STREAM` 必须保留。

每次平仓后追加一行：

```text
COACH // TACTICAL HIT · FLOW ALIGNED · WINDOW VALID
```

或：

```text
COACH // LATE COMMIT · FLOW ALIGNED · WINDOW DECAY
```

不要弹出新的全屏窗口，不要中断玩家下一次操作。

---

# 19. 回合复盘

## 19.1 聚合数据

建议保存：

```js
const coach = {
  entries: 0,
  aligned: 0,
  windowEntries: 0,
  lateEntries: 0,
  counterFlow: 0,
  highPressure: 0,
  liquidations: 0,
  reports: []
};
```

## 19.2 三项核心指标

### FLOW ALIGN

```text
aligned / entries
```

### WINDOW USE

```text
windowEntries / entries
```

### PRESSURE DISCIPLINE

基础 100 分，扣除：

- 高杠杆入场。
- 强平。

## 19.3 战术等级

推荐：

```text
S  >= 92
A  >= 82
B  >= 70
C  >= 55
D  < 55
```

等级综合考虑：

- FLOW ALIGN。
- WINDOW USE。
- PRESSURE DISCIPLINE。
- 本局是否盈利。
- 逆流入场次数。
- 入场过晚次数。

## 19.4 复盘原因

结算只显示最近一笔最重要的三条原因，例如：

```text
FLOW ALIGNED / 方向与资金流一致
WINDOW DECAY / 入场已经偏晚
PRESSURE CONTROLLED 10×
```

---

# 20. 与原函数的集成位置

## 20.1 `marketTick()`

在价格和 K 线更新完成后调用：

```js
updateTacticalModel();
```

然后继续：

```js
bossAI();
specialsTick();
checkLiq();
checkWin();
checkSignal(f);
```

## 20.2 `trade(delta, silent)`

- 仓位从 0 变为非零时调用 `beginTradeContext()`。
- 加仓不创建新上下文。
- 反向单造成平仓时，先结算旧上下文。
- 如果反向后翻转方向，为新方向创建新上下文。

## 20.3 `closeAll()`

- 复制 `activeTradeContext`。
- 清空仓位。
- 调用扩展后的 `settle()`。

## 20.4 `settle()`

保留原有盈利、亏损、连击、特效和统计。

只新增：

```js
recordTradeReport(...);
```

## 20.5 `checkLiq()`

强平前保存上下文并生成 `HULL BREACH` 诊断。

## 20.6 `endGame()`

- 如果仍有持仓，记录自动撤离的上下文。
- 保留原胜负文字。
- 调用 `renderAfterActionReport(win)`。

## 20.7 `resetGame()`

额外重置：

```js
resetCoach();
resetTacticalRound();
resetBossIntent(...);
```

## 20.8 `refresh()`

新增：

```js
refreshTacticalUI();
```

不得删除原有刷新内容。

---

# 21. 初始化注意事项

原文件启动时会使用多次 `marketTick()` 预填充历史数据。

预填充阶段不得触发 Boss 攻击。

推荐：

```js
let nextBossMove = 1e9;
```

历史预填充完成后：

```js
resetCoach();
resetTacticalRound();
resetBossIntent(t + 120);
updateTacticalModel();
```

这样首个 Boss 攻击大约在玩家开始后 12 秒出现。

---

# 22. 性能要求

- Tactical model 每个 tick 最多计算一次。
- 使用现有数组的短切片，不扫描无限历史。
- 不创建持续增长的 DOM。
- 交易报告最多保存 12 条。
- 战报仍最多保留原有 30 条。
- 动画优先使用现有 Web Animations API。
- 不增加高频网络连接。
- 不在每帧重复创建对象或定时器。
- 1440×900 桌面端目标 60 FPS。

---

# 23. 可访问性与可读性

- 不依赖颜色作为唯一提示。
- 所有状态同时显示文字。
- 保留现有 `prefers-reduced-motion`。
- 辅助轨使用 `aria-label="行情辅助观察"`。
- 复盘使用 `aria-label="回合战术复盘"`。
- 移动端字体不能小到完全不可辨认。
- 三个主操作按钮始终可点击。

---

# 24. 验收清单

Codex 完成后必须逐项检查：

## 24.1 原功能保护

- [ ] 原界面未被替换。
- [ ] 原有按钮和技能全部存在。
- [ ] 10U 胜负条件未改变。
- [ ] 模拟行情可运行。
- [ ] 实时行情切换代码仍存在。
- [ ] 不执行真实订单。
- [ ] 做多、做空、全平正常。
- [ ] 杠杆和保证金调节正常。
- [ ] 四种协议正常。
- [ ] Boss 攻击正常。
- [ ] 强平正常。
- [ ] 键盘和手柄正常。
- [ ] 重置正常。

## 24.2 新功能

- [ ] MARKET STATE 会更新。
- [ ] VECTOR 会更新。
- [ ] SETUP 会更新。
- [ ] ATTACK WINDOW 使用状态机，不是随机倒计时。
- [ ] TARGET / INVALIDATE 会更新。
- [ ] 持仓后目标和失效位固定为开仓快照。
- [ ] Boss 攻击前显示意图和倒计时。
- [ ] 每次平仓增加 COACH 诊断。
- [ ] 回合结束显示战术等级。
- [ ] 回合结束显示三条复盘原因。
- [ ] 重置后所有辅助状态清空。

## 24.3 技术质量

- [ ] 无重复 id。
- [ ] 无未定义函数。
- [ ] 控制台零错误。
- [ ] 1440×900 无核心按钮丢失。
- [ ] 390×844 三个主操作按钮可见。
- [ ] 移动端六项辅助信息在 3×2 网格中可见。
- [ ] 页面隐藏或游戏结束时不持续制造 DOM。

---

# 25. Codex 最终交付要求

Codex 必须输出：

```text
1. 一份完整可运行的单文件 HTML。
2. 不允许省略任何代码。
3. 不允许使用 TODO。
4. 不允许只输出 diff。
5. 保留全部原功能。
6. 在代码后提供变更摘要。
7. 提供测试清单和已验证结果。
```

建议文件名：

```text
DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html
```

---

# 26. 可直接粘贴给 Codex 的主提示词

```text
请读取并修改我提供的 DEEP_LIQUIDITY_demo(1).html。

这是一次“加法式功能升级”，不是 UI 重做。现有 DEEP//LIQUIDITY 界面、配色、字体、布局、按钮、技能、动画、账户面板、战报、统计、模拟行情、实时行情、Boss AI、键盘、手柄和 10U 胜负机制全部必须保留。

产品目标：
玩家每局约 1 分钟，以 ±10U 轻松娱乐。新增信息只用于辅助观察行情和选择出击时机，不代替玩家操作，不把游戏改造成专业交易终端。

必须新增：

一、TACTICAL ASSIST 信息轨
插入在 #hud 之后、main 之前，显示：
- MARKET STATE
- FLOW VECTOR
- SETUP
- ATTACK WINDOW
- TARGET / INVALIDATE
- MAKER-Ω INTENT

桌面端保持约 52px 高；移动端使用 3列×2行，不横向滚动，不覆盖三个固定操作按钮。

二、MARKET STATE
使用现有 price、flowHist、candles、cur、jamUntil 推导：
- TREND
- RANGE
- COMPRESSION
- EXPANSION
- SHOCK
- CONTAMINATED

三、多周期 FLOW VECTOR
使用 flowHist 最近 6、20、60 个样本计算 FAST、TACTICAL、STRUCTURAL flow，并合成 -100 到 +100 的方向分数。只能称为 VECTOR 或 SIGNAL STRENGTH，不称为胜率。

四、SETUP
识别：
- BREAKOUT//DRIVE
- PULLBACK//RELOAD
- SWEEP//RECLAIM
- ABSORPTION//REVERSAL
- SETUP FORMING
- NO CLEAN SETUP

显示 0/5 至 5/5 条件进度。

五、ATTACK WINDOW 状态机
必须实现：
CLOSED → FORMING → LOCKED → OPEN → DECAY。
OPEN 持续约 1.8–3.0 秒。不能每次刷新随机生成。必须有重新武装条件，避免同一信号重复开启。

六、TARGET / INVALIDATE
使用简化 ATR 计算目标和失效位，默认 1.8R，高质量机会 2.1R。未持仓时动态显示；持仓后固定为开仓快照。不自动止盈止损，不修改 FAILSAFE//AEGIS。

七、Boss 意图
把原 Boss AI 扩展为 IDLE / TELEGRAPH / EXECUTE / RECOVERY。
- LIQUIDITY SPIKE 前摇约 2.2 秒，最后 0.9 秒显示冲击方向。
- SIGNAL CONTAMINATION 前摇约 1.8 秒。
- CARRY DRAIN 前摇约 2 秒，仅持仓时出现。
- 攻击后显示 RECOVERING / THREAT LOW。
保留原攻击特效和伤害逻辑。实时行情模式下不得制造模拟价格插针。

八、开仓快照与交易诊断
仓位从 FLAT 变为非零时保存：方向、价格、杠杆、市场状态、vector、setup、window、edge、target、invalid。
平仓后在原 AFTER-ACTION STREAM 增加：
- TACTICAL HIT
- LUCKY HIT
- GOOD LOSS
- COUNTER-FLOW COMMIT
- LATE COMMIT
- OVERPRESSURE
- FALSE BREAK
- HULL BREACH
- SCRATCH EXIT

九、回合 AFTER ACTION REPORT
在原 #overlay 内、#koSub 后增加：
- TACTICAL GRADE：S/A/B/C/D
- FLOW ALIGN
- WINDOW USE
- PRESSURE DISCIPLINE
- 最近交易三条原因
不要创建第二个结算弹窗。

十、功能保护
- ROUND_HP 必须继续为 10。
- START_HP、手续费、杠杆、保证金、强平公式和协议逻辑不能被辅助系统擅自改写。
- 做多、做空和平仓永远允许玩家手动执行；辅助系统不能禁用按钮。
- 所有实时连接仍然只读公开行情，永久显示 NO ORDER EXECUTION。
- 尽量保留原 DOM id 和函数名。

完成后进行静态和运行审计：
- 无重复 id。
- 无未定义函数。
- 控制台零错误。
- 1440×900 核心按钮可见。
- 390×844 三个固定主操作按钮可见。
- 重置后辅助状态、Boss 意图和回合复盘全部清空。

最终直接输出完整单文件 HTML，不使用省略号、伪代码或 TODO。代码后输出变更摘要和测试结果。
```

---

# 27. 最终判断标准

这次升级是否成功，不看增加了多少指标，而看以下三个结果：

1. 玩家是否更容易看懂“现在该不该出手”。
2. 玩家是否能提前识别 Boss 的攻击前摇。
3. 玩家在一局结束后是否知道自己赢或输的主要原因。

只要新增功能破坏了原有 1 分钟轻娱乐节奏，就应当删减，而不是继续堆信息。
