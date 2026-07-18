/**
 * 装配 + 主循环 · 原型 L1356-1372（含 L390 报错横幅、L464 看门狗、L1172+ 事件绑定）。
 *
 * 主循环分层（SPEC §1.1-1）：pollPad + fxRender **每帧都跑**；仅当处于顿帧冻结时
 * 暂停主画面渲染（drawChart/drawFlow/refresh）并施加高亮滤镜，特效层照常流动。
 */
import { MAXF, TICK_MS } from './config.ts';
import { installErrorBanner } from './ui/errorBanner.ts';
import { installAmbient } from './ui/ambient.ts';
import { installKeyboard } from './input/keyboard.ts';
import { installBindings } from './input/bindings.ts';
import { pollPad } from './input/gamepad.ts';
import { announce } from './ui/announcer.ts';
import { isFrozen } from './fx/core.ts';
import { fxCanvasInit, fxRender } from './fx/engine.ts';
import { drawChart, drawFlow } from './ui/chart.ts';
import { refresh } from './ui/hud.ts';
import { marketTick } from './engine/market.ts';
import { startWatchdog } from './live/connection.ts';

// 报错横幅须最先安装，捕获后续任何未捕获错误。
installErrorBanner();
installAmbient();
installKeyboard();
installBindings();

// 预热：先跑满一屏资金流/K 线，进入即有画面（原型 L1356）。
for (let i = 0; i < MAXF; i++) marketTick();
setInterval(marketTick, TICK_MS);
startWatchdog();
fxCanvasInit();

(function loop(): void {
  pollPad();
  fxRender(performance.now());
  if (isFrozen()) {
    document.body.style.filter =
      'brightness(1.28) saturate(1.35) contrast(1.08)';
  } else {
    document.body.style.filter = '';
    drawChart();
    drawFlow();
    refresh();
  }
  requestAnimationFrame(loop);
})();

addEventListener('gamepadconnected', () =>
  announce('🎮 手柄参战!', '#8A7CFF', 28),
);
setTimeout(() => announce('ROUND 1', '#FFE14D', 40), 300);
setTimeout(() => announce('FIGHT!', '#FFE14D', 48), 1200);
