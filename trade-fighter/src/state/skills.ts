/** 必杀技状态域 · 原型 L531-534（martin/grid/turtle/shield）。 */

export interface GridState {
  on: boolean;
  until: number;
  cd: number;
  anchor: number;
  lastLv: number;
  step: number;
}

export interface TurtleState {
  on: boolean;
  until: number;
  cd: number;
  peak: number;
  dir: number;
}

export interface ShieldState {
  on: boolean;
  stop: number;
  cd: number;
}

export interface SkillsState {
  martinMult: number;
  lastCloseDir: number;
  grid: GridState;
  turtle: TurtleState;
  shield: ShieldState;
}

export const skills: SkillsState = {
  martinMult: 1,
  lastCloseDir: 0,
  grid: { on: false, until: 0, cd: 0, anchor: 0, lastLv: 0, step: 0 },
  turtle: { on: false, until: 0, cd: 0, peak: 0, dir: 0 },
  shield: { on: false, stop: 0, cd: 0 },
};
