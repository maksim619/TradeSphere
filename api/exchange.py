# ═══════════════════════════════════════════════════════════════
# TradeSphere — загрузка свечей OHLCV с Binance (без API-ключа)
# ═══════════════════════════════════════════════════════════════

import aiohttp
import time

from api.http_client import get_session

BINANCE_BASE = "https://api.binance.com/api/v3"

SYMBOL_MAP = {
    "btc": "BTCUSDT", "bitcoin": "BTCUSDT",
    "eth": "ETHUSDT", "ethereum": "ETHUSDT",
    "sol": "SOLUSDT", "solana": "SOLUSDT",
    "xrp": "XRPUSDT", "ripple": "XRPUSDT",
    "doge": "DOGEUSDT", "dogecoin": "DOGEUSDT",
    "ada": "ADAUSDT", "cardano": "ADAUSDT",
    "dot": "DOTUSDT", "polkadot": "DOTUSDT",
    "avax": "AVAXUSDT", "avalanche": "AVAXUSDT",
    "link": "LINKUSDT", "chainlink": "LINKUSDT",
    "ltc": "LTCUSDT", "litecoin": "LTCUSDT",
    "trx": "TRXUSDT", "tron": "TRXUSDT",
    "ton": "TONUSDT", "toncoin": "TONUSDT",
    "sui": "SUIUSDT",
    "pepe": "PEPEUSDT",
    "shib": "SHIBUSDT",
    "bnb": "BNBUSDT",
    "matic": "MATICUSDT", "polygon": "MATICUSDT",
    "arbitrum": "ARBUSDT",
}

TF_MAP = {
    "5s": ("1m", 5),      # 5s — берём 1m свечи, агрегируем
    "10s": ("1m", 10),
    "15s": ("1m", 15),
    "30s": ("1m", 30),
    "1m": ("1m", 60),
    "5m": ("5m", 60),
    "15m": ("15m", 60),
    "30m": ("30m", 60),
    "1h": ("1h", 100),
    "4h": ("4h", 100),
    "1d": ("1d", 100),
    "auto": ("5m", 100),
}


def resolve_symbol(query: str) -> str:
    q = query.strip().lower().replace("/", "").replace("-usdt", "")
    if q in SYMBOL_MAP:
        return SYMBOL_MAP[q]
    return q.upper() + "USDT"


async def fetch_ohlcv(symbol: str, interval: str = "5m", limit: int = 100) -> list[dict]:
    """Загружает свечи OHLCV с Binance.
    Возвращает список: [{"open": float, "high": float, "low": float, "close": float, "volume": float, "time": int}, ...]
    """
    sym = resolve_symbol(symbol)
    url = f"{BINANCE_BASE}/klines"
    params = {"symbol": sym, "interval": interval, "limit": limit}

    session = get_session()
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                return []
            raw = await resp.json()
    except Exception:
        return []

    candles = []
    for k in raw:
        candles.append({
            "time": k[0],
            "open": float(k[1]),
            "high": float(k[2]),
            "low": float(k[3]),
            "close": float(k[4]),
            "volume": float(k[5]),
        })
    return candles


async def fetch_candles_for_analysis(symbol: str, timeframe: str = "auto") -> list[dict]:
    """Загружает свечи, оптимальные для заданного таймфрейма."""
    interval, limit = TF_MAP.get(timeframe, ("5m", 100))
    return await fetch_ohlcv(symbol, interval, limit)


def format_candles_summary(candles: list[dict], timeframe: str) -> str:
    """Форматирует свечи в текстовый отчёт для промта."""
    if not candles:
        return ""

    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    volumes = [c["volume"] for c in candles]

    current = closes[-1]
    high_24 = max(highs[-min(len(highs), 288):])   # ~24h для 5m
    low_24 = min(lows[-min(len(lows), 288):])
    vol_avg = sum(volumes[-20:]) / 20 if len(volumes) >= 20 else sum(volumes) / len(volumes)
    vol_last = volumes[-1]
    vol_ratio = vol_last / vol_avg if vol_avg > 0 else 1.0

    last_5 = closes[-5:] if len(closes) >= 5 else closes
    price_change_5 = ((last_5[-1] - last_5[0]) / last_5[0]) * 100 if len(last_5) >= 2 else 0

    last_20 = closes[-20:] if len(closes) >= 20 else closes
    price_change_20 = ((last_20[-1] - last_20[0]) / last_20[0]) * 100 if len(last_20) >= 2 else 0

    parts = [
        f"[REAL {timeframe.upper()} OHLCV DATA — {len(candles)} candles]",
        f"Current: ${current:,.2f}",
        f"24h High: ${high_24:,.2f} | 24h Low: ${low_24:,.2f}",
        f"Range: ${high_24 - low_24:,.2f} ({((high_24 - low_24) / low_24 * 100) if low_24 else 0:.2f}%)",
        f"Last 5 candles change: {price_change_5:+.2f}%",
        f"Last 20 candles change: {price_change_20:+.2f}%",
        f"Volume now/avg(20): {vol_ratio:.2f}x {'(elevated)' if vol_ratio > 1.5 else '(normal)' if vol_ratio > 0.7 else '(low)'}",
        "",
        "Last 10 candles (OHLCV):",
    ]
    for c in candles[-10:]:
        chg = ((c["close"] - c["open"]) / c["open"] * 100) if c["open"] else 0
        bar = "▲" if chg >= 0 else "▼"
        parts.append(f"  O:{c['open']:,.2f} H:{c['high']:,.2f} L:{c['low']:,.2f} C:{c['close']:,.2f} V:{c['volume']:,.0f} {bar}{chg:+.2f}%")

    return "\n".join(parts)
