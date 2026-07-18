/** 必杀·网格结界 · 原型 skillGrid（L546）+ specialsTick 的 grid 分支（L591）。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { game } from '../state/game.ts';
import { SIZES, GRID } from '../config.ts';
import { announce } from '../ui/announcer.ts';
import { addLog } from '../ui/log.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop } from '../fx/core.ts';
import { fxCutIn, fxRing } from '../fx/dom.ts';
import { trade } from '../engine/account.ts';

export function skillGrid(): void {
  if (game.gameOver) return;
  const { grid } = skills;
  if (grid.on) {
    announce('结界已展开', '#6E6A92', 20);
    return;
  }
  if (market.t < grid.cd) {
    announce('网格冷却中 ' + Math.ceil((grid.cd - market.t) / 10) + 's', '#6E6A92', 20);
    return;
  }
  grid.on = true;
  grid.until = market.t + GRID.DURATION;
  grid.cd = market.t + GRID.CD;
  grid.anchor = market.price;
  grid.lastLv = 0;
  grid.step = market.price * GRID.STEP_RATIO;
  buzz(0.4, 0.4, 180);
  fxCutIn('网格结界', '#4FB6FF', 'GRID FIELD · DEPLOYED');
  addLog('🕸 必杀·网格结界展开 20s', 'y');
  fxRing('#4FB6FF');
  setTimeout(() => fxRing('#7FE9FF'), 140);
  setTimeout(() => fxRing('#4FB6FF'), 280);
  hitStop(120);
}

/** 网格结界的每 tick 逻辑：跨档反向补单。 */
export function tickGrid(): void {
  const { grid } = skills;
  if (!grid.on) return;
  if (market.t >= grid.until) {
    grid.on = false;
    announce('结界消散', '#6E6A92', 20);
  } else {
    const lv = Math.round((market.price - grid.anchor) / grid.step);
    if (lv !== grid.lastLv) {
      const unit = (SIZES[account.sizeIdx] * account.lev) / market.price / GRID.UNIT_DIV;
      trade(
        -Math.sign(lv - grid.lastLv) * Math.abs(lv - grid.lastLv) * unit,
        true,
      );
      grid.lastLv = lv;
    }
  }
}
