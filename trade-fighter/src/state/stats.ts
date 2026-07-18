/** 战绩状态域 · 原型 L516（stat）。 */

export interface StatState {
  shots: number;
  wins: number;
  losses: number;
  maxCombo: number;
  bestHit: number;
  fees: number;
}

export const stat: StatState = {
  shots: 0,
  wins: 0,
  losses: 0,
  maxCombo: 0,
  bestHit: 0,
  fees: 0,
};
