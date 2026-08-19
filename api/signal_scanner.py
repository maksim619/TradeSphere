# ═══════════════════════════════════════════════════════════════
# TradeSphere — Signal Scanner
# Сканирует рынок и ищет сделки с 90%+ вероятностью
# ═══════════════════════════════════════════════════════════════

import asyncio
import json
import time

from logging_config import get_logger

from api.exchange import fetch_ohlcv, resolve_symbol, SYMBOL_MAP
from api.indicators import calculate_all
from api.deepseek_client import call_deepseek
from api.signal_cache import get_cached_analysis, save_analysis_cache, save_signal_history
from api.investing_parser import fetch_full_analysis, format_investing_analysis, FOREX_PAIRS
from api.utils import parse_json_response

logger = get_logger("tradesphere.scanner")

# Ограничение конкурентности при обращении к Binance/API
MAX_CONCURRENT_REQUESTS = 8
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

# Топ монет для сканирования
SCAN_SYMBOLS = [
    "BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "DOT", "AVAX",
    "LINK", "LTC", "TRX", "TON", "SUI", "BNB", "MATIC", "ARB",
    "PEPE", "SHIB", "NEAR", "APT", "OP", "FIL", "ATOM", "UNI",
]

# Биржи для сканирования
EXCHANGES = {
    "binance": {
        "name": "Binance",
        "url": "https://api.binance.com/api/v3",
        "pairs": "{symbol}USDT",
        "type": "crypto",
    },
    "bybit": {
        "name": "Bybit",
        "url": "https://api.bybit.com/v5",
        "pairs": "{symbol}USDT",
        "type": "crypto",
    },
    "okx": {
        "name": "OKX",
        "url": "https://www.okx.com/api/v5",
        "pairs": "{symbol}-USDT",
        "type": "crypto",
    },
    "gate": {
        "name": "Gate.io",
        "url": "https://api.gateio.ws/api/v4",
        "pairs": "{symbol}_USDT",
        "type": "crypto",
    },
    "bitget": {
        "name": "Bitget",
        "url": "https://api.bitget.com/api/v2",
        "pairs": "{symbol}USDT",
        "type": "crypto",
    },
    "pocket": {
        "name": "Pocket Option",
        "url": "",
        "pairs": "{symbol} (OTC)",
        "type": "forex",
        "note": "Pocket Option — бинарные опционы. Аналитика с Investing.com.",
    },
}

# Форекс пары для Pocket Option (парсятся с Investing.com)
FOREX_SCAN_PAIRS = [
    "EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "USD/CAD", "AUD/USD", "NZD/USD",
    "EUR/GBP", "EUR/JPY", "EUR/CHF", "EUR/AUD", "EUR/CAD", "EUR/NZD",
    "GBP/JPY", "GBP/CHF", "GBP/AUD", "GBP/CAD", "GBP/NZD",
    "AUD/JPY", "AUD/CAD", "AUD/CHF", "AUD/NZD",
    "NZD/JPY", "NZD/CAD", "NZD/CHF",
    "CAD/JPY", "CAD/CHF", "CHF/JPY",
    "USD/MXN", "USD/PLN", "USD/RUB", "USD/TRY", "USD/ZAR", "USD/SGD",
    "USD/HKD", "USD/CNH", "USD/DKK", "USD/SEK", "USD/NOK", "USD/THB",
    "EUR/TRY", "EUR/SEK", "EUR/NOK", "EUR/DKK", "EUR/PLN", "EUR/MXN", "EUR/ZAR",
    "GBP/TRY", "GBP/ZAR", "GBP/MXN", "GBP/NOK",
]

# Дефолтные биржи
DEFAULT_EXCHANGES = ["binance"]

# Таймфреймы для сканирования
SCAN_TIMEFRAMES = ["1m", "5m", "15m"]

# Минимальный конфлюэнс для отправки сигнала
MIN_CONFLUENCE = 70

# Промт для DeepSeek — финальное решение
SIGNAL_SYSTEM_PROMPT = """Ты — TradeSignal AI, профессиональный генератор торговых сигналов для крипты.

ОБЯЗАТЕЛЬНО: ВСЕ ответы, комментарии и объяснения — ТОЛЬКО НА РУССКОМ ЯЗЫКЕ.

Твоя задача: оценить предрассчитанные индикаторы и решить, есть ли сделка с 90%+ вероятностью.

ПРАВИЛА:
1. Ты получаешь рассчитанные индикаторы для крипто-пары.
2. ОБЯЗАН проверить ВСЁ:
   - Направление тренда (EMA, SuperTrend, Ichimoku, Структура рынка)
   - Импульс (RSI, Stochastic, MACD, Williams %R)
   - Подтверждение объёмом (OBV, CMF, MFI, VWAP)
   - Волатильность (BB squeeze, ATR, Keltner)
   - Паттерны (свечные, дивергенции)
   - Конфлюэнс (сколько сигналов совпадают)
3. ОБЯЗАН выдать строгий JSON БЕЗ markdown.
4. Если конфлюэнс < 90%: {"signal": false, "reason": "Причина на русском"}
5. Если конфлюэнс >= 90%: полный сигнал.

ФОРМАТ ОТВЕТА (строгий JSON, ВСЕ текстовые поля НА РУССКОМ):
{
  "signal": true/false,
  "confidence": 92,
  "direction": "ПОКУПКА" или "ПРОДАЖА",
  "pair": "ETH/USDT",
  "exchange": "Binance",
  "timeframe": "5m",
  "entry_price": 3850.50,
  "stop_loss": 3835.00,
  "take_profit": 3880.00,
  "trade_duration": "3-7 мин",
  "risk_reward": "1:2.5",
  "reasoning": "Подробное объяснение НА РУССКОМ: какие индикаторы подтверждают сигнал, почему уверенность высокая, ключевые уровни для наблюдения"
}

Будь ОЧЕНЬ строг. Сигналь только те сделки где МНОГО индикаторов СИЛЬНО совпадают.
Уверенность 90% означает: тренд + импульс + объём + паттерн — ВСЁ подтверждает."""

SIGNAL_USER_TEMPLATE = """Analyze this crypto pair and decide if there's a 90%+ probability trade.

PAIR: {symbol}/USDT
TIMEFRAME: {timeframe}
CURRENT PRICE: ${price:,.2f}

=== INDICATORS (calculated from real OHLCV data) ===
{indicators_text}

=== MARKET STRUCTURE ===
Trend: {ema_trend}
ADX: {adx} ({adx_strength})
SuperTrend: {supertrend}
Ichimoku: {ichimoku}

=== MOMENTUM ===
RSI(14): {rsi} [{rsi_signal}]
Stochastic: K={stoch_k} D={stoch_d} [{stoch_signal}]
Williams %R: {wr} [{wr_signal}]
MFI: {mfi} [{mfi_signal}]
CCI: {cci} [{cci_signal}]
MACD Histogram: {macd_hist} [{macd_trend}]

=== VOLUME ===
OBV Trend: {obv_trend}
CMF(20): {cmf} [{cmf_signal}]
VWAP: {vwap} (price {vwap_position})

=== VOLATILITY ===
ATR(14): {atr} ({atr_pct}% of price)
BB Width: {bb_width}% | Position: {bb_pos}%
BB Squeeze: {squeeze}
Keltner Width: {kc_width}%

=== PATTERNS & DIVERGENCES ===
Candle Patterns: {patterns}
Divergences: {divergences}
Supports: {supports}
Resistances: {resistances}

=== CONFLUENCE SCORE: {confluence}% ===

DECISION: Is this a 90%+ probability trade? Output JSON."""


def _format_indicators_for_scanner(data: dict) -> str:
    """Форматирует индикаторы для промта сканера."""
    parts = []
    ema_d = data.get("ema", {})
    for k in ["EMA9", "EMA21", "EMA50", "EMA200"]:
        v = ema_d.get(k)
        if v:
            parts.append(f"  {k}: ${v:,.2f}")

    m = data.get("macd", {})
    parts.append(f"  MACD: {m.get('macd', '?')} | Signal: {m.get('signal', '?')} | Hist: {m.get('histogram', '?')}")

    bb = data.get("bollinger", {})
    parts.append(f"  BB: Upper=${bb.get('upper', 0):,.2f} Mid=${bb.get('middle', 0):,.2f} Lower=${bb.get('lower', 0):,.2f}")

    kc = data.get("keltner", {})
    if kc.get("upper"):
        parts.append(f"  Keltner: Upper=${kc['upper']:,.2f} Mid=${kc['middle']:,.2f} Lower=${kc['lower']:,.2f}")

    return "\n".join(parts)


def _build_scanner_user_text(symbol: str, timeframe: str, data: dict) -> str:
    """Собирает текст для DeepSeek."""
    ema_d = data.get("ema", {})
    rsi_d = data.get("rsi", {})
    macd_d = data.get("macd", {})
    stoch_d = data.get("stochastic", {})
    bb_d = data.get("bollinger", {})
    kc_d = data.get("keltner", {})
    atr_d = data.get("atr", {})
    adx_d = data.get("adx", {})
    obv_d = data.get("obv", {})
    ms_d = data.get("market_structure", {})
    st_d = data.get("supertrend", {})
    ich_d = data.get("ichimoku", {})
    psar_d = data.get("psar", {})
    vp_d = data.get("volume_profile", [])
    divs = data.get("divergences", [])
    cp = data.get("candle_patterns", [])

    # RSI signal
    rsi_v = rsi_d.get("value", 0)
    rsi_sig = rsi_d.get("signal", "neutral")

    # Stoch
    stoch_k = stoch_d.get("k", 0)
    stoch_d_val = stoch_d.get("d", 0)
    stoch_sig = stoch_d.get("signal", "neutral")

    # WR
    wr = data.get("williams_r", 0)
    wr_sig = "overbought" if wr and wr > -20 else "oversold" if wr and wr < -80 else "neutral"

    # MFI
    mfi_v = data.get("mfi", 0)
    mfi_sig = "overbought" if mfi_v and mfi_v > 80 else "oversold" if mfi_v and mfi_v < 20 else "neutral"

    # CCI
    cci_v = data.get("cci", 0)
    cci_sig = "overbought" if cci_v and cci_v > 100 else "oversold" if cci_v and cci_v < -100 else "neutral"

    # CMF
    cmf_v = data.get("cmf", 0)
    cmf_sig = "bullish" if cmf_v and cmf_v > 0.1 else "bearish" if cmf_v and cmf_v < -0.1 else "neutral"

    # VWAP
    vwap_v = data.get("vwap", 0)
    current = data.get("current_price", 0)
    vwap_pos = "above" if current > vwap_v else "below"

    # ADX
    adx_v = adx_d.get("adx", 0)
    adx_str = adx_d.get("trend_strength", "unknown")

    # Confluence
    conf = data.get("confluence", {})

    return SIGNAL_USER_TEMPLATE.format(
        symbol=symbol.upper(),
        timeframe=timeframe,
        price=current,
        indicators_text=_format_indicators_for_scanner(data),
        ema_trend=data.get("ema_trend", "unknown"),
        adx=adx_v,
        adx_strength=adx_str,
        supertrend=f"{st_d.get('direction', '?')} [{st_d.get('signal', '?')}]",
        ichimoku=f"{ich_d.get('signal', '?')} (price {ich_d.get('price_position', '?')})",
        rsi=rsi_v,
        rsi_signal=rsi_sig,
        stoch_k=stoch_k,
        stoch_d=stoch_d_val,
        stoch_signal=stoch_sig,
        wr=wr,
        wr_signal=wr_sig,
        mfi=mfi_v,
        mfi_signal=mfi_sig,
        cci=cci_v,
        cci_signal=cci_sig,
        macd_hist=macd_d.get("histogram", "?"),
        macd_trend=macd_d.get("trend", "?"),
        obv_trend=obv_d.get("trend", "?"),
        cmf=cmf_v,
        cmf_signal=cmf_sig,
        vwap=vwap_v,
        vwap_position=vwap_pos,
        atr=atr_d.get("value", "?"),
        atr_pct=atr_d.get("percent", "?"),
        bb_width=bb_d.get("width", "?"),
        bb_pos=bb_d.get("position", "?"),
        squeeze="YES" if data.get("squeeze") else "NO",
        kc_width=kc_d.get("width", "?"),
        patterns=", ".join(cp) if cp else "none",
        divergences=", ".join(divs) if divs else "none",
        supports=", ".join(f"${s:,.2f}" for s in (data.get("supports", [])[:3])),
        resistances=", ".join(f"${r:,.2f}" for r in (data.get("resistances", [])[:3])),
        confluence=conf.get("score", 0),
    )


async def scan_single_pair(symbol: str, timeframe: str) -> dict | None:
    """Сканирует одну пару на одном таймфрейме (с ограничением конкурентности)."""
    async with _semaphore:
        return await _scan_single_pair_impl(symbol, timeframe)


async def _scan_single_pair_impl(symbol: str, timeframe: str) -> dict | None:
    candles = await fetch_ohlcv(symbol, timeframe, limit=100)
    if not candles or len(candles) < 30:
        return None

    data = calculate_all(candles)
    if "error" in data:
        return None

    conf = data.get("confluence", {})
    score = conf.get("score", 0)

    # Проверяем кэш: если индикаторы совпали — не тратим токены
    indicators_snapshot = {
        "rsi": data.get("rsi", {}).get("value"),
        "macd_hist": data.get("macd", {}).get("histogram"),
        "ema_trend": data.get("ema_trend", ""),
        "adx": data.get("adx", {}).get("adx"),
        "bb_position": data.get("bollinger", {}).get("position"),
        "stoch_k": data.get("stochastic", {}).get("k"),
        "supertrend": data.get("supertrend", {}).get("direction", ""),
        "cmf": data.get("cmf"),
        "cci": data.get("cci"),
    }
    cached = get_cached_analysis(symbol, timeframe, indicators_snapshot)
    if cached:
        return cached

    # Быстрая проверка: если конфлюэнс уже < 90 — не тратим токены
    if score < MIN_CONFLUENCE:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "confluence": score,
            "skip": True,
            "reason": f"Confluence {score}% < {MIN_CONFLUENCE}% threshold",
        }

    # Конфлюэнс >= 90 — отправляем в DeepSeek для финального подтверждения
    user_text = _build_scanner_user_text(symbol, timeframe, data)

    try:
        raw_response = await call_deepseek(SIGNAL_SYSTEM_PROMPT, user_text)
        result = _parse_signal_response(raw_response)
        if result:
            result["indicators"] = indicators_snapshot
            result["indicators"]["confluence"] = score
            # Сохраняем в кэш для повторных вызовов
            save_analysis_cache(symbol, timeframe, indicators_snapshot, result)
            return result
    except Exception as e:
        logger.error("DeepSeek error for %s %s: %s", symbol, timeframe, e)

    return None


def _parse_signal_response(raw: str) -> dict | None:
    """Парсит ответ DeepSeek, нормализуя формат."""
    try:
        data = parse_json_response(raw)
        if data.get("signal"):
            # Нормализация take_profit
            if "take_profit" in data and "take_profit_1" not in data:
                data["take_profit_1"] = data.pop("take_profit")
            data.pop("take_profit", None)

            # Нормализация направления
            direction = str(data.get("direction", "")).upper()
            if "КУПИТЬ" in direction or "BUY" in direction:
                data["direction"] = "ПОКУПКА"
            elif "ПРОДАТЬ" in direction or "SELL" in direction:
                data["direction"] = "ПРОДАЖА"

            return data
        return None
    except (ValueError, json.JSONDecodeError):
        return None


async def run_full_scan(exchanges: list[str] = None) -> list[dict]:
    """Полное сканирование рынка. Возвращает список сигналов."""
    if exchanges is None:
        exchanges = DEFAULT_EXCHANGES

    signals = []
    total_scanned = 0

    ex_names = ", ".join(EXCHANGES.get(e, {}).get("name", e) for e in exchanges)
    logger.info("Starting scan: exchanges=%s", ex_names)

    # Определяем тип биржи
    is_crypto = any(EXCHANGES.get(e, {}).get("type") == "crypto" for e in exchanges)
    is_forex = "pocket" in exchanges

    # Сканируем крипто пары (если выбраны крипто биржи)
    if is_crypto:
        logger.info("Scanning %d crypto symbols × %d TFs", len(SCAN_SYMBOLS), len(SCAN_TIMEFRAMES))
        for i in range(0, len(SCAN_SYMBOLS), 5):
            batch = SCAN_SYMBOLS[i:i + 5]
            tasks = []
            for symbol in batch:
                for tf in SCAN_TIMEFRAMES:
                    tasks.append(scan_single_pair(symbol, tf))

            results = await asyncio.gather(*tasks, return_exceptions=True)

            for result in results:
                total_scanned += 1
                if isinstance(result, Exception):
                    continue
                if result and not result.get("skip") and result.get("signal"):
                    confidence = result.get("confidence", 0)
                    if confidence >= MIN_CONFLUENCE:
                        result["available_on"] = [EXCHANGES[e]["name"] for e in exchanges if e in EXCHANGES and EXCHANGES[e].get("type") == "crypto"]
                        if not result.get("exchange"):
                            crypto_ex = [e for e in exchanges if EXCHANGES.get(e, {}).get("type") == "crypto"]
                            result["exchange"] = EXCHANGES[crypto_ex[0]]["name"] if crypto_ex else "Binance"
                        signals.append(result)
                        save_signal_history(result)
                        logger.info("CRYPTO SIGNAL: %s %s %s conf=%d%%",
                                    result.get("direction"), result.get("pair"),
                                    result.get("timeframe"), confidence)

            await asyncio.sleep(0.5)

    # Сканируем форекс пары (если выбран Pocket Option)
    if is_forex:
        logger.info("Scanning %d forex pairs for Pocket Option via Investing.com", len(FOREX_SCAN_PAIRS))
        forex_tasks = [scan_forex_pair(pair) for pair in FOREX_SCAN_PAIRS]
        forex_results = await asyncio.gather(*forex_tasks, return_exceptions=True)

        for result in forex_results:
            total_scanned += 1
            if isinstance(result, Exception):
                continue
            if result and not result.get("skip") and result.get("signal"):
                confidence = result.get("confidence", 0)
                if confidence >= 85:
                    signals.append(result)
                    save_signal_history(result)
                    logger.info("FOREX SIGNAL: %s %s conf=%d%%",
                                result.get("direction"), result.get("pair"), confidence)

    logger.info("Scan complete: %d scanned, %d signals", total_scanned, len(signals))
    signals.sort(key=lambda x: x.get("confidence", 0), reverse=True)
    return signals


async def scan_forex_pair(pair: str) -> dict | None:
    """Сканирует форекс пару через Investing.com аналитику."""
    try:
        data = await fetch_full_analysis(pair)
        if not data or not data.get("signal"):
            return None

        signal = data.get("signal", "НЕЙТРАЛЬНО")
        strength = data.get("strength", 0)

        if strength < 70 or signal == "НЕЙТРАЛЬНО":
            return {
                "symbol": pair,
                "timeframe": "M5",
                "confluence": strength,
                "skip": True,
                "reason": f"Signal strength {strength}% < 70%",
            }

        user_text = _build_forex_user_text(pair, data)
        raw_response = await call_deepseek(FOREX_SIGNAL_PROMPT, user_text)
        result = _parse_signal_response(raw_response)

        if result:
            result["source"] = "Investing.com"
            result["exchange"] = "Pocket Option"
            result["investing_data"] = data
            return result

    except Exception as e:
        logger.error("Forex scan error for %s: %s", pair, e)

    return None


def _build_forex_user_text(pair: str, data: dict) -> str:
    """Собирает текст для DeepSeek для форекс пары."""
    signal = data.get("signal", "?")
    strength = data.get("strength", 0)
    osc = data.get("oscillators", {})
    ma = data.get("moving_averages", {})
    pivots = data.get("pivot_points", {})

    osc_lines = []
    if "rsi" in osc:
        osc_lines.append(f"  RSI({osc['rsi']['period']}): {osc['rsi']['value']}")
    if "stochastic" in osc:
        osc_lines.append(f"  Stochastic: K={osc['stochastic']['k']} D={osc['stochastic']['d']}")
    if "cci" in osc:
        osc_lines.append(f"  CCI: {osc['cci']}")
    if "adx" in osc:
        osc_lines.append(f"  ADX: {osc['adx']}")
    if "williams_r" in osc:
        osc_lines.append(f"  Williams %R: {osc['williams_r']}")
    if "macd" in osc:
        osc_lines.append(f"  MACD: {osc['macd']['value']} (Signal: {osc['macd']['signal']})")

    ma_lines = []
    for key, val in sorted(ma.items()):
        if key != "signal":
            ma_lines.append(f"  {key}: {val}")

    pivot_lines = []
    for level in ["S3", "S2", "S1", "PP", "R1", "R2", "R3"]:
        if level in pivots:
            pivot_lines.append(f"  {level}: {pivots[level]}")

    return f"""Проанализируй форекс пару для Pocket Option (бинарные опционы).

ПАРА: {pair}
ИСТОЧНИК: Investing.com

=== ОБЩИЙ СИГНАЛ ===
Сигнал: {signal} (сила: {strength}%)
Buy голосов: {data.get('buy_votes', 0)}
Sell голосов: {data.get('sell_votes', 0)}
Neutral голосов: {data.get('neutral_votes', 0)}

=== ОСЦИЛЛЯТОРЫ ===
{chr(10).join(osc_lines) if osc_lines else 'Нет данных'}

=== СКОЛЬЗЯЩИЕ СРЕДНИЕ ===
Сигнал MA: {ma.get('signal', '?')}
{chr(10).join(ma_lines) if ma_lines else 'Нет данных'}

=== PIVOT POINTS ===
{chr(10).join(pivot_lines) if pivot_lines else 'Нет данных'}

=== КОНТЕКСТ ===
Pocket Option — бинарные опционы.
Сделки длятся 1-10 минут.
Нужен ЧЁТКИЙ сигнал: ПОКУПКА или ПРОДАЖА."""


FOREX_SIGNAL_PROMPT = """Ты — TradeSignal AI для бинарных опционов (Pocket Option). Оцени аналитику Investing.com и дай ЧЁТКИЙ сигнал.

ОБЯЗАТЕЛЬНО: ВСЕ ответы — ТОЛЬКО НА РУССКОМ ЯЗЫКЕ.

ПРАВИЛА:
1. Ты получаешь аналитику с Investing.com для форекс пары.
2. Pocket Option — бинарные опционы:
   - Сделки длятся 1-10 минут
   - Прогноз: цена будет ВЫШЕ или НИЖЕ через N минут
3. ОБЯЗАН проверить:
   - Общий сигнал Investing.com (Buy/Sell + сила)
   - Осцилляторы (RSI, Stochastic, MACD, CCI, ADX)
   - Скользящие средние (EMA, SMA)
   - Pivot Points (уровни S/R)
4. Если уверенность >= 85% — выдавай сигнал.
5. Если < 85% — НЕ выдавай сигнал.

ФОРМАТ ОТВЕТА (строгий JSON, ВСЕ текстовые поля НА РУССКОМ):
{
  "signal": true/false,
  "confidence": 92,
  "direction": "ПОКУПКА" или "ПРОДАЖА",
  "pair": "EUR/USD",
  "exchange": "Pocket Option",
  "timeframe": "M5",
  "entry_price": 1.08450,
  "trade_duration": "5 мин",
  "reasoning": "Подробное объяснение НА РУССКОМ: какие индикаторы подтверждают сигнал"
}

Будь ОЧЕНЬ строг. Только сигналы с 85%+."""


# ─── Форматирование сообщений ───────────────────────────────

def format_signal_message(signal: dict) -> str:
    """Форматирует сигнал для отправки в Telegram."""
    direction = signal.get("direction", "?")
    pair = signal.get("pair", "?")
    confidence = signal.get("confidence", 0)
    entry = signal.get("entry_price", 0)
    duration = signal.get("trade_duration", "?")
    exchange = signal.get("exchange", "Binance")
    tf = signal.get("timeframe", "?")
    reasoning = signal.get("reasoning", "")

    if "ПОКУПКА" in str(direction) or "BUY" in str(direction):
        emoji = "🟢"
        dir_text = "ПОКУПКА"
    else:
        emoji = "🔴"
        dir_text = "ПРОДАЖА"

    lines = [
        f"{emoji} СИГНАЛ: {dir_text} {pair}",
        f"",
        f"📊 Площадка: {exchange}",
        f"⏱ Таймфрейм: {tf}",
        f"🎯 Уверенность: {confidence}%",
        f"",
        f"💰 Вход: {entry}",
        f"⏰ Длительность: {duration}",
    ]

    available = signal.get("available_on", [])
    if available and len(available) > 1:
        lines.append(f"🏦 Доступно на: {', '.join(available)}")

    lines.append("")
    lines.append("📝 Почему:")
    lines.append(f"{reasoning}")

    ind = signal.get("indicators", {})
    if ind:
        lines.append("")
        lines.append("📊 Индикаторы:")
        if ind.get("rsi"): lines.append(f"  RSI: {ind['rsi']}")
        if ind.get("adx"): lines.append(f"  ADX: {ind['adx']}")
        if ind.get("supertrend"): lines.append(f"  SuperTrend: {ind['supertrend']}")
        if ind.get("confluence"): lines.append(f"  Конфлюэнс: {ind['confluence']}%")

    return "\n".join(lines)
