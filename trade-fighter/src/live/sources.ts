/**
 * 实盘行情源适配器 · 原型 LIVE_SOURCES（L412-421）。
 * 三源（Binance / OKX / Coinbase）公开 WS 逐笔成交流，无需 API Key。
 * 各 msg 回调把主动买卖净额累加进 live.tickNet（买正卖负），刷新 lastPrice/lastMsg。
 */
import { live } from '../state/live.ts';

export interface LiveSource {
  name: string;
  url: string;
  open(ws: WebSocket): void;
  msg(d: unknown): void;
}

export const LIVE_SOURCES: LiveSource[] = [
  {
    name: 'Binance',
    url: 'wss://stream.binance.com:9443/ws/btcusdt@aggTrade',
    open() {},
    msg(d) {
      const m = d as { p?: string; q?: string; m?: boolean };
      if (m.p) {
        live.lastPrice = +m.p;
        live.tickNet += (m.m ? -1 : 1) * +m.p * +(m.q ?? 0);
        live.lastMsg = Date.now();
      }
    },
  },
  {
    name: 'OKX',
    url: 'wss://ws.okx.com:8443/ws/v5/public',
    open(ws) {
      ws.send(
        JSON.stringify({
          op: 'subscribe',
          args: [{ channel: 'trades', instId: 'BTC-USDT' }],
        }),
      );
    },
    msg(d) {
      const m = d as {
        data?: { px: string; sz: string; side: string }[];
        arg?: { channel?: string };
      };
      if (m.data && m.arg && m.arg.channel === 'trades')
        for (const x of m.data) {
          live.lastPrice = +x.px;
          live.tickNet += (x.side === 'buy' ? 1 : -1) * +x.px * +x.sz;
          live.lastMsg = Date.now();
        }
    },
  },
  {
    name: 'Coinbase',
    url: 'wss://ws-feed.exchange.coinbase.com',
    open(ws) {
      ws.send(
        JSON.stringify({
          type: 'subscribe',
          product_ids: ['BTC-USD'],
          channels: ['matches'],
        }),
      );
    },
    msg(d) {
      const m = d as {
        type?: string;
        price?: string;
        size?: string;
        side?: string;
      };
      if (m.type === 'match') {
        live.lastPrice = +(m.price ?? 0);
        live.tickNet += (m.side === 'buy' ? -1 : 1) * +(m.price ?? 0) * +(m.size ?? 0);
        live.lastMsg = Date.now();
      }
    },
  },
];
