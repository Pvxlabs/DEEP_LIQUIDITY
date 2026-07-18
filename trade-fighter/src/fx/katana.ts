/**
 * B 技「空头斩」· 红色新月居合，劈落 + 火星迸溅 · 原型 L1013-1063。
 * 贝塞尔刀光：主刀光 + 残影细刃两层，落点触发火星与冲击环。
 */
import { pushFx, streak, type FxObj } from './engine.ts';
import { fxRing } from './dom.ts';

export function fxKatana(): void {
  const W = innerWidth,
    H = innerHeight;
  const p0 = { x: W * 0.18, y: -H * 0.06 },
    p1 = { x: W * 0.42, y: H * 0.34 },
    p2 = { x: W * 0.84, y: H * 0.74 };
  const bez = (t: number): { x: number; y: number } => ({
    x: (1 - t) * (1 - t) * p0.x + 2 * (1 - t) * t * p1.x + t * t * p2.x,
    y: (1 - t) * (1 - t) * p0.y + 2 * (1 - t) * t * p1.y + t * t * p2.y,
  });
  const mkBlade = (
    delay: number,
    life: number,
    wScale: number,
    coreOnly: boolean,
  ): void => {
    let impacted = false;
    const blade: FxObj = {
      t0: performance.now() + delay,
      life,
      draw(ctx, age, _dt, _now) {
        const head = Math.min(1, age / 0.42);
        const tail = Math.max(0, (age - 0.13) / 0.52);
        const layers: [number, string, number][] = coreOnly
          ? [[0.5, 'rgba(255,235,240,.75)', 0]]
          : [
              [1, 'rgba(255,55,85,.55)', 28],
              [0.42, 'rgba(255,222,230,.95)', 0],
            ];
        for (const [wMul, color, blur] of layers) {
          const N = 26,
            L: [number, number][] = [],
            R: [number, number][] = [];
          for (let i = 0; i <= N; i++) {
            const u = tail + ((head - tail) * i) / N;
            const q = bez(u),
              q2 = bez(Math.min(1, u + 0.015));
            const ang = Math.atan2(q2.y - q.y, q2.x - q.x) + Math.PI / 2;
            const prog = (u - tail) / Math.max(0.001, head - tail);
            const wdt =
              Math.sin(prog * Math.PI) *
              W *
              0.052 *
              wMul *
              wScale *
              (1 - age * 0.55);
            L.push([q.x + Math.cos(ang) * wdt, q.y + Math.sin(ang) * wdt]);
            R.push([q.x - Math.cos(ang) * wdt, q.y - Math.sin(ang) * wdt]);
          }
          ctx.beginPath();
          ctx.moveTo(L[0][0], L[0][1]);
          for (const p of L) ctx.lineTo(p[0], p[1]);
          for (let i = R.length - 1; i >= 0; i--) ctx.lineTo(R[i][0], R[i][1]);
          ctx.closePath();
          ctx.fillStyle = color;
          ctx.shadowColor = 'rgba(255,60,85,.9)';
          ctx.shadowBlur = blur;
          ctx.fill();
          ctx.shadowBlur = 0;
        }
        if (!coreOnly && head < 1 && Math.random() < 0.8) {
          const q = bez(head);
          streak(
            q.x,
            q.y,
            (Math.random() - 0.7) * 420,
            (Math.random() * 0.6 + 0.4) * 520,
            '#FF9FB0',
            3,
            340,
            900,
          );
        }
        if (!coreOnly && head >= 1 && !impacted) {
          impacted = true;
          const q = bez(1);
          for (let i = 0; i < 16; i++) {
            const a = -Math.PI * (0.12 + Math.random() * 0.76);
            const sp = 430 + Math.random() * 640;
            streak(
              q.x,
              q.y,
              Math.cos(a) * sp,
              Math.sin(a) * sp,
              i % 3 ? '#FF6B6B' : '#FFFFFF',
              3.6,
              540,
              1500,
            );
          }
          fxRing('#FF6B6B', (q.x / W) * 100, (q.y / H) * 100);
        }
      },
    };
    pushFx(blade);
  };
  mkBlade(0, 460, 1, false); // 主刀光
  mkBlade(70, 360, 0.34, true); // 残影细刃
}
