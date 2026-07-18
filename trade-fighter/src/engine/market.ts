/**
 * 市场推进 · 模拟资金流 + 每 tick 主循环 · 原型 L405-409, L484-509。
 *
 * SPEC §1.1-1：marketTick 在冻结（顿帧）期间直接 return，不推进逻辑；
 * FX 层由主循环单独驱动，不受此影响。
 * SPEC §1.1-3：实盘用真实主动买卖净额经 tanh 按滚动均量归一到 [-1,1]；
 * 模拟盘资金流领先价格 LEAD 个 tick（有预测力）。
 */
import { market, type Candle } from '../state/market.ts';
import { live } from '../state/live.ts';
import { game } from '../state/game.ts';
import {
  MAXC,
  MAXF,
  LEAD,
  TICKS_PER_CANDLE,
  SIM,
  LIVE,
} from '../config.ts';
import { rng } from '../util/rng.ts';
import { isFrozen } from '../fx/core.ts';
import { bossAI, checkSignal } from './boss.ts';
import { checkLiq, checkWin } from './referee.ts';
import { specialsTick } from '../skills/index.ts';
import { spikeCheck } from '../live/flow.ts';

/** 模拟盘原始资金流 · 三段正弦 + 噪声，震荡陷阱期额外加噪 · 原型 flowRaw（L405）。 */
export function flowRaw(x: number): number {
  let f =
    SIM.FLOW_SIN.reduce(
      (a, s) => a + s.amp * Math.sin(x * s.freq + s.phase),
      0,
    ) +
    (rng() - 0.5) * SIM.FLOW_NOISE;
  if (market.t < market.jamUntil) f += (rng() - 0.5) * SIM.JAM_NOISE;
  return Math.max(-1, Math.min(1, f));
}

/** 每 tick 主推进 · 原型 marketTick（L484）。 */
export function marketTick(): void {
  if (game.gameOver) return;
  if (isFrozen()) return;
  market.t++;
  let f: number;
  if (live.on && live.ready) {
    // 真实资金流：本 tick 主动买卖净额，按滚动均量 tanh 归一到 [-1,1]
    live.volWin.push(Math.abs(live.tickNet));
    if (live.volWin.length > LIVE.VOL_WIN) live.volWin.shift();
    const avg =
      live.volWin.reduce((a, b) => a + b, 0) /
        Math.max(1, live.volWin.length) +
      1e-6;
    f = Math.tanh(live.tickNet / (avg * LIVE.TANH_DIV));
    live.tickNet = 0;
    if (live.lastPrice > 0) {
      const prev = market.price;
      market.price = live.lastPrice;
      spikeCheck(prev, market.price);
    }
    market.flowHist.push(f);
    if (market.flowHist.length > MAXF + LEAD) market.flowHist.shift();
  } else {
    f = flowRaw(market.t);
    market.flowHist.push(f);
    if (market.flowHist.length > MAXF + LEAD) market.flowHist.shift();
    const lagged =
      market.flowHist[Math.max(0, market.flowHist.length - 1 - LEAD)];
    let d = lagged * SIM.FLOW_GAIN + (rng() - 0.5) * SIM.NOISE;
    if (market.impulseTicks > 0) {
      d += market.impulse;
      market.impulseTicks--;
      if (market.impulseTicks === SIM.IMPULSE_DECAY_TICK)
        market.impulse *= SIM.IMPULSE_DECAY_MUL;
    }
    market.price = Math.max(SIM.PRICE_FLOOR, market.price + d);
  }
  if (!market.cur)
    market.cur = {
      o: market.price,
      h: market.price,
      l: market.price,
      c: market.price,
    };
  market.cur.c = market.price;
  market.cur.h = Math.max(market.cur.h, market.price);
  market.cur.l = Math.min(market.cur.l, market.price);
  if (market.t % TICKS_PER_CANDLE === 0) {
    market.candles.push(market.cur);
    if (market.candles.length > MAXC) market.candles.shift();
    const fresh: Candle = {
      o: market.price,
      h: market.price,
      l: market.price,
      c: market.price,
    };
    market.cur = fresh;
  }
  bossAI();
  specialsTick();
  checkLiq();
  checkWin();
  checkSignal(f);
}
