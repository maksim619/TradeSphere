# ═══════════════════════════════════════════════════════════════
# TradeSphere — рыночные данные Yahoo Finance по HTTP (без yfinance).
# Работает на ПК и Android (через requests/urllib-адаптер и SSL CA).
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
from urllib.parse import quote

import aiohttp

from app.ai.http_client import get_session

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

_INTERVAL_MAP = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "4h": "1h", "1d": "1d",
}
_RANGE_MAP = {
    "1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d",
    "1h": "730d", "4h": "730d", "1d": "10y",
}

STOCK_TICKERS = [
    ("AAPL", "Apple"),
    ("MSFT", "Microsoft"),
    ("NVDA", "NVIDIA"),
    ("TSLA", "Tesla"),
    ("AMZN", "Amazon"),
    ("GOOGL", "Alphabet"),
    ("META", "Meta"),
    ("AMD", "AMD"),
]

MARKET_TICKERS = [
    ("^GSPC", "S&P 500"),
    ("^IXIC", "NASDAQ"),
    ("^DJI", "Dow Jones"),
    ("BTC-USD", "Bitcoin"),
    ("ETH-USD", "Ethereum"),
    ("GC=F", "Gold"),
    ("CL=F", "Oil"),
]


def _chart_url(ticker: str, interval: str, rng: str) -> str:
    sym = quote(ticker.strip(), safe="=^.-")
    return (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
        f"?interval={interval}&range={rng}"
    )


async def _fetch_chart(ticker: str, interval: str, rng: str) -> dict | None:
    session = get_session()
    url = _chart_url(ticker, interval, rng)
    try:
        async with session.get(
            url, headers=_HEADERS, timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
    except Exception:
        return None
    try:
        results = (data.get("chart") or {}).get("result") or []
        return results[0] if results else None
    except Exception:
        return None


def _aggregate(candles: list[dict], hours: int) -> list[dict]:
    buckets: dict[int, dict] = {}
    for candle in candles:
        bucket = candle["time"] // (hours * 3600 * 1000)
        existing = buckets.get(bucket)
        if existing is None:
            buckets[bucket] = {
                "time": candle["time"], "open": candle["open"],
                "high": candle["high"], "low": candle["low"],
                "close": candle["close"], "volume": candle.get("volume") or 0.0,
            }
        else:
            existing["time"] = max(existing["time"], candle["time"])
            existing["high"] = max(existing["high"], candle["high"])
            existing["low"] = min(existing["low"], candle["low"])
            existing["close"] = candle["close"]
            existing["volume"] += candle.get("volume") or 0.0
    return [buckets[key] for key in sorted(buckets)]


async def fetch_yahoo_candles(ticker: str, timeframe: str) -> list[dict]:
    """Свечи Yahoo Finance: акции, валюты, сырьё, индексы, крипта."""
    interval = _INTERVAL_MAP.get(timeframe, "1h")
    rng = _RANGE_MAP.get(timeframe, "730d")
    result = await _fetch_chart(ticker, interval, rng)
    if not result:
        return []
    timestamps = result.get("timestamp") or []
    indicators = result.get("indicators") or {}
    quote_data = (indicators.get("quote") or [{}])[0]
    opens = quote_data.get("open") or []
    highs = quote_data.get("high") or []
    lows = quote_data.get("low") or []
    closes = quote_data.get("close") or []
    volumes = quote_data.get("volume") or []

    candles: list[dict] = []
    for i, ts in enumerate(timestamps):
        try:
            close = closes[i]
            if close is None:
                continue
            open_ = opens[i] if i < len(opens) and opens[i] is not None else close
            high = highs[i] if i < len(highs) and highs[i] is not None else max(open_, close)
            low = lows[i] if i < len(lows) and lows[i] is not None else min(open_, close)
            volume = volumes[i] if i < len(volumes) and volumes[i] is not None else 0.0
            candles.append({
                "time": int(ts) * 1000,
                "open": float(open_),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "volume": float(volume),
            })
        except Exception:
            continue
    if timeframe == "4h":
        candles = _aggregate(candles, 4)
    return candles[-300:]


async def fetch_yahoo_quote(ticker: str) -> dict | None:
    """Цена и изменение за период по данным Yahoo Finance."""
    result = await _fetch_chart(ticker, "1d", "5d")
    if not result:
        return None
    meta = result.get("meta") or {}
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if price is None:
        timestamps = result.get("timestamp") or []
        quote_data = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        closes = [c for c in (quote_data.get("close") or []) if c is not None]
        if not closes:
            return None
        price = closes[-1]
        prev = closes[-2] if len(closes) > 1 else closes[-1]
    change = 0.0
    try:
        if prev:
            change = ((float(price) - float(prev)) / float(prev)) * 100.0
    except Exception:
        change = 0.0
    return {"price": float(price), "change_pct": change}


async def _quote_line(symbol: str, name: str, header: str | None = None) -> str | None:
    quote = await fetch_yahoo_quote(symbol)
    if not quote:
        return None
    sign = "+" if quote["change_pct"] >= 0 else ""
    return f"{name}: ${quote['price']:,.2f} ({sign}{quote['change_pct']:.2f}%)"


async def get_stocks_snapshot() -> str:
    lines = await asyncio.gather(*[
        _quote_line(symbol, name) for symbol, name in STOCK_TICKERS
    ])
    rows = [line for line in lines if line]
    if not rows:
        return ""
    return "[STOCKS SNAPSHOT]\n" + "\n".join(rows)


async def get_market_snapshot_text() -> str:
    lines = await asyncio.gather(*[
        _quote_line(symbol, name) for symbol, name in MARKET_TICKERS
    ])
    rows = [line for line in lines if line]
    if not rows:
        return ""
    return "[MARKET CONTEXT]\n" + "\n".join(rows)
