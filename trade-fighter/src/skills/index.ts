/** 必杀技调度聚合 · cancelSpecials + specialsTick · 原型 L583-618。 */
import { skills } from '../state/skills.ts';
import { announce } from '../ui/announcer.ts';
import { tickGrid } from './grid.ts';
import { tickTurtle } from './turtle.ts';
import { tickShield } from './shield.ts';

export { skillMartin } from './martin.ts';
export { skillGrid } from './grid.ts';
export { skillTurtle } from './turtle.ts';
export { skillShield } from './shield.ts';

/** 收势：解除所有进行中的策略 · 原型 cancelSpecials（L583）。 */
export function cancelSpecials(quiet?: boolean): void {
  let any = false;
  if (skills.grid.on) {
    skills.grid.on = false;
    any = true;
  }
  if (skills.turtle.on) {
    skills.turtle.on = false;
    any = true;
  }
  if (skills.shield.on) {
    skills.shield.on = false;
    any = true;
  }
  if (any && !quiet) announce('收势', '#6E6A92', 24);
}

/** 每 tick 推进所有进行中的必杀技 · 原型 specialsTick（L590）。 */
export function specialsTick(): void {
  tickGrid();
  tickTurtle();
  tickShield();
}
