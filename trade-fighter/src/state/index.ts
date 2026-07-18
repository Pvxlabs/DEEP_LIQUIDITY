/**
 * 状态域聚合桶 · SPEC §1.2「集中 store + 可变」。
 *
 * 各域为普通可变对象，模块通过它们读写。复位边界（resetGame）集中在
 * engine/referee.ts —— 那里是唯一批量重置多域的写入点。
 */
export { market, type MarketState, type Candle } from './market.ts';
export { account, type AccountState } from './account.ts';
export {
  skills,
  type SkillsState,
  type GridState,
  type TurtleState,
  type ShieldState,
} from './skills.ts';
export { stat, type StatState } from './stats.ts';
export { live, spike, type LiveState, type SpikeState } from './live.ts';
export { game, type GameState } from './game.ts';
