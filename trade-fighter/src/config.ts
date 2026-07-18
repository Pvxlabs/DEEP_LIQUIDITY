/**
 * 全局数值配置 · SPEC §3 数值收敛清单
 *
 * 规则：所有值与原型 `trade-fighter_9.html` **逐一保持不变**，仅做集中与命名。
 * 这是 M2 平衡性调整的地基。FX 纯视觉时序（各 anim duration）按 SPEC §3.7
 * 就近保留在各 fx 模块内，不进本文件（本文件优先承载玩法/平衡数值）。
 */

/* ═══ 3.1 对局与账户（原型 L383-387）═══ */
export const START_HP = 10000; // 账户初始权益
export const ROUND_HP = 10; // 本局筹码：±10 U 定胜负
export const HP_SCALE = 10; // 1 U = 10 HP，双方各 100 HP
export const TICK_MS = 100;
export const TICKS_PER_CANDLE = 10;
export const LEAD = 30; // 模拟盘资金流领先价格的 tick 数
export const FEE = 0.0005;
export const SIZES = [20, 50, 100, 200, 300] as const; // 每招保证金(U)，仓位=保证金×杠杆
export const MAXC = 120; // K 线最大保留根数
export const MAXF = 240; // 资金流最大保留点数

export const LEV_MIN = 1;
export const LEV_MAX = 100;
export const LEV_DEFAULT = 10;
export const SIZE_IDX_DEFAULT = 2;

/* ═══ 3.2 模拟市场（L405-409, L497-504）═══ */
export const SIM = {
  // flowRaw 三段正弦 + 噪声
  FLOW_SIN: [
    { amp: 0.55, freq: 0.011, phase: 0 },
    { amp: 0.3, freq: 0.0047, phase: 1.7 },
    { amp: 0.25, freq: 0.0023, phase: 0.6 },
  ],
  FLOW_NOISE: 0.22, // (rand-.5)*.22
  JAM_NOISE: 1.1, // 震荡陷阱额外 (rand-.5)*1.1
  // 价格推进
  FLOW_GAIN: 4.5, // lagged*4.5
  NOISE: 16, // (rand-.5)*16
  IMPULSE_DECAY_TICK: 4, // impulseTicks===4 时反冲
  IMPULSE_DECAY_MUL: -0.55,
  PRICE_FLOOR: 1000,
  // 插针脉冲幅度（庄家 spike / boss 共用）
  SPIKE_MAG_BASE: 28,
  SPIKE_MAG_RAND: 22,
  IMPULSE_TICKS: 10,
} as const;

/* ═══ 3.3 实盘（L437-497, L465-482）═══ */
export const LIVE = {
  FAIL_TIMEOUT_MS: 6000, // 首帧超时判失败，故障转移
  STALL_MS: 8000, // 断流阈值
  WATCHDOG_MS: 4000, // 看门狗轮询间隔
  VOL_WIN: 80, // 滚动均量窗口
  TANH_DIV: 1.6, // tanh 归一分母系数
} as const;

export const SPIKE = {
  RET_WIN_MAX: 300, // retWin 最大长度
  RET_WIN_MIN: 50, // 触发所需最小样本
  FLOOR: 0.0004, // 触发下限
  SIGMA_MUL: 6, // sig*6
  CD: 300, // 冷却（tick）
} as const;

/* ═══ 3.4 结算/强平/连击（L657-696）═══ */
export const WIN_THRESH = ROUND_HP * 0.03;
export const LOSS_THRESH = -ROUND_HP * 0.03;
export const CRIT_THRESH = ROUND_HP * 0.12;
export const HEAVY_LOSS_THRESH = -ROUND_HP * 0.25;
export const LIQ_RATIO = 0.9; // liqPrice: entry*.9/lev；checkLiq: upnl<=-margin*.9
export const COMBO_SHOW_AT = 2;
export const COMBO_ANNOUNCE = [3, 5] as const;

/* ═══ 3.5 必杀技（L536-582, L590-618）═══ */
export const MARTIN = { MULT_MAX: 8, MULT_STEP: 2 } as const;
export const GRID = {
  DURATION: 200,
  CD: 650,
  STEP_RATIO: 0.0008,
  UNIT_DIV: 3,
  LEVELS: 3, // 图上 ±3 档网格线
} as const;
export const TURTLE = {
  DURATION: 300,
  CD: 800,
  MIN_SIGNAL: 0.08,
  SIZE_MUL: 1.5,
  RETRACE: 0.0012,
  SMOOTH_WIN: 20,
} as const;
export const SHIELD = { CD: 200, DIST_RATIO: 0.5 } as const;

/* ═══ 3.6 庄家 AI / 信号（L726-752, L1313-1320）═══ */
export const BOSS = {
  MOVE_BASE: 150,
  MOVE_RAND: 250,
  SPIKE_ROLL: 0.45,
  JAM_ROLL: 0.75,
  SPIKE_DELAY_MS: 1400,
  JAM_DURATION: 100,
  FUNDING_RATE: 0.0004,
} as const;

export const SIGNAL_THRESH = 0.45; // checkSignal：|f|>.45 视为方向信号
export const PREDICT_THRESH = 0.18; // HUD 预测：均值 >.18/<-.18
export const SMOOTH_WIN = 20; // HUD/海龟 均值窗口
