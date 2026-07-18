/** 必杀·海龟冲锋 · 原型 skillTurtle（L557）+ specialsTick 的 turtle 分支（L602）。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { game } from '../state/game.ts';
import { SIZES, TURTLE } from '../config.ts';
import { announce } from '../ui/announcer.ts';
import { addLog } from '../ui/log.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit } from '../fx/core.ts';
import { fxCutIn, fxLines, fxCharge, fxFlash } from '../fx/dom.ts';
import { trade, closeAll } from '../engine/account.ts';

export function skillTurtle(): void {
  if (game.gameOver) return;
  const { turtle } = skills;
  if (turtle.on) {
    announce('冲锋进行中', '#6E6A92', 20);
    return;
  }
  if (market.t < turtle.cd) {
    announce('海龟冷却中 ' + Math.ceil((turtle.cd - market.t) / 10) + 's', '#6E6A92', 20);
    return;
  }
  const hist = market.flowHist;
  const sm =
    hist.slice(-TURTLE.SMOOTH_WIN).reduce((a, b) => a + b, 0) /
    Math.max(1, Math.min(TURTLE.SMOOTH_WIN, hist.length));
  if (Math.abs(sm) < TURTLE.MIN_SIGNAL) {
    announce('信号不明，无法冲锋', '#6E6A92', 22);
    return;
  }
  turtle.on = true;
  turtle.dir = sm > 0 ? 1 : -1;
  turtle.until = market.t + TURTLE.DURATION;
  turtle.cd = market.t + TURTLE.CD;
  turtle.peak = market.price;
  buzz(0.5, 0.5, 220);
  fxCutIn('海龟冲锋', '#3EE6A8', 'TREND CHARGE');
  addLog('🐢 必杀·海龟冲锋 (' + (turtle.dir > 0 ? '做多' : '做空') + ')', 'y');
  fxLines();
  setTimeout(() => {
    fxCharge('🐢', turtle.dir);
    fxFlash('rgba(62,230,168,.3)');
    bigHit();
  }, 380);
  hitStop(140);
  trade(
    (turtle.dir * SIZES[account.sizeIdx] * TURTLE.SIZE_MUL * account.lev) /
      market.price,
    true,
  );
}

/** 海龟冲锋的每 tick 逻辑：跟踪峰值，回撤/到期/无仓即收兵。 */
export function tickTurtle(): void {
  const { turtle } = skills;
  if (!turtle.on) return;
  turtle.peak =
    turtle.dir > 0
      ? Math.max(turtle.peak, market.price)
      : Math.min(turtle.peak, market.price);
  const re =
    turtle.dir > 0
      ? (turtle.peak - market.price) / turtle.peak
      : (market.price - turtle.peak) / turtle.peak;
  if (re > TURTLE.RETRACE || market.t >= turtle.until || !account.pos) {
    turtle.on = false;
    if (account.pos) {
      closeAll(true);
      announce('🐢 海龟收兵', '#37E68F', 26);
    }
  }
}
