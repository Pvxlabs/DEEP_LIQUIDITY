/**
 * 对局级跨域状态 · 原型散落的顶层 let：
 * gameOver（L619）、combo（L619）、hintOn/lastSig（L619）、nextBossMove（L725）。
 */

export interface GameState {
  gameOver: boolean;
  combo: number;
  hintOn: boolean; // 震动提醒开关
  lastSig: number; // 上一次方向信号（-1/0/1），用于信号跳变震动
  nextBossMove: number; // 下一次庄家出招的 tick
}

export const game: GameState = {
  gameOver: false,
  combo: 0,
  hintOn: true,
  lastSig: 0,
  nextBossMove: 200,
};
