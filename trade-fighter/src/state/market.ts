/**
 * 市场状态域 · 原型 L402-404（t/price/flowHist/candles/cur + jam/impulse）。
 *
 * SPEC §1.2：集中可变 store。字段**原地可变**（不重新赋值整个对象），
 * 保留原型高频写语义，确保逐帧一致、每帧零额外分配。
 */

export interface Candle {
  o: number;
  h: number;
  l: number;
  c: number;
}

export interface MarketState {
  t: number; // 逻辑 tick 计数
  price: number; // 当前价
  flowHist: number[]; // 资金流历史（含 LEAD 前瞻余量）
  candles: Candle[]; // 已收 K 线
  cur: Candle | null; // 正在形成的 K 线
  jamUntil: number; // 震荡陷阱结束 tick
  impulse: number; // 插针脉冲量
  impulseTicks: number; // 剩余脉冲 tick
}

export const market: MarketState = {
  t: 0,
  price: 65000,
  flowHist: [],
  candles: [],
  cur: null,
  jamUntil: 0,
  impulse: 0,
  impulseTicks: 0,
};
