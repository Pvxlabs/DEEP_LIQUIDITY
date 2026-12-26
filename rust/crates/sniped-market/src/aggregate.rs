//! Candle aggregation and historical/live merge matching the Python arena API.

use std::collections::BTreeMap;

use chrono::DateTime;
use sniped_core::{round_to, CandleBar};

use crate::rest::Hist1mRow;
use crate::state::format_epoch_utc;

#[derive(Debug, Clone)]
struct FlowBucket {
    open: f64,
    high: f64,
    low: f64,
    close: f64,
    volume: f64,
    flow_weighted: f64,
    flow_sum: f64,
    count: u64,
    bid: Option<f64>,
    ask: Option<f64>,
    bid_qty: Option<f64>,
    ask_qty: Option<f64>,
}

fn epoch_seconds(bar: &CandleBar) -> Option<f64> {
    if let Some(ts_ns) = bar.ts_ns {
        return Some(ts_ns as f64 / 1_000_000_000.0);
    }
    if !bar.timestamp.is_empty() {
        return DateTime::parse_from_rfc3339(&bar.timestamp)
            .ok()
            .map(|dt| dt.timestamp() as f64 + f64::from(dt.timestamp_subsec_nanos()) / 1e9);
    }
    None
}

fn safe_float(value: f64, default: f64) -> f64 {
    if value.is_finite() {
        value
    } else {
        default
    }
}

fn optional_positive(value: f64) -> Option<f64> {
    if value.is_finite() && value > 0.0 {
        Some(value)
    } else {
        None
    }
}

fn optional_non_negative(value: f64) -> Option<f64> {
    if value.is_finite() && value >= 0.0 {
        Some(value)
    } else {
        None
    }
}

fn round_optional(value: Option<f64>) -> Option<f64> {
    value.map(|inner| round_to(inner, 6))
}

/// Aggregate raw bars into fixed `bucket_seconds` buckets.
///
/// Mirrors Python `_aggregate_candles`: chronological sort is enforced,
/// flows are volume-weighted, and all floats are rounded to the API contract.
pub fn aggregate_bars(
    raw_candles: &[CandleBar],
    bucket_seconds: i64,
    limit: usize,
    max_epoch: Option<f64>,
) -> Vec<CandleBar> {
    if bucket_seconds <= 0 || limit == 0 {
        return Vec::new();
    }
    let mut parsed: Vec<(f64, &CandleBar)> = Vec::new();
    for candle in raw_candles {
        let Some(epoch) = epoch_seconds(candle) else {
            continue;
        };
        if !epoch.is_finite() {
            continue;
        }
        if let Some(max_epoch) = max_epoch {
            if epoch > max_epoch + 1e-6 {
                continue;
            }
        }
        parsed.push((epoch, candle));
    }
    parsed.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));

    let mut buckets: BTreeMap<i64, FlowBucket> = BTreeMap::new();
    for (epoch, candle) in parsed {
        let mut close = safe_float(candle.close, safe_float(candle.open, 0.0));
        let mut open_px = candle.open;
        if !open_px.is_finite() || open_px <= 0.0 {
            open_px = close;
        }
        if close <= 0.0 && open_px <= 0.0 {
            continue;
        }
        if close <= 0.0 {
            close = open_px;
        }
        if open_px <= 0.0 {
            open_px = close;
        }
        let max_oc = open_px.max(close);
        let min_oc = open_px.min(close);
        let high_raw = safe_float(candle.high, max_oc);
        let high = high_raw.max(open_px).max(close);
        let low_raw = safe_float(candle.low, min_oc);
        let low = (if low_raw > 0.0 { low_raw } else { min_oc })
            .min(open_px)
            .min(close);
        let volume = safe_float(candle.volume, 0.0).max(0.0);
        let flow = safe_float(candle.flow, 0.0).clamp(-1.0, 1.0);
        let mut bid = optional_positive(candle.bid.unwrap_or(f64::NAN));
        let mut ask = optional_positive(candle.ask.unwrap_or(f64::NAN));
        if let (Some(b), Some(a)) = (bid, ask) {
            if a < b {
                bid = None;
                ask = None;
            }
        }
        let bid_qty = optional_non_negative(candle.bid_qty.unwrap_or(f64::NAN));
        let ask_qty = optional_non_negative(candle.ask_qty.unwrap_or(f64::NAN));
        let bucket = (epoch / bucket_seconds as f64).floor() as i64 * bucket_seconds;
        match buckets.get_mut(&bucket) {
            None => {
                buckets.insert(
                    bucket,
                    FlowBucket {
                        open: open_px,
                        high,
                        low,
                        close,
                        volume,
                        flow_weighted: flow * volume,
                        flow_sum: flow,
                        count: 1,
                        bid,
                        ask,
                        bid_qty,
                        ask_qty,
                    },
                );
            }
            Some(existing) => {
                existing.high = existing.high.max(high);
                existing.low = existing.low.min(low);
                existing.close = close;
                existing.volume += volume;
                existing.flow_weighted += flow * volume;
                existing.flow_sum += flow;
                existing.count += 1;
                if bid.is_some() && ask.is_some() {
                    existing.bid = bid;
                    existing.ask = ask;
                    existing.bid_qty = bid_qty;
                    existing.ask_qty = ask_qty;
                }
            }
        }
    }

    let skip = buckets.len().saturating_sub(limit);
    let mut out = Vec::new();
    for (bucket, item) in buckets.into_iter().skip(skip) {
        let count = item.count.max(1) as f64;
        let flow = if item.volume > 0.0 {
            item.flow_weighted / item.volume
        } else {
            item.flow_sum / count
        };
        out.push(CandleBar {
            open: round_to(item.open, 6),
            high: round_to(item.high, 6),
            low: round_to(item.low, 6),
            close: round_to(item.close, 6),
            volume: round_to(item.volume, 6),
            flow: round_to(flow.clamp(-1.0, 1.0), 4),
            timestamp: format_epoch_utc(bucket),
            ts_ns: Some(bucket * 1_000_000_000),
            bid: round_optional(item.bid),
            ask: round_optional(item.ask),
            bid_qty: round_optional(item.bid_qty),
            ask_qty: round_optional(item.ask_qty),
        });
    }
    out
}

fn historical_as_raw(historical: &[Hist1mRow]) -> Vec<CandleBar> {
    historical
        .iter()
        .map(|row| CandleBar {
            open: row.open,
            high: row.high,
            low: row.low,
            close: row.close,
            volume: row.volume,
            flow: 0.0,
            timestamp: format_epoch_utc(row.ts_ms / 1000),
            ts_ns: Some(row.ts_ms * 1_000_000),
            bid: None,
            ask: None,
            bid_qty: None,
            ask_qty: None,
        })
        .collect()
}

/// Merge REST 1m history with the live 1s/tick tail without double counting.
pub fn merge_historical_1m(
    historical: &[Hist1mRow],
    live_raw_1s: &[CandleBar],
    limit: usize,
    max_epoch: Option<f64>,
) -> Vec<CandleBar> {
    let raw_hist = historical_as_raw(historical);
    let historical_items = aggregate_bars(&raw_hist, 60, limit, max_epoch);
    if live_raw_1s.is_empty() {
        return historical_items;
    }
    let live_items = aggregate_bars(live_raw_1s, 60, limit.min(10), max_epoch);
    if live_items.is_empty() {
        return historical_items;
    }

    let mut by_ts: BTreeMap<i64, CandleBar> = BTreeMap::new();
    for item in historical_items {
        by_ts.insert(item.ts_ns.unwrap_or(0), item);
    }
    let first_hist = by_ts.keys().next().copied();
    for live in live_items {
        let ts = live.ts_ns.unwrap_or(0);
        if let Some(first_hist) = first_hist {
            if ts < first_hist {
                continue;
            }
        }
        match by_ts.get(&ts) {
            None => {
                by_ts.insert(ts, live);
            }
            Some(existing) => {
                let use_live_flow = live.volume > 0.0 || existing.volume <= 0.0;
                let merged = CandleBar {
                    open: existing.open,
                    high: round_to(existing.high.max(live.high), 6),
                    low: round_to(existing.low.min(live.low), 6),
                    close: live.close,
                    volume: round_to(existing.volume.max(live.volume), 6),
                    flow: if use_live_flow {
                        live.flow
                    } else {
                        existing.flow
                    },
                    timestamp: existing.timestamp.clone(),
                    ts_ns: Some(ts),
                    bid: live.bid.or(existing.bid),
                    ask: live.ask.or(existing.ask),
                    bid_qty: live.bid_qty.or(existing.bid_qty),
                    ask_qty: live.ask_qty.or(existing.ask_qty),
                };
                by_ts.insert(ts, merged);
            }
        }
    }
    let skip = by_ts.len().saturating_sub(limit);
    by_ts.into_values().skip(skip).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bar(sec: i64, open: f64, high: f64, low: f64, close: f64, vol: f64, flow: f64) -> CandleBar {
        CandleBar {
            open,
            high,
            low,
            close,
            volume: vol,
            flow,
            timestamp: format_epoch_utc(sec),
            ts_ns: Some(sec * 1_000_000_000),
            bid: Some(100.0),
            ask: Some(100.2),
            bid_qty: Some(5.0),
            ask_qty: Some(6.0),
        }
    }

    #[test]
    fn aggregates_1s_to_1m_with_weighted_flow_and_chronology() {
        // Deliberately unsorted input; aggregation must sort first.
        let raw = vec![
            bar(60 + 30, 102.0, 103.0, 101.0, 102.5, 3.0, 0.5),
            bar(60, 100.0, 101.0, 99.5, 100.5, 1.0, -0.2),
            bar(60 + 15, 100.5, 102.5, 100.0, 102.0, 2.0, 0.8),
            bar(60 + 60, 102.5, 104.0, 102.0, 103.5, 4.0, 0.1),
        ];
        let out = aggregate_bars(&raw, 60, 10, None);
        assert_eq!(out.len(), 2);
        assert_eq!(out[0].timestamp, "1970-01-01T00:01:00Z");
        assert_eq!(out[0].open, 100.0);
        assert_eq!(out[0].close, 102.5);
        assert_eq!(out[0].high, 103.0);
        assert_eq!(out[0].low, 99.5);
        assert_eq!(out[0].volume, 6.0);
        // (1*-0.2 + 2*0.8 + 3*0.5) / 6 = 2.9 / 6
        assert_eq!(out[0].flow, round_to(2.9 / 6.0, 4));
        assert_eq!(out[1].open, 102.5);
        assert_eq!(out[1].close, 103.5);
    }

    #[test]
    fn drops_bars_past_live_tick_max_epoch() {
        let raw = vec![bar(120, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0), bar(180, 2.0, 2.0, 2.0, 2.0, 1.0, 0.0)];
        let out = aggregate_bars(&raw, 60, 10, Some(130.0));
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].close, 1.0);
    }

    #[test]
    fn merges_historical_and_live_without_double_counting() {
        let hist = vec![
            Hist1mRow { ts_ms: 60_000, open: 10.0, high: 11.0, low: 9.0, close: 10.5, volume: 100.0 },
            Hist1mRow { ts_ms: 120_000, open: 10.5, high: 12.0, low: 10.0, close: 11.0, volume: 200.0 },
        ];
        // Live 1s bars covering minute 120 (tail) with a newer close.
        let live = vec![
            bar(120, 11.0, 11.5, 10.8, 11.2, 1.0, 0.2),
            bar(121, 11.2, 11.3, 11.1, 11.3, 1.0, 0.4),
        ];
        let out = merge_historical_1m(&hist, &live, 10, None);
        assert_eq!(out.len(), 2);
        assert_eq!(out[0].close, 10.5);
        assert_eq!(out[1].open, 10.5);
        assert_eq!(out[1].close, 11.3);
        // volume = max(hist 200, live 2) to avoid double counting
        assert_eq!(out[1].volume, 200.0);
        // flow uses live flow because live volume > 0
        assert_eq!(out[1].flow, round_to(0.3, 4));
    }
}
