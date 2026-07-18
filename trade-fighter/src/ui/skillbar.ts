/** 必杀技栏刷新 · 原型 refreshSpecials（L1198）。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { skills } from '../state/skills.ts';
import { fmt } from '../util/format.ts';

export function refreshSpecials(): void {
  const set = (
    id: string,
    active: boolean,
    ready: boolean,
    txt: string,
  ): void => {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle('active', active);
    el.classList.toggle('ready', !active && ready);
    const i = el.querySelector('i');
    if (i) i.textContent = txt;
  };
  const { martinMult, grid, turtle, shield } = skills;
  const t = market.t;
  set(
    'spM',
    false,
    martinMult > 1,
    martinMult > 1 ? '就绪 ×' + martinMult : '需先亏一场',
  );
  set(
    'spG',
    grid.on,
    t >= grid.cd,
    grid.on
      ? '结界生效中'
      : t < grid.cd
        ? '冷却 ' + Math.ceil((grid.cd - t) / 10) + 's'
        : '就绪',
  );
  set(
    'spT',
    turtle.on,
    t >= turtle.cd,
    turtle.on
      ? '冲锋中'
      : t < turtle.cd
        ? '冷却 ' + Math.ceil((turtle.cd - t) / 10) + 's'
        : '就绪',
  );
  // NOTE(M2)：`.shielded` 类当前无对应 CSS 规则（SPEC §2.3-2），M1 保留原型
  // toggle 行为不变，护盾态血条描边样式待 M2 补齐。
  document.querySelector('.p1 .hpTrack')?.classList.toggle('shielded', shield.on);
  set(
    'spS',
    shield.on,
    t >= shield.cd,
    shield.on
      ? '守护中 @' + fmt(shield.stop, 0)
      : t < shield.cd
        ? '冷却 ' + Math.ceil((shield.cd - t) / 10) + 's'
        : account.pos
          ? '就绪'
          : '需持仓',
  );
}
