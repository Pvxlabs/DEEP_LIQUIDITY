/** 海洋氛围：气泡与游鱼 · 原型 IIFE（L1335-1353）。纯 CSS 动画装饰层。 */
export function installAmbient(): void {
  const sea = document.getElementById('sea');
  if (!sea) return;
  for (let i = 0; i < 14; i++) {
    const b = document.createElement('i');
    b.className = 'bub';
    const s = 4 + Math.random() * 10;
    b.style.left = Math.random() * 100 + '%';
    b.style.width = b.style.height = s + 'px';
    b.style.animationDuration = 7 + Math.random() * 9 + 's';
    b.style.animationDelay = -Math.random() * 12 + 's';
    sea.appendChild(b);
  }
  ['🐠', '🐟', '🐡', '🪼'].forEach((f, i) => {
    const e = document.createElement('span');
    e.className = 'fish';
    e.textContent = f;
    e.style.top = 14 + i * 20 + '%';
    e.style.animationDuration = 24 + i * 10 + 's';
    e.style.animationDelay = -i * 7 + 's';
    sea.appendChild(e);
  });
}
