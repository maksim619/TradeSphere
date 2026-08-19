# ═══════════════════════════════════════════════════════════════
# TradeSphere — расчёт технических индикаторов (чистый Python)
# Полный набор: 20+ индикаторов, дивергенции, структура рынка
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations


# ─── БАЗОВЫЕ ФУНКЦИИ ─────────────────────────────────────────

def _ema(data: list[float], period: int) -> list:
    if len(data) < period:
        return [None] * len(data)
    k = 2 / (period + 1)
    result = [None] * (period - 1)
    result.append(sum(data[:period]) / period)
    for i in range(period, len(data)):
        result.append(data[i] * k + result[-1] * (1 - k))
    return result


def _sma(data: list[float], period: int) -> list:
    if len(data) < period:
        return [None] * len(data)
    result = [None] * (period - 1)
    window_sum = sum(data[:period])
    result.append(window_sum / period)
    for i in range(period, len(data)):
        window_sum += data[i] - data[i - period]
        result.append(window_sum / period)
    return result


def _wilder_smooth(data: list[float], period: int) -> list:
    """Wilder's smoothing (для RSI, ATR, ADX)."""
    if len(data) < period:
        return [None] * len(data)
    result = [None] * (period - 1)
    result.append(sum(data[:period]) / period)
    for i in range(period, len(data)):
        result.append((result[-1] * (period - 1) + data[i]) / period)
    return result


# ─── ТРЕНДОВЫЕ ИНДИКАТОРЫ ───────────────────────────────────

def ema(candles: list[dict], periods: list[int] | None = None) -> dict:
    if periods is None:
        periods = [9, 21, 50, 200]
    closes = [c["close"] for c in candles]
    result = {}
    for p in periods:
        vals = _ema(closes, p)
        result[f"EMA{p}"] = round(vals[-1], 2) if vals[-1] is not None else None
    result["current"] = closes[-1]
    return result


def macd(candles: list[dict], fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    closes = [c["close"] for c in candles]
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    macd_line = []
    for i in range(len(closes)):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line.append(ema_fast[i] - ema_slow[i])
        else:
            macd_line.append(None)
    valid_macd = [v for v in macd_line if v is not None]
    if len(valid_macd) < signal:
        return {"macd": None, "signal": None, "histogram": None}
    signal_line = _ema(valid_macd, signal)
    hist = valid_macd[-1] - signal_line[-1] if signal_line[-1] is not None else None
    return {
        "macd": round(valid_macd[-1], 4),
        "signal": round(signal_line[-1], 4) if signal_line[-1] is not None else None,
        "histogram": round(hist, 4) if hist is not None else None,
        "trend": "bullish" if hist and hist > 0 else "bearish" if hist and hist < 0 else "neutral",
    }


def _atr_series(candles: list[dict], period: int = 14) -> list:
    """Скользящий ряд ATR (Wilder-сглаживание), выровненный по индексам свечей.

    Возвращает список длины len(candles); None на warmup-периоде.
    """
    n = len(candles)
    if n < period + 1:
        return [None] * n
    trs = []
    for i in range(1, n):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    # Первый ATR (индекс `period`) = SMA первых `period` TR
    series = [None] * period
    prev = sum(trs[:period]) / period
    series.append(prev)
    for tr in trs[period:]:
        prev = (prev * (period - 1) + tr) / period
        series.append(prev)
    return series


def supertrend(candles: list[dict], period: int = 10, multiplier: float = 3.0) -> dict:
    """SuperTrend — трендовый индикатор (с корректным скользящим ATR)."""
    n = len(candles)
    if n < period + 2:
        return {"value": None, "direction": None, "signal": "unknown"}

    atr_series = _atr_series(candles, period)
    hl2 = [(c["high"] + c["low"]) / 2 for c in candles]

    upper_basic = [None] * n
    lower_basic = [None] * n
    start = None
    for i in range(n):
        if atr_series[i] is not None:
            upper_basic[i] = hl2[i] + multiplier * atr_series[i]
            lower_basic[i] = hl2[i] - multiplier * atr_series[i]
            if start is None:
                start = i
    if start is None:
        return {"value": None, "direction": None, "signal": "unknown"}

    upper_final = [None] * n
    lower_final = [None] * n
    upper_final[start] = upper_basic[start]
    lower_final[start] = lower_basic[start]

    for i in range(start + 1, n):
        ub, lb = upper_basic[i], lower_basic[i]
        puf, plf = upper_final[i - 1], lower_final[i - 1]
        pc = candles[i - 1]["close"]
        upper_final[i] = ub if (ub < puf or pc > puf) else puf
        lower_final[i] = lb if (lb > plf or pc < plf) else plf

    # Направление и линия SuperTrend
    direction = [0] * n
    st_line = [None] * n
    init_up = candles[start]["close"] >= (upper_final[start] + lower_final[start]) / 2
    direction[start] = 1 if init_up else -1
    st_line[start] = lower_final[start] if init_up else upper_final[start]

    for i in range(start + 1, n):
        close = candles[i]["close"]
        if direction[i - 1] == 1:
            if close < lower_final[i]:
                direction[i] = -1
                st_line[i] = upper_final[i]
            else:
                direction[i] = 1
                st_line[i] = max(lower_final[i], st_line[i - 1])
        else:
            if close > upper_final[i]:
                direction[i] = 1
                st_line[i] = lower_final[i]
            else:
                direction[i] = -1
                st_line[i] = min(upper_final[i], st_line[i - 1])

    cur_dir = direction[-1]
    cur_val = st_line[-1]
    prev_dir = direction[-2] if n > start + 1 else cur_dir
    return {
        "value": round(cur_val, 2) if cur_val is not None else None,
        "direction": "UP" if cur_dir == 1 else "DOWN",
        "signal": "buy" if cur_dir == 1 and prev_dir == -1 else
                  "sell" if cur_dir == -1 and prev_dir == 1 else
                  "bullish" if cur_dir == 1 else "bearish",
    }


def ichimoku(candles: list[dict]) -> dict:
    """Ichimoku Cloud — полная система."""
    if len(candles) < 52:
        return {"error": "Need 52+ candles"}

    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    closes = [c["close"] for c in candles]

    def _hl_mid(period):
        # Правильная формула: (макс. high за N периодов + мин. low за N периодов) / 2
        return (max(highs[-period:]) + min(lows[-period:])) / 2

    tenkan = _hl_mid(9)
    kijun = _hl_mid(26)
    senkou_a = round((tenkan + kijun) / 2, 2)
    senkou_b = round(_hl_mid(52), 2)
    chikou = closes[-26] if len(closes) >= 26 else closes[0]

    current = closes[-1]
    cloud_top = max(senkou_a, senkou_b)
    cloud_bottom = min(senkou_a, senkou_b)

    if current > cloud_top:
        price_pos = "above_cloud"
    elif current < cloud_bottom:
        price_pos = "below_cloud"
    else:
        price_pos = "in_cloud"

    tk_cross = "bullish" if tenkan > kijun else "bearish"

    return {
        "tenkan": round(tenkan, 2),
        "kijun": round(kijun, 2),
        "senkou_a": senkou_a,
        "senkou_b": senkou_b,
        "chikou": round(chikou, 2),
        "cloud_top": round(cloud_top, 2),
        "cloud_bottom": round(cloud_bottom, 2),
        "price_position": price_pos,
        "tk_cross": tk_cross,
        "signal": "strong_bullish" if price_pos == "above_cloud" and tk_cross == "bullish" else
                  "strong_bearish" if price_pos == "below_cloud" and tk_cross == "bearish" else
                  "neutral",
    }


def psar(candles: list[dict], af_start: float = 0.02, af_step: float = 0.02, af_max: float = 0.2) -> dict:
    """Parabolic SAR — точки разворота тренда."""
    if len(candles) < 3:
        return {"value": None, "direction": None}

    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]

    is_long = highs[1] > highs[0]
    af = af_start
    ep = highs[0] if is_long else lows[0]
    sar_val = lows[0] if is_long else highs[0]

    for i in range(1, len(candles)):
        prev_sar = sar_val
        sar_val = prev_sar + af * (ep - prev_sar)

        if is_long:
            if sar_val > lows[i]:
                is_long = False
                sar_val = ep
                ep = lows[i]
                af = af_start
            else:
                if highs[i] > ep:
                    ep = highs[i]
                    af = min(af + af_step, af_max)
        else:
            if sar_val < highs[i]:
                is_long = True
                sar_val = ep
                ep = highs[i]
                af = af_start
            else:
                if lows[i] < ep:
                    ep = lows[i]
                    af = min(af + af_step, af_max)

    return {
        "value": round(sar_val, 2),
        "direction": "UP (buy)" if is_long else "DOWN (sell)",
        "signal": "buy" if is_long else "sell",
    }


# ─── ОСЦИЛЛЯТОРЫ ────────────────────────────────────────────

def vwap(candles: list[dict]) -> float | None:
    """Volume Weighted Average Price — якорь институционалов."""
    if not candles:
        return None
    total_tp_vol = 0
    total_vol = 0
    for c in candles:
        tp = (c["high"] + c["low"] + c["close"]) / 3
        total_tp_vol += tp * c["volume"]
        total_vol += c["volume"]
    if total_vol == 0:
        return None
    return round(total_tp_vol / total_vol, 2)


def cci(candles: list[dict], period: int = 20) -> float | None:
    """Commodity Channel Index."""
    if len(candles) < period:
        return None
    typical_prices = [(c["high"] + c["low"] + c["close"]) / 3 for c in candles]
    sma_tp = sum(typical_prices[-period:]) / period
    mean_dev = sum(abs(tp - sma_tp) for tp in typical_prices[-period:]) / period
    if mean_dev == 0:
        return 0.0
    return round((typical_prices[-1] - sma_tp) / (0.015 * mean_dev), 2)


def pivot_points(candles: list[dict]) -> dict:
    """Daily Pivot Points (Classic)."""
    if len(candles) < 2:
        return {}
    prev = candles[-2]
    h, l, c = prev["high"], prev["low"], prev["close"]
    pp = (h + l + c) / 3
    r1 = 2 * pp - l
    r2 = pp + (h - l)
    r3 = h + 2 * (pp - l)
    s1 = 2 * pp - h
    s2 = pp - (h - l)
    s3 = l - 2 * (h - pp)
    return {
        "PP": round(pp, 2),
        "R1": round(r1, 2), "R2": round(r2, 2), "R3": round(r3, 2),
        "S1": round(s1, 2), "S2": round(s2, 2), "S3": round(s3, 2),
    }


def rsi(candles: list[dict], period: int = 14) -> float | None:
    closes = [c["close"] for c in candles]
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    return round(100 - (100 / (1 + avg_gain / avg_loss)), 2)


def stochastic(candles: list[dict], k_period: int = 14, d_period: int = 3) -> dict:
    if len(candles) < k_period:
        return {"k": None, "d": None, "signal": None}
    k_values = []
    for i in range(k_period - 1, len(candles)):
        window = candles[i - k_period + 1:i + 1]
        highest = max(c["high"] for c in window)
        lowest = min(c["low"] for c in window)
        if highest == lowest:
            k_values.append(50)
        else:
            k_values.append(((candles[i]["close"] - lowest) / (highest - lowest)) * 100)
    d_values = _sma(k_values, d_period)
    k_val = round(k_values[-1], 1)
    d_val = round(d_values[-1], 1) if d_values[-1] is not None else None
    signal = "neutral"
    if d_val is None:
        return {"k": k_val, "d": None, "signal": signal}
    if k_val > 80 and d_val > 80:
        signal = "overbought"
    elif k_val < 20 and d_val < 20:
        signal = "oversold"
    elif k_val > d_val:
        signal = "bullish_cross"
    elif k_val < d_val:
        signal = "bearish_cross"
    return {"k": k_val, "d": d_val, "signal": signal}


def williams_r(candles: list[dict], period: int = 14) -> float | None:
    """Williams %R — перекупленность/перепроданность."""
    if len(candles) < period:
        return None
    highest = max(c["high"] for c in candles[-period:])
    lowest = min(c["low"] for c in candles[-period:])
    if highest == lowest:
        return -50.0
    wr = ((highest - candles[-1]["close"]) / (highest - lowest)) * -100
    return round(wr, 1)


def mfi(candles: list[dict], period: int = 14) -> float | None:
    """Money Flow Index — RSI с учётом объёма."""
    if len(candles) < period + 1:
        return None
    typical_prices = [(c["high"] + c["low"] + c["close"]) / 3 for c in candles]
    raw_mf = [typical_prices[i] * candles[i]["volume"] for i in range(len(candles))]

    pos_mf = []
    neg_mf = []
    for i in range(1, len(typical_prices)):
        if typical_prices[i] > typical_prices[i - 1]:
            pos_mf.append(raw_mf[i])
            neg_mf.append(0)
        elif typical_prices[i] < typical_prices[i - 1]:
            pos_mf.append(0)
            neg_mf.append(raw_mf[i])
        else:
            pos_mf.append(0)
            neg_mf.append(0)

    if len(pos_mf) < period:
        return None

    pos_sum = sum(pos_mf[-period:])
    neg_sum = sum(neg_mf[-period:])
    if neg_sum == 0:
        return 50.0 if pos_sum == 0 else 100.0
    mfr = pos_sum / neg_sum
    return round(100 - (100 / (1 + mfr)), 1)


def cmf(candles: list[dict], period: int = 20) -> float | None:
    """Chaikin Money Flow — денежный поток."""
    if len(candles) < period:
        return None
    mf_volume = []
    for c in candles:
        hl = c["high"] - c["low"]
        if hl == 0:
            mf_volume.append(0)
        else:
            mfm = ((c["close"] - c["low"]) - (c["high"] - c["close"])) / hl
            mf_volume.append(mfm * c["volume"])
    total_vol = sum(c["volume"] for c in candles[-period:])
    if total_vol == 0:
        return 0.0
    cmf_val = sum(mf_volume[-period:]) / total_vol
    return round(cmf_val, 4)


# ─── ВОЛАТИЛЬНОСТЬ ──────────────────────────────────────────

def atr(candles: list[dict], period: int = 14) -> float | None:
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return None
    atr_val = sum(trs[:period]) / period
    for i in range(period, len(trs)):
        atr_val = (atr_val * (period - 1) + trs[i]) / period
    return round(atr_val, 4)


def bollinger_bands(candles: list[dict], period: int = 20, std_dev: float = 2.0) -> dict:
    closes = [c["close"] for c in candles]
    if len(closes) < period:
        return {"upper": None, "middle": None, "lower": None, "width": None, "position": None}
    sma_vals = _sma(closes, period)
    middle = sma_vals[-1]
    recent = closes[-period:]
    variance = sum((x - middle) ** 2 for x in recent) / period
    std = variance ** 0.5
    upper = middle + std_dev * std
    lower = middle - std_dev * std
    width = ((upper - lower) / middle * 100) if middle else 0
    current = closes[-1]
    position = ((current - lower) / (upper - lower) * 100) if (upper - lower) else 50
    return {
        "upper": round(upper, 2), "middle": round(middle, 2), "lower": round(lower, 2),
        "width": round(width, 2), "position": round(position, 1), "squeeze": width < 2.0,
    }


def keltner_channels(candles: list[dict], ema_period: int = 20, atr_period: int = 10, multiplier: float = 2.0) -> dict:
    """Keltner Channels — полосы на основе ATR (лучше Bollinger)."""
    closes = [c["close"] for c in candles]
    if len(closes) < max(ema_period, atr_period) + 1:
        return {"upper": None, "middle": None, "lower": None, "width": None}
    ema_vals = _ema(closes, ema_period)
    middle = ema_vals[-1]
    atr_val = atr(candles, atr_period)
    if not middle or not atr_val:
        return {"upper": None, "middle": None, "lower": None, "width": None}
    upper = middle + multiplier * atr_val
    lower = middle - multiplier * atr_val
    width = ((upper - lower) / middle * 100) if middle else 0
    return {
        "upper": round(upper, 2), "middle": round(middle, 2), "lower": round(lower, 2),
        "width": round(width, 2), "position": round((closes[-1] - lower) / (upper - lower) * 100, 1) if (upper - lower) else 50,
    }


# ─── ОБЪЁМ ──────────────────────────────────────────────────

def obv(candles: list[dict]) -> dict:
    if len(candles) < 2:
        return {"obv": 0, "trend": "neutral"}
    obv_val = 0
    obv_values = []
    for i in range(1, len(candles)):
        if candles[i]["close"] > candles[i - 1]["close"]:
            obv_val += candles[i]["volume"]
        elif candles[i]["close"] < candles[i - 1]["close"]:
            obv_val -= candles[i]["volume"]
        obv_values.append(obv_val)
    if len(obv_values) >= 10:
        recent_avg = sum(obv_values[-5:]) / 5
        older_avg = sum(obv_values[-10:-5]) / 5
        trend = "rising" if recent_avg > older_avg else "falling"
    else:
        trend = "neutral"
    return {"obv": round(obv_val, 0), "trend": trend}


def volume_profile(candles: list[dict], bins: int = 20) -> list[dict]:
    """Volume Profile — объём на уровне цены."""
    if len(candles) < 10:
        return []
    all_prices = []
    for c in candles:
        all_prices.extend([c["high"], c["low"]])
    min_p = min(all_prices)
    max_p = max(all_prices)
    if min_p == max_p:
        return []
    step = (max_p - min_p) / bins
    profile = []
    for i in range(bins):
        level_low = min_p + i * step
        level_high = level_low + step
        vol = 0
        for c in candles:
            if c["low"] < level_high and c["high"] > level_low:
                vol += c["volume"]
        profile.append({"price": round((level_low + level_high) / 2, 2), "volume": round(vol, 0)})
    max_vol = max((p["volume"] for p in profile), default=0)
    if max_vol == 0:
        return []
    for p in profile:
        p["percent"] = round(p["volume"] / max_vol * 100, 1)
    return sorted(profile, key=lambda x: x["volume"], reverse=True)[:5]


# ─── ТОРГОВЫЕ УРОВНИ ────────────────────────────────────────

def adx(candles: list[dict], period: int = 14) -> dict:
    if len(candles) < period * 2:
        return {"adx": None, "trend_strength": "unknown"}
    plus_dm, minus_dm, tr_list = [], [], []
    for i in range(1, len(candles)):
        h_diff = candles[i]["high"] - candles[i - 1]["high"]
        l_diff = candles[i - 1]["low"] - candles[i]["low"]
        plus_dm.append(max(h_diff, 0) if h_diff > l_diff else 0)
        minus_dm.append(max(l_diff, 0) if l_diff > h_diff else 0)
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        tr_list.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(tr_list) < period:
        return {"adx": None, "trend_strength": "unknown"}
    atr_val = sum(tr_list[:period])
    plus_dm_val = sum(plus_dm[:period])
    minus_dm_val = sum(minus_dm[:period])
    dx_list = []
    for i in range(period, len(tr_list)):
        atr_val = atr_val - atr_val / period + tr_list[i]
        plus_dm_val = plus_dm_val - plus_dm_val / period + plus_dm[i]
        minus_dm_val = minus_dm_val - minus_dm_val / period + minus_dm[i]
        if atr_val == 0:
            continue
        plus_di = (plus_dm_val / atr_val) * 100
        minus_di = (minus_dm_val / atr_val) * 100
        if plus_di + minus_di == 0:
            dx_list.append(0)
        else:
            dx_list.append(abs(plus_di - minus_di) / (plus_di + minus_di) * 100)
    if len(dx_list) < period:
        return {"adx": None, "trend_strength": "unknown"}
    adx_val = sum(dx_list[:period]) / period
    for i in range(period, len(dx_list)):
        adx_val = (adx_val * (period - 1) + dx_list[i]) / period
    return {"adx": round(adx_val, 1), "trend_strength": "strong" if adx_val > 25 else "weak" if adx_val > 20 else "sideways"}


# ─── ДИВЕРГЕНЦИИ ────────────────────────────────────────────

def detect_divergence(candles: list[dict]) -> list[str]:
    """Обнаружение дивергенций RSI и MACD."""
    if len(candles) < 30:
        return []

    patterns = []
    closes = [c["close"] for c in candles]
    rsi_vals = []
    rsi_closes_raw = [c["close"] for c in candles]
    gains, losses = [], []
    for i in range(1, len(rsi_closes_raw)):
        d = rsi_closes_raw[i] - rsi_closes_raw[i - 1]
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
    period = 14
    if len(gains) >= period:
        ag = sum(gains[:period]) / period
        al = sum(losses[:period]) / period
        for i in range(period, len(gains)):
            ag = (ag * (period - 1) + gains[i]) / period
            al = (al * (period - 1) + losses[i]) / period
            rsi_vals.append(100 - (100 / (1 + ag / al)) if al > 0 else 100)

    if len(rsi_vals) < 20:
        return patterns

    price_lows = [(candles[i]["low"], i) for i in range(-20, 0)]
    rsi_lows = [(rsi_vals[i], i) for i in range(-20, 0)]

    price_highs = [(candles[i]["high"], i) for i in range(-20, 0)]
    rsi_highs = [(rsi_vals[i], i) for i in range(-20, 0)]

    if len(price_lows) >= 4:
        p1, p2 = price_lows[-4], price_lows[-1]
        r1, r2 = rsi_lows[-4], rsi_lows[-1]
        if p2[0] < p1[0] and r2[0] > r1[0]:
            patterns.append("BULLISH DIVERGENCE (RSI): цена делает Lower Low, RSI делает Higher Low — бычий сигнал")

    if len(price_highs) >= 4:
        p1, p2 = price_highs[-4], price_highs[-1]
        r1, r2 = rsi_highs[-4], rsi_highs[-1]
        if p2[0] > p1[0] and r2[0] < r1[0]:
            patterns.append("BEARISH DIVERGENCE (RSI): цена Higher High, RSI Lower High — медвежий сигнал")

    macd_vals_raw = []
    ema_f = _ema(closes, 12)
    ema_s = _ema(closes, 26)
    for i in range(len(closes)):
        if ema_f[i] is not None and ema_s[i] is not None:
            macd_vals_raw.append(ema_f[i] - ema_s[i])
        else:
            macd_vals_raw.append(None)
    valid_macd = [v for v in macd_vals_raw if v is not None]
    if len(valid_macd) >= 20:
        macd_lows = valid_macd[-20:]
        price_sub = closes[-20:]
        if len(macd_lows) >= 4:
            if price_sub[-1] < price_sub[-4] and macd_lows[-1] > macd_lows[-4]:
                patterns.append("BULLISH DIVERGENCE (MACD)")
            if price_sub[-1] > price_sub[-4] and macd_lows[-1] < macd_lows[-4]:
                patterns.append("BEARISH DIVERGENCE (MACD)")

    return patterns


# ─── СТРУКТУРА РЫНКА ────────────────────────────────────────

def market_structure(candles: list[dict]) -> dict:
    """Определение структуры рынка: HH/HL/LH/LL."""
    if len(candles) < 20:
        return {"structure": "unknown", "bias": "neutral"}

    swing_highs = []
    swing_lows = []
    for i in range(2, len(candles) - 2):
        if candles[i]["high"] > candles[i-1]["high"] and candles[i]["high"] > candles[i+1]["high"] and \
           candles[i]["high"] > candles[i-2]["high"] and candles[i]["high"] > candles[i+2]["high"]:
            swing_highs.append((candles[i]["high"], i))
        if candles[i]["low"] < candles[i-1]["low"] and candles[i]["low"] < candles[i+1]["low"] and \
           candles[i]["low"] < candles[i-2]["low"] and candles[i]["low"] < candles[i+2]["low"]:
            swing_lows.append((candles[i]["low"], i))

    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return {"structure": "insufficient_data", "bias": "neutral"}

    hh = swing_highs[-1][0] > swing_highs[-2][0]
    hl = swing_lows[-1][0] > swing_lows[-2][0]
    lh = swing_highs[-1][0] < swing_highs[-2][0]
    ll = swing_lows[-1][0] < swing_lows[-2][0]

    if hh and hl:
        structure = "UPTREND (HH + HL)"
        bias = "bullish"
    elif lh and ll:
        structure = "DOWNTREND (LH + LL)"
        bias = "bearish"
    elif hh and ll:
        structure = "RANGE (HH + LL)"
        bias = "neutral"
    elif lh and hl:
        structure = "RANGE (LH + HL)"
        bias = "neutral"
    else:
        structure = "TRANSITIONING"
        bias = "neutral"

    return {
        "structure": structure,
        "bias": bias,
        "swing_highs": [round(h[0], 2) for h in swing_highs[-3:]],
        "swing_lows": [round(l[0], 2) for l in swing_lows[-3:]],
    }


# ─── СВЕЧЕВЫЕ ПАТТЕРНЫ ──────────────────────────────────────

def candle_patterns(candles: list[dict]) -> list[str]:
    """Расширенное распознавание свечных паттернов."""
    if len(candles) < 5:
        return []

    patterns = []
    last = candles[-1]
    prev = candles[-2]

    body = abs(last["close"] - last["open"])
    range_ = last["high"] - last["low"]
    upper_wick = last["high"] - max(last["close"], last["open"])
    lower_wick = min(last["close"], last["open"]) - last["low"]
    is_bullish = last["close"] > last["open"]

    if range_ > 0:
        if lower_wick > body * 2.5 and upper_wick < body * 0.5:
            patterns.append("Hammer" if is_bullish else "Hanging Man")
        if upper_wick > body * 2.5 and lower_wick < body * 0.5:
            patterns.append("Shooting Star" if not is_bullish else "Inverted Hammer")
        if body < range_ * 0.1:
            patterns.append("Doji")
        if body < range_ * 0.3 and upper_wick > body and lower_wick > body:
            patterns.append("Spinning Top")

    prev_body = abs(prev["close"] - prev["open"])
    if body > prev_body * 2 and body > range_ * 0.7:
        patterns.append("Marubozu (bullish)" if is_bullish else "Marubozu (bearish)")

    if prev["close"] < prev["open"] and last["close"] > last["open"]:
        if last["close"] > prev["open"] and last["open"] <= prev["close"]:
            patterns.append("Bullish Engulfing")
    elif prev["close"] > prev["open"] and last["close"] < last["open"]:
        if last["open"] >= prev["close"] and last["close"] < prev["open"]:
            patterns.append("Bearish Engulfing")

    if len(candles) >= 3:
        c1, c2, c3 = candles[-3], candles[-2], candles[-1]
        if c1["close"] < c1["open"] and c2["close"] < c2["open"] and c3["close"] > c3["open"]:
            if c3["close"] > (c1["open"] + c1["close"]) / 2:
                patterns.append("Morning Star")
        elif c1["close"] > c1["open"] and c2["close"] > c2["open"] and c3["close"] < c3["open"]:
            if c3["close"] < (c1["open"] + c1["close"]) / 2:
                patterns.append("Evening Star")

    return patterns


# ─── FIBONACCI ──────────────────────────────────────────────

def fibonacci_levels(candles: list[dict]) -> dict:
    if len(candles) < 20:
        return {}
    highs = [c["high"] for c in candles[-50:]]
    lows = [c["low"] for c in candles[-50:]]
    swing_high = max(highs)
    swing_low = min(lows)
    rng = swing_high - swing_low
    levels = {}
    for ratio, name in [(0, "0%"), (0.236, "23.6%"), (0.382, "38.2%"), (0.5, "50%"), (0.618, "61.8%"), (0.786, "78.6%"), (1.0, "100%")]:
        levels[name] = round(swing_low + rng * ratio, 2)
    return levels


# ─── ГЛАВНАЯ ФУНКЦИЯ ────────────────────────────────────────

def calculate_all(candles: list[dict]) -> dict:
    if not candles or len(candles) < 30:
        return {"error": "Недостаточно данных (нужно минимум 30 свечей)"}

    current_price = candles[-1]["close"]
    closes = [c["close"] for c in candles]

    ema_vals = ema(candles)
    rsi_val = rsi(candles)
    macd_vals = macd(candles)
    bb = bollinger_bands(candles)
    kc = keltner_channels(candles)
    atr_val = atr(candles)
    stoch = stochastic(candles)
    adx_vals = adx(candles)
    obv_vals = obv(candles)
    wr = williams_r(candles)
    mfi_val = mfi(candles)
    cmf_val = cmf(candles)
    st = supertrend(candles)
    ich = ichimoku(candles)
    psar_val = psar(candles)
    ms = market_structure(candles)
    divs = detect_divergence(candles)
    vp = volume_profile(candles)
    fib = fibonacci_levels(candles)
    cp = candle_patterns(candles)
    vwap_val = vwap(candles)
    cci_val = cci(candles)
    pivots = pivot_points(candles)

    # EMA Trend — учитываем EMA200 для долгосрочного контекста
    ema_trend = "neutral"
    e9 = ema_vals.get("EMA9")
    e21 = ema_vals.get("EMA21")
    e50 = ema_vals.get("EMA50")
    e200 = ema_vals.get("EMA200")

    if e9 and e21 and e50 and e200:
        # Полная картина: все 4 EMA выровнены
        if e9 > e21 > e50 > e200:
            ema_trend = "strong_uptrend"
        elif e9 < e21 < e50 < e200:
            ema_trend = "strong_downtrend"
        elif e9 > e21 and e50 > e200:
            ema_trend = "uptrend"
        elif e9 < e21 and e50 < e200:
            ema_trend = "downtrend"
        elif current_price > e200 and e9 > e21:
            ema_trend = "uptrend"  # бычий bias если цена > EMA200
        elif current_price < e200 and e9 < e21:
            ema_trend = "downtrend"  # медвежий bias если цена < EMA200
    elif e9 and e21:
        if e9 > e21 and (not e50 or e21 > e50):
            ema_trend = "strong_uptrend"
        elif e9 < e21 and (not e50 or e21 < e50):
            ema_trend = "strong_downtrend"
        elif e9 > e21:
            ema_trend = "uptrend"
        else:
            ema_trend = "downtrend"

    # RSI Signal
    rsi_signal = "neutral"
    if rsi_val:
        if rsi_val > 70: rsi_signal = "overbought"
        elif rsi_val < 30: rsi_signal = "oversold"
        elif rsi_val > 55: rsi_signal = "bullish"
        elif rsi_val < 45: rsi_signal = "bearish"

    # Keltner vs BB squeeze
    squeeze = False
    if bb.get("width") and kc.get("width"):
        squeeze = bb["width"] < kc["width"]

    # ATR levels
    atr_pct = (atr_val / current_price * 100) if atr_val and current_price else None

    # Supports / Resistances (aggregated)
    supports = set()
    resistances = set()
    if bb.get("lower"): supports.add(bb["lower"])
    if bb.get("upper"): resistances.add(bb["upper"])
    if kc.get("lower"): supports.add(kc["lower"])
    if kc.get("upper"): resistances.add(kc["upper"])
    if st.get("value"):
        if st["direction"] == "UP":
            supports.add(st["value"])
        else:
            resistances.add(st["value"])
    if psar_val.get("value"):
        if psar_val["signal"] == "buy":
            supports.add(psar_val["value"])
        else:
            resistances.add(psar_val["value"])
    if atr_val and current_price:
        supports.add(round(current_price - 2 * atr_val, 2))
        resistances.add(round(current_price + 2 * atr_val, 2))
    if ich.get("cloud_bottom"): supports.add(ich["cloud_bottom"])
    if ich.get("cloud_top"): resistances.add(ich["cloud_top"])

    # Confluence score — расширенный
    bullish_signals = 0
    bearish_signals = 0

    # Тренд (макс +3)
    if ema_trend in ("strong_uptrend",): bullish_signals += 3
    elif ema_trend in ("uptrend",): bullish_signals += 2
    elif ema_trend in ("strong_downtrend",): bearish_signals += 3
    elif ema_trend in ("downtrend",): bearish_signals += 2

    # RSI (макс +1)
    if rsi_signal == "bullish": bullish_signals += 1
    elif rsi_signal == "bearish": bearish_signals += 1

    # MACD (макс +1)
    if macd_vals.get("trend") == "bullish": bullish_signals += 1
    elif macd_vals.get("trend") == "bearish": bearish_signals += 1

    # SuperTrend (макс +2)
    if st.get("signal") in ("buy", "bullish"): bullish_signals += 2
    elif st.get("signal") in ("sell", "bearish"): bearish_signals += 2

    # Ichimoku (макс +2) — добавлен
    ich_sig = ich.get("signal", "neutral")
    if ich_sig == "strong_bullish": bullish_signals += 2
    elif ich_sig == "bullish": bullish_signals += 1
    elif ich_sig == "strong_bearish": bearish_signals += 2
    elif ich_sig == "bearish": bearish_signals += 1

    # PSAR (макс +1)
    if psar_val.get("signal") == "buy": bullish_signals += 1
    elif psar_val.get("signal") == "sell": bearish_signals += 1

    # Market Structure (макс +1)
    if ms.get("bias") == "bullish": bullish_signals += 1
    elif ms.get("bias") == "bearish": bearish_signals += 1

    # Williams %R (макс +1)
    if wr and wr < -80: bullish_signals += 1
    elif wr and wr > -20: bearish_signals += 1

    # CMF (макс +1)
    if cmf_val and cmf_val > 0.1: bullish_signals += 1
    elif cmf_val and cmf_val < -0.1: bearish_signals += 1

    # MFI (макс +1) — добавлен
    if mfi_val and mfi_val > 80: bearish_signals += 1
    elif mfi_val and mfi_val < 20: bullish_signals += 1

    # Определяем доминирующее направление
    total = bullish_signals + bearish_signals
    if total == 0:
        confluence = 50
    else:
        dominant = max(bullish_signals, bearish_signals)
        confluence = round(dominant / total * 100)

    # Штраф за слабый ADX (нет тренда — сигналы ненадёжны)
    adx_val = adx_vals.get("adx")
    if adx_val is not None:
        if adx_val < 15:
            confluence = round(confluence * 0.5)  # сильный штраф: рынок плоский
        elif adx_val < 20:
            confluence = round(confluence * 0.75)  # умеренный штраф
        elif adx_val < 25:
            confluence = round(confluence * 0.9)  # лёгкий штраф

    # Штраф за конфликт тренда и импульса (например, EMA uptrend + RSI bearish)
    trend_bull = ema_trend in ("uptrend", "strong_uptrend")
    trend_bear = ema_trend in ("downtrend", "strong_downtrend")
    if trend_bull and rsi_signal == "overbought":
        confluence = round(confluence * 0.85)
    elif trend_bear and rsi_signal == "oversold":
        confluence = round(confluence * 0.85)

    return {
        "current_price": current_price,
        "ema": ema_vals,
        "ema_trend": ema_trend,
        "rsi": {"value": rsi_val, "signal": rsi_signal},
        "macd": macd_vals,
        "bollinger": bb,
        "keltner": kc,
        "atr": {"value": atr_val, "percent": round(atr_pct, 3) if atr_pct else None},
        "stochastic": stoch,
        "adx": adx_vals,
        "obv": obv_vals,
        "williams_r": wr,
        "mfi": mfi_val,
        "cmf": cmf_val,
        "vwap": vwap_val,
        "cci": cci_val,
        "supertrend": st,
        "ichimoku": ich,
        "psar": psar_val,
        "market_structure": ms,
        "divergences": divs,
        "volume_profile": vp,
        "fibonacci": fib,
        "pivots": pivots,
        "candle_patterns": cp,
        "supports": sorted(supports),
        "resistances": sorted(resistances),
        "squeeze": squeeze,
        "volume_ratio": _safe_volume_ratio(candles),
        "confluence": {"bullish": bullish_signals, "bearish": bearish_signals, "score": confluence},
    }


def _safe_volume_ratio(candles: list[dict]) -> float | None:
    """Отношение последнего объёма к среднему за 20 свечей (безопасно при нулевом объёме)."""
    if len(candles) < 20:
        return None
    avg = sum(c["volume"] for c in candles[-20:]) / 20
    if avg <= 0:
        return None
    return round(candles[-1]["volume"] / avg, 2)


# ─── ФОРМАТИРОВАНИЕ ОТЧЁТА ──────────────────────────────────

def format_indicators_report(data: dict) -> str:
    if "error" in data:
        return f"[INDICATORS] {data['error']}"

    parts = [
        "[CALCULATED INDICATORS — REAL DATA]",
        f"Price: ${data['current_price']:,.2f}",
    ]

    # Confluence
    conf = data.get("confluence", {})
    if conf:
        score = conf.get("score", 50)
        bias = "BULLISH" if score > 60 else "BEARISH" if score < 40 else "NEUTRAL"
        parts.append(f"\n*** CONFLUENCE SCORE: {score}% {bias} (bull:{conf.get('bullish',0)} bear:{conf.get('bearish',0)}) ***")

    # EMA
    ema = data.get("ema", {})
    parts.append("\n--- EMA ---")
    for k in ["EMA9", "EMA21", "EMA50", "EMA200"]:
        v = ema.get(k)
        if v: parts.append(f"  {k}: ${v:,.2f}")
    parts.append(f"  Trend: {data.get('ema_trend', '?')}")

    # RSI
    rsi = data.get("rsi", {})
    parts.append(f"\n--- RSI(14): {rsi.get('value', '?')} [{rsi.get('signal', '?')}] ---")

    # MACD
    m = data.get("macd", {})
    parts.append("\n--- MACD ---")
    parts.append(f"  Line: {m.get('macd', '?')} | Signal: {m.get('signal', '?')} | Hist: {m.get('histogram', '?')} ({m.get('trend', '?')})")

    # Bollinger
    bb = data.get("bollinger", {})
    parts.append("\n--- BOLLINGER BANDS ---")
    parts.append(f"  Upper: ${bb.get('upper', '?'):,} | Mid: ${bb.get('middle', '?'):,} | Lower: ${bb.get('lower', '?'):,}")
    parts.append(f"  Width: {bb.get('width', '?')}% | Pos: {bb.get('position', '?')}%")
    if bb.get("squeeze"): parts.append("  *** BB SQUEEZE ***")

    # Keltner
    kc = data.get("keltner", {})
    if kc.get("upper"):
        parts.append("\n--- KELTNER CHANNELS ---")
        parts.append(f"  Upper: ${kc['upper']:,} | Mid: ${kc['middle']:,} | Lower: ${kc['lower']:,}")
        parts.append(f"  Width: {kc['width']}% | Pos: {kc['position']}%")
    if data.get("squeeze"): parts.append("  *** SQUEEZE (BB < KC) — пробой вероятен ***")

    # ATR
    atr_d = data.get("atr", {})
    parts.append(f"\n--- ATR(14): {atr_d.get('value', '?')} ({atr_d.get('percent', '?')}% price) ---")

    # Stochastic
    st = data.get("stochastic", {})
    parts.append(f"\n--- STOCH(14,3): K={st.get('k', '?')} D={st.get('d', '?')} [{st.get('signal', '?')}] ---")

    # ADX
    adx_d = data.get("adx", {})
    parts.append(f"\n--- ADX(14): {adx_d.get('adx', '?')} [{adx_d.get('trend_strength', '?')}] ---")

    # Williams %R
    wr = data.get("williams_r")
    if wr is not None:
        wr_sig = "overbought" if wr > -20 else "oversold" if wr < -80 else "neutral"
        parts.append(f"\n--- WILLIAMS %R(14): {wr} [{wr_sig}] ---")

    # MFI
    mfi_v = data.get("mfi")
    if mfi_v is not None:
        mfi_sig = "overbought" if mfi_v > 80 else "oversold" if mfi_v < 20 else "neutral"
        parts.append(f"\n--- MFI(14): {mfi_v} [{mfi_sig}] ---")

    # CMF
    cmf_v = data.get("cmf")
    if cmf_v is not None:
        cmf_sig = "bullish" if cmf_v > 0.1 else "bearish" if cmf_v < -0.1 else "neutral"
        parts.append(f"\n--- CMF(20): {cmf_v} [{cmf_sig}] ---")

    # VWAP
    vwap_v = data.get("vwap")
    if vwap_v is not None:
        vwap_pos = "above" if data["current_price"] > vwap_v else "below"
        parts.append(f"\n--- VWAP: ${vwap_v:,.2f} (price {vwap_pos}) ---")

    # CCI
    cci_v = data.get("cci")
    if cci_v is not None:
        cci_sig = "overbought" if cci_v > 100 else "oversold" if cci_v < -100 else "neutral"
        parts.append(f"\n--- CCI(20): {cci_v} [{cci_sig}] ---")

    # SuperTrend
    st_v = data.get("supertrend", {})
    if st_v.get("value"):
        parts.append(f"\n--- SUPERTREND(10,3): ${st_v['value']:,} [{st_v['signal']}] ---")

    # Ichimoku
    ich = data.get("ichimoku", {})
    if ich.get("tenkan"):
        parts.append("\n--- ICHIMOKU ---")
        parts.append(f"  Tenkan: ${ich['tenkan']:,} | Kijun: ${ich['kijun']:,}")
        parts.append(f"  Cloud: ${ich['cloud_bottom']:,} — ${ich['cloud_top']:,}")
        parts.append(f"  Price: {ich['price_position']} | TK Cross: {ich['tk_cross']} [{ich['signal']}]")

    # Parabolic SAR
    psar = data.get("psar", {})
    if psar.get("value"):
        parts.append(f"\n--- PSAR: ${psar['value']:,} [{psar['signal']}] ---")

    # Market Structure
    ms = data.get("market_structure", {})
    if ms.get("structure") and ms["structure"] != "unknown":
        parts.append(f"\n--- MARKET STRUCTURE: {ms['structure']} [{ms['bias']}] ---")
        if ms.get("swing_highs"): parts.append(f"  Swing Highs: {', '.join(f'${h:,}' for h in ms['swing_highs'])}")
        if ms.get("swing_lows"): parts.append(f"  Swing Lows: {', '.join(f'${l:,}' for l in ms['swing_lows'])}")

    # Divergences
    divs = data.get("divergences", [])
    if divs:
        parts.append("\n--- DIVERGENCES ---")
        for d in divs:
            parts.append(f"  *** {d} ***")

    # OBV
    obv_v = data.get("obv", {})
    parts.append(f"\n--- OBV: {obv_v.get('obv', '?')} (trend: {obv_v.get('trend', '?')}) ---")

    # Volume Profile
    vp = data.get("volume_profile", [])
    if vp:
        parts.append("\n--- VOLUME PROFILE (top levels) ---")
        for v in vp[:3]:
            parts.append(f"  ${v['price']:,.2f}: {v['volume']:,.0f} ({v['percent']}%)")

    # Candle Patterns
    cp = data.get("candle_patterns", [])
    if cp:
        parts.append(f"\n--- CANDLE PATTERNS: {', '.join(cp)} ---")

    # Levels
    sups = data.get("supports", [])
    ress = data.get("resistances", [])
    if sups or ress:
        parts.append("\n--- KEY LEVELS (aggregated from all indicators) ---")
        if sups: parts.append(f"  Supports: {', '.join(f'${s:,.2f}' for s in sups[:5])}")
        if ress: parts.append(f"  Resistances: {', '.join(f'${r:,.2f}' for r in ress[:5])}")

    # Fibonacci
    fib = data.get("fibonacci", {})
    if fib:
        parts.append("\n--- FIBONACCI ---")
        for k, v in fib.items():
            parts.append(f"  {k}: ${v:,.2f}")

    # Pivot Points
    pivots = data.get("pivots", {})
    if pivots:
        parts.append("\n--- PIVOT POINTS (Classic) ---")
        parts.append(f"  PP: ${pivots.get('PP', 0):,.2f}")
        parts.append(f"  R1: ${pivots.get('R1', 0):,.2f} | R2: ${pivots.get('R2', 0):,.2f} | R3: ${pivots.get('R3', 0):,.2f}")
        parts.append(f"  S1: ${pivots.get('S1', 0):,.2f} | S2: ${pivots.get('S2', 0):,.2f} | S3: ${pivots.get('S3', 0):,.2f}")

    # Volume
    vr = data.get("volume_ratio")
    if vr is not None:
        vl = "elevated" if vr > 1.5 else "normal" if vr > 0.7 else "low"
        parts.append(f"\n--- VOLUME: {vr}x avg ({vl}) ---")

    return "\n".join(parts)
