import { useMemo } from 'react';
import type { ArenaRoundSnapshot } from '../api/arena-client.ts';

export interface HitCalloutItem {
  readonly id: number;
  readonly text: string;
  readonly sub: string;
  readonly tone: 'long' | 'short' | 'combo' | 'flip' | 'close-up' | 'close-down';
  readonly price: number;
}

export function fmtPrice(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '--';
  if (value >= 1000) return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (value >= 10) return value.toFixed(2);
  return value.toFixed(4);
}

export function fmtTimeShort(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return '--:--:--';
  return parsed.toISOString().slice(11, 19);
}

export function OpenMarketChart({
  round,
  laserShot,
  hitCallouts,
}: {
  readonly round: ArenaRoundSnapshot;
  readonly laserShot: { readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null;
  readonly hitCallouts: readonly HitCalloutItem[];
}) {
  const width = 960;
  const height = 520;
  const padTop = 18;
  const padBottom = 26;
  const padLeft = 8;
  const axisW = 72;
  const plotW = width - padLeft - axisW;
  const plotH = height - padTop - padBottom;

  const history = round.history;
  const candles = history.map((pt, idx) => {
    const prevClose = idx > 0 ? (history[idx - 1].close ?? history[idx - 1].price) : pt.price;
    const close = pt.close ?? pt.price;
    const open = pt.open ?? prevClose;
    const high = pt.high ?? Math.max(open, close);
    const low = pt.low ?? Math.min(open, close);
    return {
      open,
      high,
      low,
      close,
      flow: pt.flow,
      volume: Math.max(0.05, pt.volume ?? Math.abs(pt.flow) * 10),
      timestamp: pt.timestamp,
      isBull: close >= open,
    };
  });

  const lastCandle = candles[candles.length - 1];
  const lastPrice = round.mark_price;
  const scaleValues = candles.flatMap((c) => [c.high, c.low]);
  if (round.entry_price !== null) scaleValues.push(round.entry_price);
  const sMin = Math.min(...scaleValues);
  const sMax = Math.max(...scaleValues);
  const spread = sMax - sMin;
  const padPrice = spread > 0 ? spread * 0.24 : Math.max(0.1, lastPrice * 0.0008);
  const minP = sMin - padPrice;
  const maxP = sMax + padPrice;
  const rangeP = Math.max(1e-9, maxP - minP);

  const yForPrice = (p: number) => padTop + (1 - (p - minP) / rangeP) * plotH;
  const clampPct = (y: number) => `${Math.max(4, Math.min(93, (y / height) * 100)).toFixed(2)}%`;

  const changeVal = lastCandle.close - lastCandle.open;
  const changePct = lastCandle.open > 0 ? (changeVal / lastCandle.open) * 100 : 0;
  const isBarUp = changeVal >= 0;

  const slotCount = Math.max(candles.length + 6, 66);
  const slotW = plotW / slotCount;
  const candleW = Math.max(3, Math.min(9, slotW * 0.62));
  const startOffset = (slotCount - 6 - candles.length) * slotW;

  const maxVol = Math.max(1e-6, ...candles.map((c) => c.volume));
  const volBaseY = padTop + plotH;
  const volMaxH = Math.min(96, plotH * 0.22);

  const volMaPoints = candles.map((_, idx) => {
    const from = Math.max(0, idx - 6);
    let sum = 0;
    for (let j = from; j <= idx; j++) sum += candles[j].volume;
    const avg = sum / (idx - from + 1);
    const cx = padLeft + startOffset + (idx + 0.5) * slotW;
    const y = volBaseY - Math.max(2, (avg / maxVol) * volMaxH);
    return { x: cx, y, avg };
  });
  const volMaPath = volMaPoints
    .map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
    .join(' ');
  const latestVolMa = volMaPoints[volMaPoints.length - 1]?.avg ?? lastCandle.volume;

  const tickCount = 10;
  const priceTicks = Array.from({ length: tickCount }, (_, i) => {
    const frac = i / (tickCount - 1);
    const p = maxP - frac * rangeP;
    return { price: p, y: yForPrice(p), isMajor: i % 2 === 1 };
  });

  const heatmapBands = useMemo(() => {
    const bands: { y: number; cells: { x: number; fill: string; opacity: number }[] }[] = [];
    const bandRows = 14;
    const colCount = Math.min(72, slotCount);
    const colW = plotW / colCount;
    for (let r = 0; r < bandRows; r++) {
      const frac = (r + 0.5) / bandRows;
      const p = maxP - frac * rangeP;
      const y = yForPrice(p);
      const roundScore = Math.abs(Math.sin(p * 3.7) * Math.cos(p * 0.41));
      if (roundScore < 0.32) continue;
      const cells: { x: number; fill: string; opacity: number }[] = [];
      const isStrongWall = roundScore > 0.72;
      const isMidWall = roundScore > 0.52;
      for (let c = 0; c < colCount - 4; c++) {
        const wave = Math.sin((c + r * 3) * 0.28 + roundScore * 6);
        if (!isStrongWall && wave < -0.15) continue;
        const fill = isStrongWall
          ? wave > 0.35
            ? '#65f06c'
            : '#2dd4bf'
          : isMidWall
            ? '#2dd4bf'
            : '#524b78';
        const opacity = isStrongWall ? (wave > 0.35 ? 0.62 : 0.38) : isMidWall ? 0.24 : 0.16;
        cells.push({ x: padLeft + c * colW + 1, fill, opacity });
      }
      if (cells.length > 0) bands.push({ y, cells });
    }
    return bands;
  }, [maxP, plotW, rangeP, slotCount]);

  const latestX = padLeft + startOffset + (candles.length - 0.5) * slotW;
  const latestY = yForPrice(lastPrice);
  const latestXPct = `${Math.max(4, Math.min(89, (latestX / width) * 100)).toFixed(2)}%`;
  const latestYPct = `${Math.max(8, Math.min(88, (latestY / height) * 100)).toFixed(2)}%`;

  const reticleState =
    laserShot !== null
      ? `reticle-fire reticle-${laserShot.side.toLowerCase()}`
      : round.position_side === 'LONG'
        ? 'reticle-locked-long'
        : round.position_side === 'SHORT'
          ? 'reticle-locked-short'
          : 'reticle-aiming';
  const beamColor =
    laserShot?.side === 'LONG'
      ? '#2dd4bf'
      : laserShot?.side === 'SHORT'
        ? '#ef5350'
        : '#38bdf8';

  const entryY = round.entry_price !== null ? yForPrice(round.entry_price) : null;
  const isAvgCost = (round.position_stacks ?? 0) > 1;
  const costLineColor = isAvgCost ? '#facc15' : '#38bdf8';
  const tpY =
    round.target_price !== null && round.target_price >= minP && round.target_price <= maxP
      ? yForPrice(round.target_price)
      : null;
  const liqY =
    round.liquidation_price !== null &&
    round.liquidation_price >= minP &&
    round.liquidation_price <= maxP
      ? yForPrice(round.liquidation_price)
      : null;

  const timeTickIndices = [0.12, 0.34, 0.56, 0.78, 0.96].map((f) =>
    Math.min(candles.length - 1, Math.max(0, Math.floor(f * (candles.length - 1)))),
  );

  return (
    <div className="om-chart-wrap" data-testid="arena-price-chart">
      <div className="om-chart-legend" aria-hidden="true">
        <div className="om-legend-title">
          <strong>{round.symbol.replace('-', ' ')}</strong>
          <span>Bitget Perp · 1s</span>
          {round.position_side !== 'FLAT' && (
            <em className={round.position_side === 'LONG' ? 'om-up' : 'om-down'}>
              {round.position_side} {round.effective_leverage}x{isAvgCost ? ` · x${round.position_stacks}` : ''}
            </em>
          )}
        </div>
        <div className="om-legend-ohlc">
          <span>开 <b>{fmtPrice(lastCandle.open)}</b></span>
          <span>高 <b>{fmtPrice(lastCandle.high)}</b></span>
          <span>低 <b>{fmtPrice(lastCandle.low)}</b></span>
          <span>收 <b>{fmtPrice(lastCandle.close)}</b></span>
          <span className={isBarUp ? 'om-up' : 'om-down'}>
            {`${isBarUp ? '+' : ''}${changeVal.toFixed(2)} (${isBarUp ? '+' : ''}${changePct.toFixed(2)}%)`}
          </span>
        </div>
        <div className="om-legend-vol">
          <span>成交量 <b>{lastCandle.volume.toFixed(2)}</b></span>
          <span>MA <b className="om-ma-val">{latestVolMa.toFixed(2)}</b></span>
          <span className="om-heatmap-tag">订单簿热力图</span>
        </div>
      </div>

      {entryY !== null && round.entry_price !== null && (
        <span
          key={`cost-${round.position_stacks ?? 1}`}
          className={`arena-level-tag tag-entry${isAvgCost ? ' tag-cost' : ''}`}
          style={{ top: clampPct(entryY) }}
        >
          {isAvgCost
            ? `AVG COST x${round.position_stacks} · $${fmtPrice(round.entry_price)}`
            : `ENTRY $${fmtPrice(round.entry_price)}`}
        </span>
      )}
      {tpY !== null && round.target_price !== null && (
        <span className="arena-level-tag tag-tp" style={{ top: clampPct(tpY) }}>
          TP {fmtPrice(round.target_price)}
        </span>
      )}
      {liqY !== null && round.liquidation_price !== null && (
        <span className="arena-level-tag tag-liq" style={{ top: clampPct(liqY) }}>
          LIQ {fmtPrice(round.liquidation_price)}
        </span>
      )}

      <div
        className={`sniper-reticle ${reticleState}`}
        style={{ left: latestXPct, top: latestYPct }}
        aria-hidden="true"
      >
        <span className="sniper-ring-outer" />
        <span className="sniper-ring-inner" />
        <span className="sniper-cross-h" />
        <span className="sniper-cross-v" />
        <span className="sniper-core" />
        <span className="sniper-tag">
          {laserShot
            ? 'FIRE!'
            : round.position_side === 'FLAT'
              ? 'AIM // READY'
              : `LOCK // ${round.position_side}`}
        </span>
        {laserShot && <span key={laserShot.id} className="sniper-shockwave" />}
      </div>

      {hitCallouts.map((callout, idx) => (
        <div
          key={callout.id}
          className={`sniper-callout callout-${callout.tone}`}
          style={{
            left: latestXPct,
            top: clampPct(yForPrice(callout.price) - idx * 20),
          }}
          aria-hidden="true"
        >
          <strong>{callout.text}</strong>
          <span>{callout.sub}</span>
        </div>
      ))}

      <svg
        className="om-chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${round.symbol} perpetual 1s live candlestick chart`}
      >
        <rect x={padLeft + plotW} y={0} width={axisW} height={height} fill="#0e1118" />
        <line x1={padLeft + plotW} y1={0} x2={padLeft + plotW} y2={height} stroke="#1e222d" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1={0} y1={padTop + plotH} x2={width} y2={padTop + plotH} stroke="#1e222d" strokeWidth="1" vectorEffect="non-scaling-stroke" />

        {priceTicks.map((t, idx) => (
          <g key={`pt-${idx}`}>
            <line
              x1={padLeft}
              y1={t.y}
              x2={padLeft + plotW}
              y2={t.y}
              stroke="rgba(148, 163, 184, 0.06)"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
            <text
              x={padLeft + plotW + 8}
              y={t.y + 3.5}
              fill={t.isMajor ? '#9ca3af' : '#525866'}
              fontSize="10.5"
              fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
              fontWeight={t.isMajor ? '700' : '500'}
            >
              {fmtPrice(t.price)}
            </text>
          </g>
        ))}

        {heatmapBands.map((band, bIdx) => (
          <g key={`hm-${bIdx}`}>
            {band.cells.map((cell, cIdx) => (
              <rect
                key={`hmc-${bIdx}-${cIdx}`}
                x={cell.x.toFixed(1)}
                y={(band.y - 2.2).toFixed(1)}
                width={Math.max(3.5, (plotW / 72) * 0.62).toFixed(1)}
                height="4.4"
                rx="2"
                fill={cell.fill}
                fillOpacity={cell.opacity}
              />
            ))}
          </g>
        ))}

        {candles.map((c, idx) => {
          const cx = padLeft + startOffset + (idx + 0.5) * slotW;
          const vh = Math.max(2, (c.volume / maxVol) * volMaxH);
          const color = c.isBull ? 'rgba(38, 166, 154, 0.34)' : 'rgba(239, 83, 80, 0.34)';
          return (
            <rect
              key={`v-${idx}`}
              x={(cx - candleW / 2).toFixed(1)}
              y={(volBaseY - vh).toFixed(1)}
              width={candleW.toFixed(1)}
              height={vh.toFixed(1)}
              fill={color}
            />
          );
        })}

        {volMaPath && (
          <path
            d={volMaPath}
            fill="none"
            stroke="#eab308"
            strokeWidth="1.35"
            strokeOpacity="0.88"
            vectorEffect="non-scaling-stroke"
          />
        )}

        {entryY !== null && (
          <g className="arena-cost-line-group">
            <line
              className="arena-cost-line-glow"
              x1={padLeft}
              y1={entryY}
              x2={padLeft + plotW}
              y2={entryY}
              stroke={costLineColor}
              strokeWidth={isAvgCost ? '6.5' : '5'}
              strokeOpacity={isAvgCost ? '0.26' : '0.18'}
              vectorEffect="non-scaling-stroke"
            />
            <line
              className="arena-cost-line-core"
              x1={padLeft}
              y1={entryY}
              x2={padLeft + plotW}
              y2={entryY}
              stroke={costLineColor}
              strokeWidth={isAvgCost ? '2.4' : '2'}
              strokeDasharray={isAvgCost ? '8 3' : '6 4'}
              vectorEffect="non-scaling-stroke"
            />
          </g>
        )}
        {tpY !== null && (
          <line x1={padLeft} y1={tpY} x2={padLeft + plotW} y2={tpY} stroke="#2dd4bf" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}
        {liqY !== null && (
          <line x1={padLeft} y1={liqY} x2={padLeft + plotW} y2={liqY} stroke="#ef5350" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}

        <line
          x1={padLeft}
          y1={latestY}
          x2={padLeft + plotW}
          y2={latestY}
          stroke={lastCandle.isBull ? 'rgba(45, 212, 191, 0.55)' : 'rgba(239, 83, 80, 0.55)'}
          strokeWidth="1"
          strokeDasharray="2 3"
          vectorEffect="non-scaling-stroke"
        />
        <g>
          <rect
            x={padLeft + plotW + 3}
            y={latestY - 9.5}
            width={axisW - 6}
            height="19"
            rx="3"
            fill={lastCandle.isBull ? '#14b8a6' : '#ef5350'}
          />
          <text
            x={padLeft + plotW + axisW / 2}
            y={latestY + 3.5}
            textAnchor="middle"
            fill="#071013"
            fontSize="10.5"
            fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
            fontWeight="800"
          >
            {fmtPrice(lastPrice)}
          </text>
        </g>

        {candles.map((c, idx) => {
          const cx = padLeft + startOffset + (idx + 0.5) * slotW;
          const yHigh = yForPrice(c.high);
          const yLow = yForPrice(c.low);
          const yOpen = yForPrice(c.open);
          const yClose = yForPrice(c.close);
          const bodyTop = Math.min(yOpen, yClose);
          const bodyH = Math.max(1.8, Math.abs(yClose - yOpen));
          const color = c.isBull ? '#26a69a' : '#ef5350';
          return (
            <g key={`k-${idx}`} data-candle={c.isBull ? 'bull' : 'bear'}>
              <line
                x1={cx.toFixed(1)}
                y1={yHigh.toFixed(1)}
                x2={cx.toFixed(1)}
                y2={yLow.toFixed(1)}
                stroke={color}
                strokeWidth="1.2"
                vectorEffect="non-scaling-stroke"
              />
              <rect
                x={(cx - candleW / 2).toFixed(1)}
                y={bodyTop.toFixed(1)}
                width={candleW.toFixed(1)}
                height={bodyH.toFixed(1)}
                fill={color}
                rx="0.5"
              />
            </g>
          );
        })}

        {timeTickIndices.map((cIdx, idx) => {
          const cx = padLeft + startOffset + (cIdx + 0.5) * slotW;
          return (
            <text
              key={`tm-${idx}`}
              x={cx.toFixed(1)}
              y={height - 8}
              textAnchor="middle"
              fill="#64748b"
              fontSize="10"
              fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
            >
              {fmtTimeShort(candles[cIdx].timestamp)}
            </text>
          );
        })}

        {laserShot && (
          <g key={laserShot.id} className="arena-laser-group">
            <line
              className="arena-laser-aura"
              x1={padLeft + plotW}
              y1={height * 0.44}
              x2={latestX.toFixed(1)}
              y2={latestY.toFixed(1)}
              stroke={beamColor}
              strokeWidth="10"
              strokeLinecap="round"
            />
            <line
              className="arena-laser-core"
              x1={padLeft + plotW}
              y1={height * 0.44}
              x2={latestX.toFixed(1)}
              y2={latestY.toFixed(1)}
              stroke="#ffffff"
              strokeWidth="2.8"
              strokeLinecap="round"
            />
            <circle
              className="arena-laser-impact"
              cx={latestX.toFixed(1)}
              cy={latestY.toFixed(1)}
              r="14"
              fill={beamColor}
              fillOpacity="0.45"
              stroke="#ffffff"
              strokeWidth="2"
            />
          </g>
        )}
      </svg>
    </div>
  );
}
