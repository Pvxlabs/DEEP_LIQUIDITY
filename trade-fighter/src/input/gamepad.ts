/**
 * 手柄轮询 / 震动 / 手柄图 · 原型 L1119-1169。
 *
 * SPEC §1.1-4：getGamepads 包 try/catch，受限环境标记 padBlocked 后降级键盘模式。
 */
import { account } from '../state/account.ts';
import { game } from '../state/game.ts';
import { SIZES } from '../config.ts';
import { announce } from '../ui/announcer.ts';
import { trade, closeAll, atkQty, setLev } from '../engine/account.ts';
import { resetGame } from '../engine/referee.ts';
import {
  skillMartin,
  skillGrid,
  skillTurtle,
  skillShield,
  cancelSpecials,
} from '../skills/index.ts';

let prevBtn: boolean[] = [];
let padOn = false;
let activePad: Gamepad | null = null;
let padBlocked = false;

/** 手柄震动 · 原型 buzz（L1158）。受限环境静默降级。 */
export function buzz(w: number, s: number, ms: number): void {
  try {
    const act = activePad?.vibrationActuator as
      | { playEffect?: (t: string, o: object) => void }
      | undefined;
    act?.playEffect?.('dual-rumble', {
      duration: ms,
      weakMagnitude: w,
      strongMagnitude: s,
    });
  } catch {
    /* ignore */
  }
}

const litMap: Record<number, string> = {
  0: 'bA',
  1: 'bB',
  2: 'bX',
  3: 'bY',
  4: 'bLB',
  5: 'bRB',
  9: 'bStart',
  12: 'dU',
  13: 'dD',
  14: 'dL',
  15: 'dR',
};

function drawPad(b: boolean[], lt: number, rt: number, axes: number[]): void {
  for (const [i, id] of Object.entries(litMap)) {
    const el = document.getElementById(id);
    if (el) el.classList.toggle('lit', !!b[+i]);
  }
  const set = (id: string, y: number, h: number): void => {
    const e = document.getElementById(id);
    if (!e) return;
    e.setAttribute('y', String(y));
    e.setAttribute('height', String(h));
  };
  set('ltFill', 39 - 33 * lt, 33 * lt);
  set('rtFill', 39 - 33 * rt, 33 * rt);
  const ls = document.getElementById('lStick');
  const rs = document.getElementById('rStick');
  ls?.setAttribute('cx', String(80 + (axes[0] || 0) * 6));
  ls?.setAttribute('cy', String(80 + (axes[1] || 0) * 6));
  rs?.setAttribute('cx', String(186 + (axes[2] || 0) * 5));
  rs?.setAttribute('cy', String(112 + (axes[3] || 0) * 5));
}

export function pollPad(): void {
  let pads: (Gamepad | null)[] = [];
  if (!padBlocked) {
    try {
      pads = navigator.getGamepads ? navigator.getGamepads() : [];
    } catch {
      padBlocked = true;
    }
  }
  const gp = Array.from(pads).find((p) => p && p.connected) || null;
  padOn = !!gp;
  activePad = gp;
  document.getElementById('padDot')?.classList.toggle('on', padOn);
  const nm = document.getElementById('padName');
  if (gp) {
    if (nm) nm.textContent = (gp.id || '手柄已连接').slice(0, 26);
    const b = gp.buttons.map((x) => x.pressed);
    const hit = (i: number): boolean => b[i] && !prevBtn[i];
    const mod = b[4]; // 按住 LB = 必杀键
    if (mod) {
      if (hit(0)) skillMartin();
      if (hit(1)) skillGrid();
      if (hit(2)) skillTurtle();
      if (hit(3)) skillShield();
    } else {
      if (hit(0)) trade(+atkQty());
      if (hit(1)) trade(-atkQty());
      if (hit(2)) closeAll();
      if (hit(3)) {
        game.hintOn = !game.hintOn;
        announce('震动提醒 ' + (game.hintOn ? 'ON' : 'OFF'), '#8A7CFF', 24);
      }
    }
    if (hit(5)) cancelSpecials();
    if (hit(14)) account.sizeIdx = Math.max(0, account.sizeIdx - 1);
    if (hit(15)) account.sizeIdx = Math.min(SIZES.length - 1, account.sizeIdx + 1);
    if (hit(12)) setLev(account.lev + 1);
    if (hit(13)) setLev(account.lev - 1);
    if (hit(9)) resetGame();
    const lt = gp.buttons[6] ? gp.buttons[6].value : 0;
    const rt = gp.buttons[7] ? gp.buttons[7].value : 0;
    account.levAcc += (rt - lt) * 0.2;
    if (Math.abs(account.levAcc) >= 1) {
      setLev(account.lev + Math.sign(account.levAcc));
      account.levAcc = 0;
    }
    prevBtn = b;
    drawPad(b, lt, rt, Array.from(gp.axes || []));
  } else {
    prevBtn = [];
    if (nm)
      nm.textContent = padBlocked
        ? '预览环境禁用手柄 · 键盘模式'
        : '键盘模式 · 手柄插入后按任意键唤醒';
    drawPad([], 0, 0, []);
  }
}
