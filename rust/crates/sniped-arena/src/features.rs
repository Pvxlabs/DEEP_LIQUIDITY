//! Microstructure + SMC feature vector mirroring `arena_features.py`.

use serde::{Deserialize, Serialize};

use crate::types::{
    py_round, ArenaPositionSide, ArenaRoundSnapshot, ArenaRoundStatus, ArenaTickPoint,
};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct SmcLevelZone {
    pub top: f64,
    pub bottom: f64,
    pub distance_bps: f64,
    pub inside: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct SmcTelemetryFeatures {
    pub internal_trend: String,
    pub swing_trend: String,
    pub last_internal_break: String,
    pub last_internal_break_bars_ago: Option<i64>,
    pub last_swing_break: String,
    pub last_swing_break_bars_ago: Option<i64>,
    pub price_zone: String,
    pub range_position_pct: f64,
    pub trailing_high: Option<f64>,
    pub trailing_low: Option<f64>,
    pub nearest_bull_ob: Option<SmcLevelZone>,
    pub nearest_bear_ob: Option<SmcLevelZone>,
    pub nearest_bull_fvg: Option<SmcLevelZone>,
    pub nearest_bear_fvg: Option<SmcLevelZone>,
    pub p1m_high: Option<f64>,
    pub p1m_low: Option<f64>,
}

impl Default for SmcTelemetryFeatures {
    fn default() -> Self {
        Self {
            internal_trend: "NEUTRAL".to_string(),
            swing_trend: "NEUTRAL".to_string(),
            last_internal_break: "NONE".to_string(),
            last_internal_break_bars_ago: None,
            last_swing_break: "NONE".to_string(),
            last_swing_break_bars_ago: None,
            price_zone: "UNKNOWN".to_string(),
            range_position_pct: 0.5,
            trailing_high: None,
            trailing_low: None,
            nearest_bull_ob: None,
            nearest_bear_ob: None,
            nearest_bull_fvg: None,
            nearest_bear_fvg: None,
            p1m_high: None,
            p1m_low: None,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ArenaFeatureVector {
    pub mark_price: f64,
    pub vwap_60s: f64,
    pub vwap_diff_bps: f64,
    pub delta_15s: f64,
    pub delta_1s: f64,
    pub delta_label: String,
    pub vol_15s_bps: f64,
    pub vol_regime: String,
    pub cvd: f64,
    pub cvd_ema14: f64,
    pub cvd_above_ema: bool,
    pub cvd_divergence: String,
    pub fire_score: u32,
    pub strike_action: String,
    pub exit_alert: String,
    pub unrealized_roe_pct: f64,
    pub valid_actions: Vec<String>,
    pub smc: SmcTelemetryFeatures,
}

fn zone_distance_bps(mark: f64, top: f64, bottom: f64) -> (f64, bool) {
    let lo = top.min(bottom);
    let hi = top.max(bottom);
    if mark <= 0.0 {
        return (0.0, false);
    }
    if lo <= mark && mark <= hi {
        return (0.0, true);
    }
    if mark > hi {
        return (py_round(((mark - hi) / mark) * 10_000.0, 2), false);
    }
    (py_round(((lo - mark) / mark) * 10_000.0, 2), false)
}

fn pick_nearest(zones: &[(f64, f64)], mark_price: f64) -> Option<SmcLevelZone> {
    if zones.is_empty() {
        return None;
    }
    let best = zones
        .iter()
        .min_by(|left, right| {
            let left_dist = zone_distance_bps(mark_price, left.0, left.1).0;
            let right_dist = zone_distance_bps(mark_price, right.0, right.1).0;
            left_dist
                .partial_cmp(&right_dist)
                .unwrap_or(std::cmp::Ordering::Equal)
        })
        .copied()?;
    let (distance_bps, inside) = zone_distance_bps(mark_price, best.0, best.1);
    Some(SmcLevelZone {
        top: py_round(best.0, 4),
        bottom: py_round(best.1, 4),
        distance_bps,
        inside,
    })
}

fn compute_smc_summary(bars: &[ArenaTickPoint], mark_price: f64) -> SmcTelemetryFeatures {
    let n = bars.len();
    if n < 8 {
        return SmcTelemetryFeatures::default();
    }
    let swing_len = (n / 5).clamp(6, 30);
    let int_len = 5usize;

    let mut swing_leg = 0i32;
    let mut int_leg = 0i32;
    let mut swing_high_lvl: Option<f64> = None;
    let mut swing_high_idx = 0usize;
    let mut swing_high_crossed = false;
    let mut swing_low_lvl: Option<f64> = None;
    let mut swing_low_idx = 0usize;
    let mut swing_low_crossed = false;
    let mut int_high_lvl: Option<f64> = None;
    let mut int_high_idx = 0usize;
    let mut int_high_crossed = false;
    let mut int_low_lvl: Option<f64> = None;
    let mut int_low_idx = 0usize;
    let mut int_low_crossed = false;
    let mut int_bias = 0i32;
    let mut swing_bias = 0i32;
    let mut last_int_break = "NONE".to_string();
    let mut last_int_break_idx: Option<usize> = None;
    let mut last_swg_break = "NONE".to_string();
    let mut last_swg_break_idx: Option<usize> = None;
    let mut trailing_top: Option<f64> = None;
    let mut trailing_bot: Option<f64> = None;
    let mut parsed_highs: Vec<f64> = Vec::with_capacity(n);
    let mut parsed_lows: Vec<f64> = Vec::with_capacity(n);
    let mut cum_tr = 0.0f64;
    let mut atr = 0.0f64;
    let mut bull_obs: Vec<(f64, f64)> = Vec::new();
    let mut bear_obs: Vec<(f64, f64)> = Vec::new();
    let mut bull_fvgs: Vec<(f64, f64)> = Vec::new();
    let mut bear_fvgs: Vec<(f64, f64)> = Vec::new();
    let mut cum_abs_fvg = 0.0f64;

    for i in 0..n {
        let bar = &bars[i];
        let prev_c = if i > 0 { bars[i - 1].close } else { bar.close };
        let tr = if i == 0 {
            bar.high - bar.low
        } else {
            (bar.high - bar.low)
                .max((bar.high - prev_c).abs())
                .max((bar.low - prev_c).abs())
        };
        cum_tr += tr;
        if i < 200 {
            atr = cum_tr / (i + 1) as f64;
        } else {
            atr = (atr * 199.0 + tr) / 200.0;
        }
        let hv = atr > 0.0 && (bar.high - bar.low) >= 2.0 * atr;
        parsed_highs.push(if hv { bar.low } else { bar.high });
        parsed_lows.push(if hv { bar.high } else { bar.low });

        if let Some(top) = trailing_top {
            if bar.high >= top {
                trailing_top = Some(bar.high);
            }
        }
        if let Some(bottom) = trailing_bot {
            if bar.low <= bottom {
                trailing_bot = Some(bar.low);
            }
        }
        bull_fvgs.retain(|(_, bottom)| bar.low >= *bottom);
        bear_fvgs.retain(|(top, _)| bar.high <= *top);

        if i >= swing_len {
            let p_idx = i - swing_len;
            let ch = bars[p_idx].high;
            let cl = bars[p_idx].low;
            let mut rec_h = f64::NEG_INFINITY;
            let mut rec_l = f64::INFINITY;
            for bar_k in &bars[(p_idx + 1)..=i] {
                rec_h = rec_h.max(bar_k.high);
                rec_l = rec_l.min(bar_k.low);
            }
            let prev_l = swing_leg;
            if ch > rec_h {
                swing_leg = 0;
            } else if cl < rec_l {
                swing_leg = 1;
            }
            let diff = swing_leg - prev_l;
            if diff == 1 {
                swing_low_lvl = Some(cl);
                swing_low_idx = p_idx;
                swing_low_crossed = false;
                trailing_bot = Some(cl);
            } else if diff == -1 {
                swing_high_lvl = Some(ch);
                swing_high_idx = p_idx;
                swing_high_crossed = false;
                trailing_top = Some(ch);
            }
        }

        if i >= int_len {
            let p_idx = i - int_len;
            let ch = bars[p_idx].high;
            let cl = bars[p_idx].low;
            let mut rec_h = f64::NEG_INFINITY;
            let mut rec_l = f64::INFINITY;
            for bar_k in &bars[(p_idx + 1)..=i] {
                rec_h = rec_h.max(bar_k.high);
                rec_l = rec_l.min(bar_k.low);
            }
            let prev_l = int_leg;
            if ch > rec_h {
                int_leg = 0;
            } else if cl < rec_l {
                int_leg = 1;
            }
            let diff = int_leg - prev_l;
            if diff == 1 {
                int_low_lvl = Some(cl);
                int_low_idx = p_idx;
                int_low_crossed = false;
            } else if diff == -1 {
                int_high_lvl = Some(ch);
                int_high_idx = p_idx;
                int_high_crossed = false;
            }
        }

        if let Some(level) = int_high_lvl {
            if i > 0
                && !int_high_crossed
                && swing_high_lvl != Some(level)
                && prev_c <= level
                && level < bar.close
            {
                let tag = if int_bias == -1 {
                    "CHoCH_BULL"
                } else {
                    "BOS_BULL"
                };
                int_high_crossed = true;
                int_bias = 1;
                last_int_break = tag.to_string();
                last_int_break_idx = Some(i);
                let sl_start = int_high_idx.min(i);
                let sl_end = (sl_start + 1).max(i);
                let mut ob_i = sl_start;
                for k in (sl_start + 1)..sl_end {
                    if k < parsed_lows.len() && parsed_lows[k] < parsed_lows[ob_i] {
                        ob_i = k;
                    }
                }
                if ob_i < parsed_lows.len() && ob_i < parsed_highs.len() {
                    bull_obs.insert(
                        0,
                        (
                            parsed_highs[ob_i].max(parsed_lows[ob_i]),
                            parsed_highs[ob_i].min(parsed_lows[ob_i]),
                        ),
                    );
                }
            }
        }
        if let Some(level) = int_low_lvl {
            if i > 0
                && !int_low_crossed
                && swing_low_lvl != Some(level)
                && prev_c >= level
                && level > bar.close
            {
                let tag = if int_bias == 1 {
                    "CHoCH_BEAR"
                } else {
                    "BOS_BEAR"
                };
                int_low_crossed = true;
                int_bias = -1;
                last_int_break = tag.to_string();
                last_int_break_idx = Some(i);
                let sl_start = int_low_idx.min(i);
                let sl_end = (sl_start + 1).max(i);
                let mut ob_i = sl_start;
                for k in (sl_start + 1)..sl_end {
                    if k < parsed_highs.len() && parsed_highs[k] > parsed_highs[ob_i] {
                        ob_i = k;
                    }
                }
                if ob_i < parsed_lows.len() && ob_i < parsed_highs.len() {
                    bear_obs.insert(
                        0,
                        (
                            parsed_highs[ob_i].max(parsed_lows[ob_i]),
                            parsed_highs[ob_i].min(parsed_lows[ob_i]),
                        ),
                    );
                }
            }
        }
        if let Some(level) = swing_high_lvl {
            if i > 0
                && !swing_high_crossed
                && prev_c <= level
                && level < bar.close
            {
                let tag = if swing_bias == -1 {
                    "CHoCH_BULL"
                } else {
                    "BOS_BULL"
                };
                swing_high_crossed = true;
                swing_bias = 1;
                last_swg_break = tag.to_string();
                last_swg_break_idx = Some(i);
                let sl_start = swing_high_idx.min(i);
                let sl_end = (sl_start + 1).max(i);
                let mut ob_i = sl_start;
                for k in (sl_start + 1)..sl_end {
                    if k < parsed_lows.len() && parsed_lows[k] < parsed_lows[ob_i] {
                        ob_i = k;
                    }
                }
                if ob_i < parsed_lows.len() && ob_i < parsed_highs.len() {
                    bull_obs.insert(
                        0,
                        (
                            parsed_highs[ob_i].max(parsed_lows[ob_i]),
                            parsed_highs[ob_i].min(parsed_lows[ob_i]),
                        ),
                    );
                }
            }
        }
        if let Some(level) = swing_low_lvl {
            if i > 0 && !swing_low_crossed && prev_c >= level && level > bar.close {
                let tag = if swing_bias == 1 {
                    "CHoCH_BEAR"
                } else {
                    "BOS_BEAR"
                };
                swing_low_crossed = true;
                swing_bias = -1;
                last_swg_break = tag.to_string();
                last_swg_break_idx = Some(i);
                let sl_start = swing_low_idx.min(i);
                let sl_end = (sl_start + 1).max(i);
                let mut ob_i = sl_start;
                for k in (sl_start + 1)..sl_end {
                    if k < parsed_highs.len() && parsed_highs[k] > parsed_highs[ob_i] {
                        ob_i = k;
                    }
                }
                if ob_i < parsed_lows.len() && ob_i < parsed_highs.len() {
                    bear_obs.insert(
                        0,
                        (
                            parsed_highs[ob_i].max(parsed_lows[ob_i]),
                            parsed_highs[ob_i].min(parsed_lows[ob_i]),
                        ),
                    );
                }
            }
        }

        bull_obs.retain(|(_, bottom)| bar.low >= *bottom);
        bear_obs.retain(|(top, _)| bar.high <= *top);
        bull_obs.truncate(12);
        bear_obs.truncate(12);

        if i >= 2 {
            let last = &bars[i - 1];
            let last2 = &bars[i - 2];
            let delta_pct = if last.open > 0.0 {
                (last.close - last.open) / (last.open * 100.0)
            } else {
                0.0
            };
            cum_abs_fvg += delta_pct.abs();
            let thresh = (cum_abs_fvg / i.max(1) as f64) * 2.0;
            if bar.low > last2.high && last.close > last2.high && delta_pct > thresh {
                bull_fvgs.insert(0, (bar.low, last2.high));
            }
            if bar.high < last2.low && last.close < last2.low && -delta_pct > thresh {
                bear_fvgs.insert(0, (last2.low, bar.high));
            }
        }
    }

    let trailing_top = trailing_top.unwrap_or_else(|| {
        bars[bars.len().saturating_sub(60)..]
            .iter()
            .map(|bar| bar.high)
            .fold(f64::NEG_INFINITY, f64::max)
    });
    let trailing_bot = trailing_bot.unwrap_or_else(|| {
        bars[bars.len().saturating_sub(60)..]
            .iter()
            .map(|bar| bar.low)
            .fold(f64::INFINITY, f64::min)
    });
    let span = (trailing_top - trailing_bot).max(1e-9);
    let pos_pct = ((mark_price - trailing_bot) / span).clamp(0.0, 1.0);
    let price_zone = if pos_pct >= 0.65 {
        "PREMIUM"
    } else if pos_pct <= 0.35 {
        "DISCOUNT"
    } else {
        "EQUILIBRIUM"
    };

    let (p1m_high, p1m_low) = if n >= 120 {
        let slice = &bars[(n - 120)..(n - 60)];
        (
            slice
                .iter()
                .map(|bar| bar.high)
                .fold(f64::NEG_INFINITY, f64::max),
            slice
                .iter()
                .map(|bar| bar.low)
                .fold(f64::INFINITY, f64::min),
        )
    } else {
        let end = n.saturating_sub(15);
        if end == 0 {
            (f64::NAN, f64::NAN)
        } else {
            let slice = &bars[..end];
            (
                slice
                    .iter()
                    .map(|bar| bar.high)
                    .fold(f64::NEG_INFINITY, f64::max),
                slice
                    .iter()
                    .map(|bar| bar.low)
                    .fold(f64::INFINITY, f64::min),
            )
        }
    };

    SmcTelemetryFeatures {
        internal_trend: if int_bias > 0 {
            "BULLISH"
        } else if int_bias < 0 {
            "BEARISH"
        } else {
            "NEUTRAL"
        }
        .to_string(),
        swing_trend: if swing_bias > 0 {
            "BULLISH"
        } else if swing_bias < 0 {
            "BEARISH"
        } else {
            "NEUTRAL"
        }
        .to_string(),
        last_internal_break: last_int_break,
        last_internal_break_bars_ago: last_int_break_idx.map(|idx| (n - 1 - idx) as i64),
        last_swing_break: last_swg_break,
        last_swing_break_bars_ago: last_swg_break_idx.map(|idx| (n - 1 - idx) as i64),
        price_zone: price_zone.to_string(),
        range_position_pct: py_round(pos_pct, 4),
        trailing_high: Some(py_round(trailing_top, 4)),
        trailing_low: Some(py_round(trailing_bot, 4)),
        nearest_bull_ob: pick_nearest(&bull_obs, mark_price),
        nearest_bear_ob: pick_nearest(&bear_obs, mark_price),
        nearest_bull_fvg: pick_nearest(&bull_fvgs, mark_price),
        nearest_bear_fvg: pick_nearest(&bear_fvgs, mark_price),
        p1m_high: if p1m_high.is_nan() {
            None
        } else {
            Some(py_round(p1m_high, 4))
        },
        p1m_low: if p1m_low.is_nan() {
            None
        } else {
            Some(py_round(p1m_low, 4))
        },
    }
}

pub fn compute_arena_features(snapshot: &ArenaRoundSnapshot) -> ArenaFeatureVector {
    let history = &snapshot.history;
    let mark = snapshot.mark_price;
    let win60: &[ArenaTickPoint] = if history.len() > 60 {
        &history[history.len() - 60..]
    } else {
        history
    };
    let mut pv_sum = 0.0f64;
    let mut v_sum = 0.0f64;
    for point in win60 {
        let typical = (point.high + point.low + point.close) / 3.0;
        let volume = point.volume.max(0.0);
        pv_sum += typical * volume;
        v_sum += volume;
    }
    let vwap_60s = if v_sum > 0.0 { pv_sum / v_sum } else { mark };
    let vwap_diff_bps = if vwap_60s > 0.0 {
        ((mark - vwap_60s) / vwap_60s) * 10_000.0
    } else {
        0.0
    };

    let win15: &[ArenaTickPoint] = if history.len() > 15 {
        &history[history.len() - 15..]
    } else {
        history
    };
    let mut w_flow = 0.0f64;
    let mut v15 = 0.0f64;
    let mut hi15 = f64::NEG_INFINITY;
    let mut lo15 = f64::INFINITY;
    for point in win15 {
        let volume = point.volume.max(0.0);
        w_flow += point.flow * volume;
        v15 += volume;
        hi15 = hi15.max(point.high);
        lo15 = lo15.min(point.low);
    }
    let delta_15s = if v15 > 0.0 {
        w_flow / v15
    } else {
        snapshot.flow
    };
    let delta_1s = snapshot.flow;
    let delta_label = if delta_15s >= 0.12 {
        "BUY_TREND"
    } else if delta_15s <= -0.12 {
        "SELL_TREND"
    } else {
        "BALANCED"
    };
    let vol_15s_bps = if !win15.is_empty() && mark > 0.0 && hi15 >= lo15 {
        ((hi15 - lo15) / mark) * 10_000.0
    } else {
        0.0
    };
    let vol_regime = if vol_15s_bps < 10.0 {
        "CALM"
    } else if vol_15s_bps < 22.0 {
        "ACTIVE"
    } else {
        "SPIKE"
    };

    let alpha = 2.0 / 15.0;
    let mut cvd = 0.0f64;
    let mut ema = 0.0f64;
    let mut cvd_series: Vec<f64> = Vec::with_capacity(win60.len());
    for (idx, point) in win60.iter().enumerate() {
        cvd += point.flow * point.volume.max(0.0);
        ema = if idx == 0 {
            cvd
        } else {
            alpha * cvd + (1.0 - alpha) * ema
        };
        cvd_series.push(cvd);
    }
    let mut cvd_divergence = "NONE";
    if win60.len() >= 12 {
        let p_diff = win60[win60.len() - 1].close - win60[win60.len() - 12].close;
        let c_diff = cvd_series[cvd_series.len() - 1] - cvd_series[cvd_series.len() - 12];
        let p_bps = if mark > 0.0 {
            (p_diff / mark) * 10_000.0
        } else {
            0.0
        };
        let recent = &cvd_series[cvd_series.len() - 12..];
        let max_val = recent.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let min_val = recent.iter().copied().fold(f64::INFINITY, f64::min);
        let c_span = (max_val - min_val).max(1e-6);
        if p_bps <= -1.2 && (c_diff / c_span) >= 0.18 {
            cvd_divergence = "BULL_DIV";
        } else if p_bps >= 1.2 && (c_diff / c_span) <= -0.18 {
            cvd_divergence = "BEAR_DIV";
        }
    }

    let mut long_votes = 0u32;
    let mut short_votes = 0u32;
    if vwap_diff_bps >= 0.6 {
        long_votes += 1;
    } else if vwap_diff_bps <= -0.6 {
        short_votes += 1;
    }
    if delta_15s >= 0.15 && delta_1s >= 0.05 {
        long_votes += 1;
    } else if delta_15s <= -0.15 && delta_1s <= -0.05 {
        short_votes += 1;
    }
    let vol_ok = (3.0..=28.0).contains(&vol_15s_bps);
    let regime_trend = snapshot.market_dimensions.trend.to_uppercase();
    if regime_trend.contains("UP") || regime_trend.contains("BULL") {
        long_votes += 1;
    } else if regime_trend.contains("DOWN") || regime_trend.contains("BEAR") {
        short_votes += 1;
    }
    let dominant = long_votes.max(short_votes);
    let fire_score = dominant
        + if dominant > 0 && vol_ok { 1 } else { 0 };
    let strike_action = if fire_score >= 3 && long_votes > short_votes {
        "STRIKE_LONG"
    } else if fire_score >= 3 && short_votes > long_votes {
        "STRIKE_SHORT"
    } else if vol_15s_bps < 2.2 {
        "HOLD_FIRE"
    } else {
        "WAIT"
    };

    let roe_pct = if snapshot.position_side != ArenaPositionSide::Flat
        && snapshot.initial_margin > 0.0
    {
        (snapshot.net_pnl / snapshot.initial_margin) * 100.0
    } else {
        0.0
    };
    let mut exit_alert = "NONE";
    if snapshot.position_side != ArenaPositionSide::Flat {
        let opposing = (snapshot.position_side == ArenaPositionSide::Long && delta_15s <= -0.18)
            || (snapshot.position_side == ArenaPositionSide::Short && delta_15s >= 0.18);
        if roe_pct >= 25.0 {
            exit_alert = "TAKE_PROFIT";
        } else if roe_pct <= -35.0 || (roe_pct <= -25.0 && opposing) {
            exit_alert = "CUT_LOSS";
        }
    }

    let valid_actions: Vec<String> = if snapshot.status != ArenaRoundStatus::Running {
        vec!["NEXT_ROUND".to_string()]
    } else if snapshot.position_side == ArenaPositionSide::Flat {
        vec!["LONG".to_string(), "SHORT".to_string(), "HOLD".to_string()]
    } else {
        let mut actions = vec!["CLOSE".to_string(), "HOLD".to_string()];
        if snapshot.position_stacks < 5 {
            actions.insert(0, snapshot.position_side.as_str().to_string());
        }
        for skill in &snapshot.skills {
            if skill.status == crate::types::ArenaSkillState::Ready {
                actions.push(skill.code.clone());
            }
        }
        actions
    };

    ArenaFeatureVector {
        mark_price: py_round(mark, 4),
        vwap_60s: py_round(vwap_60s, 4),
        vwap_diff_bps: py_round(vwap_diff_bps, 2),
        delta_15s: py_round(delta_15s, 4),
        delta_1s: py_round(delta_1s, 4),
        delta_label: delta_label.to_string(),
        vol_15s_bps: py_round(vol_15s_bps, 2),
        vol_regime: vol_regime.to_string(),
        cvd: py_round(cvd, 3),
        cvd_ema14: py_round(ema, 3),
        cvd_above_ema: cvd >= ema,
        cvd_divergence: cvd_divergence.to_string(),
        fire_score,
        strike_action: strike_action.to_string(),
        exit_alert: exit_alert.to_string(),
        unrealized_roe_pct: py_round(roe_pct, 2),
        valid_actions,
        smc: compute_smc_summary(history, mark),
    }
}
