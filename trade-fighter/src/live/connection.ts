/**
 * 实盘 WS 连接 / 重连 / 三源故障转移 / 断流看门狗 · 原型 L422-469。
 *
 * SPEC §1.1-4：WebSocket 构造包 try/catch，在受限 iframe/预览环境自动降级不报错。
 * 首帧超时（FAIL_TIMEOUT_MS）自动切下一源；断流（STALL_MS）由看门狗切线路。
 */
import { market } from '../state/market.ts';
import { live, spike } from '../state/live.ts';
import { MAXF, LIVE } from '../config.ts';
import { addLog } from '../ui/log.ts';
import { announce } from '../ui/announcer.ts';
import { resetGame } from '../engine/referee.ts';
import { marketTick } from '../engine/market.ts';
import { LIVE_SOURCES } from './sources.ts';

/** 关闭并解绑当前 ws（避免 onclose 触发误重连）。 */
function dropWs(): void {
  if (live.ws) {
    const w0 = live.ws;
    live.ws = null;
    try {
      w0.onclose = null;
      w0.close();
    } catch {
      /* ignore */
    }
  }
}

export function liveConnect(idx: number): void {
  dropWs();
  live.srcIdx = idx || 0;
  live.ready = false;
  if (live.srcIdx >= LIVE_SOURCES.length) {
    live.on = false;
    addLog('📡 实盘连接失败（网络受限？），已回退模拟盘', 'r');
    announce('实盘连接失败', '#FF6B6B', 26);
    return;
  }
  const s = LIVE_SOURCES[live.srcIdx];
  live.on = true;
  live.src = s.name;
  addLog('📡 正在连接 ' + s.name + ' …', 'b');
  let ws: WebSocket;
  try {
    ws = new WebSocket(s.url);
  } catch {
    return liveConnect(live.srcIdx + 1);
  }
  live.ws = ws;
  const failTimer = setTimeout(() => {
    if (!live.ready && live.ws === ws) {
      try {
        ws.close();
      } catch {
        /* ignore */
      }
      liveConnect(live.srcIdx + 1);
    }
  }, LIVE.FAIL_TIMEOUT_MS);
  ws.onopen = () => {
    try {
      s.open(ws);
    } catch {
      /* ignore */
    }
  };
  ws.onmessage = (ev) => {
    let d: unknown;
    try {
      d = JSON.parse(ev.data);
    } catch {
      return;
    }
    try {
      s.msg(d);
    } catch {
      /* ignore */
    }
    if (!live.ready && live.lastPrice > 0) {
      live.ready = true;
      clearTimeout(failTimer);
      market.candles = [];
      market.cur = null;
      market.flowHist = [];
      live.volWin = [];
      spike.retWin = [];
      market.price = live.lastPrice;
      resetGame();
      addLog(
        '📡 已接入 ' + s.name + ' BTC 实盘 · 真实资金流(主动买卖净额)启用',
        'g',
      );
      addLog('💡 实盘波动比模拟盘小，可调高杠杆/保证金加快节奏', 'b');
      announce('📡 LIVE!', '#3EE6A8', 38);
    }
  };
  ws.onclose = () => {
    if (live.on && live.ws === ws && live.ready) {
      live.ready = false;
      addLog('📡 连接断开，重连中…', 'r');
      liveConnect(live.srcIdx);
    }
  };
  ws.onerror = () => {};
}

export function liveStop(): void {
  dropWs();
  live.on = false;
  live.ready = false;
  live.lastPrice = 0;
  live.tickNet = 0;
  market.candles = [];
  market.cur = null;
  market.flowHist = [];
  market.price = 65000;
  resetGame();
  for (let i = 0; i < MAXF; i++) marketTick();
  addLog('已切回模拟盘', 'b');
}

export function toggleLive(): void {
  if (live.on) liveStop();
  else liveConnect(0);
}

/** 断流看门狗：STALL_MS 无消息则切下一线路 · 原型 L464。 */
export function startWatchdog(): void {
  setInterval(() => {
    if (live.on && live.ready && Date.now() - live.lastMsg > LIVE.STALL_MS) {
      live.ready = false;
      addLog('📡 行情断流，切换线路…', 'r');
      liveConnect((live.srcIdx + 1) % LIVE_SOURCES.length);
    }
  }, LIVE.WATCHDOG_MS);
}
