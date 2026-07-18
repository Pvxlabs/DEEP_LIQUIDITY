/** DOM 便捷工具 · 原型 `$` / `css`（L1275, L1220）。 */

/** 按 id 取元素（原型 `$`），带类型断言，未命中抛错以早失败。 */
export function $(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error(`[dom] 缺少元素 #${id}`);
  return el;
}

/** 读取 :root 上的 CSS 变量值（原型 `css`）。 */
export function css(v: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(v).trim();
}
