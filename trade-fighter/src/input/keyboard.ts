/** 键盘映射 · 原型 keydown 监听（L1172-1188）。 */
import { account } from '../state/account.ts';
import { SIZES } from '../config.ts';
import { trade, closeAll, atkQty, setLev } from '../engine/account.ts';
import { resetGame } from '../engine/referee.ts';
import {
  skillMartin,
  skillGrid,
  skillTurtle,
  skillShield,
  cancelSpecials,
} from '../skills/index.ts';

export function installKeyboard(): void {
  addEventListener('keydown', (e) => {
    if (e.repeat) return;
    const k = e.key.toLowerCase();
    if (k === 'j') trade(+atkQty());
    else if (k === 'k') trade(-atkQty());
    else if (k === 'l') closeAll();
    else if (k === 'arrowleft') account.sizeIdx = Math.max(0, account.sizeIdx - 1);
    else if (k === 'arrowright')
      account.sizeIdx = Math.min(SIZES.length - 1, account.sizeIdx + 1);
    else if (k === 'arrowup') {
      setLev(account.lev + 1);
      e.preventDefault();
    } else if (k === 'arrowdown') {
      setLev(account.lev - 1);
      e.preventDefault();
    } else if (k === 'r') resetGame();
    else if (k === '1') skillMartin();
    else if (k === '2') skillGrid();
    else if (k === '3') skillTurtle();
    else if (k === '4') skillShield();
    else if (k === 'escape' || k === '0') cancelSpecials();
  });
}
