/** DOM 按钮事件绑定 · 原型 L1189-1197。 */
import { trade, closeAll, atkQty } from '../engine/account.ts';
import { resetGame } from '../engine/referee.ts';
import {
  skillMartin,
  skillGrid,
  skillTurtle,
  skillShield,
} from '../skills/index.ts';
import { toggleLive } from '../live/connection.ts';

export function installBindings(): void {
  const bind = (id: string, fn: () => void): void => {
    const el = document.getElementById(id);
    if (el) (el as HTMLElement).onclick = fn;
  };
  bind('btnLong', () => trade(+atkQty()));
  bind('btnShort', () => trade(-atkQty()));
  bind('btnClose', () => closeAll());
  bind('koBtn', () => resetGame());
  bind('spM', () => skillMartin());
  bind('spG', () => skillGrid());
  bind('spT', () => skillTurtle());
  bind('spS', () => skillShield());
  bind('symEl', () => toggleLive());
}
