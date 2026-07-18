/**
 * Canvas 打击特效引擎 · 原型 L967-1011。
 *
 * 顿帧联动：本引擎在主循环里**始终**被调用（即使冻结中），特效照常流动，
 * 冻结只暂停主画面与逻辑（SPEC §1.1-1）。粒子对象自带 draw(ctx,age,dt,now)。
 */

export interface FxObj {
  t0: number; // 出场时间（可延迟）
  life: number; // 存活毫秒
  draw(
    ctx: CanvasRenderingContext2D,
    age: number,
    dt: number,
    now: number,
  ): void;
}

let fxCtx: CanvasRenderingContext2D | null = null;
let fxCvs: HTMLCanvasElement | null = null;
let fxObjs: FxObj[] = [];
let fxLast = 0;

/** 向引擎追加一个特效对象（供 katana / risingFist 使用）。 */
export function pushFx(obj: FxObj): void {
  fxObjs.push(obj);
}

export function fxCanvasInit(): void {
  fxCvs = document.createElement('canvas');
  fxCvs.style.cssText =
    'position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:16';
  document.body.appendChild(fxCvs);
  fxCtx = fxCvs.getContext('2d');
  const fit = (): void => {
    if (!fxCtx || !fxCvs) return;
    const d = devicePixelRatio || 1;
    fxCvs.width = innerWidth * d;
    fxCvs.height = innerHeight * d;
    fxCtx.setTransform(d, 0, 0, d, 0, 0);
  };
  fit();
  addEventListener('resize', fit);
}

export function fxRender(now: number): void {
  if (!fxCtx) return;
  const dt = Math.min(50, now - (fxLast || now));
  fxLast = now;
  fxCtx.clearRect(0, 0, innerWidth, innerHeight);
  if (!fxObjs.length) return;
  fxCtx.globalCompositeOperation = 'lighter';
  fxObjs = fxObjs.filter((o) => {
    if (now < o.t0) return true; // 延迟出场
    const age = (now - o.t0) / o.life;
    if (age >= 1) return false;
    try {
      o.draw(fxCtx as CanvasRenderingContext2D, age, dt, now);
    } catch {
      /* 单个粒子出错不影响整体 */
    }
    return true;
  });
  fxCtx.globalCompositeOperation = 'source-over';
}

interface Streak extends FxObj {
  x: number;
  y: number;
  vx: number;
  vy: number;
  g: number;
  color: string;
  size: number;
}

/** 带拖尾的流星粒子 · 原型 streak（L997）。 */
export function streak(
  x: number,
  y: number,
  vx: number,
  vy: number,
  color: string,
  size?: number,
  life?: number,
  g?: number,
): void {
  const s: Streak = {
    t0: performance.now(),
    life: life || 520,
    x,
    y,
    vx,
    vy,
    g: g || 0,
    color,
    size: size || 3,
    draw(ctx, age, dt) {
      this.vy += (this.g * dt) / 1000;
      this.x += (this.vx * dt) / 1000;
      this.y += (this.vy * dt) / 1000;
      ctx.strokeStyle = this.color;
      ctx.lineCap = 'round';
      ctx.globalAlpha = Math.max(0, 1 - age);
      ctx.lineWidth = this.size * (1 - age * 0.6);
      ctx.beginPath();
      ctx.moveTo(this.x - this.vx * 0.055, this.y - this.vy * 0.055);
      ctx.lineTo(this.x, this.y);
      ctx.stroke();
      ctx.globalAlpha = 1;
    },
  };
  fxObjs.push(s);
}
