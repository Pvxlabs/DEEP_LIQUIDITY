/** 必杀·马丁反击 · 原型 skillMartin（L536）。需先亏一场积累倍率方可反打。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { game } from '../state/game.ts';
import { SIZES } from '../config.ts';
import { announce } from '../ui/announcer.ts';
import { addLog } from '../ui/log.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit } from '../fx/core.ts';
import { fxCutIn, fxLines, fxFlash, fxBurst } from '../fx/dom.ts';
import { trade } from '../engine/account.ts';

export function skillMartin(): void {
  if (game.gameOver) return;
  if (skills.martinMult <= 1 || !skills.lastCloseDir) {
    announce('需先亏一场才能反击', '#6E6A92', 22);
    return;
  }
  const q =
    (SIZES[account.sizeIdx] * skills.martinMult * account.lev) / market.price *
    skills.lastCloseDir;
  buzz(0.7, 0.7, 260);
  fxCutIn(
    '马丁反击 ×' + skills.martinMult,
    '#FF8A3C',
    'MARTINGALE · DOUBLE OR NOTHING',
  );
  addLog('🎲 必杀·马丁反击 ×' + skills.martinMult, 'y');
  fxLines();
  fxFlash('rgba(255,138,60,.4)');
  fxBurst(50, 45, '#FF8A3C', 22);
  bigHit();
  hitStop(160);
  trade(q, true);
}
