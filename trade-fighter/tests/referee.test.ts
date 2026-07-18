import { describe, it, expect } from 'vitest';
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { skills } from '../src/state/skills.ts';
import { stat } from '../src/state/stats.ts';
import { game } from '../src/state/game.ts';
import { checkWin, checkLiq, resetGame } from '../src/engine/referee.ts';
import {
  START_HP,
  ROUND_HP,
  LEV_DEFAULT,
  SIZE_IDX_DEFAULT,
} from '../src/config.ts';

describe('checkWin 胜负边界', () => {
  it('净利润 >= +ROUND_HP 判胜、结束对局', () => {
    account.bal = START_HP + ROUND_HP; // profit = +10
    checkWin();
    expect(game.gameOver).toBe(true);
  });

  it('净利润 <= -ROUND_HP 判负、结束对局', () => {
    account.bal = START_HP - ROUND_HP; // profit = -10
    checkWin();
    expect(game.gameOver).toBe(true);
  });

  it('区间内不结束', () => {
    account.bal = START_HP + ROUND_HP - 0.01;
    checkWin();
    expect(game.gameOver).toBe(false);
  });

  it('已结束则幂等，不重复触发', () => {
    game.gameOver = true;
    account.bal = START_HP + ROUND_HP;
    checkWin();
    expect(game.gameOver).toBe(true);
  });
});

describe('checkLiq 爆仓强平', () => {
  it('浮亏触及 -margin*0.9 时清仓、扣减权益', () => {
    account.pos = 0.02;
    account.entry = 65000;
    account.lev = 10; // margin = 130，阈值 -117
    market.price = 59000; // upnl = (59000-65000)*0.02 = -120 <= -117
    const balBefore = account.bal;
    checkLiq();
    expect(account.pos).toBe(0);
    expect(account.entry).toBe(0);
    expect(account.bal).toBeCloseTo(Math.max(0, balBefore - 120), 6);
  });

  it('浮亏未触阈值时不强平', () => {
    account.pos = 0.02;
    account.entry = 65000;
    account.lev = 10;
    market.price = 60000; // upnl = -100 > -117
    checkLiq();
    expect(account.pos).toBeCloseTo(0.02, 12);
  });

  it('无仓时直接返回', () => {
    checkLiq();
    expect(account.pos).toBe(0);
  });
});

describe('resetGame 复位完整性', () => {
  it('把账户/技能/战绩/市场扰动/庄家节奏全部复位', () => {
    // 弄脏各域
    account.bal = 123;
    account.pos = 0.5;
    account.entry = 999;
    account.lev = 77;
    account.sizeIdx = 4;
    game.combo = 6;
    game.gameOver = true;
    skills.martinMult = 8;
    skills.lastCloseDir = -1;
    skills.grid.cd = 500;
    skills.turtle.cd = 500;
    skills.shield.cd = 500;
    stat.shots = 9;
    stat.wins = 3;
    stat.fees = 42;
    market.t = 300;
    market.jamUntil = 400;
    market.impulseTicks = 5;

    resetGame();

    expect(account.bal).toBe(START_HP);
    expect(account.pos).toBe(0);
    expect(account.entry).toBe(0);
    expect(account.lev).toBe(LEV_DEFAULT);
    expect(account.sizeIdx).toBe(SIZE_IDX_DEFAULT);
    expect(game.combo).toBe(0);
    expect(game.gameOver).toBe(false);
    expect(skills.martinMult).toBe(1);
    expect(skills.lastCloseDir).toBe(0);
    expect(skills.grid.cd).toBe(0);
    expect(skills.turtle.cd).toBe(0);
    expect(skills.shield.cd).toBe(0);
    expect(stat.shots).toBe(0);
    expect(stat.wins).toBe(0);
    expect(stat.fees).toBe(0);
    expect(market.jamUntil).toBe(0);
    expect(market.impulseTicks).toBe(0);
    expect(game.nextBossMove).toBe(market.t + 150);
  });
});
