import { useMemo } from 'react';
import type { ArenaRoundSnapshot } from '../api/arena-client.ts';
import { fmtPrice, fmtTimeShort } from './OpenMarketChart.tsx';

function fmtCompactUsd(val: number): string {
  if (val >= 1_000_000) return `$${(val / 1_000_000).toFixed(1)}M`;
  if (val >= 1_000) return `$${(val / 1_000).toFixed(1)}K`;
  return `$${Math.max(100, Math.round(val))}`;
}

export function OpenMarketOrderBook({ round }: { readonly round: ArenaRoundSnapshot | null }) {
  const mid = round?.mark_price ?? 0;
  const flow = round?.flow ?? 0;
  const buyPct = Math.round(Math.max(12, Math.min(88, 50 + flow * 35)) * 10) / 10;
  const sellPct = Math.round((100 - buyPct) * 10) / 10;
  const step = mid >= 1000 ? 0.5 : mid >= 10 ? 0.05 : 0.001;

  const { asks, bids, maxCum } = useMemo(() => {
    if (mid <= 0) return { asks: [], bids: [], maxCum: 1 };
    const seed = Math.floor(mid * 100);
    const askRows: { price: number; qty: number; cum: number }[] = [];
    const bidRows: { price: number; qty: number; cum: number }[] = [];
    let askCum = 0;
    let bidCum = 0;
    for (let i = 1; i <= 5; i++) {
      const aQty = Number((8 + ((seed * (i + 3) * 17) % 62) * (sellPct / 50)).toFixed(2));
      askCum = Number((askCum + aQty).toFixed(2));
      askRows.push({ price: mid + i * step, qty: aQty, cum: askCum });

      const bQty = Number((8 + ((seed * (i + 5) * 19) % 62) * (buyPct / 50)).toFixed(2));
      bidCum = Number((bidCum + bQty).toFixed(2));
      bidRows.push({ price: Math.max(0.01, mid - i * step), qty: bQty, cum: bidCum });
    }
    return { asks: askRows.reverse(), bids: bidRows, maxCum: Math.max(askCum, bidCum, 1) };
  }, [buyPct, mid, sellPct, step]);

  return (
    <section className="om-dock-card om-book-card">
      <div className="om-dock-head">
        <span>订单簿 · ORDERBOOK</span>
        <span className="om-dock-meta">L2 DEPTH</span>
      </div>
      <div className="om-book-cols">
        <span>价格</span>
        <span>数量</span>
        <span>总计</span>
      </div>
      <div className="om-book-rows">
        {asks.map((row) => (
          <div key={`a-${row.price}`} className="om-book-row is-ask">
            <span className="om-depth-bar" style={{ width: `${Math.min(100, (row.cum / maxCum) * 100)}%` }} />
            <span className="om-down">{fmtPrice(row.price)}</span>
            <span>{row.qty.toFixed(2)}</span>
            <span>{row.cum.toFixed(2)}</span>
          </div>
        ))}
      </div>
      <div className="om-book-mid">
        <strong className={flow >= 0 ? 'om-up' : 'om-down'}>
          {mid > 0 ? fmtPrice(mid) : '--'} {flow >= 0 ? '▲' : '▼'}
        </strong>
        <small>失衡 {buyPct.toFixed(1)}% 买 · {sellPct.toFixed(1)}% 卖</small>
      </div>
      <div className="om-book-rows">
        {bids.map((row) => (
          <div key={`b-${row.price}`} className="om-book-row is-bid">
            <span className="om-depth-bar" style={{ width: `${Math.min(100, (row.cum / maxCum) * 100)}%` }} />
            <span className="om-up">{fmtPrice(row.price)}</span>
            <span>{row.qty.toFixed(2)}</span>
            <span>{row.cum.toFixed(2)}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

export function OpenMarketTradeTape({ round }: { readonly round: ArenaRoundSnapshot | null }) {
  const rows = (round?.history ?? []).slice(-6).reverse();
  const maxVal = Math.max(
    1,
    ...rows.map((pt) => Math.max(0.2, pt.volume ?? Math.abs(pt.flow) * 10) * pt.price),
  );

  return (
    <div className="om-tape-list">
      {rows.map((pt, idx) => {
        const vol = Math.max(0.2, pt.volume ?? Math.abs(pt.flow) * 10);
        const totalUsd = vol * pt.price;
        const buyShare = Math.max(0.15, Math.min(0.85, 0.5 + pt.flow * 0.4));
        const buyUsd = totalUsd * buyShare;
        const sellUsd = totalUsd * (1 - buyShare);
        return (
          <div key={`tp-${idx}-${pt.timestamp}`} className="om-tape-row">
            <time>{fmtTimeShort(pt.timestamp)}</time>
            <div className="om-tape-bars">
              <div className="om-tape-line">
                <span className="om-up">▲ {fmtCompactUsd(buyUsd)}</span>
                <span className="om-tape-pill is-buy" style={{ width: `${Math.max(10, (buyUsd / maxVal) * 76)}px` }} />
              </div>
              <div className="om-tape-line">
                <span className="om-down">▼ {fmtCompactUsd(sellUsd)}</span>
                <span className="om-tape-pill is-sell" style={{ width: `${Math.max(10, (sellUsd / maxVal) * 76)}px` }} />
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
