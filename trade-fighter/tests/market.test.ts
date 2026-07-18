import { describe, it, expect } from 'vitest';
import { market } from '../src/state/market.ts';
import { live } from '../src/state/live.ts';
import { game } from '../src/state/game.ts';
import { flowRaw, marketTick } from '../src/engine/market.ts';
import { hitStop } from '../src/fx/core.ts';
import { stubRng } from './helpers.ts';
import { TICKS_PER_CANDLE } from '../src/config.ts';

describe('flowRaw', () => {
  it('输出恒在 [-1,1]', () => {
    stubRng(0.99); // 噪声偏大，逼近钳制
    for (let x = 0; x < 2000; x += 7) {
      const f = flowRaw(x);
      expect(f).toBeGreaterThanOrEqual(-1);
      expect(f).toBeLessThanOrEqual(1);
    }
  });

  it('固定随机源下结果可复现', () => {
    stubRng(0.5);
    const a = flowRaw(123);
    stubRng(0.5);
    const b = flowRaw(123);
    expect(a).toBe(b);
  });

  it('震荡陷阱期走加噪分支（覆盖）', () => {
    stubRng(0.5); // 噪声项为 0，结果与非 jam 一致但覆盖该分支
    market.t = 0;
    market.jamUntil = 100;
    const f = flowRaw(50);
    expect(f).toBeGreaterThanOrEqual(-1);
    expect(f).toBeLessThanOrEqual(1);
  });
});

describe('marketTick 模拟推进', () => {
  it('固定随机源下价格推进确定', () => {
    stubRng(0.5); // 噪声归零
    market.price = 65000;
    marketTick();
    expect(market.t).toBe(1);
    const p1 = market.price;
    // 复位重放
    market.t = 0;
    market.price = 65000;
    market.flowHist = [];
    marketTick();
    expect(market.price).toBe(p1);
  });

  it('每 TICKS_PER_CANDLE 收一根 K 线', () => {
    stubRng(0.5);
    for (let i = 0; i < TICKS_PER_CANDLE; i++) marketTick();
    expect(market.t).toBe(TICKS_PER_CANDLE);
    expect(market.candles.length).toBe(1);
    expect(market.cur).not.toBeNull();
  });

  it('顿帧冻结期间不推进逻辑（SPEC §1.1-1）', () => {
    hitStop(5000);
    marketTick();
    expect(market.t).toBe(0);
  });

  it('gameOver 时不推进', () => {
    game.gameOver = true;
    marketTick();
    expect(market.t).toBe(0);
  });
});

describe('实盘 tanh 资金流归一（SPEC §1.1-3）', () => {
  it('净买入 → 归一到 tanh(1/TANH_DIV) 附近的正值', () => {
    live.on = true;
    live.ready = true;
    live.tickNet = 100;
    live.lastPrice = 66000;
    marketTick();
    const f = market.flowHist[market.flowHist.length - 1];
    expect(f).toBeGreaterThan(0);
    expect(f).toBeCloseTo(Math.tanh(1 / 1.6), 3); // 首帧 avg≈|tickNet|
    expect(market.price).toBe(66000);
  });
});
