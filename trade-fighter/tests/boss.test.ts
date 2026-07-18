import { describe, it, expect, vi } from 'vitest';
import { account } from '../src/state/account.ts';
import { market } from '../src/state/market.ts';
import { game } from '../src/state/game.ts';
import { bossAI, checkSignal } from '../src/engine/boss.ts';
import { BOSS, SIM, SIGNAL_THRESH } from '../src/config.ts';
import { stubRng } from './helpers.ts';

describe('bossAI 调度', () => {
  it('未到出招 tick 时不动作', () => {
    game.nextBossMove = 500;
    market.t = 10;
    market.jamUntil = 0;
    bossAI();
    expect(market.jamUntil).toBe(0);
  });

  it('震荡陷阱分支：设定信号失真窗口', () => {
    stubRng(0.5); // nextBossMove 用一次 rng，roll=0.5 ∈ [0.45,0.75)
    game.nextBossMove = 0;
    market.t = 0;
    bossAI();
    expect(market.jamUntil).toBe(BOSS.JAM_DURATION);
  });

  it('资金费率吸血分支：持仓时抽血', () => {
    stubRng(0.9); // roll=0.9 ≥ 0.75
    game.nextBossMove = 0;
    market.t = 0;
    market.price = 65000;
    account.pos = 0.02;
    account.entry = 65000;
    const balBefore = account.bal;
    bossAI();
    const drain = Math.abs(account.pos) * market.price * BOSS.FUNDING_RATE;
    expect(account.bal).toBeCloseTo(balBefore - drain, 6);
  });

  it('插针分支：延迟后注入脉冲（模拟盘）', () => {
    vi.useFakeTimers();
    stubRng(0.1); // roll=0.1 < 0.45，canFake（实盘关）
    game.nextBossMove = 0;
    market.t = 0;
    bossAI();
    expect(market.impulseTicks).toBe(0); // 尚未到延迟
    vi.advanceTimersByTime(BOSS.SPIKE_DELAY_MS);
    expect(market.impulseTicks).toBe(SIM.IMPULSE_TICKS);
    expect(Math.abs(market.impulse)).toBeGreaterThan(0);
    vi.useRealTimers();
  });
});

describe('checkSignal', () => {
  it('强正信号记为 +1', () => {
    market.jamUntil = 0;
    market.t = 10;
    checkSignal(SIGNAL_THRESH + 0.1);
    expect(game.lastSig).toBe(1);
  });

  it('弱信号记为 0', () => {
    checkSignal(0);
    expect(game.lastSig).toBe(0);
  });
});
