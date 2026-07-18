/** 数字格式化 · 原型 `fmt`（L1277）。 */
export function fmt(n: number, d = 2): string {
  return n.toLocaleString('en-US', {
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  });
}
