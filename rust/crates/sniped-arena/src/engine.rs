//! Pure-Rust `PerpetualArenaEngine` mirroring the Python Arena service.

use std::collections::HashMap;
use std::sync::Arc;
use std::time::Instant;

use parking_lot::Mutex;
use serde_json::Value;
use uuid::Uuid;

use crate::provider::ArenaMarket;
use crate::types::*;

#[derive(Debug, Clone, PartialEq)]
pub enum ArenaError {
    RoundNotFound,
    RoundFinished,
    AgentPaused,
    SlippageExceeded(String),
    InvalidValue(String),
}

impl std::fmt::Display for ArenaError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ArenaError::RoundNotFound => write!(formatter, "Arena round not found."),
            ArenaError::RoundFinished => write!(formatter, "Round has already settled."),
            ArenaError::AgentPaused => write!(formatter, "Agent execution is paused by operator."),
            ArenaError::SlippageExceeded(message) => write!(formatter, "{message}"),
            ArenaError::InvalidValue(message) => write!(formatter, "{message}"),
        }
    }
}

impl std::error::Error for ArenaError {}

pub trait ArenaClock: Send + Sync {
    fn now_secs(&self) -> f64;
}

#[derive(Debug)]
pub struct SystemArenaClock {
    start: Instant,
}

impl SystemArenaClock {
    pub fn new() -> Self {
        Self {
            start: Instant::now(),
        }
    }
}

impl Default for SystemArenaClock {
    fn default() -> Self {
        Self::new()
    }
}

impl ArenaClock for SystemArenaClock {
    fn now_secs(&self) -> f64 {
        self.start.elapsed().as_secs_f64()
    }
}

#[derive(Debug)]
pub struct ManualArenaClock {
    secs: Mutex<f64>,
}

impl ManualArenaClock {
    pub fn new(secs: f64) -> Self {
        Self {
            secs: Mutex::new(secs),
        }
    }

    pub fn set(&self, secs: f64) {
        *self.secs.lock() = secs;
    }

    pub fn advance(&self, delta: f64) {
        *self.secs.lock() += delta;
    }
}

impl ArenaClock for ManualArenaClock {
    fn now_secs(&self) -> f64 {
        *self.secs.lock()
    }
}

#[derive(Debug, Clone, Default)]
pub struct ActionOptions {
    pub actor: Option<String>,
    pub confidence: Option<f64>,
    pub reason: Option<String>,
    pub ref_price: Option<f64>,
    pub max_slippage_bps: Option<f64>,
}

#[derive(Debug, Clone, Default)]
struct PlayerStatsRecord {
    rounds_started: u32,
    rounds_played: u32,
    wins: u32,
    losses: u32,
    win_streak: u32,
    cumulative_pnl: f64,
    cumulative_fees: f64,
}

#[derive(Debug, Clone)]
struct RoundRecord {
    round_id: Uuid,
    user_id: Uuid,
    round_number: u32,
    symbol: String,
    status: ArenaRoundStatus,
    end_reason: Option<ArenaEndReason>,
    finished_remaining_seconds: Option<f64>,
    clip_margin: f64,
    initial_margin: f64,
    target_profit: f64,
    base_leverage: u32,
    balance: f64,
    hold_elapsed_seconds: f64,
    position_opened_mono: Option<f64>,
    position_side: ArenaPositionSide,
    position_stacks: usize,
    entry_price: Option<f64>,
    entry_notional: f64,
    peak_pnl: f64,
    fees_paid: f64,
    trade_count: u32,
    last_price: f64,
    last_flow: f64,
    dimensions: ArenaMarketDimensions,
    overdrive_used: bool,
    overdrive_until: f64,
    aegis_used: bool,
    aegis_until: f64,
    flip_used: bool,
    lock_used: bool,
    trailing_lock_armed: bool,
    trailing_peak_pnl: Option<f64>,
    trailing_floor_pnl: Option<f64>,
    history: Vec<ArenaTickPoint>,
    last_bar_ts_ns: Option<i64>,
    last_tick_sec: Option<i64>,
    mfe_roe_pct: f64,
    mae_roe_pct: f64,
    last_actor: String,
    policy_version_at_entry: u32,
    events: Vec<ArenaEventItem>,
    settled_in_stats: bool,
}

#[derive(Debug, Clone)]
struct IndicatorBuffer {
    name: String,
    actor: String,
    color: String,
    overlay: bool,
    updated_mono: f64,
    points: Vec<ArenaAgentIndicatorPoint>,
}

#[derive(Debug, Default)]
struct UserState {
    policy: Option<ArenaAgentPolicy>,
    stats: PlayerStatsRecord,
    attributions: Vec<ArenaRoundAttribution>,
    indicators: Vec<(String, IndicatorBuffer)>,
    triggers: Option<ArenaConditionalTriggers>,
}

impl UserState {
    fn policy(&mut self) -> &mut ArenaAgentPolicy {
        self.policy.get_or_insert_with(ArenaAgentPolicy::default)
    }

    fn triggers(&mut self) -> &mut ArenaConditionalTriggers {
        self.triggers
            .get_or_insert_with(ArenaConditionalTriggers::default)
    }
}

#[derive(Debug, Default)]
struct InnerState {
    rounds: HashMap<Uuid, RoundRecord>,
    active_round_by_user: HashMap<Uuid, Uuid>,
    users: HashMap<Uuid, UserState>,
}

/// Shared server-authoritative Arena round engine.
#[derive(Clone)]
pub struct ArenaEngine {
    clock: Arc<dyn ArenaClock>,
    market: Arc<dyn ArenaMarket>,
    state: Arc<Mutex<InnerState>>,
}

fn truncate_chars(value: &str, max_chars: usize) -> String {
    value.chars().take(max_chars).collect()
}

fn fmt_money(value: f64) -> String {
    let raw = format!("{value:.2}");
    let (sign, digits) = match raw.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", raw.as_str()),
    };
    let mut parts = digits.split('.');
    let integer = parts.next().unwrap_or("0");
    let fraction = parts.next().unwrap_or("00");
    let mut grouped = String::new();
    let chars: Vec<char> = integer.chars().collect();
    for (index, character) in chars.iter().enumerate() {
        if index > 0 && (chars.len() - index).is_multiple_of(3) {
            grouped.push(',');
        }
        grouped.push(*character);
    }
    format!("{sign}{grouped}.{fraction}")
}

impl ArenaEngine {
    pub fn new(market: Arc<dyn ArenaMarket>) -> Self {
        Self::with_clock(Arc::new(SystemArenaClock::new()), market)
    }

    pub fn with_clock(clock: Arc<dyn ArenaClock>, market: Arc<dyn ArenaMarket>) -> Self {
        Self {
            clock,
            market,
            state: Arc::new(Mutex::new(InnerState::default())),
        }
    }

    pub fn get_stats(&self, user_id: Uuid) -> ArenaPlayerStats {
        let guard = self.state.lock();
        let stats = guard
            .users
            .get(&user_id)
            .map(|user| &user.stats)
            .cloned()
            .unwrap_or_default();
        to_stats(&stats)
    }

    pub fn start_round(
        &self,
        user_id: Uuid,
        symbol: &str,
        initial_margin: f64,
        base_leverage: u32,
        actor: Option<String>,
    ) -> ArenaRoundSnapshot {
        let normalized_symbol = symbol.trim().to_ascii_uppercase();
        let margin = if [1.0, 5.0, 10.0].contains(&initial_margin) {
            initial_margin
        } else {
            DEFAULT_MARGIN_USDT
        };
        let leverage = if [50, 100, 200].contains(&base_leverage) {
            base_leverage
        } else {
            DEFAULT_LEVERAGE
        };
        let sample = self.market.sample(&normalized_symbol);
        let mut price = sample.price;
        let mut flow = sample.flow;
        let mut history: Vec<ArenaTickPoint> = Vec::new();
        let mut last_bar_ts_ns: Option<i64> = None;
        let candles = self.market.recent_candles(&normalized_symbol, 300);
        for candle in &candles {
            if let Some(ts) = candle.ts_ns {
                last_bar_ts_ns = Some(ts);
            }
            history.push(ArenaTickPoint::from_candle(candle));
        }
        if !history.is_empty() {
            if let Some(last) = history.last() {
                price = last.price;
                flow = last.flow;
            }
        }
        let now_mono = self.clock.now_secs();
        let now_text = now_iso();
        if history.is_empty() {
            history.push(ArenaTickPoint {
                price,
                open: price,
                high: price,
                low: price,
                close: price,
                flow,
                volume: 0.0,
                bid: None,
                ask: None,
                bid_qty: None,
                ask_qty: None,
                timestamp: now_text.clone(),
            });
        }
        if history.len() > 300 {
            let drop_count = history.len() - 300;
            history.drain(0..drop_count);
        }

        let mut guard = self.state.lock();
        let InnerState {
            rounds,
            active_round_by_user,
            users,
        } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let policy_version = user.policy().policy_version;
        let stats = &mut user.stats;
        stats.rounds_started = (stats.rounds_started + 1).max(stats.rounds_played + 1);
        let round_number = stats.rounds_started;
        let record = RoundRecord {
            round_id: Uuid::new_v4(),
            user_id,
            round_number,
            symbol: normalized_symbol.clone(),
            status: ArenaRoundStatus::Running,
            end_reason: None,
            finished_remaining_seconds: None,
            clip_margin: margin,
            initial_margin: margin,
            target_profit: margin,
            base_leverage: leverage,
            balance: margin,
            hold_elapsed_seconds: 0.0,
            position_opened_mono: None,
            position_side: ArenaPositionSide::Flat,
            position_stacks: 0,
            entry_price: None,
            entry_notional: 0.0,
            peak_pnl: 0.0,
            fees_paid: 0.0,
            trade_count: 0,
            last_price: price,
            last_flow: flow,
            dimensions: sample.dimensions,
            overdrive_used: false,
            overdrive_until: 0.0,
            aegis_used: false,
            aegis_until: 0.0,
            flip_used: false,
            lock_used: false,
            trailing_lock_armed: false,
            trailing_peak_pnl: None,
            trailing_floor_pnl: None,
            history,
            last_bar_ts_ns,
            last_tick_sec: Some(now_mono as i64),
            mfe_roe_pct: 0.0,
            mae_roe_pct: 0.0,
            last_actor: actor.clone().filter(|value| !value.is_empty()).unwrap_or_else(|| "HUMAN".to_string()),
            policy_version_at_entry: policy_version,
            events: Vec::new(),
            settled_in_stats: false,
        };
        let mut record = record;
        let actor_tag = actor
            .as_deref()
            .filter(|value| !value.is_empty())
            .map(|value| format!("[{value}] "))
            .unwrap_or_default();
        append_event(
            &mut record,
            &format!(
                "{actor_tag}ROUND #{round_number:02} READY · {normalized_symbol} · ${margin:.0} MARGIN · {leverage}x · WAIT ENTRY"
            ),
            "cyan",
        );
        let round_id = record.round_id;
        let snapshot = build_snapshot(&record, user, now_mono);
        rounds.insert(round_id, record);
        active_round_by_user.insert(user_id, round_id);
        snapshot
    }

    pub fn get_round(&self, user_id: Uuid, round_id: Uuid) -> Result<ArenaRoundSnapshot, ArenaError> {
        let mut guard = self.state.lock();
        let now_mono = self.clock.now_secs();
        let InnerState { rounds, users, .. } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let record = rounds
            .get_mut(&round_id)
            .filter(|record| record.user_id == user_id)
            .ok_or(ArenaError::RoundNotFound)?;
        if record.status == ArenaRoundStatus::Running {
            tick_locked(record, user, self.market.as_ref(), now_mono);
        }
        Ok(build_snapshot(record, user, now_mono))
    }

    pub fn get_active_round(&self, user_id: Uuid, auto_create: bool) -> Option<ArenaRoundSnapshot> {
        let active_snapshot = {
            let mut guard = self.state.lock();
            let now_mono = self.clock.now_secs();
            let InnerState {
                rounds,
                active_round_by_user,
                users,
            } = &mut *guard;
            let active_id = active_round_by_user.get(&user_id).copied();
            if let Some(round_id) = active_id {
                if rounds.contains_key(&round_id) {
                    let user = users.entry(user_id).or_default();
                    let record = rounds.get_mut(&round_id)?;
                    if record.status == ArenaRoundStatus::Running {
                        tick_locked(record, user, self.market.as_ref(), now_mono);
                    }
                    Some(build_snapshot(record, user, now_mono))
                } else {
                    None
                }
            } else {
                None
            }
        };
        if active_snapshot.is_some() {
            return active_snapshot;
        }
        if auto_create {
            let policy = self.get_policy(user_id);
            return Some(self.start_round(
                user_id,
                &policy.symbol,
                f64::from(policy.initial_margin),
                policy.base_leverage,
                Some("AGENT".to_string()),
            ));
        }
        None
    }

    pub fn get_policy(&self, user_id: Uuid) -> ArenaAgentPolicy {
        let mut guard = self.state.lock();
        let user = guard.users.entry(user_id).or_default();
        user.policy().clone()
    }

    pub fn update_policy(
        &self,
        user_id: Uuid,
        patch: ArenaPolicyPatch,
        actor: &str,
        reason: Option<&str>,
    ) -> Result<ArenaAgentPolicy, ArenaError> {
        patch.validate().map_err(ArenaError::InvalidValue)?;
        let mut guard = self.state.lock();
        let InnerState {
            rounds,
            active_round_by_user,
            users,
        } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let current = user.policy().clone();
        let bump = u32::from(!patch.is_empty() || reason.is_some_and(|value| !value.is_empty()));
        let next_version = current.policy_version + bump;
        let mut updated = current;
        updated.policy_version = next_version;
        updated.updated_at = now_iso();
        updated.updated_by = actor.to_string();
        if let Some(reason_text) = reason.filter(|value| !value.is_empty()) {
            updated.note = truncate_chars(reason_text, 200);
        }
        let mut merged = updated.clone();
        apply_policy_patch(&mut merged, &patch);
        merged.policy_version = next_version;
        user.policy = Some(merged.clone());
        if let Some(active_id) = active_round_by_user.get(&user_id).copied() {
            if let Some(record) = rounds.get_mut(&active_id) {
                let parts = patch.summary_parts();
                let summary = if parts.is_empty() {
                    format!("MODE={}", merged.mode.as_str())
                } else {
                    parts.into_iter().take(5).collect::<Vec<_>>().join(", ")
                };
                let note_suffix = reason
                    .filter(|value| !value.is_empty())
                    .map(|value| format!(" · {}", truncate_chars(value, 120)))
                    .unwrap_or_default();
                append_event(
                    record,
                    &format!(
                        "[{actor}] POLICY v{} -> {summary}{note_suffix}",
                        merged.policy_version
                    ),
                    "warning",
                );
            }
        }
        Ok(merged)
    }

    pub fn get_triggers(&self, user_id: Uuid) -> ArenaConditionalTriggers {
        let mut guard = self.state.lock();
        let user = guard.users.entry(user_id).or_default();
        user.triggers().clone()
    }

    pub fn set_triggers(
        &self,
        user_id: Uuid,
        triggers: ArenaConditionalTriggers,
    ) -> Result<ArenaConditionalTriggers, ArenaError> {
        triggers.validate().map_err(ArenaError::InvalidValue)?;
        let mut guard = self.state.lock();
        let InnerState {
            rounds,
            active_round_by_user,
            users,
        } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let previous = user.triggers().clone();
        let next_version = previous.version + 1;
        let stored = ArenaConditionalTriggers {
            enabled: triggers.enabled,
            actor: triggers.actor.clone(),
            note: triggers.note.clone(),
            long_when: triggers.long_when.clone(),
            short_when: triggers.short_when.clone(),
            close_when: triggers.close_when.clone(),
            flip_when: triggers.flip_when.clone(),
            overdrive_roe_pct: triggers.overdrive_roe_pct,
            lock_roe_pct: triggers.lock_roe_pct,
            aegis_roe_pct: triggers.aegis_roe_pct,
            tp_roe_pct: triggers.tp_roe_pct,
            sl_roe_pct: triggers.sl_roe_pct,
            min_remaining_sec: triggers.min_remaining_sec,
            cooldown_sec: triggers.cooldown_sec,
            auto_next_round: triggers.auto_next_round,
            indicator_formulas: triggers.indicator_formulas.clone(),
            version: next_version,
            updated_at: Some(now_iso()),
            last_fired_action: previous.last_fired_action.clone(),
            last_fired_at: previous.last_fired_at.clone(),
        };
        user.triggers = Some(stored.clone());
        if let Some(active_id) = active_round_by_user.get(&user_id).copied() {
            if let Some(record) = rounds.get_mut(&active_id) {
                let state_label = if stored.enabled { "ARMED" } else { "DISARMED" };
                let note_suffix = if stored.note.is_empty() {
                    String::new()
                } else {
                    format!(" · {}", truncate_chars(&stored.note, 90))
                };
                append_event(
                    record,
                    &format!(
                        "[{}] TRIGGERS v{} {state_label}{note_suffix}",
                        stored.actor, stored.version
                    ),
                    "warning",
                );
            }
        }
        Ok(stored)
    }

    pub fn clear_triggers(&self, user_id: Uuid, actor: &str) -> ArenaConditionalTriggers {
        let mut guard = self.state.lock();
        let InnerState {
            rounds,
            active_round_by_user,
            users,
        } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let previous = user.triggers().clone();
        let cleared = ArenaConditionalTriggers {
            enabled: false,
            actor: actor.to_string(),
            note: "Cleared by operator".to_string(),
            version: previous.version + 1,
            updated_at: Some(now_iso()),
            ..ArenaConditionalTriggers::default()
        };
        user.triggers = Some(cleared.clone());
        if let Some(active_id) = active_round_by_user.get(&user_id).copied() {
            if let Some(record) = rounds.get_mut(&active_id) {
                append_event(
                    record,
                    &format!("[{actor}] CONDITIONAL TRIGGERS CLEARED"),
                    "info",
                );
            }
        }
        cleared
    }

    pub fn get_recent_attributions(
        &self,
        user_id: Uuid,
        limit: usize,
    ) -> Vec<ArenaRoundAttribution> {
        let guard = self.state.lock();
        let Some(user) = guard.users.get(&user_id) else {
            return Vec::new();
        };
        user.attributions
            .iter()
            .take(limit.max(1))
            .cloned()
            .collect()
    }

    pub fn publish_agent_indicators(
        &self,
        user_id: Uuid,
        values: &[(String, f64)],
        actor: &str,
        meta: Option<&Value>,
        timestamp: Option<String>,
    ) -> Vec<ArenaAgentIndicatorSeries> {
        let now_mono = self.clock.now_secs();
        let ts_iso = timestamp.unwrap_or_else(now_iso);
        let trimmed_actor = actor.trim();
        let clean_actor = if trimmed_actor.is_empty() {
            "CUSTOM AGENT".to_string()
        } else {
            truncate_chars(trimmed_actor, 40)
        };
        let mut guard = self.state.lock();
        let InnerState {
            rounds,
            active_round_by_user,
            users,
        } = &mut *guard;
        let reference_price = active_round_by_user
            .get(&user_id)
            .and_then(|round_id| rounds.get(round_id))
            .map(|record| record.last_price)
            .unwrap_or(0.0);
        let user = users.entry(user_id).or_default();
        user.indicators.retain(|(_, buffer)| {
            now_mono - buffer.updated_mono <= AGENT_INDICATOR_TTL_SECONDS
        });
        for (raw_name, raw_value) in values.iter().take(AGENT_INDICATOR_MAX_SERIES) {
            let name = truncate_chars(raw_name.trim(), 32);
            if name.is_empty() || !raw_value.is_finite() {
                continue;
            }
            let meta_entry = meta
                .and_then(|value| value.as_object())
                .and_then(|object| object.get(raw_name).or_else(|| object.get(&name)));
            let explicit_color = meta_entry
                .and_then(|entry| entry.get("color"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .to_string();
            let explicit_overlay = meta_entry
                .and_then(|entry| entry.get("overlay"))
                .and_then(Value::as_bool);
            let is_overlay = explicit_overlay.unwrap_or_else(|| {
                if reference_price > 0.0 {
                    reference_price * 0.5 <= *raw_value && *raw_value <= reference_price * 1.5
                } else {
                    raw_value.abs() > 100.0
                }
            });
            let valid_color = explicit_color.starts_with('#')
                && matches!(explicit_color.chars().count(), 4 | 7);
            if let Some((_, buffer)) = user.indicators.iter_mut().find(|(key, _)| *key == name) {
                buffer.actor = clean_actor.clone();
                buffer.updated_mono = now_mono;
                buffer.overlay = is_overlay;
                if valid_color {
                    buffer.color = explicit_color;
                }
                let point = ArenaAgentIndicatorPoint {
                    timestamp: ts_iso.clone(),
                    value: py_round(*raw_value, 6),
                };
                if buffer.points.last().map(|last| last.timestamp == ts_iso) == Some(true) {
                    if let Some(last) = buffer.points.last_mut() {
                        *last = point;
                    }
                } else {
                    buffer.points.push(point);
                }
                if buffer.points.len() > AGENT_INDICATOR_MAX_POINTS {
                    let drop_count = buffer.points.len() - AGENT_INDICATOR_MAX_POINTS;
                    buffer.points.drain(0..drop_count);
                }
            } else {
                if user.indicators.len() >= AGENT_INDICATOR_MAX_SERIES {
                    if let Some((oldest_index, _)) = user
                        .indicators
                        .iter()
                        .enumerate()
                        .min_by(|(_, (_, left)), (_, (_, right))| {
                            left.updated_mono
                                .partial_cmp(&right.updated_mono)
                                .unwrap_or(std::cmp::Ordering::Equal)
                        })
                    {
                        user.indicators.remove(oldest_index);
                    }
                }
                let color = if valid_color {
                    explicit_color
                } else {
                    AGENT_INDICATOR_PALETTE
                        [user.indicators.len() % AGENT_INDICATOR_PALETTE.len()]
                    .to_string()
                };
                let point = ArenaAgentIndicatorPoint {
                    timestamp: ts_iso.clone(),
                    value: py_round(*raw_value, 6),
                };
                user.indicators.push((
                    name.clone(),
                    IndicatorBuffer {
                        name,
                        actor: clean_actor.clone(),
                        color,
                        overlay: is_overlay,
                        updated_mono: now_mono,
                        points: vec![point],
                    },
                ));
            }
        }
        build_agent_indicators_locked(&mut user.indicators, now_mono)
    }

    pub fn execute_action(
        &self,
        user_id: Uuid,
        round_id: Uuid,
        action_type: ArenaActionType,
        options: ActionOptions,
    ) -> Result<ArenaRoundSnapshot, ArenaError> {
        let mut guard = self.state.lock();
        let now_mono = self.clock.now_secs();
        let InnerState { rounds, users, .. } = &mut *guard;
        let user = users.entry(user_id).or_default();
        let policy = user.policy().clone();
        if options
            .actor
            .as_deref()
            .map(|value| !value.is_empty() && value.to_uppercase() != "HUMAN")
            .unwrap_or(false)
            && policy.paused
        {
            return Err(ArenaError::AgentPaused);
        }
        let record = rounds
            .get_mut(&round_id)
            .filter(|record| record.user_id == user_id)
            .ok_or(ArenaError::RoundNotFound)?;
        if record.status == ArenaRoundStatus::Running {
            tick_locked(record, user, self.market.as_ref(), now_mono);
        }
        if record.status != ArenaRoundStatus::Running {
            return Err(ArenaError::RoundFinished);
        }
        let price = record.last_price;
        if let (Some(ref_price), Some(max_slippage_bps)) =
            (options.ref_price, options.max_slippage_bps)
        {
            if ref_price > 0.0
                && matches!(action_type, ArenaActionType::Long | ArenaActionType::Short)
            {
                let adverse_diff = if action_type == ArenaActionType::Long {
                    price - ref_price
                } else {
                    ref_price - price
                };
                let adverse_bps = (adverse_diff / ref_price) * 10_000.0;
                if adverse_bps > max_slippage_bps {
                    let actor_label = options
                        .actor
                        .as_deref()
                        .filter(|value| !value.is_empty())
                        .unwrap_or("AGENT");
                    append_event(
                        record,
                        &format!(
                            "[{actor_label} SLIPPAGE GUARD] REJECTED {} ({adverse_bps:.1}bp > {max_slippage_bps:.1}bp)",
                            action_type.as_str()
                        ),
                        "warning",
                    );
                    return Err(ArenaError::SlippageExceeded(format!(
                        "Adverse slippage {adverse_bps:.2} bps exceeded max_slippage_bps {max_slippage_bps:.2}."
                    )));
                }
            }
        }

        let actor_present = options
            .actor
            .as_deref()
            .filter(|value| !value.is_empty())
            .is_some();
        let actor_label = if let Some(actor) = options.actor.as_deref().filter(|v| !v.is_empty()) {
            record.last_actor = actor.to_string();
            record.policy_version_at_entry = policy.policy_version;
            let confidence_text = options
                .confidence
                .map(|value| format!(" {:.0}%", value * 100.0))
                .unwrap_or_default();
            format!("[{actor}{confidence_text}] ")
        } else {
            String::new()
        };
        let reason_sfx = options
            .reason
            .as_deref()
            .filter(|value| !value.is_empty())
            .map(|value| format!(" · {}", truncate_chars(value, 110)))
            .unwrap_or_default();

        match action_type {
            ArenaActionType::Long => {
                enter_direction(
                    record,
                    ArenaPositionSide::Long,
                    price,
                    now_mono,
                    &actor_label,
                    &reason_sfx,
                    1.0,
                );
            }
            ArenaActionType::Short => {
                enter_direction(
                    record,
                    ArenaPositionSide::Short,
                    price,
                    now_mono,
                    &actor_label,
                    &reason_sfx,
                    1.0,
                );
            }
            ArenaActionType::Close => {
                if record.position_side != ArenaPositionSide::Flat {
                    let close_tag = if actor_present {
                        format!("{actor_label}CLOSE")
                    } else {
                        "MANUAL CLOSE".to_string()
                    };
                    let pre_margin = record.initial_margin;
                    let pre_lev = record.base_leverage;
                    let pre_trades = record.trade_count;
                    let pre_mfe = record.mfe_roe_pct;
                    let pre_mae = record.mae_roe_pct;
                    close_position(record, price, now_mono, &close_tag, &reason_sfx);
                    let realized_net = py_round(record.balance - pre_margin, 4);
                    let roe_pct = if pre_margin > 0.0 {
                        py_round((realized_net / pre_margin) * 100.0, 2)
                    } else {
                        0.0
                    };
                    record_attribution_locked(
                        user,
                        AttributionInput {
                            round_number: record.round_number,
                            symbol: record.symbol.clone(),
                            outcome: if realized_net >= 0.0 { "WIN" } else { "LOSS" }.to_string(),
                            end_reason: if actor_present {
                                "AGENT_CLOSE"
                            } else {
                                "MANUAL_CLOSE"
                            }
                            .to_string(),
                            initial_margin: pre_margin,
                            base_leverage: pre_lev,
                            net_pnl: py_round(realized_net, 2),
                            net_roe_pct: roe_pct,
                            mfe_roe_pct: py_round(pre_mfe.max(roe_pct), 2),
                            mae_roe_pct: py_round(pre_mae.min(roe_pct), 2),
                            trade_count: pre_trades,
                            hold_seconds: py_round(record.hold_elapsed_seconds, 1),
                            actor: record.last_actor.clone(),
                            policy_version: record.policy_version_at_entry,
                        },
                    );
                    user.stats.rounds_played += 1;
                    user.stats.cumulative_pnl =
                        py_round(user.stats.cumulative_pnl + realized_net, 2);
                    user.stats.cumulative_fees =
                        py_round(user.stats.cumulative_fees + record.fees_paid, 2);
                    if realized_net >= 0.0 {
                        user.stats.wins += 1;
                        user.stats.win_streak += 1;
                    } else {
                        user.stats.losses += 1;
                        user.stats.win_streak = 0;
                    }
                    record.round_number += 1;
                    record.initial_margin = record.clip_margin;
                    record.target_profit = record.clip_margin;
                    record.balance = record.clip_margin;
                    record.peak_pnl = 0.0;
                    record.mfe_roe_pct = 0.0;
                    record.mae_roe_pct = 0.0;
                    record.fees_paid = 0.0;
                    record.trade_count = 0;
                    record.hold_elapsed_seconds = 0.0;
                    record.position_opened_mono = None;
                    record.overdrive_used = false;
                    record.overdrive_until = 0.0;
                    record.aegis_used = false;
                    record.aegis_until = 0.0;
                    record.flip_used = false;
                    record.lock_used = false;
                    record.trailing_lock_armed = false;
                    record.trailing_peak_pnl = None;
                    record.trailing_floor_pnl = None;
                }
            }
            ArenaActionType::Overdrive => {
                if !record.overdrive_used {
                    record.overdrive_used = true;
                    record.overdrive_until = now_mono + OVERDRIVE_DURATION_SECONDS;
                    if record.position_side != ArenaPositionSide::Flat {
                        let active_span = record
                            .position_opened_mono
                            .map(|opened| (now_mono - opened).max(0.0))
                            .unwrap_or(0.0);
                        record.hold_elapsed_seconds = ((record.hold_elapsed_seconds + active_span)
                            - OVERDRIVE_HOLD_EXTENSION_SECONDS)
                            .max(0.0);
                        if record.position_opened_mono.is_some() {
                            record.position_opened_mono = Some(now_mono);
                        }
                    }
                    let boosted_leverage = (record.base_leverage * 2).min(MAX_EXCHANGE_LEVERAGE);
                    let message = if record.base_leverage < MAX_EXCHANGE_LEVERAGE {
                        format!(
                            "OVERDRIVE SURGE · {boosted_leverage}x UPSIDE BOOST +12s HOLD (10s)"
                        )
                    } else {
                        format!(
                            "OVERDRIVE CRIT · {MAX_EXCHANGE_LEVERAGE}x + 1.5x UPSIDE SURGE +12s (10s)"
                        )
                    };
                    append_event(
                        record,
                        &format!("{actor_label}{message}{reason_sfx}"),
                        "warning",
                    );
                }
            }
            ArenaActionType::Aegis => {
                if !record.aegis_used {
                    record.aegis_used = true;
                    record.aegis_until = now_mono + AEGIS_DURATION_SECONDS;
                    if record.position_side != ArenaPositionSide::Flat
                        && remaining_hold_seconds(record, now_mono) < 12.0
                    {
                        let active_span = record
                            .position_opened_mono
                            .map(|opened| (now_mono - opened).max(0.0))
                            .unwrap_or(0.0);
                        record.hold_elapsed_seconds = ((record.hold_elapsed_seconds + active_span)
                            - AEGIS_HOLD_GRACE_SECONDS)
                            .max(0.0);
                        if record.position_opened_mono.is_some() {
                            record.position_opened_mono = Some(now_mono);
                        }
                    }
                    append_event(
                        record,
                        &format!(
                            "{actor_label}AEGIS BUNKER ACTIVE · -65% DD SHIELD / LIQ IMMUNE (8s){reason_sfx}"
                        ),
                        "cyan",
                    );
                }
            }
            ArenaActionType::Flip => {
                if !record.flip_used {
                    record.flip_used = true;
                    let target = match record.position_side {
                        ArenaPositionSide::Long => ArenaPositionSide::Short,
                        ArenaPositionSide::Short => ArenaPositionSide::Long,
                        ArenaPositionSide::Flat => {
                            if record.last_flow >= 0.0 {
                                ArenaPositionSide::Long
                            } else {
                                ArenaPositionSide::Short
                            }
                        }
                    };
                    record.trailing_lock_armed = false;
                    record.trailing_peak_pnl = None;
                    record.trailing_floor_pnl = None;
                    enter_direction(
                        record,
                        target,
                        price,
                        now_mono,
                        &format!("{actor_label}FLIP 1.2x -> "),
                        &reason_sfx,
                        FLIP_COUNTER_BOOST,
                    );
                }
            }
            ArenaActionType::Lock => {
                if !record.lock_used {
                    record.lock_used = true;
                    record.trailing_lock_armed = true;
                    let current_upnl = compute_unrealized_pnl(record, price, now_mono);
                    record.trailing_peak_pnl = Some(current_upnl.max(0.0));
                    let (_, fee_rate) = resolve_fee_group(&record.symbol);
                    let estimated_round_fee = record.entry_notional * fee_rate * 2.0;
                    let min_lock_floor = (record.initial_margin * 0.015)
                        .max(py_round(estimated_round_fee * 1.25, 4));
                    if current_upnl >= (record.initial_margin * 0.02).max(min_lock_floor) {
                        let floor = min_lock_floor.max(current_upnl * LOCK_INSTANT_FLOOR_FRAC);
                        record.trailing_floor_pnl = Some(floor);
                        append_event(
                            record,
                            &format!(
                                "{actor_label}RATCHET LOCK ARMED · FLOOR +${floor:.2} · TIGHT 25% TRAIL{reason_sfx}"
                            ),
                            "protocol",
                        );
                    } else {
                        record.trailing_floor_pnl = None;
                        append_event(
                            record,
                            &format!(
                                "{actor_label}RATCHET LOCK ARMED · TIGHT 25% TRAIL{reason_sfx}"
                            ),
                            "protocol",
                        );
                    }
                }
            }
        }
        evaluate_settlement(record, user, now_mono);
        Ok(build_snapshot(record, user, now_mono))
    }
}

fn apply_policy_patch(policy: &mut ArenaAgentPolicy, patch: &ArenaPolicyPatch) {
    if let Some(value) = patch.mode {
        policy.mode = value;
    }
    if let Some(value) = patch.paused {
        policy.paused = value;
    }
    if let Some(value) = patch.symbol.as_ref() {
        policy.symbol = value.trim().to_ascii_uppercase();
    }
    if let Some(value) = patch.initial_margin {
        policy.initial_margin = value;
    }
    if let Some(value) = patch.base_leverage {
        policy.base_leverage = value;
    }
    if let Some(value) = patch.directional_bias {
        policy.directional_bias = value;
    }
    if let Some(value) = patch.microfm_threshold {
        policy.microfm_threshold = value;
    }
    if let Some(value) = patch.min_fire_score {
        policy.min_fire_score = value;
    }
    if let Some(value) = patch.smc_zone_gate {
        policy.smc_zone_gate = value;
    }
    if let Some(value) = patch.max_vol_bps {
        policy.max_vol_bps = value;
    }
    if let Some(value) = patch.combo_max_stacks {
        policy.combo_max_stacks = value;
    }
    if let Some(value) = patch.tp_roe_pct {
        policy.tp_roe_pct = value;
    }
    if let Some(value) = patch.sl_roe_pct {
        policy.sl_roe_pct = value;
    }
    if let Some(value) = patch.aegis_roe_pct {
        policy.aegis_roe_pct = value;
    }
    if let Some(value) = patch.lock_arm_roe_pct {
        policy.lock_arm_roe_pct = value;
    }
    if let Some(value) = patch.overdrive_on_bos {
        policy.overdrive_on_bos = value;
    }
    if let Some(value) = patch.flip_on_choch {
        policy.flip_on_choch = value;
    }
    if let Some(value) = patch.auto_next_round {
        policy.auto_next_round = value;
    }
}

fn to_stats(stats: &PlayerStatsRecord) -> ArenaPlayerStats {
    ArenaPlayerStats {
        rounds_played: stats.rounds_played,
        wins: stats.wins,
        losses: stats.losses,
        win_streak: stats.win_streak,
        cumulative_pnl: py_round(stats.cumulative_pnl, 2),
        cumulative_fees: py_round(stats.cumulative_fees, 2),
    }
}

fn append_event(record: &mut RoundRecord, message: &str, tone: &str) {
    record.events.push(ArenaEventItem {
        id: Uuid::new_v4().to_string(),
        timestamp: now_iso(),
        message: message.to_string(),
        tone: tone.to_string(),
    });
    if record.events.len() > 25 {
        let drop_count = record.events.len() - 25;
        record.events.drain(0..drop_count);
    }
}

fn effective_leverage(record: &RoundRecord, now_mono: f64) -> u32 {
    if now_mono < record.overdrive_until {
        (record.base_leverage * 2).min(MAX_EXCHANGE_LEVERAGE)
    } else {
        record.base_leverage.min(MAX_EXCHANGE_LEVERAGE)
    }
}

fn remaining_hold_seconds(record: &RoundRecord, now_mono: f64) -> f64 {
    if let Some(finished) = record.finished_remaining_seconds {
        return finished;
    }
    let active_span = if record.position_side != ArenaPositionSide::Flat {
        record
            .position_opened_mono
            .map(|opened| (now_mono - opened).max(0.0))
            .unwrap_or(0.0)
    } else {
        0.0
    };
    (MAX_HOLD_SECONDS - (record.hold_elapsed_seconds + active_span)).max(0.0)
}

fn compute_unrealized_pnl(record: &RoundRecord, mark_price: f64, now_mono: f64) -> f64 {
    let Some(entry_price) = record.entry_price else {
        return 0.0;
    };
    if record.position_side == ArenaPositionSide::Flat || entry_price <= 0.0 {
        return 0.0;
    }
    let direction = if record.position_side == ArenaPositionSide::Long {
        1.0
    } else {
        -1.0
    };
    let mut pnl = record.entry_notional * (((mark_price - entry_price) / entry_price) * direction);
    if now_mono < record.overdrive_until && pnl > 0.0 {
        let boosted_leverage = (record.base_leverage * 2).min(MAX_EXCHANGE_LEVERAGE);
        let upside_mult = if record.base_leverage < MAX_EXCHANGE_LEVERAGE {
            f64::from(boosted_leverage) / f64::from(record.base_leverage.max(1))
        } else {
            OVERDRIVE_200X_GAIN_MULT
        };
        pnl *= upside_mult;
    }
    if now_mono < record.aegis_until && pnl < 0.0 {
        pnl *= AEGIS_LOSS_MULT;
    }
    pnl
}

fn compute_reference_prices(record: &RoundRecord) -> (Option<f64>, Option<f64>) {
    let Some(entry_price) = record.entry_price else {
        return (None, None);
    };
    if record.position_side == ArenaPositionSide::Flat
        || entry_price <= 0.0
        || record.entry_notional <= 0.0
    {
        return (None, None);
    }
    let direction = if record.position_side == ArenaPositionSide::Long {
        1.0
    } else {
        -1.0
    };
    let liq_price = (entry_price
        * (1.0 + direction * (-record.balance / record.entry_notional)))
        .max(0.01);
    let target_price = (entry_price
        * (1.0
            + direction
                * (((record.initial_margin + record.target_profit) - record.balance)
                    / record.entry_notional)))
        .max(0.01);
    (Some(py_round(liq_price, 4)), Some(py_round(target_price, 4)))
}

fn charge_taker_fee(record: &mut RoundRecord, notional: f64) -> f64 {
    let (_, fee_rate) = resolve_fee_group(&record.symbol);
    let fee = py_round(notional.max(0.0) * fee_rate, 4);
    record.fees_paid = py_round(record.fees_paid + fee, 4);
    fee
}

fn enter_direction(
    record: &mut RoundRecord,
    side: ArenaPositionSide,
    price: f64,
    now_mono: f64,
    prefix: &str,
    suffix: &str,
    notional_mult: f64,
) {
    let leverage = record.base_leverage;
    let displayed_leverage = effective_leverage(record, now_mono);
    let tone = if side == ArenaPositionSide::Long {
        "long"
    } else {
        "short"
    };

    if record.position_side == side
        && record.entry_price.is_some()
        && record.entry_notional > 0.0
    {
        record.hold_elapsed_seconds = 0.0;
        record.position_opened_mono = Some(now_mono);
        if record.position_stacks < MAX_COMBO_STACKS {
            let add_margin = record.clip_margin;
            let add_notional = add_margin.max(0.01) * f64::from(leverage);
            let Some(entry_price) = record.entry_price else {
                return;
            };
            let old_qty = record.entry_notional / entry_price;
            let add_qty = add_notional / price;
            let new_notional = record.entry_notional + add_notional;
            let new_entry = new_notional / (old_qty + add_qty);
            let add_fee = charge_taker_fee(record, add_notional);
            record.initial_margin = py_round(record.initial_margin + add_margin, 2);
            record.target_profit = py_round(record.target_profit + add_margin, 2);
            record.balance = py_round(record.balance + add_margin - add_fee, 4).max(0.0);
            record.entry_notional = new_notional;
            record.entry_price = Some(new_entry);
            record.position_stacks += 1;
            record.trade_count += 1;
            append_event(
                record,
                &format!(
                    "{prefix}COMBO x{} · +${add_margin:.0} {} {leverage}x @ ${} (TOTAL ${:.0} · AVG ${} · FEE -${add_fee:.2}){suffix}",
                    record.position_stacks,
                    side.as_str(),
                    fmt_money(price),
                    record.initial_margin,
                    fmt_money(new_entry),
                ),
                tone,
            );
        } else {
            append_event(
                record,
                &format!("MAX COMBO x{MAX_COMBO_STACKS} · HOLD TIMER RESET 60.0s"),
                tone,
            );
        }
        return;
    }

    if record.position_side != ArenaPositionSide::Flat {
        close_position(record, price, now_mono, "REVERSE", "");
    }
    let open_notional =
        record.balance.max(0.01) * f64::from(leverage) * notional_mult.max(0.1);
    let open_fee = charge_taker_fee(record, open_notional);
    record.balance = (py_round(record.balance - open_fee, 4)).max(0.0);
    record.position_side = side;
    record.position_stacks = 1;
    record.entry_price = Some(price);
    record.entry_notional = open_notional;
    record.hold_elapsed_seconds = 0.0;
    record.position_opened_mono = Some(now_mono);
    record.trade_count += 1;
    if record.trailing_lock_armed {
        record.trailing_peak_pnl = Some(0.0);
    }
    append_event(
        record,
        &format!(
            "{prefix}SNIPED {} {displayed_leverage}x @ ${} (${:.0} · FEE -${open_fee:.2}){suffix}",
            side.as_str(),
            fmt_money(price),
            record.entry_notional
        ),
        tone,
    );
}

fn close_position(
    record: &mut RoundRecord,
    price: f64,
    now_mono: f64,
    reason: &str,
    suffix: &str,
) {
    if record.position_side == ArenaPositionSide::Flat {
        return;
    }
    let upnl = compute_unrealized_pnl(record, price, now_mono);
    let old_side = record.position_side.as_str();
    let exit_notional = match record.entry_price {
        Some(entry) if entry > 0.0 => record.entry_notional * (price / entry),
        _ => record.entry_notional,
    };
    let close_fee = charge_taker_fee(record, exit_notional);
    let net_close = upnl - close_fee;
    record.balance = py_round(record.balance + net_close, 4).max(0.0);
    if let Some(opened) = record.position_opened_mono {
        record.hold_elapsed_seconds += (now_mono - opened).max(0.0);
        record.position_opened_mono = None;
    }
    record.position_side = ArenaPositionSide::Flat;
    record.position_stacks = 0;
    record.entry_price = None;
    record.entry_notional = 0.0;
    record.trailing_lock_armed = false;
    record.trailing_peak_pnl = None;
    record.trailing_floor_pnl = None;
    let sign = if net_close >= 0.0 { "+" } else { "" };
    append_event(
        record,
        &format!(
            "{reason} {old_side} @ ${} · LOCKED {sign}${net_close:.2} (FEE -${close_fee:.2}){suffix}",
            fmt_money(price)
        ),
        if net_close >= 0.0 { "long" } else { "short" },
    );
}

struct AttributionInput {
    round_number: u32,
    symbol: String,
    outcome: String,
    end_reason: String,
    initial_margin: f64,
    base_leverage: u32,
    net_pnl: f64,
    net_roe_pct: f64,
    mfe_roe_pct: f64,
    mae_roe_pct: f64,
    trade_count: u32,
    hold_seconds: f64,
    actor: String,
    policy_version: u32,
}

fn record_attribution_locked(user: &mut UserState, input: AttributionInput) {
    user.attributions.insert(
        0,
        ArenaRoundAttribution {
            round_number: input.round_number,
            symbol: input.symbol,
            outcome: input.outcome,
            end_reason: input.end_reason,
            initial_margin: input.initial_margin,
            base_leverage: input.base_leverage,
            net_pnl: input.net_pnl,
            net_roe_pct: input.net_roe_pct,
            mfe_roe_pct: input.mfe_roe_pct,
            mae_roe_pct: input.mae_roe_pct,
            trade_count: input.trade_count,
            hold_seconds: input.hold_seconds,
            actor: input.actor,
            policy_version: input.policy_version,
            settled_at: now_iso(),
        },
    );
    if user.attributions.len() > 30 {
        user.attributions.truncate(30);
    }
}

fn finalize(
    record: &mut RoundRecord,
    user: &mut UserState,
    status: ArenaRoundStatus,
    reason: ArenaEndReason,
    remaining: f64,
) {
    record.status = status;
    record.end_reason = Some(reason);
    record.finished_remaining_seconds = Some(py_round(remaining, 1));
    let net_pnl = record.balance - record.initial_margin;
    let sign = if net_pnl >= 0.0 { "+" } else { "" };
    append_event(
        record,
        &format!(
            "ROUND #{:02} {} ({}) · NET {sign}${net_pnl:.2}",
            record.round_number,
            status.as_str(),
            reason.as_str()
        ),
        if status == ArenaRoundStatus::Win {
            "long"
        } else {
            "short"
        },
    );
    if record.settled_in_stats {
        return;
    }
    record.settled_in_stats = true;
    let roe_final = if record.initial_margin > 0.0 {
        py_round((net_pnl / record.initial_margin) * 100.0, 2)
    } else {
        0.0
    };
    record_attribution_locked(
        user,
        AttributionInput {
            round_number: record.round_number,
            symbol: record.symbol.clone(),
            outcome: status.as_str().to_string(),
            end_reason: reason.as_str().to_string(),
            initial_margin: record.initial_margin,
            base_leverage: record.base_leverage,
            net_pnl: py_round(net_pnl, 2),
            net_roe_pct: roe_final,
            mfe_roe_pct: py_round(record.mfe_roe_pct.max(roe_final), 2),
            mae_roe_pct: py_round(record.mae_roe_pct.min(roe_final), 2),
            trade_count: record.trade_count,
            hold_seconds: py_round((MAX_HOLD_SECONDS - remaining).max(0.0), 1),
            actor: record.last_actor.clone(),
            policy_version: record.policy_version_at_entry,
        },
    );
    user.stats.rounds_played += 1;
    user.stats.cumulative_pnl = py_round(user.stats.cumulative_pnl + net_pnl, 2);
    user.stats.cumulative_fees = py_round(user.stats.cumulative_fees + record.fees_paid, 2);
    if status == ArenaRoundStatus::Win {
        user.stats.wins += 1;
        user.stats.win_streak += 1;
    } else {
        user.stats.losses += 1;
        user.stats.win_streak = 0;
    }
}

fn evaluate_settlement(record: &mut RoundRecord, user: &mut UserState, now_mono: f64) {
    if record.status != ArenaRoundStatus::Running {
        return;
    }
    let upnl = compute_unrealized_pnl(record, record.last_price, now_mono);
    let equity = record.balance + upnl;
    let net_pnl = equity - record.initial_margin;
    if net_pnl > record.peak_pnl {
        record.peak_pnl = net_pnl;
    }
    if record.position_side != ArenaPositionSide::Flat && record.initial_margin > 0.0 {
        let roe_now = (net_pnl / record.initial_margin) * 100.0;
        if roe_now > record.mfe_roe_pct {
            record.mfe_roe_pct = roe_now;
        }
        if roe_now < record.mae_roe_pct {
            record.mae_roe_pct = roe_now;
        }
    }
    let remaining = remaining_hold_seconds(record, now_mono);
    let aegis_active = now_mono < record.aegis_until;
    let target_equity = record.initial_margin + record.target_profit;
    if equity >= target_equity {
        if record.position_side != ArenaPositionSide::Flat {
            close_position(record, record.last_price, now_mono, "TARGET HIT", "");
        }
        finalize(
            record,
            user,
            ArenaRoundStatus::Win,
            ArenaEndReason::TargetHit,
            remaining,
        );
        return;
    }
    if equity <= 0.0 && !aegis_active {
        if let Some(opened) = record.position_opened_mono {
            record.hold_elapsed_seconds += (now_mono - opened).max(0.0);
            record.position_opened_mono = None;
        }
        record.balance = 0.0;
        record.position_side = ArenaPositionSide::Flat;
        record.entry_price = None;
        record.entry_notional = 0.0;
        finalize(
            record,
            user,
            ArenaRoundStatus::Loss,
            ArenaEndReason::Liquidated,
            remaining,
        );
        return;
    }
    if remaining <= 0.0 {
        if record.position_side != ArenaPositionSide::Flat {
            close_position(record, record.last_price, now_mono, "MAX HOLD 60s", "");
        }
        let outcome = if (record.balance - record.initial_margin) > 0.0 {
            ArenaRoundStatus::Win
        } else {
            ArenaRoundStatus::Loss
        };
        finalize(record, user, outcome, ArenaEndReason::TimeUp, 0.0);
    }
}

fn tick_locked(
    record: &mut RoundRecord,
    user: &mut UserState,
    market: &dyn ArenaMarket,
    now_mono: f64,
) {
    let sample = market.sample(&record.symbol);
    let price = sample.price;
    let flow = sample.flow;
    record.last_price = price;
    record.last_flow = flow;
    record.dimensions = sample.dimensions;
    let now_text = now_iso();
    let latest_candle = market.latest_candle(&record.symbol);
    let tick_sec = now_mono as i64;
    if let Some(candle) = latest_candle {
        let bar_ts_ns = candle.ts_ns;
        let point = ArenaTickPoint::from_candle(&candle);
        if bar_ts_ns.is_some()
            && !record.history.is_empty()
            && record.last_bar_ts_ns == bar_ts_ns
        {
            if let Some(last) = record.history.last_mut() {
                *last = point;
            }
        } else {
            let mut synced_from_recent = false;
            if let (Some(bar_ts), Some(last_ts)) = (bar_ts_ns, record.last_bar_ts_ns) {
                if bar_ts > last_ts {
                    let gap_sec = ((bar_ts - last_ts) / 1_000_000_000).max(1);
                    let fetch_count = if gap_sec > 60 {
                        300
                    } else {
                        (gap_sec + 3).min(300) as usize
                    };
                    let recent = market.recent_candles(&record.symbol, fetch_count);
                    let recent_with_ts: Vec<(i64, ArenaTickPoint)> = recent
                        .iter()
                        .filter_map(|bar| {
                            bar.ts_ns
                                .map(|ts| (ts, ArenaTickPoint::from_candle(bar)))
                        })
                        .collect();
                    if let Some((last_any, _)) = recent_with_ts.last() {
                        if *last_any >= bar_ts {
                            let last_recent_ts = *last_any;
                            if gap_sec > 60 {
                                let skip = recent_with_ts.len().saturating_sub(300);
                                record.history = recent_with_ts
                                    .into_iter()
                                    .skip(skip)
                                    .map(|(_, point)| point)
                                    .collect();
                            } else {
                                for (c_ts, recent_point) in recent_with_ts {
                                    if Some(c_ts) == record.last_bar_ts_ns && !record.history.is_empty() {
                                        if let Some(last) = record.history.last_mut() {
                                            *last = recent_point;
                                        }
                                    } else if c_ts > record.last_bar_ts_ns.unwrap_or(i64::MIN) {
                                        record.history.push(recent_point);
                                    }
                                }
                            }
                            record.last_bar_ts_ns = Some(last_recent_ts);
                            record.last_tick_sec = Some(tick_sec);
                            synced_from_recent = true;
                        }
                    }
                }
            }
            if !synced_from_recent {
                record.history.push(point);
                record.last_bar_ts_ns = bar_ts_ns;
                record.last_tick_sec = Some(tick_sec);
            }
        }
    } else if !record.history.is_empty() && record.last_tick_sec == Some(tick_sec) {
        if let Some(previous) = record.history.last().cloned() {
            if let Some(last) = record.history.last_mut() {
                *last = ArenaTickPoint {
                    price,
                    open: previous.open,
                    high: previous.high.max(price),
                    low: previous.low.min(price),
                    close: price,
                    flow,
                    volume: previous.volume,
                    bid: None,
                    ask: None,
                    bid_qty: None,
                    ask_qty: None,
                    timestamp: previous.timestamp,
                };
            }
        }
    } else {
        let previous_close = record
            .history
            .last()
            .map(|point| point.close)
            .unwrap_or(price);
        record.history.push(ArenaTickPoint {
            price,
            open: previous_close,
            high: previous_close.max(price),
            low: previous_close.min(price),
            close: price,
            flow,
            volume: 0.0,
            bid: None,
            ask: None,
            bid_qty: None,
            ask_qty: None,
            timestamp: now_text,
        });
        record.last_tick_sec = Some(tick_sec);
    }
    if record.history.len() > 300 {
        let drop_count = record.history.len() - 300;
        record.history.drain(0..drop_count);
    }

    if record.trailing_lock_armed && record.position_side != ArenaPositionSide::Flat {
        let upnl = compute_unrealized_pnl(record, price, now_mono);
        let peak = record.trailing_peak_pnl.unwrap_or(0.0).max(upnl);
        record.trailing_peak_pnl = Some(peak);
        let min_profit = record.initial_margin * TRAILING_MIN_PROFIT_RATIO;
        let dynamic_pullback = (record.initial_margin * TRAILING_PULLBACK_MAX_RATIO).min(
            (record.initial_margin * TRAILING_PULLBACK_MIN_RATIO)
                .max(peak * TRAILING_PEAK_GIVEBACK_FRAC),
        );
        let floor_hit = record
            .trailing_floor_pnl
            .map(|floor| upnl <= floor)
            .unwrap_or(false);
        let ratchet_hit = peak >= min_profit && (peak - upnl) >= dynamic_pullback;
        if floor_hit || ratchet_hit {
            close_position(record, price, now_mono, "RATCHET LOCK", "");
        }
    }
    evaluate_settlement(record, user, now_mono);
}

fn build_agent_indicators_locked(
    indicators: &mut Vec<(String, IndicatorBuffer)>,
    now_mono: f64,
) -> Vec<ArenaAgentIndicatorSeries> {
    let mut out = Vec::new();
    let mut index = 0;
    while index < indicators.len() {
        let expired = now_mono - indicators[index].1.updated_mono > AGENT_INDICATOR_TTL_SECONDS
            || indicators[index].1.points.is_empty();
        if expired {
            indicators.remove(index);
            continue;
        }
        let buffer = &indicators[index].1;
        let latest = buffer
            .points
            .last()
            .map(|point| point.value)
            .unwrap_or(buffer.points[0].value);
        out.push(ArenaAgentIndicatorSeries {
            name: buffer.name.clone(),
            actor: buffer.actor.clone(),
            color: buffer.color.clone(),
            overlay: buffer.overlay,
            latest,
            points: buffer.points.clone(),
        });
        index += 1;
    }
    out
}

fn build_skills(record: &RoundRecord, now_mono: f64) -> Vec<ArenaSkillSnapshot> {
    let overdrive_remaining = (record.overdrive_until - now_mono).max(0.0);
    let aegis_remaining = (record.aegis_until - now_mono).max(0.0);
    let boosted_leverage = (record.base_leverage * 2).min(MAX_EXCHANGE_LEVERAGE);
    let overdrive_name = if record.base_leverage < MAX_EXCHANGE_LEVERAGE {
        format!("OVERDRIVE // {boosted_leverage}x")
    } else {
        format!("OVERDRIVE // {MAX_EXCHANGE_LEVERAGE}x CRIT")
    };
    let overdrive_description = if record.base_leverage < MAX_EXCHANGE_LEVERAGE {
        format!("10s · {boosted_leverage}x SURGE +12s")
    } else {
        "10s · 1.5x SURGE +12s".to_string()
    };
    let overdrive_status = if overdrive_remaining > 0.0 {
        ArenaSkillState::Active
    } else if record.overdrive_used {
        ArenaSkillState::Used
    } else {
        ArenaSkillState::Ready
    };
    let aegis_status = if aegis_remaining > 0.0 {
        ArenaSkillState::Active
    } else if record.aegis_used {
        ArenaSkillState::Used
    } else {
        ArenaSkillState::Ready
    };
    let flip_status = if record.flip_used {
        ArenaSkillState::Used
    } else {
        ArenaSkillState::Ready
    };
    let lock_status = if record.trailing_lock_armed {
        ArenaSkillState::Active
    } else if record.lock_used {
        ArenaSkillState::Used
    } else {
        ArenaSkillState::Ready
    };
    vec![
        ArenaSkillSnapshot {
            code: "OVERDRIVE".to_string(),
            name: overdrive_name,
            hotkey: "1".to_string(),
            description: overdrive_description,
            status: overdrive_status,
            remaining_seconds: py_round(overdrive_remaining, 1),
        },
        ArenaSkillSnapshot {
            code: "AEGIS".to_string(),
            name: "AEGIS // BUNKER".to_string(),
            hotkey: "2".to_string(),
            description: "8s · -65% DD · NO LIQ".to_string(),
            status: aegis_status,
            remaining_seconds: py_round(aegis_remaining, 1),
        },
        ArenaSkillSnapshot {
            code: "FLIP".to_string(),
            name: "FLIP // PIVOT".to_string(),
            hotkey: "3".to_string(),
            description: "1.2x STOP & REVERSE".to_string(),
            status: flip_status,
            remaining_seconds: 0.0,
        },
        ArenaSkillSnapshot {
            code: "LOCK".to_string(),
            name: "LOCK // RATCHET".to_string(),
            hotkey: "4".to_string(),
            description: "45% FLOOR · 3% TRAIL".to_string(),
            status: lock_status,
            remaining_seconds: 0.0,
        },
    ]
}

fn build_snapshot(record: &RoundRecord, user: &mut UserState, now_mono: f64) -> ArenaRoundSnapshot {
    let upnl = if record.status == ArenaRoundStatus::Running {
        compute_unrealized_pnl(record, record.last_price, now_mono)
    } else {
        0.0
    };
    let equity = (record.balance + upnl).max(0.0);
    let net_pnl = equity - record.initial_margin;
    let remaining = remaining_hold_seconds(record, now_mono);
    let timer_active =
        record.status == ArenaRoundStatus::Running && record.position_side != ArenaPositionSide::Flat;
    let (liquidation_price, target_price) = compute_reference_prices(record);
    let (fee_group, taker_fee_rate) = resolve_fee_group(&record.symbol);
    ArenaRoundSnapshot {
        round_id: record.round_id,
        round_number: record.round_number,
        symbol: record.symbol.clone(),
        status: record.status,
        end_reason: record.end_reason,
        initial_margin: record.initial_margin,
        target_profit: record.target_profit,
        base_leverage: record.base_leverage,
        effective_leverage: effective_leverage(record, now_mono),
        duration_seconds: MAX_HOLD_SECONDS,
        remaining_seconds: py_round(remaining, 1),
        timer_active,
        balance: py_round(record.balance, 2),
        unrealized_pnl: py_round(upnl, 2),
        equity: py_round(equity, 2),
        net_pnl: py_round(net_pnl, 2),
        peak_pnl: py_round(record.peak_pnl, 2),
        fee_group: fee_group.to_string(),
        taker_fee_rate,
        fees_paid: py_round(record.fees_paid, 2),
        trade_count: record.trade_count,
        position_side: record.position_side,
        position_stacks: record.position_stacks,
        entry_price: record.entry_price.map(|value| py_round(value, 4)),
        liquidation_price,
        target_price,
        mark_price: py_round(record.last_price, 4),
        flow: py_round(record.last_flow, 4),
        market_dimensions: record.dimensions.clone(),
        trailing_lock_armed: record.trailing_lock_armed,
        trailing_peak_pnl: record.trailing_peak_pnl.map(|value| py_round(value, 2)),
        skills: build_skills(record, now_mono),
        history: record.history.clone(),
        events: record.events.iter().rev().cloned().collect(),
        stats: to_stats(&user.stats),
        agent_indicators: build_agent_indicators_locked(&mut user.indicators, now_mono),
    }
}
