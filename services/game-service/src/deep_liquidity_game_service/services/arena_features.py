from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from .arena import ArenaPositionSide, ArenaRoundSnapshot, ArenaRoundStatus, ArenaTickPoint


class SmcLevelZone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top: float
    bottom: float
    distance_bps: float
    inside: bool


class SmcTelemetryFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    internal_trend: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    swing_trend: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    last_internal_break: str
    last_internal_break_bars_ago: int | None
    last_swing_break: str
    last_swing_break_bars_ago: int | None
    price_zone: Literal["PREMIUM", "EQUILIBRIUM", "DISCOUNT", "UNKNOWN"]
    range_position_pct: float
    trailing_high: float | None
    trailing_low: float | None
    nearest_bull_ob: SmcLevelZone | None
    nearest_bear_ob: SmcLevelZone | None
    nearest_bull_fvg: SmcLevelZone | None
    nearest_bear_fvg: SmcLevelZone | None
    p1m_high: float | None
    p1m_low: float | None


class ArenaFeatureVector(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mark_price: float
    vwap_60s: float
    vwap_diff_bps: float
    delta_15s: float
    delta_1s: float
    delta_label: Literal["BUY_TREND", "SELL_TREND", "BALANCED"]
    vol_15s_bps: float
    vol_regime: Literal["CALM", "ACTIVE", "SPIKE"]
    cvd: float
    cvd_ema14: float
    cvd_above_ema: bool
    cvd_divergence: Literal["BULL_DIV", "BEAR_DIV", "NONE"]
    fire_score: int
    strike_action: Literal["STRIKE_LONG", "STRIKE_SHORT", "HOLD_FIRE", "WAIT"]
    exit_alert: Literal["TAKE_PROFIT", "CUT_LOSS", "NONE"]
    unrealized_roe_pct: float
    valid_actions: list[str]
    smc: SmcTelemetryFeatures


def _zone_distance_bps(mark: float, top: float, bottom: float) -> tuple[float, bool]:
    lo = min(top, bottom)
    hi = max(top, bottom)
    if mark <= 0:
        return 0.0, False
    if lo <= mark <= hi:
        return 0.0, True
    if mark > hi:
        return round(((mark - hi) / mark) * 10000.0, 2), False
    return round(((lo - mark) / mark) * 10000.0, 2), False


def _compute_smc_summary(bars: list[ArenaTickPoint], mark_price: float) -> SmcTelemetryFeatures:
    n = len(bars)
    if n < 8:
        return SmcTelemetryFeatures(
            internal_trend="NEUTRAL",
            swing_trend="NEUTRAL",
            last_internal_break="NONE",
            last_internal_break_bars_ago=None,
            last_swing_break="NONE",
            last_swing_break_bars_ago=None,
            price_zone="UNKNOWN",
            range_position_pct=0.5,
            trailing_high=None,
            trailing_low=None,
            nearest_bull_ob=None,
            nearest_bear_ob=None,
            nearest_bull_fvg=None,
            nearest_bear_fvg=None,
            p1m_high=None,
            p1m_low=None,
        )

    swing_len = min(30, max(6, n // 5))
    int_len = 5

    swing_leg = 0
    int_leg = 0
    swing_high_lvl: float | None = None
    swing_high_idx = 0
    swing_high_crossed = False
    swing_low_lvl: float | None = None
    swing_low_idx = 0
    swing_low_crossed = False

    int_high_lvl: float | None = None
    int_high_idx = 0
    int_high_crossed = False
    int_low_lvl: float | None = None
    int_low_idx = 0
    int_low_crossed = False

    int_bias = 0
    swing_bias = 0
    last_int_break = "NONE"
    last_int_break_idx: int | None = None
    last_swg_break = "NONE"
    last_swg_break_idx: int | None = None

    trailing_top: float | None = None
    trailing_bot: float | None = None

    parsed_highs: list[float] = []
    parsed_lows: list[float] = []
    cum_tr = 0.0
    atr = 0.0

    # Active unmitigated OBs: (top, bottom, bias)
    bull_obs: list[tuple[float, float]] = []
    bear_obs: list[tuple[float, float]] = []
    # Active unmitigated FVGs: (top, bottom)
    bull_fvgs: list[tuple[float, float]] = []
    bear_fvgs: list[tuple[float, float]] = []
    cum_abs_fvg = 0.0

    for i, b in enumerate(bars):
        prev_c = bars[i - 1].close if i > 0 else b.close
        tr = (b.high - b.low) if i == 0 else max(b.high - b.low, abs(b.high - prev_c), abs(b.low - prev_c))
        cum_tr += tr
        atr = (cum_tr / (i + 1)) if i < 200 else ((atr * 199.0 + tr) / 200.0)
        hv = atr > 0 and (b.high - b.low) >= 2.0 * atr
        parsed_highs.append(b.low if hv else b.high)
        parsed_lows.append(b.high if hv else b.low)

        if trailing_top is not None and b.high >= trailing_top:
            trailing_top = b.high
        if trailing_bot is not None and b.low <= trailing_bot:
            trailing_bot = b.low

        bull_fvgs = [(t, bo) for (t, bo) in bull_fvgs if b.low >= bo]
        bear_fvgs = [(t, bo) for (t, bo) in bear_fvgs if b.high <= t]

        if i >= swing_len:
            p_idx = i - swing_len
            ch = bars[p_idx].high
            cl = bars[p_idx].low
            rec_h = max(bars[k].high for k in range(p_idx + 1, i + 1))
            rec_l = min(bars[k].low for k in range(p_idx + 1, i + 1))
            prev_l = swing_leg
            if ch > rec_h:
                swing_leg = 0
            elif cl < rec_l:
                swing_leg = 1
            diff = swing_leg - prev_l
            if diff == 1:
                swing_low_lvl = cl
                swing_low_idx = p_idx
                swing_low_crossed = False
                trailing_bot = cl
            elif diff == -1:
                swing_high_lvl = ch
                swing_high_idx = p_idx
                swing_high_crossed = False
                trailing_top = ch

        if i >= int_len:
            p_idx = i - int_len
            ch = bars[p_idx].high
            cl = bars[p_idx].low
            rec_h = max(bars[k].high for k in range(p_idx + 1, i + 1))
            rec_l = min(bars[k].low for k in range(p_idx + 1, i + 1))
            prev_l = int_leg
            if ch > rec_h:
                int_leg = 0
            elif cl < rec_l:
                int_leg = 1
            diff = int_leg - prev_l
            if diff == 1:
                int_low_lvl = cl
                int_low_idx = p_idx
                int_low_crossed = False
            elif diff == -1:
                int_high_lvl = ch
                int_high_idx = p_idx
                int_high_crossed = False

        # Internal BOS / CHoCH
        if (
            i > 0
            and int_high_lvl is not None
            and not int_high_crossed
            and int_high_lvl != swing_high_lvl
            and prev_c <= int_high_lvl < b.close
        ):
            tag = "CHoCH_BULL" if int_bias == -1 else "BOS_BULL"
            int_high_crossed = True
            int_bias = 1
            last_int_break = tag
            last_int_break_idx = i
            sl_start = max(0, min(int_high_idx, i))
            sl_end = max(sl_start + 1, i)
            ob_i = min(range(sl_start, sl_end), key=lambda k: parsed_lows[k])
            bull_obs.insert(0, (max(parsed_highs[ob_i], parsed_lows[ob_i]), min(parsed_highs[ob_i], parsed_lows[ob_i])))

        if (
            i > 0
            and int_low_lvl is not None
            and not int_low_crossed
            and int_low_lvl != swing_low_lvl
            and prev_c >= int_low_lvl > b.close
        ):
            tag = "CHoCH_BEAR" if int_bias == 1 else "BOS_BEAR"
            int_low_crossed = True
            int_bias = -1
            last_int_break = tag
            last_int_break_idx = i
            sl_start = max(0, min(int_low_idx, i))
            sl_end = max(sl_start + 1, i)
            ob_i = max(range(sl_start, sl_end), key=lambda k: parsed_highs[k])
            bear_obs.insert(0, (max(parsed_highs[ob_i], parsed_lows[ob_i]), min(parsed_highs[ob_i], parsed_lows[ob_i])))

        # Swing BOS / CHoCH
        if i > 0 and swing_high_lvl is not None and not swing_high_crossed and prev_c <= swing_high_lvl < b.close:
            tag = "CHoCH_BULL" if swing_bias == -1 else "BOS_BULL"
            swing_high_crossed = True
            swing_bias = 1
            last_swg_break = tag
            last_swg_break_idx = i
            sl_start = max(0, min(swing_high_idx, i))
            sl_end = max(sl_start + 1, i)
            ob_i = min(range(sl_start, sl_end), key=lambda k: parsed_lows[k])
            bull_obs.insert(0, (max(parsed_highs[ob_i], parsed_lows[ob_i]), min(parsed_highs[ob_i], parsed_lows[ob_i])))

        if i > 0 and swing_low_lvl is not None and not swing_low_crossed and prev_c >= swing_low_lvl > b.close:
            tag = "CHoCH_BEAR" if swing_bias == 1 else "BOS_BEAR"
            swing_low_crossed = True
            swing_bias = -1
            last_swg_break = tag
            last_swg_break_idx = i
            sl_start = max(0, min(swing_low_idx, i))
            sl_end = max(sl_start + 1, i)
            ob_i = max(range(sl_start, sl_end), key=lambda k: parsed_highs[k])
            bear_obs.insert(0, (max(parsed_highs[ob_i], parsed_lows[ob_i]), min(parsed_highs[ob_i], parsed_lows[ob_i])))

        # OB mitigation (High/Low standard)
        bull_obs = [(t, bo) for (t, bo) in bull_obs if b.low >= bo][:12]
        bear_obs = [(t, bo) for (t, bo) in bear_obs if b.high <= t][:12]

        # 1s FVG
        if i >= 2:
            last = bars[i - 1]
            last2 = bars[i - 2]
            delta_pct = ((last.close - last.open) / (last.open * 100.0)) if last.open > 0 else 0.0
            cum_abs_fvg += abs(delta_pct)
            thresh = (cum_abs_fvg / max(1, i)) * 2.0
            if b.low > last2.high and last.close > last2.high and delta_pct > thresh:
                bull_fvgs.insert(0, (b.low, last2.high))
            if b.high < last2.low and last.close < last2.low and -delta_pct > thresh:
                bear_fvgs.insert(0, (last2.low, b.high))

    if trailing_top is None:
        trailing_top = max(x.high for x in bars[-60:])
    if trailing_bot is None:
        trailing_bot = min(x.low for x in bars[-60:])

    span = max(1e-9, trailing_top - trailing_bot)
    pos_pct = max(0.0, min(1.0, (mark_price - trailing_bot) / span))
    if pos_pct >= 0.65:
        p_zone: Literal["PREMIUM", "EQUILIBRIUM", "DISCOUNT", "UNKNOWN"] = "PREMIUM"
    elif pos_pct <= 0.35:
        p_zone = "DISCOUNT"
    else:
        p_zone = "EQUILIBRIUM"

    def _pick_nearest(zones: list[tuple[float, float]]) -> SmcLevelZone | None:
        if not zones:
            return None
        best = min(zones, key=lambda tb: _zone_distance_bps(mark_price, tb[0], tb[1])[0])
        dist, inside = _zone_distance_bps(mark_price, best[0], best[1])
        return SmcLevelZone(top=round(best[0], 4), bottom=round(best[1], 4), distance_bps=dist, inside=inside)

    # Prior 1-minute high/low
    p1m_slice = bars[-120:-60] if n >= 120 else bars[:-15]
    p1m_high = round(max(x.high for x in p1m_slice), 4) if p1m_slice else None
    p1m_low = round(min(x.low for x in p1m_slice), 4) if p1m_slice else None

    return SmcTelemetryFeatures(
        internal_trend="BULLISH" if int_bias > 0 else ("BEARISH" if int_bias < 0 else "NEUTRAL"),
        swing_trend="BULLISH" if swing_bias > 0 else ("BEARISH" if swing_bias < 0 else "NEUTRAL"),
        last_internal_break=last_int_break,
        last_internal_break_bars_ago=(n - 1 - last_int_break_idx) if last_int_break_idx is not None else None,
        last_swing_break=last_swg_break,
        last_swing_break_bars_ago=(n - 1 - last_swg_break_idx) if last_swg_break_idx is not None else None,
        price_zone=p_zone,
        range_position_pct=round(pos_pct, 4),
        trailing_high=round(trailing_top, 4),
        trailing_low=round(trailing_bot, 4),
        nearest_bull_ob=_pick_nearest(bull_obs),
        nearest_bear_ob=_pick_nearest(bear_obs),
        nearest_bull_fvg=_pick_nearest(bull_fvgs),
        nearest_bear_fvg=_pick_nearest(bear_fvgs),
        p1m_high=p1m_high,
        p1m_low=p1m_low,
    )


def compute_arena_features(snapshot: ArenaRoundSnapshot) -> ArenaFeatureVector:
    history = snapshot.history
    mark = snapshot.mark_price
    win60 = history[-60:] if history else []
    pv_sum = 0.0
    v_sum = 0.0
    for pt in win60:
        tp = (pt.high + pt.low + pt.close) / 3.0
        pv_sum += tp * max(0.0, pt.volume)
        v_sum += max(0.0, pt.volume)
    vwap_60s = (pv_sum / v_sum) if v_sum > 0 else mark
    vwap_diff_bps = (((mark - vwap_60s) / vwap_60s) * 10000.0) if vwap_60s > 0 else 0.0

    win15 = history[-15:] if history else []
    w_flow = 0.0
    v15 = 0.0
    hi15 = -1e18
    lo15 = 1e18
    for pt in win15:
        vol = max(0.0, pt.volume)
        w_flow += pt.flow * vol
        v15 += vol
        if pt.high > hi15:
            hi15 = pt.high
        if pt.low < lo15:
            lo15 = pt.low
    delta_15s = (w_flow / v15) if v15 > 0 else snapshot.flow
    delta_1s = snapshot.flow
    delta_label: Literal["BUY_TREND", "SELL_TREND", "BALANCED"] = (
        "BUY_TREND" if delta_15s >= 0.12 else ("SELL_TREND" if delta_15s <= -0.12 else "BALANCED")
    )

    vol_15s_bps = (((hi15 - lo15) / mark) * 10000.0) if (win15 and mark > 0 and hi15 >= lo15) else 0.0
    vol_regime: Literal["CALM", "ACTIVE", "SPIKE"] = (
        "CALM" if vol_15s_bps < 10.0 else ("ACTIVE" if vol_15s_bps < 22.0 else "SPIKE")
    )

    # CVD & 14-bar EMA over visible 60s window
    alpha = 2.0 / 15.0
    cvd = 0.0
    ema = 0.0
    cvd_series: list[float] = []
    for idx, pt in enumerate(win60):
        cvd += pt.flow * max(0.0, pt.volume)
        ema = cvd if idx == 0 else (alpha * cvd + (1.0 - alpha) * ema)
        cvd_series.append(cvd)

    cvd_div: Literal["BULL_DIV", "BEAR_DIV", "NONE"] = "NONE"
    if len(win60) >= 12:
        p_diff = win60[-1].close - win60[-12].close
        c_diff = cvd_series[-1] - cvd_series[-12]
        p_bps = (p_diff / mark) * 10000.0 if mark > 0 else 0.0
        c_span = max(1e-6, max(cvd_series[-12:]) - min(cvd_series[-12:]))
        if p_bps <= -1.2 and (c_diff / c_span) >= 0.18:
            cvd_div = "BULL_DIV"
        elif p_bps >= 1.2 and (c_diff / c_span) <= -0.18:
            cvd_div = "BEAR_DIV"

    # 4-lamp Fire-Control score & strike / exit alerts
    long_votes = 0
    short_votes = 0
    if vwap_diff_bps >= 0.6:
        long_votes += 1
    elif vwap_diff_bps <= -0.6:
        short_votes += 1
    if delta_15s >= 0.15 and delta_1s >= 0.05:
        long_votes += 1
    elif delta_15s <= -0.15 and delta_1s <= -0.05:
        short_votes += 1
    vol_ok = 3.0 <= vol_15s_bps <= 28.0
    reg = snapshot.market_dimensions.trend.upper()
    if "UP" in reg or "BULL" in reg:
        long_votes += 1
    elif "DOWN" in reg or "BEAR" in reg:
        short_votes += 1

    dom = max(long_votes, short_votes)
    fire_score = dom + (1 if (dom > 0 and vol_ok) else 0)
    if fire_score >= 3 and long_votes > short_votes:
        strike_action: Literal["STRIKE_LONG", "STRIKE_SHORT", "HOLD_FIRE", "WAIT"] = "STRIKE_LONG"
    elif fire_score >= 3 and short_votes > long_votes:
        strike_action = "STRIKE_SHORT"
    elif vol_15s_bps < 2.2:
        strike_action = "HOLD_FIRE"
    else:
        strike_action = "WAIT"

    roe_pct = (
        ((snapshot.unrealized_pnl / snapshot.initial_margin) * 100.0)
        if (snapshot.position_side is not ArenaPositionSide.FLAT and snapshot.initial_margin > 0)
        else 0.0
    )
    exit_alert: Literal["TAKE_PROFIT", "CUT_LOSS", "NONE"] = "NONE"
    if snapshot.position_side is not ArenaPositionSide.FLAT:
        opposing = (
            (snapshot.position_side is ArenaPositionSide.LONG and delta_15s <= -0.18)
            or (snapshot.position_side is ArenaPositionSide.SHORT and delta_15s >= 0.18)
        )
        if roe_pct >= 25.0:
            exit_alert = "TAKE_PROFIT"
        elif roe_pct <= -35.0 or (roe_pct <= -25.0 and opposing):
            exit_alert = "CUT_LOSS"

    # Valid action mask
    if snapshot.status is not ArenaRoundStatus.RUNNING:
        valid_actions = ["NEXT_ROUND"]
    elif snapshot.position_side is ArenaPositionSide.FLAT:
        valid_actions = ["LONG", "SHORT", "HOLD"]
    else:
        valid_actions = ["CLOSE", "HOLD"]
        if snapshot.position_stacks < 5:
            valid_actions.insert(0, snapshot.position_side.value)
        ready_skills = {s.code for s in snapshot.skills if s.status.value == "READY"}
        for sk in ("OVERDRIVE", "AEGIS", "FLIP", "LOCK"):
            if sk in ready_skills:
                valid_actions.append(sk)

    return ArenaFeatureVector(
        mark_price=round(mark, 4),
        vwap_60s=round(vwap_60s, 4),
        vwap_diff_bps=round(vwap_diff_bps, 2),
        delta_15s=round(delta_15s, 4),
        delta_1s=round(delta_1s, 4),
        delta_label=delta_label,
        vol_15s_bps=round(vol_15s_bps, 2),
        vol_regime=vol_regime,
        cvd=round(cvd, 3),
        cvd_ema14=round(ema, 3),
        cvd_above_ema=(cvd >= ema),
        cvd_divergence=cvd_div,
        fire_score=fire_score,
        strike_action=strike_action,
        exit_alert=exit_alert,
        unrealized_roe_pct=round(roe_pct, 2),
        valid_actions=valid_actions,
        smc=_compute_smc_summary(history, mark),
    )
