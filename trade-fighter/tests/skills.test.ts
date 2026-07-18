import { describe, it, expect } from 'vitest';
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { skills } from '../src/state/skills.ts';
import { skillMartin } from '../src/skills/martin.ts';
import { skillGrid, tickGrid } from '../src/skills/grid.ts';
import { skillTurtle } from '../src/skills/turtle.ts';
import { skillShield, tickShield } from '../src/skills/shield.ts';
import { GRID, TURTLE, SHIELD, SIZES } from '../src/config.ts';

describe('马丁反击', () => {
  it('倍率<=1 或无上次亏损方向时不出手', () => {
    skills.martinMult = 1;
    skills.lastCloseDir = 0;
    skillMartin();
    expect(account.pos).toBe(0);
  });

  it('具备倍率时按 档×倍率×杠杆/价×方向 反打', () => {
    market.price = 65000;
    account.sizeIdx = 2;
    account.lev = 10;
    skills.martinMult = 4;
    skills.lastCloseDir = 1;
    skillMartin();
    const q = (SIZES[2] * 4 * 10) / 65000;
    expect(account.pos).toBeCloseTo(q, 10);
  });
});

describe('网格结界', () => {
  it('展开：记录锚点/步长/时长/冷却', () => {
    market.t = 0;
    market.price = 65000;
    skillGrid();
    expect(skills.grid.on).toBe(true);
    expect(skills.grid.anchor).toBe(65000);
    expect(skills.grid.step).toBeCloseTo(65000 * GRID.STEP_RATIO, 9);
    expect(skills.grid.until).toBe(GRID.DURATION);
    expect(skills.grid.cd).toBe(GRID.CD);
  });

  it('冷却中不可重复展开', () => {
    market.t = 10;
    skills.grid.cd = 100; // t < cd
    skillGrid();
    expect(skills.grid.on).toBe(false);
  });

  it('跨档触发反向补单', () => {
    market.t = 0;
    market.price = 65000;
    account.sizeIdx = 2;
    account.lev = 10;
    skillGrid();
    // 上移 2 档
    market.price = skills.grid.anchor + skills.grid.step * 2;
    tickGrid();
    expect(skills.grid.lastLv).toBe(2);
    expect(account.pos).toBeLessThan(0); // 网格高抛 → 反向做空
  });
});

describe('海龟冲锋', () => {
  it('信号不明（|均值|<MIN_SIGNAL）时不冲锋', () => {
    market.flowHist = new Array(20).fill(TURTLE.MIN_SIGNAL / 2);
    skillTurtle();
    expect(skills.turtle.on).toBe(false);
    expect(account.pos).toBe(0);
  });

  it('强正信号 → 做多冲锋并开仓', () => {
    market.t = 0;
    market.price = 65000;
    account.sizeIdx = 2;
    account.lev = 10;
    market.flowHist = new Array(20).fill(0.5);
    skillTurtle();
    expect(skills.turtle.on).toBe(true);
    expect(skills.turtle.dir).toBe(1);
    expect(account.pos).toBeGreaterThan(0);
  });
});

describe('止损护盾', () => {
  it('无仓不可用', () => {
    account.pos = 0;
    skillShield();
    expect(skills.shield.on).toBe(false);
  });

  it('多头护盾止损价 = 现价 - margin*DIST_RATIO/|pos|', () => {
    market.t = 0;
    market.price = 65000;
    account.pos = 0.02;
    account.entry = 65000;
    account.lev = 10;
    skillShield();
    const margin = (Math.abs(account.pos) * account.entry) / account.lev; // 130
    const dist = (margin * SHIELD.DIST_RATIO) / Math.abs(account.pos);
    expect(skills.shield.on).toBe(true);
    expect(skills.shield.stop).toBeCloseTo(65000 - dist, 6);
  });

  it('价格触及止损价 → 自动平仓', () => {
    market.t = 0;
    market.price = 65000;
    account.pos = 0.02;
    account.entry = 65000;
    account.lev = 10;
    skillShield();
    market.price = skills.shield.stop - 1; // 跌破止损
    tickShield();
    expect(skills.shield.on).toBe(false);
    expect(account.pos).toBe(0);
  });
});
