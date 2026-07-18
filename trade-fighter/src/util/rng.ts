/**
 * 可注入随机源 · SPEC §4「RNG 可测化」
 *
 * 运行时默认行为与原型完全一致（委托 Math.random）。测试可通过 setRng
 * 注入确定性序列，让市场/庄家/必杀技逻辑可复现。这是为可测性做的最小接口
 * 抽取，不改变默认运行时行为。
 */
let source: () => number = Math.random;

/** 返回 [0,1) 随机数。默认 Math.random。 */
export function rng(): number {
  return source();
}

/** 注入随机源（测试用）。 */
export function setRng(fn: () => number): void {
  source = fn;
}

/** 复位为默认 Math.random。 */
export function resetRng(): void {
  source = Math.random;
}
