/** 必杀·止损护盾 · 原型 skillShield（L570）+ specialsTick 的 shield 分支（L610）。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { game } from '../state/game.ts';
import { SHIELD } from '../config.ts';
import { fmt } from '../util/format.ts';
import { announce } from '../ui/announcer.ts';
import { addLog } from '../ui/log.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop } from '../fx/core.ts';
import { fxCutIn, fxRing, fxSpark } from '../fx/dom.ts';
import { closeAll, margin } from '../engine/account.ts';

export function skillShield(): void {
  if (game.gameOver) return;
  const { shield } = skills;
  if (!account.pos) {
    announce('无仓可护', '#6E6A92', 20);
    return;
  }
  if (shield.on) {
    announce('护盾已生效', '#6E6A92', 20);
    return;
  }
  if (market.t < shield.cd) {
    announce('护盾冷却中 ' + Math.ceil((shield.cd - market.t) / 10) + 's', '#6E6A92', 20);
    return;
  }
  shield.on = true;
  shield.cd = market.t + SHIELD.CD;
  const dist = (margin() * SHIELD.DIST_RATIO) / Math.abs(account.pos);
  shield.stop = account.pos > 0 ? market.price - dist : market.price + dist;
  buzz(0.4, 0.4, 180);
  fxCutIn('止损护盾', '#B49CFF', 'STOP SHIELD');
  addLog('🛡 必杀·止损护盾 @' + fmt(shield.stop, 1), 'y');
  fxRing('#B49CFF', 15, 10);
  setTimeout(() => fxRing('#CBBAFF', 15, 10), 160);
  hitStop(100);
}

/** 止损护盾的每 tick 逻辑：触及止损价即自动平仓。 */
export function tickShield(): void {
  const { shield } = skills;
  if (!shield.on) return;
  if (!account.pos) {
    shield.on = false;
  } else if (
    (account.pos > 0 && market.price <= shield.stop) ||
    (account.pos < 0 && market.price >= shield.stop)
  ) {
    shield.on = false;
    closeAll(true);
    announce('🛡 护盾触发 · 自动止损', '#8A7CFF', 28);
    buzz(0.3, 0.3, 150);
    fxRing('#B49CFF', 15, 10);
    fxSpark(15, 10, '#B49CFF');
    addLog('🛡 护盾触发自动止损', 'y');
  }
}
