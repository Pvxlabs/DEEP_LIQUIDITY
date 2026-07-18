import { describe, it, expect } from 'vitest';
import { market } from '../src/state/market.ts';
import { spike } from '../src/state/live.ts';
import { spikeCheck } from '../src/live/flow.ts';
import { SPIKE } from '../src/config.ts';

describe('spikeCheck 真实插针检测', () => {
  it('prev<=0 时直接返回，不累计', () => {
    spikeCheck(0, 100);
    expect(spike.retWin.length).toBe(0);
  });

  it('样本内小波动不触发', () => {
    market.t = 100;
    let p = 65000;
    for (let i = 0; i < 60; i++) {
      const n = p + 0.001;
      spikeCheck(p, n);
      p = n;
    }
    expect(spike.retWin.length).toBe(60);
    expect(spike.spikeCd).toBe(0); // 未触发
  });

  it('样本足够且瞬时波动超阈值 → 触发并进入冷却', () => {
    market.t = 100;
    let p = 65000;
    for (let i = 0; i < 60; i++) {
      const n = p + 0.001;
      spikeCheck(p, n);
      p = n;
    }
    spikeCheck(65000, 66000); // r ≈ 1.5% ≫ FLOOR
    expect(spike.spikeCd).toBe(market.t + SPIKE.CD);
  });

  it('retWin 长度上限为 RET_WIN_MAX', () => {
    market.t = 1;
    let p = 65000;
    for (let i = 0; i < SPIKE.RET_WIN_MAX + 50; i++) {
      const n = p + 0.001;
      spikeCheck(p, n);
      p = n;
    }
    expect(spike.retWin.length).toBe(SPIKE.RET_WIN_MAX);
  });
});
