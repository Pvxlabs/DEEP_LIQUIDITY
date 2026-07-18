/**
 * DOM/WAAPI 特效 · 原型 L831-965。
 *
 * 全部走 Web Animations API（不依赖 CSS 动画，不受系统减弱动效影响，SPEC §1.1-2）。
 * 特效元素挂到 #fx 层，到期自动移除，并有堆积上限保护。
 */
import { anim } from '../util/waapi.ts';

/** #fx 特效层容器。 */
function fxL(): HTMLElement {
  return document.getElementById('fx') as HTMLElement;
}

/** 挂载特效元素并在 life 毫秒后移除；超过 70 个时淘汰最旧，防堆积。 */
export function fxAdd(el: HTMLElement, life: number): void {
  const L = fxL();
  if (L.childElementCount > 70) L.firstElementChild?.remove();
  L.appendChild(el);
  setTimeout(() => el.remove(), life);
}

export function fxFlash(bg: string): void {
  const e = document.createElement('div');
  e.className = 'fxFlash';
  e.style.background = bg;
  fxAdd(e, 650);
  anim(e, [{ opacity: 0 }, { opacity: 0.65, offset: 0.15 }, { opacity: 0 }], {
    duration: 560,
    easing: 'ease-out',
    fill: 'both',
  });
}

export function fxRing(color: string, x?: number, y?: number): void {
  const e = document.createElement('div');
  e.className = 'fxRing';
  e.style.borderColor = color;
  e.style.left = (x == null ? 50 : x) + '%';
  e.style.top = (y == null ? 40 : y) + '%';
  fxAdd(e, 760);
  anim(
    e,
    [
      { transform: 'translate(-50%,-50%) scale(.15)', opacity: 1 },
      { transform: 'translate(-50%,-50%) scale(22)', opacity: 0 },
    ],
    { duration: 700, easing: 'cubic-bezier(.1,.8,.3,1)', fill: 'both' },
  );
}

/** 大范围横扫刀光 · 原型 fxSlashBig（L851）。保留原型实现（原型未调用，M1 不删）。 */
export function fxSlashBig(up: boolean): void {
  const col = up ? '#3EE6A8' : '#FF6B6B';
  for (let i = 0; i < 3; i++) {
    const r = (up ? -1 : 1) * (11 + i * 3);
    const e = document.createElement('div');
    e.className = 'fxSlashBig';
    e.style.top = 20 + i * 15 + Math.random() * 8 + '%';
    e.style.background =
      'linear-gradient(90deg,transparent,' + col + ' 45%,#fff 72%,transparent)';
    e.style.boxShadow = '0 0 26px ' + col;
    fxAdd(e, 760);
    anim(
      e,
      [
        { transform: 'translateX(-200vw) rotate(' + r + 'deg)' },
        { transform: 'translateX(130vw) rotate(' + r + 'deg)' },
      ],
      {
        duration: 310,
        delay: i * 60,
        easing: 'cubic-bezier(.5,0,.8,1)',
        fill: 'both',
      },
    );
  }
  fxSpark(50, 38, col);
}

export function fxSpark(x: number, y: number, color: string): void {
  const s = document.createElement('div');
  s.className = 'spark';
  s.style.left = x + '%';
  s.style.top = y + '%';
  s.style.color = color;
  ['0deg', '90deg', '45deg'].forEach((r) => {
    const i = document.createElement('i');
    s.appendChild(i);
    anim(
      i,
      [
        { transform: 'rotate(' + r + ') scale(.12)', opacity: 1 },
        { transform: 'rotate(' + r + ') scale(1.7)', opacity: 0 },
      ],
      { duration: 420, easing: 'cubic-bezier(.1,.9,.3,1)', fill: 'both' },
    );
  });
  fxAdd(s, 500);
  fxBurst(x, y, color, 8);
}

export function fxCharge(emoji: string, dir: number): void {
  const e = document.createElement('div');
  e.className = 'fxCharge';
  e.textContent = emoji;
  e.style.top = 30 + Math.random() * 16 + '%';
  fxAdd(e, 1100);
  const flip = dir >= 0 ? ' scaleX(-1)' : '';
  anim(
    e,
    [
      {
        transform:
          (dir >= 0 ? 'translateX(-20vw)' : 'translateX(112vw)') + flip,
      },
      {
        transform:
          (dir >= 0 ? 'translateX(112vw)' : 'translateX(-20vw)') + flip,
      },
    ],
    { duration: 950, easing: 'cubic-bezier(.4,0,.6,1)', fill: 'both' },
  );
  for (let i = 0; i < 6; i++)
    setTimeout(
      () => fxBurst(dir < 0 ? 92 - i * 15 : 8 + i * 15, 40, '#7FE9FF', 4),
      i * 130,
    );
}

export function fxWhale(rev?: boolean): void {
  const e = document.createElement('div');
  e.className = 'fxWhale';
  e.textContent = '🐳';
  fxAdd(e, 1000);
  anim(
    e,
    rev
      ? [
          { transform: 'translateX(115vw) rotate(10deg)' },
          { transform: 'translateX(-35vw) rotate(-8deg)' },
        ]
      : [
          { transform: 'translateX(-35vw) rotate(-10deg) scaleX(-1)' },
          { transform: 'translateX(115vw) rotate(8deg) scaleX(-1)' },
        ],
    { duration: 880, easing: 'cubic-bezier(.35,.05,.25,1)', fill: 'both' },
  );
}

export function fxBurst(
  xPct: number,
  yPct: number,
  color: string,
  n?: number,
): void {
  for (let i = 0; i < (n || 10); i++) {
    const p = document.createElement('div');
    p.className = 'fxP';
    p.style.left = xPct + '%';
    p.style.top = yPct + '%';
    p.style.background = color;
    p.style.color = color;
    fxAdd(p, 880);
    anim(
      p,
      [
        { transform: 'translate(0,0) scale(1)', opacity: 1 },
        {
          transform:
            'translate(' +
            (Math.random() * 220 - 110) +
            'px,' +
            (Math.random() * 220 - 110) +
            'px) scale(.1)',
          opacity: 0,
        },
      ],
      { duration: 820, easing: 'cubic-bezier(.2,.8,.5,1)', fill: 'both' },
    );
  }
}

export function fxLines(): void {
  const e = document.createElement('div');
  e.className = 'fxLines';
  fxAdd(e, 640);
  anim(
    e,
    [
      { opacity: 0 },
      { opacity: 0.85, offset: 0.12 },
      { opacity: 0.25, offset: 0.35 },
      { opacity: 0.7, offset: 0.55 },
      { opacity: 0 },
    ],
    { duration: 580, easing: 'ease-out', fill: 'both' },
  );
}

export function fxBolt(): void {
  const e = document.createElement('div');
  e.className = 'fxBolt';
  e.innerHTML =
    '<svg viewBox="0 0 100 300" preserveAspectRatio="none" width="100%" height="100%">' +
    '<polyline points="55,0 40,70 62,90 35,170 58,190 30,300" fill="none" stroke="#FFF7C0" stroke-width="11" stroke-linejoin="round" stroke-linecap="round"/>' +
    '<polyline points="55,0 40,70 62,90 35,170 58,190 30,300" fill="none" stroke="#FFD437" stroke-width="4.5"/></svg>';
  fxAdd(e, 720);
  anim(
    e,
    [
      { transform: 'scaleY(0)', opacity: 0 },
      { transform: 'scaleY(1)', opacity: 1, offset: 0.1 },
      { transform: 'scaleY(1)', opacity: 0.35, offset: 0.28 },
      { transform: 'scaleY(1)', opacity: 1, offset: 0.42 },
      { transform: 'scaleY(1)', opacity: 0 },
    ],
    { duration: 560, easing: 'ease-out', fill: 'both' },
  );
}

export function fxCutIn(main: string, color: string, sub?: string): void {
  const w = document.createElement('div');
  w.className = 'cutin';
  const dim = document.createElement('div');
  dim.className = 'cutinDim';
  const band = document.createElement('div');
  band.className = 'cutinBand';
  band.style.borderColor = color;
  const tx = document.createElement('span');
  tx.className = 'cutinTxt';
  tx.style.color = color;
  tx.textContent = main;
  band.appendChild(tx);
  if (sub) {
    const sb = document.createElement('span');
    sb.className = 'cutinSub';
    sb.textContent = sub;
    band.appendChild(sb);
  }
  w.appendChild(dim);
  w.appendChild(band);
  fxAdd(w, 1150);
  anim(
    dim,
    [
      { opacity: 0 },
      { opacity: 1, offset: 0.08 },
      { opacity: 1, offset: 0.78 },
      { opacity: 0 },
    ],
    { duration: 1080, fill: 'both' },
  );
  anim(
    band,
    [
      { transform: 'skewY(-4deg) translateX(-120%)' },
      { transform: 'skewY(-4deg) translateX(0)', offset: 0.16 },
      { transform: 'skewY(-4deg) translateX(0)', opacity: 1, offset: 0.8 },
      { transform: 'skewY(-4deg) translateX(10%)', opacity: 0 },
    ],
    { duration: 1080, easing: 'cubic-bezier(.12,.9,.15,1)', fill: 'both' },
  );
  anim(
    tx,
    [
      { transform: 'translateX(-150%) scale(1.4)' },
      { transform: 'translateX(0) scale(1)', offset: 0.17 },
      { transform: 'translateX(0) scale(1)', opacity: 1, offset: 0.8 },
      { transform: 'translateX(6%)', opacity: 0 },
    ],
    { duration: 1080, easing: 'cubic-bezier(.08,1,.2,1)', fill: 'both' },
  );
}

export function fxVictory(): void {
  let k = 0;
  const iv = setInterval(() => {
    fxBurst(
      15 + Math.random() * 70,
      50 + Math.random() * 35,
      k % 2 ? '#FFE14D' : '#7FE9FF',
      16,
    );
    fxRing(
      k % 2 ? '#FFE14D' : '#7FE9FF',
      20 + Math.random() * 60,
      40 + Math.random() * 30,
    );
    if (++k >= 9) clearInterval(iv);
  }, 200);
}
