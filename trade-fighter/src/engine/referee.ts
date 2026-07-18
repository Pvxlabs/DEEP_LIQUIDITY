/**
 * 裁判 · 强平 / 胜负 / 终局 / 复位 · 原型 L679-721。
 *
 * resetGame 是全局唯一批量重置多状态域的写入点（SPEC §1.2 复位边界）。
 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { stat } from '../state/stats.ts';
import { game } from '../state/game.ts';
import {
  START_HP,
  ROUND_HP,
  LEV_DEFAULT,
  SIZE_IDX_DEFAULT,
  LIQ_RATIO,
  BOSS,
} from '../config.ts';
import { fmt } from '../util/format.ts';
import { addLog } from '../ui/log.ts';
import { announce, dmgPop } from '../ui/announcer.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit } from '../fx/core.ts';
import { fxFlash, fxCutIn, fxVictory } from '../fx/dom.ts';
import { upnl, equity, margin, profit } from './account.ts';
import { cancelSpecials } from '../skills/index.ts';

/** 爆仓强平检查 · 原型 checkLiq（L679）。 */
export function checkLiq(): void {
  if (!account.pos) return;
  if (upnl() <= -margin() * LIQ_RATIO) {
    const loss = upnl();
    account.bal = Math.max(0, account.bal + loss);
    account.realized += loss;
    account.pos = 0;
    account.entry = 0;
    buzz(1, 1, 700);
    dmgPop(loss, 'me');
    fxFlash('rgba(255,255,255,.75)');
    setTimeout(() => fxFlash('rgba(255,40,70,.6)'), 90);
    fxCutIn('致命一击', '#FF6B6B', 'LIQUIDATED');
    bigHit();
    hitStop(240);
    addLog('💀 爆仓强平 ' + fmt(loss, 0) + ' U', 'r');
    announce('庄家：致命一击!', '#FF5C7A', 34);
    if (equity() > 200)
      setTimeout(() => announce('爆仓! 残血苟活', '#FF5C7A', 28), 900);
    checkWin();
  }
}

/** 胜负判定 · 原型 checkWin（L692）。 */
export function checkWin(): void {
  if (game.gameOver) return;
  if (profit() >= ROUND_HP) endGame(true);
  else if (profit() <= -ROUND_HP) endGame(false);
}

/** 终局结算 + KO 面板 · 原型 endGame（L697）。 */
export function endGame(win: boolean): void {
  game.gameOver = true;
  if (account.pos) {
    account.bal += upnl();
    account.pos = 0;
    account.entry = 0;
  }
  const o = document.getElementById('overlay');
  const k = document.getElementById('koText');
  const s = document.getElementById('koSub');
  if (k) {
    k.textContent = 'K.O.';
    k.className = win ? 'win' : 'lose';
  }
  if (win) fxVictory();
  if (s)
    s.textContent = win
      ? '你打爆了大庄家！本局净赚 ' +
        fmt(profit(), 1) +
        ' U · 最高连击 ×' +
        game.combo
      : '被庄家收割了 ' +
        fmt(Math.min(ROUND_HP, -profit()), 1) +
        ' U……想想刚才是杠杆开太大，还是逆着资金流出招？';
  o?.classList.add('show');
  buzz(win ? 0.4 : 1, win ? 0.4 : 1, win ? 300 : 800);
}

/** 复位一局 · 原型 resetGame（L708）。批量重置账户/技能/战绩/市场扰动/庄家节奏。 */
export function resetGame(): void {
  account.bal = START_HP;
  account.realized = 0;
  account.pos = 0;
  account.entry = 0;
  account.lev = LEV_DEFAULT;
  account.sizeIdx = SIZE_IDX_DEFAULT;
  game.combo = 0;
  game.gameOver = false;
  skills.martinMult = 1;
  skills.lastCloseDir = 0;
  cancelSpecials(true);
  stat.shots = 0;
  stat.wins = 0;
  stat.losses = 0;
  stat.maxCombo = 0;
  stat.bestHit = 0;
  stat.fees = 0;
  const _ul = document.getElementById('logList');
  if (_ul) _ul.replaceChildren();
  addLog('🔔 ROUND START — FIGHT!', 'y');
  skills.grid.cd = 0;
  skills.turtle.cd = 0;
  skills.shield.cd = 0;
  market.jamUntil = 0;
  market.impulseTicks = 0;
  game.nextBossMove = market.t + BOSS.MOVE_BASE;
  document.getElementById('overlay')?.classList.remove('show');
  document.getElementById('comboEl')?.classList.remove('show');
  announce('ROUND 1', '#FFE14D', 40);
  setTimeout(() => announce('FIGHT!', '#FFE14D', 48), 900);
  buzz(0.2, 0.2, 80);
}
