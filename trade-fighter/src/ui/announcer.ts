/**
 * 播报 / 伤害·回血飘字 · 原型 L755-810。
 * announce/bossWarn 走 WAAPI；dmgPop/healPop 生成飘字并自动移除。
 */
import { anim } from '../util/waapi.ts';
import { fmt } from '../util/format.ts';
import { addLog } from './log.ts';
import { HP_SCALE } from '../config.ts';

export function announce(txt: string, color: string, size: number): void {
  const box = document.getElementById('announcer');
  if (!box) return;
  const d = document.createElement('div');
  d.textContent = txt;
  d.style.color = color;
  d.style.fontSize = size + 'px';
  box.replaceChildren(d);
  anim(
    d,
    [
      { opacity: 0, transform: 'scale(.6)' },
      { opacity: 1, transform: 'scale(1.12)', offset: 0.1 },
      { opacity: 1, transform: 'scale(1)', offset: 0.25 },
      { opacity: 1, transform: 'scale(1)', offset: 0.8 },
      { opacity: 0, transform: 'scale(1.05)' },
    ],
    { duration: 1400, easing: 'ease-out', fill: 'both' },
  );
  setTimeout(() => d.remove(), 1500);
}

export function bossWarn(txt: string): void {
  const w = document.getElementById('bossWarn');
  if (!w) return;
  w.textContent = txt;
  anim(
    w,
    [
      { opacity: 0 },
      { opacity: 1, offset: 0.15 },
      { opacity: 1, offset: 0.75 },
      { opacity: 0 },
    ],
    { duration: 1500, easing: 'ease-out', fill: 'both' },
  );
  const bossState = document.getElementById('bossState');
  if (bossState) bossState.textContent = txt.replace(/^[^\s]+\s/, '');
  addLog('🐳 ' + txt, 'b');
  setTimeout(() => {
    const bs = document.getElementById('bossState');
    if (bs) bs.textContent = '';
  }, 4000);
}

export function dmgPop(v: number, side: 'boss' | 'me'): void {
  const d = document.createElement('div');
  d.className = 'dmg';
  const mag = Math.abs(v) * HP_SCALE;
  d.style.fontSize = 22 + Math.min(34, mag / 4) + 'px';
  d.textContent = '-' + fmt(mag, 0);
  if (side === 'boss') {
    d.style.color = '#FFE14D';
    d.style.right = 6 + Math.random() * 15 + '%';
  } else {
    d.style.color = '#FF6B6B';
    d.style.left = 6 + Math.random() * 15 + '%';
  }
  d.style.top = 9 + Math.random() * 6 + '%';
  document.body.appendChild(d);
  anim(
    d,
    [
      { opacity: 0, transform: 'translateY(10px) scale(.6)' },
      { opacity: 1, transform: 'translateY(0) scale(1.25)', offset: 0.15 },
      { opacity: 1, transform: 'translateY(-4px) scale(1)', offset: 0.3 },
      { opacity: 0, transform: 'translateY(-48px) scale(.95)' },
    ],
    { duration: 1150, easing: 'ease-out', fill: 'both' },
  );
  setTimeout(() => d.remove(), 1200);
}

export function healPop(v: number): void {
  const d = document.createElement('div');
  d.className = 'dmg';
  d.textContent = '+' + fmt(Math.abs(v) * HP_SCALE, 0);
  d.style.color = '#37E68F';
  d.style.left = 8 + Math.random() * 14 + '%';
  d.style.top = '11%';
  document.body.appendChild(d);
  anim(
    d,
    [
      { opacity: 0, transform: 'translateY(10px) scale(.6)' },
      { opacity: 1, transform: 'translateY(0) scale(1.25)', offset: 0.15 },
      { opacity: 1, transform: 'translateY(-4px) scale(1)', offset: 0.3 },
      { opacity: 0, transform: 'translateY(-48px) scale(.95)' },
    ],
    { duration: 1150, easing: 'ease-out', fill: 'both' },
  );
  setTimeout(() => d.remove(), 1200);
}
