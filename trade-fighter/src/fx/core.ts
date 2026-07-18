/**
 * FX 核心 · 顿帧（hit-stop）+ 屏震 · 原型 L813-830。
 *
 * SPEC §1.1-1：freezeUntil 冻结 marketTick 与主画面渲染，但 FX 特效层继续
 * 流动。这里只持有冻结时间戳与查询/写入接口；主循环与 marketTick 据此分层，
 * fxRender 不受冻结影响。
 */
import { anim } from '../util/waapi.ts';

let freezeUntil = 0;

/** 追加顿帧：把冻结截止时间往后推 ms 毫秒（取较大值，不缩短已有冻结）。 */
export function hitStop(ms: number): void {
  freezeUntil = Math.max(freezeUntil, performance.now() + ms);
}

/** 当前是否处于冻结中。 */
export function isFrozen(now: number = performance.now()): boolean {
  return now < freezeUntil;
}

/** 复位冻结（测试/复位用）。 */
export function clearFreeze(): void {
  freezeUntil = 0;
}

/** 小幅屏震 · 原型 shake（L816）。 */
export function shake(): void {
  anim(
    document.body,
    [
      { transform: 'translate(0,0)' },
      { transform: 'translate(-7px,4px)' },
      { transform: 'translate(6px,-5px)' },
      { transform: 'translate(-5px,3px)' },
      { transform: 'translate(4px,-2px)' },
      { transform: 'translate(0,0)' },
    ],
    { duration: 340, easing: 'ease-out' },
  );
}

/** 重击屏震（带缩放）· 原型 bigHit（L822）。 */
export function bigHit(): void {
  anim(
    document.body,
    [
      { transform: 'scale(1.07) translate(-10px,6px)' },
      { transform: 'scale(1.055) translate(9px,-7px)', offset: 0.22 },
      { transform: 'scale(1.03) translate(-6px,4px)', offset: 0.45 },
      { transform: 'scale(1.014) translate(4px,-2px)', offset: 0.7 },
      { transform: 'scale(1) translate(0,0)' },
    ],
    { duration: 430, easing: 'cubic-bezier(.15,.85,.3,1)' },
  );
}
