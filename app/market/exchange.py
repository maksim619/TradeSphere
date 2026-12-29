# ═══════════════════════════════════════════════════════════════
# TradeSphere — загрузка свечей OHLCV с Binance (без API-ключа)
# ═══════════════════════════════════════════════════════════════

import asyncio
import aiohttp

from app.ai.http_client import get_session
from app.settings_store import get_enabled_exchanges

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
    """Нормализует запрос в символ биржи: btc → BTCUSDT, BTC/USDT → BTCUSDT,
    BTCUSDT.P (перпетуал Bybit) → BTCUSDT."""
    q = query.strip().lower().replace("/", "").replace("-", "").replace(" ", "")
    q = q.split(".")[0]           # BTCUSDT.P → btcusdt
    if q.endswith("perp"):
        q = q[:-4]
    if not q:
        return "BTCUSDT"
    if q in SYMBOL_MAP:
        return SYMBOL_MAP[q]
    if q.endswith("usdt"):
        return q.upper()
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
    """Загружает свечи с выбранной в настройках биржи (только с неё)."""
    interval, limit = TF_MAP.get(timeframe, ("5m", 100))
    enabled = list(get_enabled_exchanges())
    exchange = enabled[0] if enabled else "binance"
    if exchange in ("binance", "bybit", "okx"):
        return await fetch_ohlcv_exchange(symbol, interval, limit, exchange, market="spot")
    return []


# ─── Мультибиржевой фетчер (Binance / Bybit / OKX) ───────────

BYBIT_INTERVALS = {"1m": "1", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "4h": "240", "1d": "D"}
OKX_INTERVALS = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H", "4h": "4H", "1d": "1D"}


BINANCE_FAPI = "https://fapi.binance.com/fapi/v1"
PERP_EXCHANGES = ("binance", "bybit", "okx", "bitget", "gate")  # есть USDT-перпетуал


async def fetch_ohlcv_exchange(symbol: str, interval: str = "5m", limit: int = 100,
                               exchange: str = "binance", market: str = "spot") -> list[dict]:
    """Загружает свечи с указанной биржи (binance | bybit | okx).

    market="spot" | "perp" — для перпетуала берутся контракты USDT-M/linear/swap,
    как их видит трейдер в терминале. Fallback — Binance spot.
    """
    exchange = (exchange or "binance").lower()
    market = "perp" if market == "perp" and exchange in PERP_EXCHANGES else "spot"

    if exchange == "binance":
        if market == "perp":
            # USDT-M фьючерс Binance — тот же формат klines
            session = get_session()
            try:
                params = {"symbol": resolve_symbol(symbol), "interval": interval, "limit": limit}
                async with session.get(f"{BINANCE_FAPI}/klines", params=params,
                                       timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status == 200:
                        raw = await resp.json()
                        if isinstance(raw, list) and raw:
                            return [{
                                "time": k[0], "open": float(k[1]), "high": float(k[2]),
                                "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                            } for k in raw]
            except Exception:
                pass
        return await fetch_ohlcv(symbol, interval, limit)

    sym = resolve_symbol(symbol)
    session = get_session()
    try:
        if exchange == "bybit":
            url = "https://api.bybit.com/v5/market/kline"
            params = {"category": "linear" if market == "perp" else "spot",
                      "symbol": sym,
                      "interval": BYBIT_INTERVALS.get(interval, "5"), "limit": limit}
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return []
                raw = await resp.json()
            rows = (raw.get("result") or {}).get("list") or []
            candles = [{
                "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
            } for k in rows if len(k) >= 6]
            candles.reverse()  # Bybit отдаёт новые свечи первыми
        elif exchange == "okx":
            url = "https://www.okx.com/api/v5/market/candles"
            inst_id = sym.replace("USDT", "-USDT-SWAP") if market == "perp" \
                else sym.replace("USDT", "-USDT")
            params = {"instId": inst_id,
                      "bar": OKX_INTERVALS.get(interval, "5m"), "limit": limit}
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return []
                raw = await resp.json()
            rows = raw.get("data") or []
            candles = [{
                "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
            } for k in rows if len(k) >= 6]
            candles.reverse()  # OKX тоже новые первыми
        else:
            # Другие биржи не подменяем Binance — иначе выбор биржи
            # в настройках перестаёт быть эксклюзивным.
            return []
    except Exception:
        return []

    return candles


async def fetch_candles_for_platform(symbol: str, timeframe: str = "auto",
                                     exchange: str = "binance",
                                     market: str = "spot") -> list[dict]:
    """Свечи для анализа скриншота с учётом выбранной биржи пользователя."""
    interval, limit = TF_MAP.get(timeframe, ("5m", 100))
    # Секундные ТФ существуют только у некоторых платформ (Pocket Option и т.п.) —
    # публичные криптобиржи их не отдают, берём минутные.
    if interval.endswith("s"):
        interval = "1m"
        limit = 60
    return await fetch_ohlcv_exchange(symbol, interval, limit, exchange, market=market)


# ─── Сравнение цен между биржами ────────────────────────────

EXCHANGE_LABELS = {
    "binance": "Binance", "bybit": "Bybit", "okx": "OKX",
    "bitget": "Bitget", "kucoin": "KuCoin", "gate": "Gate.io", "htx": "HTX",
}
PRICE_EXCHANGES = tuple(EXCHANGE_LABELS)


async def fetch_price(symbol: str, exchange: str, market: str = "spot") -> float | None:
    """Текущая цена на указанной бирже. None — если биржа/рынок недоступен.

    market="spot" — спот-пара; "perp" — USDT-перпетуал/фьючерс (как в терминале трейдера).
    Для kucoin/htx перпетуал не поддерживается.
    """
    sym = resolve_symbol(symbol)
    exchange = (exchange or "").lower()
    if exchange not in EXCHANGE_LABELS:
        return None
    if market == "perp":
        if exchange not in PERP_EXCHANGES:
            return None
        return await _fetch_perp_price(symbol, exchange)
    session = get_session()
    url, params = "", {}
    try:
        if exchange == "binance":
            url, params = "https://api.binance.com/api/v3/ticker/price", {"symbol": sym}
        elif exchange == "bybit":
            url = "https://api.bybit.com/v5/market/tickers"
            params = {"category": "spot", "symbol": sym}
        elif exchange == "okx":
            url = "https://www.okx.com/api/v5/market/ticker"
            params = {"instId": sym.replace("USDT", "-USDT")}
        elif exchange == "bitget":
            url = "https://api.bitget.com/api/v2/spot/market/ticker"
            params = {"symbol": sym}
        elif exchange == "kucoin":
            url = "https://api.kucoin.com/api/v1/market/orderLevel1"
            params = {"symbol": sym.replace("USDT", "-USDT")}
        elif exchange == "gate":
            url = "https://api.gateio.ws/api/v4/spot/ticker"
            pair = sym[:-4] + "_USDT" if sym.endswith("USDT") else sym
            params = {"currency_pair": pair}
        elif exchange == "htx":
            url = "https://api.huobi.pro/market/detail/merged"
            params = {"symbol": sym.lower()}

        async with session.get(url, params=params,
                               timeout=aiohttp.ClientTimeout(total=4)) as resp:
            if resp.status != 200:
                return None
            raw = await resp.json()

        if exchange == "binance":
            return float(raw["price"])
        if exchange == "bybit":
            rows = (raw.get("result") or {}).get("list") or []
            return float(rows[0]["lastPrice"]) if rows else None
        if exchange == "okx":
            rows = raw.get("data") or []
            return float(rows[0]["last"]) if rows else None
        if exchange == "bitget":
            return float(raw["data"]["lastPr"])
        if exchange == "kucoin":
            return float(raw["price"])
        if exchange == "gate":
            rows = raw if isinstance(raw, list) else []
            return float(rows[0]["last"]) if rows else None
        if exchange == "htx":
            return float(raw["tick"]["close"])
    except Exception:
        return None
    return None


async def _fetch_perp_price(symbol: str, exchange: str) -> float | None:
    """Цена USDT-перпетуала (Binance USDT-M / Bybit linear / OKX swap / Bitget / Gate)."""
    sym = resolve_symbol(symbol)
    session = get_session()
    pair = sym[:-4] + "_USDT" if sym.endswith("USDT") else sym
    try:
        if exchange == "binance":
            url, params = f"{BINANCE_FAPI}/lastPrice", {"symbol": sym}
        elif exchange == "bybit":
            url, params = "https://api.bybit.com/v5/market/tickers", \
                {"category": "linear", "symbol": sym}
        elif exchange == "okx":
            url, params = "https://www.okx.com/api/v5/market/ticker", \
                {"instId": sym.replace("USDT", "-USDT-SWAP")}
        elif exchange == "bitget":
            url, params = "https://api.bitget.com/api/v2/mix/market/ticker", \
                {"productType": "usdt-futures", "symbol": sym}
        elif exchange == "gate":
            url, params = "https://api.gateio.ws/api/v4/futures/usdt/tickers", \
                {"contract": pair}
        else:
            return None

        async with session.get(url, params=params,
                               timeout=aiohttp.ClientTimeout(total=4)) as resp:
            if resp.status != 200:
                return None
            raw = await resp.json()

        if exchange == "binance":
            return float(raw["lastPrice"])
        if exchange == "bybit":
            rows = (raw.get("result") or {}).get("list") or []
            return float(rows[0]["lastPrice"]) if rows else None
        if exchange == "okx":
            rows = raw.get("data") or []
            return float(rows[0]["last"]) if rows else None
        if exchange == "bitget":
            rows = raw.get("data") or []
            return float(rows[0]["lastPr"]) if rows else None
        if exchange == "gate":
            rows = raw if isinstance(raw, list) else []
            return float(rows[0]["last"]) if rows else None
    except Exception:
        return None
    return None


async def fetch_exchange_prices(symbol: str,
                                exchanges: tuple | None = None,
                                market: str = "spot") -> dict[str, float]:
    """Цены одного символа на выбранных биржах параллельно.
    market="spot" | "perp". Возвращает {"binance": 78471.2, ...} (только успешные)."""
    if exchanges is None:
        exchanges = tuple(get_enabled_exchanges())
    if market == "perp":
        exchanges = tuple(ex for ex in exchanges if ex in PERP_EXCHANGES)
    results = await asyncio.gather(
        *(fetch_price(symbol, ex, market=market) for ex in exchanges)
    )
    return {ex: price for ex, price in zip(exchanges, results) if price}


def _fmt_price(p: float) -> str:
    if p >= 1:
        return f"{p:,.2f}"
    text = f"{p:.8f}".rstrip("0")
    return text if text else str(p)


def summarize_prices(prices: dict[str, float], selected: str | None = None,
                     market: str = "spot") -> dict | None:
    """Структурированное сравнение: цены по биржам, разница, средняя."""
    if not prices:
        return None
    order = [ex for ex in PRICE_EXCHANGES if ex in prices]
    if not order:
        return None
    labeled = {EXCHANGE_LABELS[ex]: round(prices[ex], 8) for ex in order}
    hi_ex = max(order, key=lambda e: prices[e])
    lo_ex = min(order, key=lambda e: prices[e])
    diff = prices[hi_ex] - prices[lo_ex]
    pct = (diff / prices[lo_ex] * 100) if prices[lo_ex] else 0.0
    return {
        "market": market,
        "prices": labeled,
        "selected": EXCHANGE_LABELS.get(selected) if selected in prices else None,
        "highest": EXCHANGE_LABELS[hi_ex],
        "lowest": EXCHANGE_LABELS[lo_ex],
        "diff_abs": round(diff, 8),
        "diff_pct": round(pct, 4),
        "avg": round(sum(prices[e] for e in order) / len(order), 8),
        "count": len(order),
    }


def format_price_comparison(summary: dict) -> str:
    """Текстовый блок сравнения цен — для промта AI."""
    market_label = "ПЕРПЕТУАЛ (USDT-контракты)" if summary.get("market") == "perp" \
        else "СПОТ"
    lines = [f"═══ СРАВНЕНИЕ ЦЕН · {market_label} · НА БИРЖАХ (на момент запроса) ═══"]
    for name, price in summary["prices"].items():
        mark = " ← ВЫБРАНА ПОЛЬЗОВАТЕЛЕМ" if summary.get("selected") == name else ""
        lines.append(f"{name}: {_fmt_price(price)}{mark}")
    lines.append(
        f"Разница (макс {summary['highest']} − мин {summary['lowest']}): "
        f"{_fmt_price(summary['diff_abs'])} = {summary['diff_pct']:.3f}% "
        f"· средняя {_fmt_price(summary['avg'])}"
    )
    lines.append("Норма для крупных бирж — до 0.05%; большее расхождение = "
                 "узкая ликвидность, разные сети/токены или локальный арбитраж.")
    lines.append("═══════════════════════════════════════════════════════════════")
    return "\n".join(lines)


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
