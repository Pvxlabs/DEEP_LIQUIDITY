/** 测试公共设施：DOM 桩 + 状态复位。 */
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { skills } from '../src/state/skills.ts';
import { stat } from '../src/state/stats.ts';
import { game } from '../src/state/game.ts';
import { live, spike } from '../src/state/live.ts';
import { clearFreeze } from '../src/fx/core.ts';
import { resetRng, setRng } from '../src/util/rng.ts';
import { START_HP, LEV_DEFAULT, SIZE_IDX_DEFAULT } from '../src/config.ts';

/** 注入演出层依赖的容器元素，避免 fx/announce/log 触碰 null。 */
export function setupDom(): void {
  document.body.innerHTML = '';
  for (const id of [
    'fx',
    'logList',
    'announcer',
    'bossWarn',
    'bossState',
    'comboEl',
    'overlay',
    'koText',
    'koSub',
  ]) {
    const el = id === 'logList' ? document.createElement('ul') : document.createElement('div');
    el.id = id;
    document.body.appendChild(el);
  }
}

/** 把所有单例状态域复位到初始值，保证用例间隔离。 */
export function resetState(): void {
  account.bal = START_HP;
  account.realized = 0;
  account.pos = 0;
  account.entry = 0;
  account.lev = LEV_DEFAULT;
  account.sizeIdx = SIZE_IDX_DEFAULT;
  account.levAcc = 0;

  market.t = 0;
  market.price = 65000;
  market.flowHist = [];
  market.candles = [];
  market.cur = null;
  market.jamUntil = 0;
  market.impulse = 0;
  market.impulseTicks = 0;

  skills.martinMult = 1;
  skills.lastCloseDir = 0;
  skills.grid = { on: false, until: 0, cd: 0, anchor: 0, lastLv: 0, step: 0 };
  skills.turtle = { on: false, until: 0, cd: 0, peak: 0, dir: 0 };
  skills.shield = { on: false, stop: 0, cd: 0 };

  stat.shots = 0;
  stat.wins = 0;
  stat.losses = 0;
  stat.maxCombo = 0;
  stat.bestHit = 0;
  stat.fees = 0;

  game.gameOver = false;
  game.combo = 0;
  game.hintOn = true;
  game.lastSig = 0;
  game.nextBossMove = 200;

  live.on = false;
  live.ready = false;
  live.ws = null;
  live.src = '';
  live.lastPrice = 0;
  live.tickNet = 0;
  live.volWin = [];
  live.lastMsg = 0;
  live.srcIdx = 0;

  spike.retWin = [];
  spike.spikeCd = 0;

  clearFreeze();
  resetRng();
}

/** 注入常量随机源（默认 0.5 → 噪声项归零，便于确定性断言）。 */
export function stubRng(value = 0.5): void {
  setRng(() => value);
}

/** 每个用例前统一初始化。 */
export function freshEnv(): void {
  setupDom();
  resetState();
}
