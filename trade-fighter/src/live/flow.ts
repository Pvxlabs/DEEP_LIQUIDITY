/**
 * 真实插针检测 · 原型 spikeCheck（L472）。
 * 瞬时收益率异常放大（超过滚动均值 SIGMA_MUL 倍且过下限）时触发庄家演出。
 * 实盘 tanh 资金流归一（SPEC §1.1-3）在 engine/market.ts 的 marketTick 内实现。
 */
import { market } from '../state/market.ts';
import { spike } from '../state/live.ts';
import { SPIKE } from '../config.ts';
import { bossWarn } from '../ui/announcer.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit } from '../fx/core.ts';
import { fxWhale, fxBolt, fxFlash } from '../fx/dom.ts';

export function spikeCheck(prev: number, now2: number): void {
  if (prev <= 0) return;
  const r = Math.abs(now2 - prev) / prev;
  spike.retWin.push(r);
  if (spike.retWin.length > SPIKE.RET_WIN_MAX) spike.retWin.shift();
  const sig =
    spike.retWin.reduce((a, b) => a + b, 0) / Math.max(1, spike.retWin.length);
  if (
    market.t > spike.spikeCd &&
    spike.retWin.length > SPIKE.RET_WIN_MIN &&
    r > Math.max(SPIKE.FLOOR, sig * SPIKE.SIGMA_MUL)
  ) {
    spike.spikeCd = market.t + SPIKE.CD;
    bossWarn('⚡ 真实插针！瞬时波动 ' + (r * 100).toFixed(2) + '%');
    fxWhale();
    fxBolt();
    fxFlash('rgba(255,255,255,.55)');
    bigHit();
    hitStop(180);
    buzz(0.8, 0.8, 300);
  }
}
