/**
 * A 技「多头突刺」· 聚气 + 昇龙式能量柱 + 拳头冲顶 · 原型 L1065-1116。
 */
import { pushFx, streak, type FxObj } from './engine.ts';
import { fxRing } from './dom.ts';

export function fxRisingFist(): void {
  const W = innerWidth,
    H = innerHeight;
  const bx = W * (0.44 + Math.random() * 0.12),
    by = H * 0.82,
    ty = H * 0.1;
  for (let i = 0; i < 10; i++) {
    // 聚气：粒子向脚下汇聚
    const a = Math.random() * Math.PI * 2,
      r = 90 + Math.random() * 80;
    streak(
      bx + Math.cos(a) * r,
      by + Math.sin(a) * r,
      -Math.cos(a) * r * 7,
      -Math.sin(a) * r * 7,
      '#A6FFDD',
      2.5,
      160,
      0,
    );
  }
  let burst = false;
  const obj: FxObj = {
    t0: performance.now() + 70,
    life: 560,
    draw(ctx, age, _dt, now) {
      const rise = 1 - Math.pow(1 - Math.min(1, age / 0.5), 3);
      const yh = by + (ty - by) * rise;
      for (const [wMul, color, blur] of [
        [1, 'rgba(62,230,168,.5)', 30],
        [0.4, 'rgba(234,255,246,.95)', 0],
      ] as [number, string, number][]) {
        const N = 20,
          L: [number, number][] = [],
          R: [number, number][] = [];
        for (let i = 0; i <= N; i++) {
          const yy = by + ((yh - by) * i) / N,
            prog = i / N;
          const wav = Math.sin(prog * 7 + now * 0.025) * W * 0.012;
          const wdt =
            W *
            0.045 *
            (1 - prog * 0.55) *
            wMul *
            (1 - age * 0.45) *
            Math.min(1, age * 6);
          L.push([bx + wav - wdt, yy]);
          R.push([bx + wav + wdt, yy]);
        }
        ctx.beginPath();
        ctx.moveTo(L[0][0], L[0][1]);
        for (const p of L) ctx.lineTo(p[0], p[1]);
        for (let i = R.length - 1; i >= 0; i--) ctx.lineTo(R[i][0], R[i][1]);
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.shadowColor = 'rgba(62,230,168,.9)';
        ctx.shadowBlur = blur;
        ctx.fill();
        ctx.shadowBlur = 0;
      }
      ctx.save(); // 乘柱冲顶的拳头
      ctx.globalAlpha = Math.max(0, Math.min(1, (1 - age) * 2.2));
      ctx.translate(bx + Math.sin(now * 0.025) * 4, yh - 8);
      ctx.rotate(-0.26);
      ctx.font = '62px serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.shadowColor = '#3EE6A8';
      ctx.shadowBlur = 26;
      ctx.fillText('✊', 0, 0);
      ctx.restore();
      if (age < 0.6 && Math.random() < 0.9)
        streak(
          bx + (Math.random() - 0.5) * W * 0.07,
          by - Math.random() * 24,
          (Math.random() - 0.5) * 150,
          -(520 + Math.random() * 520),
          Math.random() < 0.3 ? '#FFFFFF' : '#3EE6A8',
          3,
          460,
          -280,
        );
      if (rise >= 0.999 && !burst) {
        burst = true;
        for (let i = 0; i < 14; i++) {
          const a = -Math.PI / 2 + (Math.random() - 0.5) * 1.7,
            sp = 400 + Math.random() * 540;
          streak(
            bx,
            ty,
            Math.cos(a) * sp,
            Math.sin(a) * sp,
            i % 3 ? '#3EE6A8' : '#FFFFFF',
            3.6,
            520,
            1100,
          );
        }
        fxRing('#3EE6A8', (bx / W) * 100, (ty / H) * 100);
      }
    },
  };
  pushFx(obj);
  setTimeout(() => fxRing('#7CF7BE', (bx / W) * 100, 58), 140);
  setTimeout(() => fxRing('#7CF7BE', (bx / W) * 100, 32), 270);
}
