#![forbid(unsafe_code)]

use std::collections::HashMap;
use std::env;
use std::fs;
use std::io::{self, BufRead, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

use anyhow::{Context, Result};
use hft_backtest::{
    load_leadmm_gaps, CausalClockMode, CausalCursor, GapInterval, PHYS_LOOKAHEAD_RECV_NS,
};
use hft_microfm::{
    DynamicMakerReadoutV04, FilmSnapshot, HotPathEngine, HotPathReadout, HotPathState,
    InlineFeatureBuilder,
};
use serde::{Deserialize, Serialize};

const NS_PER_MS: i64 = 1_000_000;
const NS_PER_SEC: i64 = 1_000_000_000;
const NS_PER_DAY: i64 = 86_400 * NS_PER_SEC;
const WARMUP_NS: i64 = 600 * NS_PER_SEC; // 10-minute strictly causal warmup
const WINDOW_AHEAD_NS: i64 = 3_600 * NS_PER_SEC; // 1-hour rolling open cursor horizon
const STEP_INTERVAL_NS: i64 = 50_000_000; // 50ms sub-second AVX2 SSM step cadence
const GAP_REWARM_NS: i64 = 30 * NS_PER_SEC;

const DEFAULT_OMFM_PRIMARY: &str =
    "/hot/orion-research/orion-microfm/runs/stage2_v0.4_r2_m1_sw250_incr_8h/best_hotpath_v04.omfm";
const DEFAULT_OMFM_FALLBACK: &str =
    "/hot/orion-research/orion-microfm/runs/stage2_v0.4_presweep_heavy/best_hotpath_v04.omfm";
const DEFAULT_TAPE_ROOT: &str = "/hot/orion-data/canonical/tape";
const DEFAULT_RAW_ROOT: &str = "/hot/orion-data/canonical/raw/v2-multi-venue";
const DEFAULT_META_ROOT: &str = "/hot/orion-data/canonical/meta";
const DEFAULT_INSTRUMENTS_JSON: &str = "/hot/orion-research/orion-microfm/audit/instruments.json";

#[derive(Deserialize)]
struct QueryReq {
    symbol: String,
    cutoff_ns: i64,
}

#[derive(Serialize)]
struct ReadoutResp {
    ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<String>,
    symbol: String,
    day: String,
    cutoff_ns: i64,
    ready: bool,
    steps_1s: u32,
    events_1s: u32,
    elapsed_us: u64,
    bg_bid: f64,
    bg_ask: f64,
    s_eff_bp: f32,
    sigma1s_bp: f32,
    p_sweep_bid: f32,
    p_sweep_ask: f32,
    p_fill_near: f32,
    p_fill_deep: f32,
    edge_near_seff: f32,
    edge_deep_seff: f32,
    quote_skew_hs: f32,
    passive_exit_ticks: f32,
    max_p_sweep_bid_1s: f32,
    max_p_sweep_ask_1s: f32,
    mean_p_sweep_bid_1s: f32,
    mean_p_sweep_ask_1s: f32,
    mean_quote_skew_hs_1s: f32,
}

struct SimpleGapTracker {
    gaps: Vec<GapInterval>,
    idx: usize,
    rewarm_until_ns: i64,
}

impl SimpleGapTracker {
    fn new(all_gaps: &[GapInterval], base_warmup_ns: i64, eval_start_ns: i64, window_end_ns: i64) -> (i64, Self) {
        let pre_floor = all_gaps
            .iter()
            .filter(|g| g.end_ns <= eval_start_ns)
            .map(|g| g.end_ns)
            .max()
            .unwrap_or(i64::MIN);
        let warmup_ns = base_warmup_ns.max(pre_floor);
        let rewarm_until_ns = if pre_floor > i64::MIN {
            pre_floor.saturating_add(GAP_REWARM_NS)
        } else {
            i64::MIN
        };
        let gaps: Vec<GapInterval> = all_gaps
            .iter()
            .copied()
            .filter(|g| g.end_ns > warmup_ns && g.start_ns < window_end_ns)
            .collect();
        (warmup_ns, Self { gaps, idx: 0, rewarm_until_ns })
    }

    fn on_event_ts(&mut self, ts_ns: i64) -> (bool, bool) {
        let mut trigger_reset = false;
        while self.idx < self.gaps.len() && ts_ns >= self.gaps[self.idx].end_ns {
            self.rewarm_until_ns = self.rewarm_until_ns.max(self.gaps[self.idx].end_ns + GAP_REWARM_NS);
            trigger_reset = true;
            self.idx += 1;
        }
        let drop_in_gap = self.idx < self.gaps.len()
            && ts_ns >= self.gaps[self.idx].start_ns
            && ts_ns < self.gaps[self.idx].end_ns;
        (trigger_reset, drop_in_gap)
    }
}

struct LiveSymbolSession {
    symbol: String,
    day_str: String,
    window_end_ns: i64,
    current_cutoff_ns: i64,
    cursors: Vec<CausalCursor>,
    gap_tracker: SimpleGapTracker,
    fb: InlineFeatureBuilder,
    engine: Arc<HotPathEngine>,
    state: HotPathState,
    film: FilmSnapshot,
    last_step_ts_ns: Option<i64>,
    last_v04: Option<DynamicMakerReadoutV04>,
}

fn normalize_base_symbol(raw: &str) -> String {
    let up = raw.trim().to_ascii_uppercase().replace(['_', '/'], "-");
    if let Some((base, _)) = up.split_once('-') {
        return base.to_string();
    }
    if let Some(stripped) = up.strip_suffix("USDT") {
        if !stripped.is_empty() {
            return stripped.to_string();
        }
    }
    up
}

fn resolve_sym_tick(sym: &str, ticks: &HashMap<String, f64>) -> f64 {
    if let Some(&t) = ticks.get(&format!("{sym}USDT")).or_else(|| ticks.get(sym)) {
        if t > 0.0 && t.is_finite() {
            return t;
        }
    }
    match sym {
        "BTC" => 0.1,
        "ETH" | "SOL" | "XAU" | "XAUT" | "PAXG" => 0.01,
        _ => 0.0001,
    }
}

fn load_bitget_ticks(path: &Path) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    let Ok(raw) = fs::read_to_string(path) else {
        return out;
    };
    let Ok(val) = serde_json::from_str::<serde_json::Value>(&raw) else {
        return out;
    };
    let arr_opt = val
        .get("bitget")
        .and_then(|v| v.as_array())
        .or_else(|| val.get("data").and_then(|v| v.as_array()))
        .or_else(|| val.as_array());
    if let Some(arr) = arr_opt {
        for item in arr {
            let Some(sym) = item.get("symbol").and_then(|v| v.as_str()) else {
                continue;
            };
            let price_place = item
                .get("pricePlace")
                .and_then(|v| v.as_str().and_then(|s| s.parse::<u32>().ok()).or_else(|| v.as_u64().map(|u| u as u32)))
                .unwrap_or(2);
            let price_end_step = item
                .get("priceEndStep")
                .and_then(|v| v.as_str().and_then(|s| s.parse::<u32>().ok()).or_else(|| v.as_u64().map(|u| u as u32)))
                .unwrap_or(1)
                .max(1);
            let tick_size = (price_end_step as f64) * 10f64.powi(-(price_place as i32));
            if tick_size > 0.0 && tick_size.is_finite() {
                out.insert(sym.to_ascii_uppercase(), tick_size);
            }
        }
    }
    out
}

fn extract_v04(ro: HotPathReadout) -> DynamicMakerReadoutV04 {
    match ro {
        HotPathReadout::V04(v4) => v4,
        HotPathReadout::V03(v3) => DynamicMakerReadoutV04 {
            p_sweep_bid: v3.p_tox_cancel * 0.5,
            p_sweep_ask: v3.p_tox_cancel * 0.5,
            p_fill_near: 0.10,
            p_fill_deep: 0.05,
            edge_near_seff: -1.0,
            edge_deep_seff: -1.0,
            quote_skew_hs: v3.quote_skew_hs,
            passive_exit_ticks: v3.passive_exit_ticks,
        },
    }
}

impl LiveSymbolSession {
    fn open(
        engine: Arc<HotPathEngine>,
        tape_root: &Path,
        raw_root: &Path,
        gaps_by_day: &mut HashMap<String, HashMap<String, Vec<GapInterval>>>,
        meta_root: &Path,
        tick_map: &HashMap<String, f64>,
        sym: &str,
        day_str: &str,
        day_start_ns: i64,
        target_cutoff_ns: i64,
    ) -> Result<Self> {
        let day_end_ns = day_start_ns + NS_PER_DAY;
        let base_warmup_ns = day_start_ns.max(target_cutoff_ns - WARMUP_NS);
        let window_end_ns = day_end_ns
            .min(target_cutoff_ns + WINDOW_AHEAD_NS)
            .max(target_cutoff_ns + NS_PER_SEC);

        if !gaps_by_day.contains_key(day_str) {
            let gp = meta_root.join(day_str).join("GAPS_WINDOW.jsonl");
            let loaded = if gp.is_file() {
                load_leadmm_gaps(&gp).unwrap_or_default()
            } else {
                HashMap::new()
            };
            gaps_by_day.insert(day_str.to_string(), loaded);
        }
        let sym_gaps = gaps_by_day
            .get(day_str)
            .and_then(|m| m.get(sym))
            .map(|v| v.as_slice())
            .unwrap_or(&[]);

        let (read_start_ns, gap_tracker) = SimpleGapTracker::new(
            sym_gaps,
            base_warmup_ns,
            target_cutoff_ns.saturating_sub(NS_PER_SEC),
            window_end_ns,
        );

        let clock = CausalClockMode::tokyo_wire_default();
        let tape_opt = if tape_root.is_dir() { Some(tape_root) } else { None };
        let mut cursors: Vec<CausalCursor> = Vec::with_capacity(6);

        for (venue, stream, kind) in [
            ("binance", "bbo", 0u8),
            ("binance", "trade", 2u8),
            ("bitget", "bbo", 5u8),
            ("bitget", "trade", 8u8),
            ("okx", "bbo", 10u8),
            ("okx", "trade", 11u8),
        ] {
            let tc = if venue == "okx" && stream == "trade" {
                None
            } else {
                tape_opt
            };
            if let Some(c) = CausalCursor::open_with_mode(
                raw_root,
                venue,
                stream,
                sym,
                read_start_ns,
                window_end_ns,
                kind,
                tc,
                clock,
                PHYS_LOOKAHEAD_RECV_NS,
            ) {
                cursors.push(c);
            }
        }

        let sym_tick = resolve_sym_tick(sym, tick_map);
        let fb = InlineFeatureBuilder::new(sym_tick);

        Ok(Self {
            symbol: sym.to_string(),
            day_str: day_str.to_string(),
            window_end_ns,
            current_cutoff_ns: read_start_ns.saturating_sub(1),
            cursors,
            gap_tracker,
            fb,
            engine,
            state: HotPathState::new(),
            film: FilmSnapshot::identity(0),
            last_step_ts_ns: None,
            last_v04: None,
        })
    }

    #[inline]
    fn step_engine_at(&mut self, ts_ns: i64) -> Option<DynamicMakerReadoutV04> {
        let fv = self.engine.feature_version();
        let x56 = self.fb.build_x56_versioned(ts_ns, fv)?;
        let dt_sec = match self.last_step_ts_ns {
            Some(pt) if ts_ns > pt => ((ts_ns - pt) as f32 * 1e-9).clamp(5.0e-5, 30.0),
            _ => 0.05,
        };
        let ro_any = self
            .engine
            .step_any_guarded_avx2(&x56, dt_sec, &self.film, &mut self.state);
        self.last_step_ts_ns = Some(ts_ns);
        let v4 = extract_v04(ro_any);
        self.last_v04 = Some(v4);
        Some(v4)
    }

    fn advance_to(&mut self, cutoff_ns: i64) -> ReadoutResp {
        let t0 = Instant::now();
        let bar_window_start_ns = cutoff_ns.saturating_sub(NS_PER_SEC);
        let mut events_1s: u32 = 0;
        let mut steps_1s: u32 = 0;
        let mut max_sw_bid: f32 = 0.0;
        let mut max_sw_ask: f32 = 0.0;
        let mut sum_sw_bid: f64 = 0.0;
        let mut sum_sw_ask: f64 = 0.0;
        let mut sum_skew: f64 = 0.0;

        while let Some(ci) = self
            .cursors
            .iter()
            .enumerate()
            .filter(|(_, c)| c.ts <= cutoff_ns)
            .min_by_key(|(_, c)| (c.ts, c.kind))
            .map(|(i, _)| i)
        {
            let ts_ns = self.cursors[ci].ts;
            let kind = self.cursors[ci].kind;
            let (trigger_reset, drop_in_gap) = self.gap_tracker.on_event_ts(ts_ns);
            if trigger_reset {
                self.fb.reset();
                self.state.reset();
                self.last_step_ts_ns = None;
            }
            if !drop_in_gap {
                if ts_ns > bar_window_start_ns {
                    events_1s = events_1s.saturating_add(1);
                }
                let tev = &self.cursors[ci].ev;
                match kind {
                    0 => {
                        for b in &tev.bbos {
                            self.fb.on_binance_bbo(ts_ns, b.bid, b.ask);
                        }
                    }
                    2 => {
                        for tr in &tev.trades {
                            self.fb.on_binance_trade(ts_ns, tr.px, tr.sz, tr.side);
                        }
                    }
                    5 => {
                        for b in &tev.bbos {
                            let ex_ns = if b.exch_ms > 0 {
                                b.exch_ms * NS_PER_MS
                            } else {
                                tev.exch_ns
                            };
                            self.fb
                                .on_bitget_bbo(ts_ns, ex_ns, b.bid, b.ask, b.bid_sz, b.ask_sz);
                        }
                    }
                    8 => {
                        for tr in &tev.trades {
                            let ex_ns = if tr.ts_us > 0 {
                                tr.ts_us * 1_000
                            } else {
                                tev.exch_ns
                            };
                            self.fb
                                .on_bitget_trade(ts_ns, ex_ns, tr.px, tr.sz, tr.side);
                        }
                    }
                    10 => {
                        for b in &tev.bbos {
                            self.fb.on_okx_bbo(ts_ns, b.bid, b.ask);
                        }
                    }
                    11 => {
                        for tr in &tev.trades {
                            self.fb.on_okx_trade(ts_ns, tr.px, tr.sz, tr.side);
                        }
                    }
                    _ => {}
                }

                let due = match self.last_step_ts_ns {
                    Some(prev) => ts_ns - prev >= STEP_INTERVAL_NS,
                    None => true,
                };
                if due && matches!(kind, 0 | 2 | 5 | 8) && self.fb.is_ready() {
                    if let Some(v4) = self.step_engine_at(ts_ns) {
                        if ts_ns > bar_window_start_ns {
                            steps_1s = steps_1s.saturating_add(1);
                            max_sw_bid = max_sw_bid.max(v4.p_sweep_bid);
                            max_sw_ask = max_sw_ask.max(v4.p_sweep_ask);
                            sum_sw_bid += v4.p_sweep_bid as f64;
                            sum_sw_ask += v4.p_sweep_ask as f64;
                            sum_skew += v4.quote_skew_hs as f64;
                        }
                    }
                }
            }
            let _ = self.cursors[ci].advance();
        }

        // Exact bar-close evaluation if >=10ms elapsed since last step
        if self.fb.is_ready() {
            let need_close = match self.last_step_ts_ns {
                Some(lt) => cutoff_ns.saturating_sub(lt) >= 10 * NS_PER_MS,
                None => true,
            };
            if need_close {
                if let Some(v4) = self.step_engine_at(cutoff_ns) {
                    steps_1s = steps_1s.saturating_add(1);
                    max_sw_bid = max_sw_bid.max(v4.p_sweep_bid);
                    max_sw_ask = max_sw_ask.max(v4.p_sweep_ask);
                    sum_sw_bid += v4.p_sweep_bid as f64;
                    sum_sw_ask += v4.p_sweep_ask as f64;
                    sum_skew += v4.quote_skew_hs as f64;
                }
            }
        }

        self.current_cutoff_ns = cutoff_ns;
        let (bg_bid, bg_ask) = self.fb.bg_bbo().unwrap_or((0.0, 0.0));
        let mid = 0.5 * (bg_bid + bg_ask);
        let s_eff_bp = if mid > 0.0 {
            ((self.fb.s_abs_eff() / mid) * 10_000.0) as f32
        } else {
            1.0
        };
        let sigma1s_bp = (self.fb.sigma1s() * 10_000.0) as f32;
        let ro = self.last_v04.unwrap_or_default();
        let ready = self.last_v04.is_some() && bg_bid > 0.0 && bg_ask > bg_bid;
        let denom = (steps_1s.max(1)) as f64;
        let (mean_bid, mean_ask, mean_skew, peak_bid, peak_ask) = if steps_1s > 0 {
            (
                (sum_sw_bid / denom) as f32,
                (sum_sw_ask / denom) as f32,
                (sum_skew / denom) as f32,
                max_sw_bid,
                max_sw_ask,
            )
        } else {
            (
                ro.p_sweep_bid,
                ro.p_sweep_ask,
                ro.quote_skew_hs,
                ro.p_sweep_bid,
                ro.p_sweep_ask,
            )
        };

        ReadoutResp {
            ok: true,
            error: None,
            symbol: self.symbol.clone(),
            day: self.day_str.clone(),
            cutoff_ns,
            ready,
            steps_1s,
            events_1s,
            elapsed_us: t0.elapsed().as_micros() as u64,
            bg_bid,
            bg_ask,
            s_eff_bp,
            sigma1s_bp,
            p_sweep_bid: ro.p_sweep_bid,
            p_sweep_ask: ro.p_sweep_ask,
            p_fill_near: ro.p_fill_near,
            p_fill_deep: ro.p_fill_deep,
            edge_near_seff: ro.edge_near_seff,
            edge_deep_seff: ro.edge_deep_seff,
            quote_skew_hs: ro.quote_skew_hs,
            passive_exit_ticks: ro.passive_exit_ticks,
            max_p_sweep_bid_1s: peak_bid,
            max_p_sweep_ask_1s: peak_ask,
            mean_p_sweep_bid_1s: mean_bid,
            mean_p_sweep_ask_1s: mean_ask,
            mean_quote_skew_hs_1s: mean_skew,
        }
    }
}

fn resolve_default_omfm_path() -> PathBuf {
    if let Ok(p) = env::var("ORION_MICROFM_OMFM_PATH") {
        let pb = PathBuf::from(p);
        if pb.is_file() {
            return pb;
        }
    }
    let primary = PathBuf::from(DEFAULT_OMFM_PRIMARY);
    if primary.is_file() {
        return primary;
    }
    PathBuf::from(DEFAULT_OMFM_FALLBACK)
}

fn main() -> Result<()> {
    let mut omfm_path = resolve_default_omfm_path();
    let mut tape_root = PathBuf::from(
        env::var("ORION_CANONICAL_TAPE_ROOT").unwrap_or_else(|_| DEFAULT_TAPE_ROOT.to_string()),
    );
    let mut raw_root = PathBuf::from(
        env::var("ORION_CANONICAL_RAW_ROOT").unwrap_or_else(|_| DEFAULT_RAW_ROOT.to_string()),
    );
    let meta_root = PathBuf::from(
        env::var("ORION_CANONICAL_META_ROOT").unwrap_or_else(|_| DEFAULT_META_ROOT.to_string()),
    );
    let instruments_path = PathBuf::from(DEFAULT_INSTRUMENTS_JSON);

    let args: Vec<String> = env::args().skip(1).collect();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--omfm" if i + 1 < args.len() => {
                omfm_path = PathBuf::from(&args[i + 1]);
                i += 2;
            }
            "--tape-root" if i + 1 < args.len() => {
                tape_root = PathBuf::from(&args[i + 1]);
                i += 2;
            }
            "--raw-root" if i + 1 < args.len() => {
                raw_root = PathBuf::from(&args[i + 1]);
                i += 2;
            }
            _ => i += 1,
        }
    }

    let tick_map = if instruments_path.is_file() {
        load_bitget_ticks(&instruments_path)
    } else {
        HashMap::new()
    };

    let engine = Arc::new(
        HotPathEngine::load(&omfm_path)
            .with_context(|| format!("failed to load OMFM weights at {}", omfm_path.display()))?,
    );

    let mut sessions: HashMap<String, LiveSymbolSession> = HashMap::new();
    let mut gaps_by_day: HashMap<String, HashMap<String, Vec<GapInterval>>> = HashMap::new();

    let stdin = io::stdin();
    let mut stdout = io::stdout().lock();

    for line_res in stdin.lock().lines() {
        let line = match line_res {
            Ok(l) => l,
            Err(_) => break,
        };
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if trimmed == "ping" || trimmed == "{\"type\":\"ping\"}" {
            writeln!(
                stdout,
                "{{\"ok\":true,\"omfm\":\"{}\",\"feature_version\":{},\"is_v04\":{}}}",
                omfm_path.display(),
                engine.feature_version(),
                engine.is_v04()
            )?;
            stdout.flush()?;
            continue;
        }

        let req: QueryReq = match serde_json::from_str(trimmed) {
            Ok(r) => r,
            Err(e) => {
                writeln!(
                    stdout,
                    "{{\"ok\":false,\"error\":\"invalid JSON request: {}\"}}",
                    e
                )?;
                stdout.flush()?;
                continue;
            }
        };

        let sym = normalize_base_symbol(&req.symbol);
        let cutoff_ns = req.cutoff_ns;
        let day_idx = cutoff_ns.div_euclid(NS_PER_DAY);
        let day_start_ns = day_idx * NS_PER_DAY;
        let day_str = chrono::DateTime::from_timestamp(day_idx * 86_400, 0)
            .map(|dt| dt.format("%Y-%m-%d").to_string())
            .unwrap_or_else(|| "1970-01-01".to_string());

        let need_reopen = match sessions.get(&sym) {
            None => true,
            Some(s) => {
                s.day_str != day_str
                    || cutoff_ns < s.current_cutoff_ns
                    || cutoff_ns > s.current_cutoff_ns + 1_800 * NS_PER_SEC
                    || cutoff_ns >= s.window_end_ns - 5 * NS_PER_SEC
            }
        };

        if need_reopen {
            match LiveSymbolSession::open(
                Arc::clone(&engine),
                &tape_root,
                &raw_root,
                &mut gaps_by_day,
                &meta_root,
                &tick_map,
                &sym,
                &day_str,
                day_start_ns,
                cutoff_ns,
            ) {
                Ok(sess) => {
                    sessions.insert(sym.clone(), sess);
                }
                Err(err) => {
                    let err_resp = ReadoutResp {
                        ok: false,
                        error: Some(format!("{err:#}")),
                        symbol: sym,
                        day: day_str,
                        cutoff_ns,
                        ready: false,
                        steps_1s: 0,
                        events_1s: 0,
                        elapsed_us: 0,
                        bg_bid: 0.0,
                        bg_ask: 0.0,
                        s_eff_bp: 0.0,
                        sigma1s_bp: 0.0,
                        p_sweep_bid: 0.0,
                        p_sweep_ask: 0.0,
                        p_fill_near: 0.0,
                        p_fill_deep: 0.0,
                        edge_near_seff: 0.0,
                        edge_deep_seff: 0.0,
                        quote_skew_hs: 0.0,
                        passive_exit_ticks: 0.0,
                        max_p_sweep_bid_1s: 0.0,
                        max_p_sweep_ask_1s: 0.0,
                        mean_p_sweep_bid_1s: 0.0,
                        mean_p_sweep_ask_1s: 0.0,
                        mean_quote_skew_hs_1s: 0.0,
                    };
                    writeln!(stdout, "{}", serde_json::to_string(&err_resp)?)?;
                    stdout.flush()?;
                    continue;
                }
            }
        }

        let sess = sessions.get_mut(&sym).expect("session inserted");
        let resp = sess.advance_to(cutoff_ns);
        writeln!(stdout, "{}", serde_json::to_string(&resp)?)?;
        stdout.flush()?;
    }

    Ok(())
}
