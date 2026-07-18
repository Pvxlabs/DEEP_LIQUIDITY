/** K 线 + 资金流绘制 · 原型 L1213-1272。 */
import { market } from '../state/market.ts';
import { account } from '../state/account.ts';
import { skills } from '../state/skills.ts';
import { MAXC, MAXF } from '../config.ts';
import { css } from '../util/dom.ts';
import { liqPrice } from '../engine/account.ts';

const cvs = document.getElementById('chart') as HTMLCanvasElement;
const ctx = cvs.getContext('2d') as CanvasRenderingContext2D;
const fcv = document.getElementById('flow') as HTMLCanvasElement;
const fx = fcv.getContext('2d') as CanvasRenderingContext2D;

function fitCanvas(c: HTMLCanvasElement): { w: number; h: number } {
  const dpr = devicePixelRatio || 1,
    w = c.clientWidth,
    h = +(c.getAttribute('height') as string);
  if (c.width !== w * dpr) {
    c.width = w * dpr;
    c.height = h * dpr;
    c.getContext('2d')?.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  return { w, h };
}

export function drawChart(): void {
  const { w, h } = fitCanvas(cvs);
  ctx.clearRect(0, 0, w, h);
  const all = market.cur ? market.candles.concat([market.cur]) : market.candles;
  if (!all.length) return;
  let hi = -1e9,
    lo = 1e9;
  for (const c of all) {
    hi = Math.max(hi, c.h);
    lo = Math.min(lo, c.l);
  }
  const pd = (hi - lo) * 0.1 + 1;
  hi += pd;
  lo -= pd;
  const y = (p: number): number => h - ((p - lo) / (hi - lo)) * h,
    cw = w / MAXC,
    off = w - all.length * cw;
  const LONG = css('--long'),
    SHORT = css('--short');
  ctx.strokeStyle = css('--line');
  ctx.lineWidth = 1;
  for (let i = 1; i < 4; i++) {
    ctx.beginPath();
    ctx.moveTo(0, (h * i) / 4);
    ctx.lineTo(w, (h * i) / 4);
    ctx.stroke();
  }
  all.forEach((c, i) => {
    const x = off + i * cw + cw / 2,
      up = c.c >= c.o,
      col = up ? LONG : SHORT;
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, y(c.h));
    ctx.lineTo(x, y(c.l));
    ctx.stroke();
    const bw = Math.max(1.5, cw * 0.6),
      top = y(Math.max(c.o, c.c)),
      bh = Math.max(1, Math.abs(y(c.o) - y(c.c)));
    ctx.fillRect(x - bw / 2, top, bw, bh);
  });
  if (account.pos) {
    const ref = (p: number, col: string, lbl: string): void => {
      if (p < lo || p > hi) return;
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = col;
      ctx.beginPath();
      ctx.moveTo(0, y(p));
      ctx.lineTo(w, y(p));
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = col;
      ctx.font = '10px ' + css('--mono');
      ctx.fillText(lbl + ' ' + p.toFixed(1), 6, y(p) - 4);
    };
    ref(account.entry, account.pos > 0 ? LONG : SHORT, '均价');
    ref(liqPrice(), css('--lev'), '☠ 强平');
    if (skills.shield.on) ref(skills.shield.stop, css('--pad'), '🛡 止损');
  }
  if (skills.grid.on) {
    ctx.setLineDash([2, 5]);
    ctx.strokeStyle = 'rgba(79,182,255,.45)';
    for (let k = -3; k <= 3; k++) {
      const p = skills.grid.anchor + k * skills.grid.step;
      if (p < lo || p > hi) continue;
      ctx.beginPath();
      ctx.moveTo(0, y(p));
      ctx.lineTo(w, y(p));
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.fillStyle = 'rgba(79,182,255,.8)';
    ctx.font = '10px sans-serif';
    ctx.fillText('🕸 网格结界', 6, 14);
  }
  ctx.fillStyle = css('--text');
  ctx.font = '11px ' + css('--mono');
  ctx.fillText(market.price.toFixed(1), w - 64, y(market.price) - 4);
}

export function drawFlow(): void {
  const { w, h } = fitCanvas(fcv);
  fx.clearRect(0, 0, w, h);
  const data = market.flowHist.slice(-MAXF),
    mid = h / 2,
    bw = w / MAXF,
    off = w - data.length * bw;
  fx.strokeStyle = css('--line');
  fx.beginPath();
  fx.moveTo(0, mid);
  fx.lineTo(w, mid);
  fx.stroke();
  data.forEach((f, i) => {
    fx.fillStyle = f >= 0 ? css('--long') : css('--short');
    fx.globalAlpha = 0.35 + 0.65 * Math.abs(f);
    const bh = Math.abs(f) * mid * 0.92;
    fx.fillRect(off + i * bw, f >= 0 ? mid - bh : mid, Math.max(1, bw - 0.5), bh);
  });
  fx.globalAlpha = 1;
  if (market.t < market.jamUntil) {
    fx.fillStyle = 'rgba(255,92,122,.12)';
    fx.fillRect(0, 0, w, h);
    fx.fillStyle = css('--short');
    fx.font = 'bold 12px sans-serif';
    fx.fillText('🌀 信号被干扰中…', 10, 16);
  }
}
