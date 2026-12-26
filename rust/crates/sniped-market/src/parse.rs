//! Bitget V2 public WebSocket frame parsing.

use serde_json::Value;

/// Parsed normalized market events from one WebSocket frame.
#[derive(Debug, Clone, PartialEq)]
pub enum WsEvent {
    Ticker {
        inst_id: String,
        last_price: f64,
        bid: Option<f64>,
        ask: Option<f64>,
        bid_qty: Option<f64>,
        ask_qty: Option<f64>,
        ts_ms: i64,
        volume: f64,
    },
    Books1 {
        inst_id: String,
        action: String,
        bid: Option<f64>,
        ask: Option<f64>,
        bid_qty: Option<f64>,
        ask_qty: Option<f64>,
        ts_ms: i64,
    },
    Trade(TradeRow),
}

/// Normalized trade/fill row shared by WS trade pushes and REST fills.
#[derive(Debug, Clone, PartialEq)]
pub struct TradeRow {
    pub inst_id: String,
    pub price: f64,
    pub size: f64,
    pub side: String,
    pub ts_ms: i64,
}

impl TradeRow {
    pub fn is_buy(&self) -> bool {
        !self.side.trim().eq_ignore_ascii_case("sell")
    }
}

/// Parse a text/number JSON value as `f64`.
pub fn value_as_f64(value: &Value) -> Option<f64> {
    match value {
        Value::Number(number) => number.as_f64(),
        Value::String(text) => text.trim().parse::<f64>().ok(),
        _ => None,
    }
    .filter(|parsed| parsed.is_finite())
}

/// Parse a text/number JSON value as `i64` (accepts integer strings/floats).
pub fn value_as_i64(value: &Value) -> Option<i64> {
    match value {
        Value::Number(number) => number
            .as_i64()
            .or_else(|| number.as_f64().map(|float| float as i64)),
        Value::String(text) => text
            .trim()
            .parse::<i64>()
            .ok()
            .or_else(|| text.trim().parse::<f64>().ok().map(|float| float as i64)),
        _ => None,
    }
}

fn pick_f64(row: &Value, keys: &[&str]) -> Option<f64> {
    for key in keys {
        if let Some(value) = row.get(*key) {
            if !value.is_null() {
                if let Some(parsed) = value_as_f64(value) {
                    return Some(parsed);
                }
            }
        }
    }
    None
}

fn pick_str(row: &Value, key: &str) -> Option<String> {
    row.get(key).and_then(Value::as_str).map(str::to_string)
}

fn first_level(levels: Option<&Value>) -> (Option<f64>, Option<f64>) {
    let Some(levels) = levels.and_then(Value::as_array) else {
        return (None, None);
    };
    let Some(top) = levels.first().and_then(Value::as_array) else {
        return (None, None);
    };
    if top.len() < 2 {
        return (None, None);
    }
    (value_as_f64(&top[0]), value_as_f64(&top[1]))
}

/// Parse one decoded Bitget V2 public WebSocket JSON frame.
pub fn parse_frame(payload: &Value) -> Vec<WsEvent> {
    let Some(obj) = payload.as_object() else {
        return Vec::new();
    };
    let Some(arg) = obj.get("arg").and_then(Value::as_object) else {
        return Vec::new();
    };
    let Some(rows) = obj.get("data").and_then(Value::as_array) else {
        return Vec::new();
    };
    if rows.is_empty() {
        return Vec::new();
    }
    let channel = arg
        .get("channel")
        .and_then(Value::as_str)
        .unwrap_or_default();
    let arg_inst_id = arg
        .get("instId")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_ascii_uppercase();

    let mut events = Vec::new();
    match channel {
        "ticker" => {
            for row in rows {
                let inst_id = pick_str(row, "instId")
                    .map(|value| value.trim().to_ascii_uppercase())
                    .filter(|value| !value.is_empty())
                    .unwrap_or_else(|| arg_inst_id.clone());
                if inst_id.is_empty() {
                    continue;
                }
                let Some(price) = pick_f64(row, &["lastPr"]) else {
                    continue;
                };
                let Some(ts_ms) = row.get("ts").and_then(value_as_i64) else {
                    continue;
                };
                if price <= 0.0 || ts_ms <= 0 {
                    continue;
                }
                let bid = pick_f64(row, &["bidPr", "bid", "bidPrice", "bestBid"]);
                let ask = pick_f64(row, &["askPr", "ask", "askPrice", "bestAsk"]);
                let bid_qty = pick_f64(row, &["bidSz", "bidQty", "bidSize", "bid_qty"]);
                let ask_qty = pick_f64(row, &["askSz", "askQty", "askSize", "ask_qty"]);
                let volume = pick_f64(row, &["baseVolume"]).unwrap_or(0.0);
                events.push(WsEvent::Ticker {
                    inst_id,
                    last_price: price,
                    bid,
                    ask,
                    bid_qty,
                    ask_qty,
                    ts_ms,
                    volume,
                });
            }
        }
        "books1" | "books" => {
            let action = obj
                .get("action")
                .and_then(Value::as_str)
                .unwrap_or("snapshot")
                .trim()
                .to_ascii_lowercase();
            for row in rows {
                let inst_id = pick_str(row, "instId")
                    .map(|value| value.trim().to_ascii_uppercase())
                    .filter(|value| !value.is_empty())
                    .unwrap_or_else(|| arg_inst_id.clone());
                if inst_id.is_empty() {
                    continue;
                }
                let (bid, bid_qty) = first_level(
                    row.get("bids")
                        .or_else(|| row.get("b"))
                        .filter(|value| value.is_array()),
                );
                let (ask, ask_qty) = first_level(
                    row.get("asks")
                        .or_else(|| row.get("a"))
                        .filter(|value| value.is_array()),
                );
                let ts_ms = row.get("ts").and_then(value_as_i64).unwrap_or(0);
                events.push(WsEvent::Books1 {
                    inst_id,
                    action: action.clone(),
                    bid,
                    ask,
                    bid_qty,
                    ask_qty,
                    ts_ms,
                });
            }
        }
        "trade" => {
            for row in rows {
                let inst_id = pick_str(row, "instId")
                    .map(|value| value.trim().to_ascii_uppercase())
                    .filter(|value| !value.is_empty())
                    .unwrap_or_else(|| arg_inst_id.clone());
                if inst_id.is_empty() {
                    continue;
                }
                if let Some(trade) = parse_trade_row(row, &inst_id) {
                    events.push(WsEvent::Trade(trade));
                }
            }
        }
        _ => {}
    }
    events
}

fn parse_trade_row(row: &Value, inst_id: &str) -> Option<TradeRow> {
    let price = pick_f64(row, &["price", "px"])?;
    let size = pick_f64(row, &["size", "sz"])?.abs();
    let ts_ms = row.get("ts").and_then(value_as_i64)?;
    if price <= 0.0 || ts_ms <= 0 {
        return None;
    }
    let side = row
        .get("side")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    Some(TradeRow {
        inst_id: inst_id.to_string(),
        price,
        size,
        side,
        ts_ms,
    })
}

/// Parse Bitget REST `/api/v2/mix/market/fills` payload data array.
pub fn parse_fills_rows(data: &Value, inst_id: &str) -> Vec<TradeRow> {
    let Some(rows) = data.as_array() else {
        return Vec::new();
    };
    let mut parsed: Vec<TradeRow> = rows
        .iter()
        .filter_map(|row| parse_trade_row(row, inst_id))
        .collect();
    // Fills arrive newest-first; sort ascending so open/close are chronological.
    parsed.sort_by_key(|row| row.ts_ms);
    parsed
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_ticker_push() {
        let frame = json!({
            "action": "snapshot",
            "arg": {"instType": "USDT-FUTURES", "channel": "ticker", "instId": "ETHUSDT"},
            "data": [{
                "instId": "ETHUSDT",
                "lastPr": "3123.45",
                "bidPr": "3123.40",
                "askPr": "3123.50",
                "bidSz": "12.5",
                "askSz": "8.25",
                "baseVolume": "123456.7",
                "ts": "1798283053475"
            }]
        });
        let events = parse_frame(&frame);
        assert_eq!(
            events,
            vec![WsEvent::Ticker {
                inst_id: "ETHUSDT".to_string(),
                last_price: 3123.45,
                bid: Some(3123.40),
                ask: Some(3123.50),
                bid_qty: Some(12.5),
                ask_qty: Some(8.25),
                ts_ms: 1798283053475,
                volume: 123456.7,
            }]
        );
    }

    #[test]
    fn parses_books1_push_with_alternate_keys() {
        let frame = json!({
            "action": "snapshot",
            "arg": {"instType": "USDT-FUTURES", "channel": "books1", "instId": "BTCUSDT"},
            "data": [{
                "bids": [["49342.8", "1.5"]],
                "asks": [["49343.1", "2.75"]],
                "ts": "1798283054300"
            }]
        });
        let events = parse_frame(&frame);
        assert_eq!(
            events,
            vec![WsEvent::Books1 {
                inst_id: "BTCUSDT".to_string(),
                action: "snapshot".to_string(),
                bid: Some(49342.8),
                ask: Some(49343.1),
                bid_qty: Some(1.5),
                ask_qty: Some(2.75),
                ts_ms: 1798283054300,
            }]
        );

        let alias_frame = json!({
            "arg": {"channel": "books", "instId": "SOLUSDT"},
            "data": [{"b": [["150.1", "10"]], "a": [["150.2", "9"]], "ts": "1798283054400"}]
        });
        let alias_events = parse_frame(&alias_frame);
        assert_eq!(
            alias_events,
            vec![WsEvent::Books1 {
                inst_id: "SOLUSDT".to_string(),
                action: "snapshot".to_string(),
                bid: Some(150.1),
                ask: Some(150.2),
                bid_qty: Some(10.0),
                ask_qty: Some(9.0),
                ts_ms: 1798283054400,
            }]
        );
    }

    #[test]
    fn parses_trade_push_rows() {
        let frame = json!({
            "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": "MSTRUSDT"},
            "data": [
                {"price": "62.79", "size": "3.5", "side": "buy", "ts": "1798283053475"},
                {"px": "62.78", "sz": "-2.0", "side": "sell", "ts": "1798283053476"}
            ]
        });
        let events = parse_frame(&frame);
        assert_eq!(events.len(), 2);
        match &events[0] {
            WsEvent::Trade(row) => {
                assert_eq!(row.inst_id, "MSTRUSDT");
                assert_eq!(row.price, 62.79);
                assert_eq!(row.size, 3.5);
                assert!(row.is_buy());
            }
            other => panic!("unexpected event: {other:?}"),
        }
        match &events[1] {
            WsEvent::Trade(row) => {
                assert_eq!(row.size, 2.0);
                assert!(!row.is_buy());
            }
            other => panic!("unexpected event: {other:?}"),
        }
    }

    #[test]
    fn ignores_acks_pongs_and_malformed_frames() {
        assert!(parse_frame(&json!({"event": "subscribe", "arg": {}})).is_empty());
        assert!(parse_frame(&json!({"arg": {"channel": "ticker"}, "data": []})).is_empty());
        assert!(parse_frame(&json!("pong")).is_empty());
        assert!(parse_frame(&json!({
            "arg": {"channel": "trade", "instId": "BTCUSDT"},
            "data": [{"price": "0", "size": "1", "ts": "1798283053475"}]
        }))
        .is_empty());
    }

    #[test]
    fn parses_fills_sorted_ascending() {
        let data = json!([
            {"price": "100.5", "size": "2", "side": "sell", "ts": "2000"},
            {"price": "100.0", "size": "1", "side": "buy", "ts": "1000"}
        ]);
        let rows = parse_fills_rows(&data, "ETHUSDT");
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].ts_ms, 1000);
        assert_eq!(rows[1].ts_ms, 2000);
        assert!(rows[0].is_buy());
        assert!(!rows[1].is_buy());
    }
}
