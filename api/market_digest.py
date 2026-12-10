# ═══════════════════════════════════════════════════════════════
# Рыночный дайджест: крипта, акции, сырьё, валюты.
# Потенциал считается как средний дневной диапазон/ATR в процентах.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import yfinance as yf

from api.brave import search_news
from api.coingecko import get_json
from api.response_cache import TTLCache

CACHE = TTLCache(ttl=300, maxsize=1)

CRYPTO_IDS = (
    "bitcoin,ethereum,solana,binancecoin,ripple,dogecoin,cardano,"
    "avalanche-2,chainlink,the-open-network"
)

ASSETS = {
    "stocks": [
        ("AAPL", "Apple"),
        ("MSFT", "Microsoft"),
        ("NVDA", "NVIDIA"),
        ("TSLA", "Tesla"),
    ],
    "commodities": [
        ("GC=F", "Золото"),
        ("CL=F", "Нефть WTI"),
        ("NG=F", "Газ"),
        ("HG=F", "Медь"),
    ],
    "forex": [
        ("EURUSD=X", "EUR/USD"),
        ("GBPUSD=X", "GBP/USD"),
        ("USDJPY=X", "USD/JPY"),
        ("USDCHF=X", "USD/CHF"),
    ],
}


def _yf_quote(ticker: str, name: str) -> dict | None:
    try:
        hist = yf.Ticker(ticker).history(
            period="1mo", interval="1d", auto_adjust=False
        )
        if hist is None or len(hist) < 8:
            return None
        closes = hist["Close"].dropna()
        highs = hist["High"].dropna()
        lows = hist["Low"].dropna()
        if len(closes) < 8:
            return None
        last = float(closes.iloc[-1])
        prev = float(closes.iloc[-2])
        week = float(closes.iloc[-7])
        atr = float((highs.iloc[-14:] - lows.iloc[-14:]).mean())
        return {
            "name": name,
            "ticker": ticker,
            "price": last,
            "change_24h": (last / prev - 1) * 100 if prev else 0,
            "change_7d": (last / week - 1) * 100 if week else 0,
            "potential": abs(atr / last * 100) if last else 0,
        }
    except Exception:
        return None


BINANCE_SYMBOLS = {
    "BTCUSDT": "Bitcoin",
    "ETHUSDT": "Ethereum",
    "SOLUSDT": "Solana",
    "BNBUSDT": "BNB",
    "XRPUSDT": "XRP",
    "DOGEUSDT": "Dogecoin",
    "ADAUSDT": "Cardano",
    "AVAXUSDT": "Avalanche",
    "LINKUSDT": "Chainlink",
    "TONUSDT": "Toncoin",
}


def _binance_sync() -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor

    import requests

    symbols = list(BINANCE_SYMBOLS)
    tickers = requests.get(
        "https://api.binance.com/api/v3/ticker/24hr",
        params={"symbols": json.dumps(symbols, separators=(",", ":"))},
        timeout=15,
    ).json()
    if not isinstance(tickers, list):
        return []

    def _week_close(symbol: str):
        try:
            rows = requests.get(
                "https://api.binance.com/api/v3/klines",
                params={"symbol": symbol, "interval": "1d", "limit": 8},
                timeout=10,
            ).json()
            return float(rows[-8][4])
        except (requests.RequestException, ValueError, TypeError, IndexError):
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        weekly = dict(zip(symbols, pool.map(_week_close, symbols)))

    result = []
    for item in tickers:
        symbol = item.get("symbol")
        try:
            price = float(item.get("lastPrice"))
            high = float(item.get("highPrice"))
            low = float(item.get("lowPrice"))
        except (TypeError, ValueError):
            continue
        week = weekly.get(symbol)
        result.append({
            "name": BINANCE_SYMBOLS.get(symbol, symbol),
            "ticker": symbol.removesuffix("USDT"),
            "price": price,
            "change_24h": float(item.get("priceChangePercent") or 0),
            "change_7d": (price / week - 1) * 100 if week else 0,
            "potential": abs((high - low) / price * 100) if price else 0,
        })
    return result


async def _crypto_binance() -> list[dict]:
    """Резервный источник крипты, если CoinGecko недоступен/залимичен."""
    try:
        return await asyncio.to_thread(_binance_sync)
    except Exception:
        return []


async def _crypto() -> list[dict]:
    url = "https://api.coingecko.com/api/v3/coins/markets"
    data = await get_json(url, params={
        "vs_currency": "usd",
        "ids": CRYPTO_IDS,
        "order": "market_cap_desc",
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    })
    if not data:
        return await _crypto_binance()
    result = []
    for c in data:
        price = float(c.get("current_price") or 0)
        high = float(c.get("high_24h") or price)
        low = float(c.get("low_24h") or price)
        result.append({
            "name": c.get("name") or "?",
            "ticker": (c.get("symbol") or "").upper(),
            "price": price,
            "change_24h": float(c.get("price_change_percentage_24h") or 0),
            "change_7d": float(
                c.get("price_change_percentage_7d_in_currency") or 0
            ),
            "potential": abs((high - low) / price * 100) if price else 0,
        })
    if not result:
        return await _crypto_binance()
    return result


async def _category(items: list[tuple[str, str]]) -> list[dict]:
    quotes = await asyncio.gather(
        *(asyncio.to_thread(_yf_quote, ticker, name) for ticker, name in items)
    )
    return [q for q in quotes if q]


def _yf_news_sync() -> list[str]:
    result = []
    for ticker in ("BTC-USD", "AAPL", "GC=F"):
        try:
            for item in (yf.Ticker(ticker).news or [])[:2]:
                title = item.get("title") or (item.get("content") or {}).get("title")
                if title:
                    result.append(str(title))
        except Exception:
            continue
    return result[:4]


async def _news() -> list[str]:
    raw = await search_news("crypto stocks commodities forex market today", count=4)
    lines = [
        line[2:].strip()
        for line in (raw or "").splitlines()
        if line.startswith("- ")
    ][:4]
    if lines:
        return lines
    return await asyncio.to_thread(_yf_news_sync)


async def get_market_digest() -> dict:
    cached = CACHE.get("digest")
    if cached is not None:
        return cached

    crypto, stocks, commodities, forex, news = await asyncio.gather(
        _crypto(),
        _category(ASSETS["stocks"]),
        _category(ASSETS["commodities"]),
        _category(ASSETS["forex"]),
        _news(),
    )

    if not news:
        movers = sorted(
            crypto + stocks + commodities + forex,
            key=lambda item: abs(float(item.get("change_24h") or 0)),
            reverse=True,
        )[:4]
        news = [
            f"{item.get('ticker') or item.get('name')}: "
            f"{float(item.get('change_24h') or 0):+.1f}% за 24ч"
            for item in movers
        ]

    digest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "crypto": crypto,
        "stocks": stocks,
        "commodities": commodities,
        "forex": forex,
        "news": news,
    }
    CACHE.set("digest", digest)
    return digest
