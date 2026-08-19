# ═══════════════════════════════════════════════════════════════
# TradeSphere — парсер аналитики Investing.com
# Технический анализ для форекс пар (Pocket Option)
# ═══════════════════════════════════════════════════════════════

import json
import re

from bs4 import BeautifulSoup

from api.http_client import get_session
from logging_config import get_logger

logger = get_logger("tradesphere.investing")

INVESTING_BASE = "https://www.investing.com"

# Форекс пары для Pocket Option (slug — для URL Investing.com, id — внутренний номер)
FOREX_PAIRS = {
    # Мажоры
    "EUR/USD": {"slug": "eur-usd", "id": "1"},
    "GBP/USD": {"slug": "gbp-usd", "id": "2"},
    "USD/JPY": {"slug": "usd-jpy", "id": "3"},
    "AUD/USD": {"slug": "aud-usd", "id": "4"},
    "USD/CHF": {"slug": "usd-chf", "id": "5"},
    "NZD/USD": {"slug": "nzd-usd", "id": "6"},
    "USD/CAD": {"slug": "usd-cad", "id": "7"},
    # Кроссы EUR
    "EUR/GBP": {"slug": "eur-gbp", "id": "8"},
    "EUR/JPY": {"slug": "eur-jpy", "id": "9"},
    "EUR/CHF": {"slug": "eur-chf", "id": "21"},
    "EUR/AUD": {"slug": "eur-aud", "id": "12"},
    "EUR/CAD": {"slug": "eur-cad", "id": "22"},
    "EUR/NZD": {"slug": "eur-nzd", "id": "23"},
    # Кроссы GBP
    "GBP/JPY": {"slug": "gbp-jpy", "id": "10"},
    "GBP/CHF": {"slug": "gbp-chf", "id": "24"},
    "GBP/AUD": {"slug": "gbp-aud", "id": "13"},
    "GBP/CAD": {"slug": "gbp-cad", "id": "25"},
    "GBP/NZD": {"slug": "gbp-nzd", "id": "26"},
    # Кроссы AUD / NZD
    "AUD/JPY": {"slug": "aud-jpy", "id": "11"},
    "AUD/CAD": {"slug": "aud-cad", "id": "27"},
    "AUD/CHF": {"slug": "aud-chf", "id": "28"},
    "AUD/NZD": {"slug": "aud-nzd", "id": "29"},
    "NZD/JPY": {"slug": "nzd-jpy", "id": "30"},
    "NZD/CAD": {"slug": "nzd-cad", "id": "31"},
    "NZD/CHF": {"slug": "nzd-chf", "id": "32"},
    # Кроссы CAD / CHF
    "CAD/JPY": {"slug": "cad-jpy", "id": "33"},
    "CAD/CHF": {"slug": "cad-chf", "id": "34"},
    "CHF/JPY": {"slug": "chf-jpy", "id": "35"},
    # Экзотика USD
    "USD/MXN": {"slug": "usd-mxn", "id": "17"},
    "USD/PLN": {"slug": "usd-pln", "id": "36"},
    "USD/RUB": {"slug": "usd-rub", "id": "37"},
    "USD/TRY": {"slug": "usd-try", "id": "14"},
    "USD/ZAR": {"slug": "usd-zar", "id": "15"},
    "USD/SGD": {"slug": "usd-sgd", "id": "18"},
    "USD/HKD": {"slug": "usd-hkd", "id": "19"},
    "USD/THB": {"slug": "usd-thb", "id": "20"},
    "USD/CNH": {"slug": "usd-cnh", "id": "38"},
    "USD/DKK": {"slug": "usd-dkk", "id": "39"},
    "USD/SEK": {"slug": "usd-sek", "id": "40"},
    "USD/NOK": {"slug": "usd-nok", "id": "41"},
    # Экзотика EUR
    "EUR/TRY": {"slug": "eur-try", "id": "16"},
    "EUR/SEK": {"slug": "eur-sek", "id": "42"},
    "EUR/NOK": {"slug": "eur-nok", "id": "43"},
    "EUR/DKK": {"slug": "eur-dkk", "id": "44"},
    "EUR/PLN": {"slug": "eur-pln", "id": "45"},
    "EUR/MXN": {"slug": "eur-mxn", "id": "46"},
    "EUR/ZAR": {"slug": "eur-zar", "id": "47"},
    # Экзотика GBP
    "GBP/TRY": {"slug": "gbp-try", "id": "48"},
    "GBP/ZAR": {"slug": "gbp-zar", "id": "49"},
    "GBP/MXN": {"slug": "gbp-mxn", "id": "50"},
    "GBP/NOK": {"slug": "gbp-nok", "id": "51"},
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


async def fetch_technical_analysis(pair: str) -> dict | None:
    """Получить технический анализ с Investing.com для пары."""
    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return None

    url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-technical"
    session = get_session()
    try:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            if resp.status != 200:
                logger.warning("Investing.com returned %d for %s", resp.status, pair)
                return None
            html = await resp.text()
    except Exception as e:
        logger.error("Failed to fetch Investing.com for %s: %s", pair, e)
        return None

    return _parse_technical_page(html, pair)


async def fetch_technical_summary(pair: str) -> dict | None:
    """Получить сводку теханализа (сигналы Buy/Sell/Neutral)."""
    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return None

    url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-technical"
    session = get_session()
    try:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()
    except Exception:
        return None

    return _parse_summary(html, pair)


async def fetch_oscillators(pair: str) -> dict | None:
    """Получить данные осцилляторов."""
    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return None

    url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-technical"
    session = get_session()
    try:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()
    except Exception:
        return None

    return _parse_oscillators(html, pair)


async def fetch_moving_averages(pair: str) -> dict | None:
    """Получить данные скользящих средних."""
    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return None

    url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-technical"
    session = get_session()
    try:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()
    except Exception:
        return None

    return _parse_moving_averages(html, pair)


async def fetch_pivot_points(pair: str) -> dict | None:
    """Получить Pivot Points."""
    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return None

    url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-pivot"
    session = get_session()
    try:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()
    except Exception:
        return None

    return _parse_pivot_points(html, pair)


async def fetch_full_analysis(pair: str) -> dict:
    """Полный анализ пары: техника + осцилляторы + MA + pivots.
    Оптимизировано: одна HTML-страница для техники/осцилляторов/MA, отдельный запрос для pivots."""
    import asyncio

    pair_info = FOREX_PAIRS.get(pair)
    if not pair_info:
        return {}

    # Один запрос для техники + осцилляторов + MA (все на одной странице)
    tech_url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-technical"
    pivot_url = f"{INVESTING_BASE}/currencies/{pair_info['slug']}-pivot"
    session = get_session()

    async def _fetch_html(url: str) -> str:
        try:
            async with session.get(url, headers=HEADERS, timeout=15) as resp:
                if resp.status != 200:
                    return ""
                return await resp.text()
        except Exception:
            return ""

    tech_html_task, pivot_html_task = await asyncio.gather(
        _fetch_html(tech_url), _fetch_html(pivot_url),
    )

    result = {
        "pair": pair,
        "source": "Investing.com",
    }

    if tech_html_task:
        summary = _parse_summary(tech_html_task, pair)
        oscillators = _parse_oscillators(tech_html_task, pair)
        ma = _parse_moving_averages(tech_html_task, pair)
        if summary:
            result.update(summary)
        if oscillators:
            result["oscillators"] = oscillators
        if ma:
            result["moving_averages"] = ma

    if pivot_html_task:
        pivots = _parse_pivot_points(pivot_html_task, pair)
        if pivots:
            result["pivot_points"] = pivots

    return result


def _parse_summary(html: str, pair: str) -> dict | None:
    """Парсинг общей сводки теханализа."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}

    # Ищем таблицу Summary
    summary_text = soup.get_text()

    # Ищем сигналы Buy/Sell/Neutral
    buy_count = len(re.findall(r'\bBuy\b', summary_text))
    sell_count = len(re.findall(r'\bSell\b', summary_text))
    neutral_count = len(re.findall(r'\bNeutral\b', summary_text))

    total = buy_count + sell_count + neutral_count
    if total > 0:
        if buy_count > sell_count and buy_count > neutral_count:
            signal = "ПОКУПКА"
            strength = round(buy_count / total * 100)
        elif sell_count > buy_count and sell_count > neutral_count:
            signal = "ПРОДАЖА"
            strength = round(sell_count / total * 100)
        else:
            signal = "НЕЙТРАЛЬНО"
            strength = round(max(buy_count, sell_count, neutral_count) / total * 100)

        result["signal"] = signal
        result["strength"] = strength
        result["buy_votes"] = buy_count
        result["sell_votes"] = sell_count
        result["neutral_votes"] = neutral_count

    # Ищем timeframe
    for tf_name in ["Минута", "5 минут", "15 минут", "Час", "4 Часа", "День", "Неделя", "Месяц"]:
        if tf_name in summary_text:
            result["timeframe"] = tf_name
            break

    # Ищем цены
    price_match = re.search(r'(\d+\.\d{4,6})', summary_text)
    if price_match:
        result["current_price"] = float(price_match.group(1))

    return result if result.get("signal") else None


def _parse_oscillators(html: str, pair: str) -> dict | None:
    """Парсинг осцилляторов."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}

    text = soup.get_text()

    # RSI
    rsi_match = re.search(r'RSI\s*\((\d+)\)\s*.*?(\d+\.?\d*)', text)
    if rsi_match:
        result["rsi"] = {"period": int(rsi_match.group(1)), "value": float(rsi_match.group(2))}

    # Stochastic
    stoch_match = re.search(r'Stochastic\s.*?(\d+\.?\d*)\s.*?(\d+\.?\d*)', text)
    if stoch_match:
        result["stochastic"] = {"k": float(stoch_match.group(1)), "d": float(stoch_match.group(2))}

    # CCI
    cci_match = re.search(r'CCI\s.*?(-?\d+\.?\d*)', text)
    if cci_match:
        result["cci"] = float(cci_match.group(1))

    # ADX
    adx_match = re.search(r'ADX\s.*?(\d+\.?\d*)', text)
    if adx_match:
        result["adx"] = float(adx_match.group(1))

    # Williams %R
    wr_match = re.search(r'Williams.*?(-?\d+\.?\d*)', text)
    if wr_match:
        result["williams_r"] = float(wr_match.group(1))

    # MACD
    macd_match = re.search(r'MACD\s.*?(-?\d+\.?\d*)\s.*?(-?\d+\.?\d*)', text)
    if macd_match:
        result["macd"] = {"value": float(macd_match.group(1)), "signal": float(macd_match.group(2))}

    return result if result else None


def _parse_moving_averages(html: str, pair: str) -> dict | None:
    """Парсинг скользящих средних."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}
    text = soup.get_text()

    # EMA/SMA значения
    for ma_type in ["EMA", "SMA"]:
        for period in [5, 10, 20, 50, 100, 200]:
            pattern = rf'{ma_type}\s*\({period}\)\s.*?(\d+\.?\d+)'
            match = re.search(pattern, text)
            if match:
                key = f"{ma_type}_{period}"
                result[key] = float(match.group(1))

    # Общий сигнал MA
    buy_count = len(re.findall(r'Buy', text[text.find("Moving Averages"):text.find("Moving Averages")+500] if "Moving Averages" in text else ""))
    sell_count = len(re.findall(r'Sell', text[text.find("Moving Averages"):text.find("Moving Averages")+500] if "Moving Averages" in text else ""))

    if buy_count > sell_count:
        result["signal"] = "ПОКУПКА"
    elif sell_count > buy_count:
        result["signal"] = "ПРОДАЖА"
    else:
        result["signal"] = "НЕЙТРАЛЬНО"

    return result if result else None


def _parse_pivot_points(html: str, pair: str) -> dict | None:
    """Парсинг Pivot Points."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}
    text = soup.get_text()

    # Classic Pivot
    classic_section = text[text.find("Classic"):text.find("Classic")+500] if "Classic" in text else ""

    for level in ["S3", "S2", "S1", "PP", "R1", "R2", "R3"]:
        match = re.search(rf'{level}\s.*?(\d+\.\d+)', classic_section)
        if match:
            result[level] = float(match.group(1))

    return result if result else None


def _parse_technical_page(html: str, pair: str) -> dict | None:
    """Полный парсинг страницы теханализа."""
    summary = _parse_summary(html, pair)
    oscillators = _parse_oscillators(html, pair)
    ma = _parse_moving_averages(html, pair)

    result = {"pair": pair}
    if summary:
        result.update(summary)
    if oscillators:
        result["oscillators"] = oscillators
    if ma:
        result["moving_averages"] = ma

    return result if len(result) > 1 else None


def format_investing_analysis(data: dict) -> str:
    """Форматирует анализ Investing.com для промта."""
    if not data:
        return ""

    parts = [f"[INVESTING.COM ANALYSIS — {data.get('pair', '?')}]"]

    signal = data.get("signal", "?")
    strength = data.get("strength", 0)
    parts.append(f"Overall Signal: {signal} ({strength}% strength)")
    parts.append(f"Votes: Buy={data.get('buy_votes', 0)} Sell={data.get('sell_votes', 0)} Neutral={data.get('neutral_votes', 0)}")

    osc = data.get("oscillators", {})
    if osc:
        parts.append("\nOscillators:")
        if "rsi" in osc:
            parts.append(f"  RSI({osc['rsi']['period']}): {osc['rsi']['value']}")
        if "stochastic" in osc:
            parts.append(f"  Stochastic: K={osc['stochastic']['k']} D={osc['stochastic']['d']}")
        if "cci" in osc:
            parts.append(f"  CCI: {osc['cci']}")
        if "adx" in osc:
            parts.append(f"  ADX: {osc['adx']}")
        if "williams_r" in osc:
            parts.append(f"  Williams %R: {osc['williams_r']}")
        if "macd" in osc:
            parts.append(f"  MACD: {osc['macd']['value']} (Signal: {osc['macd']['signal']})")

    ma = data.get("moving_averages", {})
    if ma:
        parts.append("\nMoving Averages:")
        parts.append(f"  Signal: {ma.get('signal', '?')}")
        for key, val in sorted(ma.items()):
            if key != "signal":
                parts.append(f"  {key}: {val}")

    pivots = data.get("pivot_points", {})
    if pivots:
        parts.append("\nPivot Points:")
        for level in ["S3", "S2", "S1", "PP", "R1", "R2", "R3"]:
            if level in pivots:
                parts.append(f"  {level}: {pivots[level]}")

    if data.get("current_price"):
        parts.append(f"\nCurrent Price: {data['current_price']}")

    return "\n".join(parts)
