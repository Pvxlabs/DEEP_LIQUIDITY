/**
 * Web Animations API 封装 · 原型 `anim`（L815）。
 *
 * SPEC §1.1-2：特效只走 WAAPI / Canvas，禁止 CSS 动画（会被系统「减弱动态
 * 效果」无障碍设置全局禁用）。此处包 try/catch，在不支持 animate 的环境静默降级。
 */
export function anim(
  el: Element,
  keyframes: Keyframe[],
  opt: KeyframeAnimationOptions,
): void {
  try {
    if ('animate' in el && typeof el.animate === 'function') {
      el.animate(keyframes, opt);
    }
  } catch {
    /* 静默降级 */
  }
}
