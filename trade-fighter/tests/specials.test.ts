import { describe, it, expect } from 'vitest';
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { skills } from '../src/state/skills.ts';
import { cancelSpecials, specialsTick } from '../src/skills/index.ts';
import { skillTurtle, tickTurtle } from '../src/skills/turtle.ts';

describe('cancelSpecials', () => {
  it('解除所有进行中的策略', () => {
    skills.grid.on = true;
    skills.turtle.on = true;
    skills.shield.on = true;
    cancelSpecials(true);
    expect(skills.grid.on).toBe(false);
    expect(skills.turtle.on).toBe(false);
    expect(skills.shield.on).toBe(false);
  });

  it('无策略时安全无副作用', () => {
    cancelSpecials();
    expect(skills.grid.on).toBe(false);
  });
});

describe('specialsTick 调度', () => {
  it('全部关闭时为安全 no-op', () => {
    specialsTick();
    expect(account.pos).toBe(0);
  });
});

describe('tickTurtle 收兵', () => {
  it('到期即收兵并平仓', () => {
    market.t = 0;
    market.price = 65000;
    account.sizeIdx = 2;
    account.lev = 10;
    market.flowHist = new Array(20).fill(0.5);
    skillTurtle(); // 开多冲锋
    expect(skills.turtle.on).toBe(true);
    market.t = skills.turtle.until + 1; // 超时
    tickTurtle();
    expect(skills.turtle.on).toBe(false);
    expect(account.pos).toBe(0); // 收兵平仓
  });

  it('回撤超阈值即收兵', () => {
    market.t = 0;
    market.price = 65000;
    account.sizeIdx = 2;
    account.lev = 10;
    market.flowHist = new Array(20).fill(0.5);
    skillTurtle();
    // 峰值先抬高，再回撤超过 RETRACE
    market.price = 66000;
    tickTurtle();
    market.price = 66000 * (1 - 0.01); // 回撤 1% ≫ RETRACE(0.0012)
    tickTurtle();
    expect(skills.turtle.on).toBe(false);
  });
});
