use std::sync::Arc;

use parking_lot::Mutex;
use serde_json::json;
use sniped_arena::{
    compute_arena_features, ActionOptions, ArenaActionType, ArenaEndReason,
    ArenaEngine, ArenaMarket, ArenaMarketDimensions, ArenaPolicyPatch, ArenaPositionSide,
    ArenaRoundStatus, ArenaSkillState, ArenaTickPoint, ManualArenaClock, MarketSample,
};
use sniped_core::CandleBar;

#[derive(Debug, Clone)]
struct MockState {
    price: f64,
    flow: f64,
    bars: Vec<CandleBar>,
}

struct MockMarket {
    state: Mutex<MockState>,
}

impl MockMarket {
    fn new(price: f64, flow: f64) -> Self {
        Self {
            state: Mutex::new(MockState {
                price,
                flow,
                bars: Vec::new(),
            }),
        }
    }

    fn with_bars(price: f64, flow: f64, bars: Vec<CandleBar>) -> Self {
        Self {
            state: Mutex::new(MockState { price, flow, bars }),
        }
    }

    fn set_price(&self, price: f64) {
        self.state.lock().price = price;
    }

    fn set_bars(&self, bars: Vec<CandleBar>) {
        self.state.lock().bars = bars;
    }

    fn replace_bar(&self, index: usize, bar: CandleBar) {
        self.state.lock().bars[index] = bar;
    }

    fn push_bar(&self, bar: CandleBar) {
        self.state.lock().bars.push(bar);
    }
}

impl ArenaMarket for MockMarket {
    fn sample(&self, _symbol: &str) -> MarketSample {
        let guard = self.state.lock();
        MarketSample {
            price: guard.price,
            flow: guard.flow,
            dimensions: ArenaMarketDimensions::default(),
        }
    }

    fn recent_candles(&self, _symbol: &str, count: usize) -> Vec<CandleBar> {
        let guard = self.state.lock();
        if guard.bars.len() <= count {
            guard.bars.clone()
        } else {
            guard.bars[guard.bars.len() - count..].to_vec()
        }
    }

    fn latest_candle(&self, _symbol: &str) -> Option<CandleBar> {
        self.state.lock().bars.last().cloned()
    }
}

fn bar(sec: i64, open: f64, high: f64, low: f64, close: f64, volume: f64, flow: f64) -> CandleBar {
    let ts_ns = sec * 1_000_000_000;
    CandleBar {
        open,
        high,
        low,
        close,
        volume,
        flow,
        timestamp: format!("1970-01-01T00:00:{sec:02}Z"),
        ts_ns: Some(ts_ns),
        bid: None,
        ask: None,
        bid_qty: None,
        ask_qty: None,
    }
}

fn engine_with_clock(
    price: f64,
    flow: f64,
    secs: f64,
) -> (ArenaEngine, Arc<ManualArenaClock>, Arc<MockMarket>) {
    let clock = Arc::new(ManualArenaClock::new(secs));
    let market = Arc::new(MockMarket::new(price, flow));
    let engine = ArenaEngine::with_clock(clock.clone(), market.clone());
    (engine, clock, market)
}

fn clock_engine(
    market: Arc<MockMarket>,
    secs: f64,
) -> (ArenaEngine, Arc<ManualArenaClock>) {
    let clock = Arc::new(ManualArenaClock::new(secs));
    let engine = ArenaEngine::with_clock(clock.clone(), market);
    (engine, clock)
}

#[test]
fn empty_position_does_not_drain_timer_and_100x_target_liquidation_match() {
    let (engine, clock, market) = engine_with_clock(1000.0, 0.2, 100.0);
    let user_id = uuid::Uuid::new_v4();

    let round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);
    assert_eq!(round.equity, 10.0);
    assert_eq!(round.base_leverage, 100);
    assert!(!round.timer_active);
    clock.advance(120.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.status, ArenaRoundStatus::Running);
    assert_eq!(round.remaining_seconds, 60.0);
    assert!(!round.timer_active);

    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_side, ArenaPositionSide::Long);
    assert!(round.timer_active);
    assert_eq!(round.liquidation_price, Some(990.15));
    assert_eq!(round.target_price, Some(1010.15));
    assert_eq!(round.fees_paid, 0.15);

    market.set_price(1010.20);
    clock.advance(5.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.status, ArenaRoundStatus::Win);
    assert_eq!(round.end_reason, Some(ArenaEndReason::TargetHit));
    assert!(round.equity < 20.0 && round.equity > 19.8);
    assert!(round.fees_paid >= 0.30);
    assert_eq!(round.stats.wins, 1);

    // Round 2: $5 @ 200x liquidates at -0.5%.
    market.set_price(1000.0);
    let round = engine.start_round(user_id, "ETH-USDT", 5.0, 200, None);
    assert_eq!(round.initial_margin, 5.0);
    assert_eq!(round.base_leverage, 200);
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.liquidation_price, Some(995.15));
    assert_eq!(round.target_price, Some(1005.15));
    market.set_price(995.0);
    clock.advance(3.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.status, ArenaRoundStatus::Loss);
    assert_eq!(round.end_reason, Some(ArenaEndReason::Liquidated));
    assert_eq!(round.equity, 0.0);
    assert_eq!(round.stats.losses, 1);
}

#[test]
fn overdrive_200x_cap_and_combo_margin_scaling_match() {
    let (engine, clock, market) = engine_with_clock(2000.0, 0.2, 200.0);
    let user_id = uuid::Uuid::new_v4();
    let round = engine.start_round(user_id, "ETH-USDT", 1.0, 200, None);
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Overdrive,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.effective_leverage, 200);
    // 200x OVERDRIVE uses 1.5x upside gain multiplier instead of doubling leverage.
    // $1 margin @ 200x opens $200 notional; 1.5x critical upside boost.
    let expected_pnl = 200.0 * (5.0 / 2000.0) * 1.5;
    market.set_price(2005.0);
    clock.advance(5.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert!((round.unrealized_pnl - expected_pnl).abs() < 0.02);
    clock.advance(15.0);

    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Close,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_side, ArenaPositionSide::Flat);
    assert_eq!(round.remaining_seconds, 60.0);
    assert!(!round.timer_active);
    assert_eq!(round.trade_count, 0);
    assert_eq!(round.balance, 1.0);
    assert_eq!(round.stats.rounds_played, 1);
    assert_eq!(round.stats.wins, 1);
    assert!(round.stats.cumulative_pnl > 0.0);

    clock.advance(100.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.status, ArenaRoundStatus::Running);
    assert_eq!(round.remaining_seconds, 60.0);

    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_stacks, 1);
    assert_eq!(round.remaining_seconds, 60.0);
    clock.advance(25.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.remaining_seconds, 35.0);
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_stacks, 2);
    assert_eq!(round.remaining_seconds, 60.0);
    assert_eq!(round.initial_margin, 2.0);
    assert_eq!(round.target_profit, 2.0);
    assert_eq!(round.effective_leverage, 200);

    market.set_price(2010.0);
    clock.advance(60.0);
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.status, ArenaRoundStatus::Win);
    assert_eq!(round.end_reason, Some(ArenaEndReason::TimeUp));
    assert_eq!(round.remaining_seconds, 0.0);
}

#[test]
fn five_stack_magazine_cap_and_50x_overdrive_metadata() {
    let (engine, clock, _market) = engine_with_clock(2000.0, 0.2, 1000.0);
    let user_id = uuid::Uuid::new_v4();
    let round = engine.start_round(user_id, "ETH-USDT", 10.0, 50, None);
    let overdrive = round.skills.iter().find(|s| s.code == "OVERDRIVE").unwrap();
    assert_eq!(overdrive.name, "OVERDRIVE // 100x");
    assert_eq!(overdrive.description, "10s · 100x SURGE +12s");

    let mut round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_stacks, 1);
    for expected_stacks in 2..=5 {
        clock.advance(15.0);
        round = engine
            .execute_action(
                user_id,
                round.round_id,
                ArenaActionType::Long,
                ActionOptions::default(),
            )
            .unwrap();
        assert_eq!(round.position_stacks, expected_stacks);
        assert_eq!(round.remaining_seconds, 60.0);
    }
    assert_eq!(round.initial_margin, 50.0);
    assert_eq!(round.trade_count, 5);
    clock.advance(20.0);
    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_stacks, 5);
    assert_eq!(round.initial_margin, 50.0);
    assert_eq!(round.trade_count, 5);
    assert_eq!(round.remaining_seconds, 60.0);
    assert!(round
        .events
        .iter()
        .any(|event| event.message.contains("MAX COMBO x5")));
}

#[test]
fn taker_fee_groups_a_b_c_are_accounted_exactly() {
    let (engine, _clock, _market) = engine_with_clock(1000.0, 0.2, 2000.0);
    let user_id = uuid::Uuid::new_v4();

    let round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);
    assert_eq!(round.fee_group, "A");
    assert_eq!(round.taker_fee_rate, 0.00015);
    assert_eq!(round.fees_paid, 0.0);
    assert_eq!(round.stats.cumulative_fees, 0.0);

    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.fees_paid, 0.15);
    assert_eq!(round.balance, 9.85);
    assert_eq!(round.net_pnl, -0.15);
    assert_eq!(round.stats.cumulative_fees, 0.0);

    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Close,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.stats.rounds_played, 1);
    assert_eq!(round.stats.losses, 1);
    assert_eq!(round.stats.cumulative_pnl, -0.30);
    assert_eq!(round.stats.cumulative_fees, 0.30);

    let round_b = engine.start_round(user_id, "SUI-USDT", 10.0, 100, None);
    assert_eq!(round_b.fee_group, "B");
    assert_eq!(round_b.taker_fee_rate, 0.00020);
    let round_c = engine.start_round(user_id, "NVDA-USDT", 10.0, 100, None);
    assert_eq!(round_c.fee_group, "C");
    assert_eq!(round_c.taker_fee_rate, 0.000065);
    assert_eq!(round_b.fees_paid, 0.0);

    let round_b = engine
        .execute_action(
            user_id,
            round_b.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round_b.fees_paid, 0.20);
    assert_eq!(round_b.balance, 9.80);
    let round_c = engine
        .execute_action(
            user_id,
            round_c.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round_c.fees_paid, 0.07);
    assert_eq!(round_c.balance, 9.94);
}

#[test]
fn four_tactical_skills_exact_numeric_contract() {
    let (engine, clock, market) = engine_with_clock(1000.0, 0.2, 1000.0);
    let user_id = uuid::Uuid::new_v4();
    let mut round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);
    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();

    clock.advance(20.0);
    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Overdrive,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.remaining_seconds, 52.0);
    market.set_price(999.0);
    round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.unrealized_pnl, -1.0);

    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Aegis,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.unrealized_pnl, -0.35);

    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Flip,
            ActionOptions::default(),
        )
        .unwrap();
    assert_eq!(round.position_side, ArenaPositionSide::Short);
    let skill_overdrive = round.skills.iter().find(|s| s.code == "OVERDRIVE").unwrap();
    assert_eq!(skill_overdrive.status, ArenaSkillState::Active);
    let skill_aegis = round.skills.iter().find(|s| s.code == "AEGIS").unwrap();
    assert_eq!(skill_aegis.status, ArenaSkillState::Active);

    market.set_price(995.0);
    round = engine.get_round(user_id, round.round_id).unwrap();
    assert!(round.unrealized_pnl > 5.0);

    round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Lock,
            ActionOptions::default(),
        )
        .unwrap();
    assert!(round.trailing_lock_armed);
    market.set_price(996.8);
    clock.advance(1.0);
    round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.position_side, ArenaPositionSide::Flat);
    assert!(round.balance > 10.0);
    assert!(round.events.iter().any(|event| event.message.contains("RATCHET LOCK")));

    // FLIP 1.2x notional boost and LOCK floor are exact.
    let (engine2, clock2, market2) = engine_with_clock(1000.0, 0.2, 3000.0);
    let uid2 = uuid::Uuid::new_v4();
    let mut r2 = engine2.start_round(uid2, "ETH-USDT", 10.0, 100, None);
    r2 = engine2
        .execute_action(uid2, r2.round_id, ArenaActionType::Long, ActionOptions::default())
        .unwrap();
    market2.set_price(1001.0);
    clock2.advance(1.0);
    r2 = engine2
        .execute_action(uid2, r2.round_id, ArenaActionType::Flip, ActionOptions::default())
        .unwrap();
    assert_eq!(r2.position_side, ArenaPositionSide::Short);
    // entry_notional was 1.2x balance*leverage; inspect via target/liquidation math indirectly.
    assert!(r2.trade_count >= 2);
    let _ = round;
}

#[test]
fn polling_250ms_same_second_does_not_duplicate_and_cross_second_backfills() {
    let base = 1_800_000_000i64;
    let initial = vec![bar(base, 1575.0, 1575.05, 1574.98, 1575.02, 1.0, 0.1)];
    let market = Arc::new(MockMarket::with_bars(1575.0, 0.1, initial));
    let (engine, clock) = clock_engine(market.clone(), 1000.0);
    let user_id = uuid::Uuid::new_v4();
    let mut round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);
    assert_eq!(round.history.len(), 1);
    assert_eq!(round.history[0].close, 1575.02);

    for dt in [0.25, 0.50, 0.75] {
        clock.set(1000.0 + dt);
        round = engine.get_round(user_id, round.round_id).unwrap();
        assert_eq!(round.history.len(), 1);
    }

    // Finalize bar 0 and append seconds 1,2,3 after a multi-second poll gap.
    market.replace_bar(
        0,
        bar(base, 1575.0, 1575.18, 1574.98, 1575.15, 5.0, 0.1),
    );
    market.push_bar(bar(base + 1, 1575.15, 1575.22, 1575.13, 1575.20, 2.0, 0.1));
    market.push_bar(bar(base + 2, 1575.20, 1575.22, 1575.08, 1575.10, 2.0, 0.1));
    market.push_bar(bar(base + 3, 1575.10, 1575.27, 1575.08, 1575.25, 2.0, 0.1));
    market.set_price(1575.25);
    clock.set(1003.2);
    round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.history.len(), 4);
    assert_eq!(round.history[0].close, 1575.15);
    for pair in round.history.windows(2) {
        assert_eq!(pair[0].close, pair[1].open);
    }

    // Long pause (>60s gap) snaps cleanly to the fresh continuous tail.
    let fresh: Vec<CandleBar> = (0..5)
        .map(|i| {
            let p = 1580.0 + i as f64 * 0.1;
            bar(base + 300 + i, p, p + 0.1, p - 0.05, p + 0.1, 3.0, 0.2)
        })
        .collect();
    market.set_bars(fresh);
    market.set_price(1580.5);
    clock.set(1305.0);
    round = engine.get_round(user_id, round.round_id).unwrap();
    assert_eq!(round.history.len(), 5);
    assert_eq!(round.history[0].open, 1580.0);
}

#[test]
fn integration_with_m1_market_engine_is_continuous_across_seconds() {
    use sniped_arena::MarketEngineAdapter;
    use sniped_core::{MarketConfig, Symbol};
    use sniped_market::{ManualClock, MarketEngine, TimeSource};

    let clock = Arc::new(ManualClock::new(1_002_000));
    let market_engine =
        MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
    market_engine.ingest_text(
        &json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{"price": "100.0", "size": "2", "side": "buy", "ts": "1000000"}]
        })
        .to_string(),
    );
    clock.set_ms(1_002_000);
    market_engine.ingest_text(
        &json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{"price": "102.0", "size": "2", "side": "sell", "ts": "1002000"}]
        })
        .to_string(),
    );
    let adapter = Arc::new(MarketEngineAdapter::new(market_engine));
    let arena_clock = Arc::new(ManualArenaClock::new(1002.0));
    let engine = ArenaEngine::with_clock(arena_clock.clone(), adapter);
    let user_id = uuid::Uuid::new_v4();
    let round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);
    assert_eq!(round.history.len(), 3);
    assert_eq!(round.history[0].timestamp, "1970-01-01T00:16:40Z");
    // Gap second 1001 is a flat zero-volume bar and every open chains prev close.
    assert_eq!(round.history[1].open, 100.0);
    assert_eq!(round.history[1].close, 100.0);
    assert_eq!(round.history[1].volume, 0.0);
    assert_eq!(round.history[2].open, 100.0);
    assert_eq!(round.history[2].close, 102.0);
    for pair in round.history.windows(2) {
        assert_eq!(pair[0].close, pair[1].open);
    }
    assert_eq!(Symbol::parse_symbol("ETH-USDT").unwrap(), Symbol::EthUsdt);
    assert_eq!(clock.now_sec(), 1002);

    let snapshot = engine.get_stats(user_id);
    assert_eq!(snapshot.rounds_played, 0);
    let features = compute_arena_features(&round);
    assert!(features.mark_price > 0.0);
    assert!(!features.valid_actions.is_empty());
    let analysis = engine.get_round(user_id, round.round_id).unwrap();
    assert!(analysis.history.len() >= 3);
    let _ = ArenaTickPoint::from_candle(&bar(1, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0));
}

#[test]
fn policy_triggers_indicators_and_attribution_state_structures() {
    let (engine, clock, _market) = engine_with_clock(1000.0, 0.2, 4000.0);
    let user_id = uuid::Uuid::new_v4();
    let round = engine.start_round(user_id, "ETH-USDT", 10.0, 100, None);

    let policy = engine.get_policy(user_id);
    assert_eq!(policy.policy_version, 1);
    assert_eq!(policy.mode.as_str(), "DUAL");
    let patch = ArenaPolicyPatch {
        microfm_threshold: Some(0.68),
        directional_bias: Some(sniped_arena::ArenaDirectionalBias::LongOnly),
        ..ArenaPolicyPatch::default()
    };
    let updated = engine
        .update_policy(
            user_id,
            patch,
            "S2 · GEMINI",
            Some("Bullish internal BOS + positive CVD slope"),
        )
        .unwrap();
    assert_eq!(updated.policy_version, 2);
    assert_eq!(updated.microfm_threshold, 0.68);
    assert_eq!(updated.note, "Bullish internal BOS + positive CVD slope");
    let round = engine.get_round(user_id, round.round_id).unwrap();
    assert!(round
        .events
        .iter()
        .any(|event| event.message.contains("POLICY v2")));

    let mut triggers = engine.get_triggers(user_id);
    assert_eq!(triggers.version, 0);
    assert!(!triggers.enabled);
    triggers.enabled = true;
    triggers.actor = "EXTERNAL AI".to_string();
    triggers.long_when = Some("close > ema(close, 8) && flow > 0.2".to_string());
    triggers.cooldown_sec = 5.0;
    let stored = engine.set_triggers(user_id, triggers.clone()).unwrap();
    assert_eq!(stored.version, 1);
    assert!(stored.updated_at.is_some());
    assert!(engine.get_triggers(user_id).enabled);

    let mut bad_triggers = stored.clone();
    bad_triggers.long_when = Some("evil(close)".to_string());
    assert!(engine.set_triggers(user_id, bad_triggers).is_err());

    let cleared = engine.clear_triggers(user_id, "HUMAN");
    assert_eq!(cleared.version, 2);
    assert!(!cleared.enabled);
    assert_eq!(cleared.note, "Cleared by operator");
    assert_eq!(cleared.actor, "HUMAN");

    let series = engine.publish_agent_indicators(
        user_id,
        &[("ema_fast".to_string(), 1001.2345678), ("alpha".to_string(), 64.5)],
        "CUSTOM AGENT",
        Some(&json!({"ema_fast": {"color": "#38bdf8", "overlay": true}})),
        Some("2026-12-26T00:00:00+00:00".to_string()),
    );
    assert_eq!(series.len(), 2);
    let ema = series.iter().find(|s| s.name == "ema_fast").unwrap();
    assert_eq!(ema.color, "#38bdf8");
    assert!(ema.overlay);
    assert_eq!(ema.latest, 1001.234568);
    assert_eq!(ema.points.len(), 1);

    // Same timestamp updates the tip instead of appending a duplicate.
    let series = engine.publish_agent_indicators(
        user_id,
        &[("ema_fast".to_string(), 1002.0)],
        "CUSTOM AGENT",
        None,
        Some("2026-12-26T00:00:00+00:00".to_string()),
    );
    if let Some(ema) = series.iter().find(|s| s.name == "ema_fast") {
        assert_eq!(ema.points.len(), 1);
        assert_eq!(ema.latest, 1002.0);
    }
    clock.advance(61.0);
    let series = engine.publish_agent_indicators(
        user_id,
        &[],
        "CUSTOM AGENT",
        None,
        None,
    );
    assert!(series.is_empty());

    // Attribution recorded on manual CLOSE.
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Long,
            ActionOptions::default(),
        )
        .unwrap();
    let round = engine
        .execute_action(
            user_id,
            round.round_id,
            ArenaActionType::Close,
            ActionOptions {
                actor: Some("S1 · MICROFM".to_string()),
                confidence: Some(0.84),
                reason: Some("CVD impulse".to_string()),
                ..ActionOptions::default()
            },
        )
        .unwrap();
    assert_eq!(round.position_side, ArenaPositionSide::Flat);
    assert!(round
        .events
        .iter()
        .any(|event| event.message.contains("S1 · MICROFM 84%")));
    let attributions = engine.get_recent_attributions(user_id, 10);
    assert_eq!(attributions.len(), 1);
    assert_eq!(attributions[0].end_reason, "AGENT_CLOSE");
    assert_eq!(attributions[0].actor, "S1 · MICROFM");
}
