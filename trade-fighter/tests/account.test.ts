import { describe, it, expect } from 'vitest';
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { stat } from '../src/state/stats.ts';
import { game } from '../src/state/game.ts';
import { skills } from '../src/state/skills.ts';
import {
  trade,
  closeAll,
  settle,
  setLev,
  atkQty,
  upnl,
  equity,
  margin,
  liqPrice,
  profit,
} from '../src/engine/account.ts';
import { FEE, START_HP } from '../src/config.ts';

describe('派生量', () => {
  it('无仓时全为 0（liqPrice/margin/upnl）', () => {
    expect(upnl()).toBe(0);
    expect(margin()).toBe(0);
    expect(liqPrice()).toBe(0);
    expect(equity()).toBe(START_HP);
    expect(profit()).toBe(0);
  });

  it('多头浮盈与保证金/强平价按公式派生', () => {
    account.pos = 0.02;
    account.entry = 65000;
    account.lev = 10;
    market.price = 66000;
    expect(upnl()).toBeCloseTo(20, 9); // (66000-65000)*0.02
    expect(margin()).toBeCloseTo(130, 9); // 0.02*65000/10
    expect(liqPrice()).toBeCloseTo(59150, 6); // 65000 - 65000*0.9/10
    expect(equity()).toBeCloseTo(START_HP + 20, 6);
    expect(profit()).toBeCloseTo(20, 6);
  });

  it('空头强平价在均价之上', () => {
    account.pos = -0.02;
    account.entry = 65000;
    account.lev = 10;
    expect(liqPrice()).toBeCloseTo(70850, 6); // 65000 + 65000*0.9/10
  });
});

describe('atkQty', () => {
  it('= 保证金档 × 杠杆 / 价', () => {
    account.sizeIdx = 2; // 100 U
    account.lev = 10;
    market.price = 50000;
    expect(atkQty()).toBeCloseTo((100 * 10) / 50000, 12);
  });
});

describe('trade 开仓', () => {
  it('空仓开多：设定均价、扣手续费、计出手次数', () => {
    market.price = 65000;
    trade(0.02, true);
    expect(account.pos).toBeCloseTo(0.02, 12);
    expect(account.entry).toBe(65000);
    const fee = 0.02 * 65000 * FEE;
    expect(account.bal).toBeCloseTo(START_HP - fee, 6);
    expect(stat.fees).toBeCloseTo(fee, 6);
    expect(stat.shots).toBe(1);
  });

  it('同向加仓：按数量加权计算均价', () => {
    market.price = 65000;
    trade(0.02, true);
    market.price = 66000;
    trade(0.02, true);
    expect(account.pos).toBeCloseTo(0.04, 12);
    expect(account.entry).toBeCloseTo(65500, 6); // (65000*.02+66000*.02)/.04
    expect(stat.shots).toBe(2);
  });

  it('保证金不足时拒绝开仓', () => {
    market.price = 65000;
    account.lev = 1;
    account.bal = 10; // 远不够 0.02*65000/1 的保证金
    trade(0.02, true);
    expect(account.pos).toBe(0);
    expect(stat.shots).toBe(0);
  });

  it('gameOver 或 delta=0 时不动作', () => {
    game.gameOver = true;
    trade(0.02);
    expect(account.pos).toBe(0);
    game.gameOver = false;
    trade(0);
    expect(account.pos).toBe(0);
  });
});

describe('反向平仓 / closeAll', () => {
  it('反向平仓结算盈亏并扣双边手续费', () => {
    market.price = 65000;
    trade(0.02, true); // 开多
    const balAfterOpen = account.bal;
    market.price = 66000;
    trade(-0.02, true); // 全平
    expect(account.pos).toBe(0);
    expect(account.entry).toBe(0);
    const r = (66000 - 65000) * 0.02; // +20
    const closeFee = 0.02 * 66000 * FEE;
    expect(account.bal).toBeCloseTo(balAfterOpen + r - closeFee, 6);
    expect(account.realized).toBeCloseTo(r, 6);
  });

  it('closeAll 无仓时安全返回', () => {
    closeAll(true);
    expect(account.pos).toBe(0);
    expect(account.realized).toBe(0);
  });

  it('反手超量：剩余反向仓位，均价切到现价', () => {
    market.price = 65000;
    trade(0.02, true); // 多 0.02
    // 用极小价差反手，避免实现盈亏越过 ±ROUND_HP 触发终局清仓
    market.price = 65001;
    trade(-0.05, true); // 平 0.02 再反手空 0.03
    expect(game.gameOver).toBe(false);
    expect(account.pos).toBeCloseTo(-0.03, 12);
    expect(account.entry).toBe(65001);
  });
});

describe('settle 连击 / 马丁', () => {
  it('盈利平仓累加连击、重置马丁倍率、记录战绩', () => {
    game.combo = 0;
    settle(5, 1); // r > WIN_THRESH(0.3)
    expect(game.combo).toBe(1);
    expect(stat.wins).toBe(1);
    expect(stat.bestHit).toBe(5);
    expect(stat.maxCombo).toBe(1);
  });

  it('亏损平仓清零连击、马丁倍率翻倍且封顶 8', () => {
    for (let i = 0; i < 5; i++) settle(-5, 1);
    // 1→2→4→8→8→8（封顶 8）
    expect(game.combo).toBe(0);
    expect(stat.losses).toBe(5);
    expect(skills.martinMult).toBe(8);
    expect(skills.lastCloseDir).toBe(1);
  });
});

describe('setLev 钳制', () => {
  it('上溢钳到 100、下溢钳到 1、四舍五入', () => {
    setLev(200);
    expect(account.lev).toBe(100);
    setLev(0);
    expect(account.lev).toBe(1);
    setLev(10.6);
    expect(account.lev).toBe(11);
  });
});
