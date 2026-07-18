/**
 * 账户引擎 · 派生量 + 开平仓/结算/杠杆 · 原型 L620-678, L722。
 *
 * 派生量（upnl/equity/margin/liqPrice/profit）是纯读函数；trade/closeAll/settle
 * 原地改写 account 状态并触发演出。SPEC §1.2 可变语义、逐帧一致。
 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { stat } from '../state/stats.ts';
import { game } from '../state/game.ts';
import {
  FEE,
  SIZES,
  START_HP,
  HP_SCALE,
  LEV_MIN,
  LEV_MAX,
  LIQ_RATIO,
  WIN_THRESH,
  LOSS_THRESH,
  CRIT_THRESH,
  HEAVY_LOSS_THRESH,
  COMBO_SHOW_AT,
  COMBO_ANNOUNCE,
  MARTIN,
} from '../config.ts';
import { fmt } from '../util/format.ts';
import { addLog } from '../ui/log.ts';
import { announce, dmgPop, healPop } from '../ui/announcer.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit, shake } from '../fx/core.ts';
import {
  fxSpark,
  fxCutIn,
  fxLines,
  fxFlash,
} from '../fx/dom.ts';
import { fxRisingFist } from '../fx/risingFist.ts';
import { fxKatana } from '../fx/katana.ts';
import { checkWin } from './referee.ts';

/* ═══ 派生量（纯读）═══ */
export const upnl = (): number =>
  account.pos ? (market.price - account.entry) * account.pos : 0;
export const equity = (): number => account.bal + upnl();
export const margin = (): number =>
  account.pos ? (Math.abs(account.pos) * account.entry) / account.lev : 0;
export const liqPrice = (): number => {
  if (!account.pos) return 0;
  const d = (account.entry * LIQ_RATIO) / account.lev;
  return account.pos > 0 ? account.entry - d : account.entry + d;
};
export const profit = (): number => equity() - START_HP;

/** 当前一招的仓位（BTC）= 保证金档 × 杠杆 / 价 · 原型 atkQty（L513）。 */
export const atkQty = (): number =>
  (SIZES[account.sizeIdx] * account.lev) / market.price;

/** 杠杆钳制 · 原型 setLev（L722）。 */
export function setLev(v: number): void {
  account.lev = Math.max(LEV_MIN, Math.min(LEV_MAX, Math.round(v)));
}

/** 开/加/减/平仓统一入口 · 原型 trade（L626）。 */
export function trade(delta: number, silent?: boolean): void {
  if (game.gameOver || !delta) return;
  const price = market.price;
  const fee = Math.abs(delta) * price * FEE;
  const same =
    account.pos === 0 || Math.sign(delta) === Math.sign(account.pos);
  if (same) {
    const need = (Math.abs(account.pos + delta) * price) / account.lev;
    if (need > equity() - fee) {
      if (!silent) {
        announce('气力不足!', '#FF5C7A', 26);
        buzz(0.6, 0.6, 120);
      }
      return;
    }
    account.entry =
      account.pos === 0
        ? price
        : (account.entry * Math.abs(account.pos) +
            price * Math.abs(delta)) /
          Math.abs(account.pos + delta);
    account.pos += delta;
    account.bal -= fee;
    stat.fees += fee;
    stat.shots++;
    addLog(
      (delta > 0 ? '⚔ 开多 ' : '⚔ 开空 ') +
        fmt(Math.abs(delta), 3) +
        ' BTC @ ' +
        fmt(price, 1) +
        ' · ' +
        account.lev +
        '×',
      delta > 0 ? 'g' : 'r',
    );
    if (!silent) {
      announce(
        delta > 0 ? '多头突刺!' : '空头斩!',
        delta > 0 ? '#3EE6A8' : '#FF6B6B',
        30,
      );
      if (delta > 0) fxRisingFist();
      else fxKatana();
      hitStop(75);
    }
  } else {
    const dir = Math.sign(account.pos);
    const cq = Math.min(Math.abs(delta), Math.abs(account.pos));
    const r = (price - account.entry) * dir * cq;
    account.bal += r - fee;
    account.realized += r;
    account.pos += delta;
    stat.fees += fee;
    if (Math.abs(delta) > cq) account.entry = price;
    else if (account.pos === 0) account.entry = 0;
    settle(r, dir);
  }
  buzz(0.25, 0.45, 70);
}

/** 一键全平 · 原型 closeAll（L649）。 */
export function closeAll(silent?: boolean): void {
  if (game.gameOver) return;
  if (!account.pos) {
    if (!silent) announce('无招可收', '#6E6A92', 22);
    return;
  }
  const dir = Math.sign(account.pos);
  const r = (market.price - account.entry) * account.pos;
  const fee = Math.abs(account.pos) * market.price * FEE;
  account.bal += r - fee;
  account.realized += r;
  account.pos = 0;
  account.entry = 0;
  stat.fees += fee;
  settle(r, dir);
  buzz(0.3, 0.3, 100);
}

/** 平仓结算 · 盈亏播报、连击/马丁、伤害飘字、会心/重创演出 · 原型 settle（L657）。 */
export function settle(r: number, dir: number): void {
  if (r > WIN_THRESH) {
    game.combo++;
    skills.martinMult = 1;
    stat.wins++;
    stat.bestHit = Math.max(stat.bestHit, r);
    stat.maxCombo = Math.max(stat.maxCombo, game.combo);
    addLog(
      '💰 盈利平仓 +' +
        fmt(r, 0) +
        ' U' +
        (game.combo > 1 ? ' · COMBO ×' + game.combo : ''),
      'g',
    );
    dmgPop(r, 'boss');
    healPop(r);
    fxSpark(83, 10, '#FFE14D');
    hitStop(60 + Math.min(150, Math.abs(r) * HP_SCALE * 1.2));
    if (r > CRIT_THRESH) {
      fxCutIn('会心一击!', '#FFE14D', 'CRITICAL HIT');
      fxLines();
      bigHit();
    }
    if (game.combo >= COMBO_SHOW_AT) {
      const c = document.getElementById('comboEl');
      if (c) {
        c.textContent = 'COMBO ×' + game.combo;
        c.classList.add('show');
      }
    }
    if (game.combo === COMBO_ANNOUNCE[0]) {
      announce('COMBO ×3!', '#FFE14D', 34);
      fxLines();
    }
    if (game.combo === COMBO_ANNOUNCE[1]) {
      announce('无情连击!', '#FFE14D', 40);
      fxLines();
      bigHit();
    }
  } else if (r < LOSS_THRESH) {
    game.combo = 0;
    skills.martinMult = Math.min(
      MARTIN.MULT_MAX,
      skills.martinMult * MARTIN.MULT_STEP,
    );
    if (dir) skills.lastCloseDir = dir;
    stat.losses++;
    addLog('💢 亏损平仓 ' + fmt(r, 0) + ' U', 'r');
    document.getElementById('comboEl')?.classList.remove('show');
    dmgPop(r, 'me');
    fxSpark(15, 10, '#FF6B6B');
    hitStop(60 + Math.min(150, Math.abs(r) * HP_SCALE * 1.2));
    fxFlash(
      'radial-gradient(circle at 50% 45%,transparent 40%,rgba(255,60,80,.5))',
    );
    if (r < HEAVY_LOSS_THRESH) {
      bigHit();
      announce('重创!', '#FF5C7A', 38);
    } else shake();
  }
  checkWin();
}
