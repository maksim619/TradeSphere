# ═══════════════════════════════════════════════════════════════
# TradeSphere — ончейн + сентимент данные
# Fear & Greed Index, Funding Rate, Open Interest, Social
# ═══════════════════════════════════════════════════════════════

from api.http_client import get_session

FNG_API = "https://api.alternative.me/fng/"
BINANCE_FAPI = "https://fapi.binance.com"


async def get_fear_greed_index() -> str:
    """Индекс страха и жадности (0-100)."""
    session = get_session()
    try:
        async with session.get(FNG_API, params={"limit": 7},
                               timeout=10) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            items = data.get("data", [])
            if not items:
                return ""

            current = items[0]
            value = int(current.get("value", 50))
            label = current.get("value_classification", "Neutral")

            history = []
            for item in items[:5]:
                v = int(item.get("value", 0))
                history.append(str(v))

            trend = ""
            if len(items) >= 2:
                prev = int(items[0].get("value", 50))
                older = int(items[1].get("value", 50))
                diff = prev - older
                if diff > 5:
                    trend = " (improving)"
                elif diff < -5:
                    trend = " (declining)"

            return (
                f"[FEAR & GREED INDEX]\n"
                f"Current: {value}/100 — {label}{trend}\n"
                f"Last 5 days: {' → '.join(history)}"
            )
    except Exception:
        return ""


async def get_funding_rate(symbol: str = "BTC") -> str:
    """Фандинг ставка на фьючерсах (Binance)."""
    pair = symbol.upper().replace("USDT", "") + "USDT"
    url = f"{BINANCE_FAPI}/fapi/v1/fundingRate"
    params = {"symbol": pair, "limit": 5}

    session = get_session()
    try:
        async with session.get(url, params=params, timeout=10) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            if not data:
                return ""

            current_rate = float(data[-1].get("fundingRate", 0))
            avg_rate = sum(float(d.get("fundingRate", 0)) for d in data) / len(data)

            annualized = current_rate * 3 * 365 * 100  # 3 funding per day * 365 days

            sentiment = "neutral"
            if current_rate > 0.001:
                sentiment = "overleveraged_long (перекупленность)"
            elif current_rate < -0.001:
                sentiment = "overleveraged_short (перепроданность)"
            elif current_rate > 0.0005:
                sentiment = "mildly_bullish"
            elif current_rate < -0.0005:
                sentiment = "mildly_bearish"

            return (
                f"[FUNDING RATE — {pair}]\n"
                f"Current: {current_rate * 100:.4f}%\n"
                f"5-period avg: {avg_rate * 100:.4f}%\n"
                f"Annualized: {annualized:.1f}%\n"
                f"Sentiment: {sentiment}"
            )
    except Exception:
        return ""


async def get_open_interest(symbol: str = "BTC") -> str:
    """Объём открытых позиций (Binance Futures)."""
    pair = symbol.upper().replace("USDT", "") + "USDT"
    url = f"{BINANCE_FAPI}/fapi/v1/openInterest"
    params = {"symbol": pair}

    session = get_session()
    try:
        async with session.get(url, params=params, timeout=10) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            oi = float(data.get("openInterest", 0))

            hist_url = f"{BINANCE_FAPI}/futures/data/openInterestHist"
            hist_params = {"symbol": pair, "period": "1d", "limit": 7}
            async with session.get(hist_url, params=hist_params, timeout=10) as resp2:
                if resp2.status == 200:
                    hist = await resp2.json()
                    if hist and len(hist) >= 2:
                        current_oi = float(hist[-1].get("sumOpenInterest", oi))
                        prev_oi = float(hist[-2].get("sumOpenInterest", oi))
                        change_pct = ((current_oi - prev_oi) / prev_oi * 100) if prev_oi else 0
                        return (
                            f"[OPEN INTEREST — {pair}]\n"
                            f"Current: {current_oi:,.2f} {pair.replace('USDT', '')}\n"
                            f"24h change: {change_pct:+.2f}%\n"
                            f"{'Rising OI — new positions opening' if change_pct > 1 else 'Falling OI — positions closing' if change_pct < -1 else 'Stable'}"
                        )

            return f"[OPEN INTEREST — {pair}]: {oi:,.2f}"
    except Exception:
        return ""


async def get_long_short_ratio(symbol: str = "BTC") -> str:
    """Соотношение long/short позиций."""
    pair = symbol.upper().replace("USDT", "") + "USDT"
    url = f"{BINANCE_FAPI}/futures/data/globalLongShortAccountRatio"
    params = {"symbol": pair, "period": "1h", "limit": 5}

    session = get_session()
    try:
        async with session.get(url, params=params, timeout=10) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            if not data:
                return ""

            current = data[-1]
            long_pct = float(current.get("longAccount", 0)) * 100
            short_pct = float(current.get("shortAccount", 0)) * 100
            ratio = float(current.get("longShortRatio", 1))

            bias = "longs dominant" if ratio > 1.2 else "shorts dominant" if ratio < 0.8 else "balanced"

            return (
                f"[LONG/SHORT RATIO — {pair}]\n"
                f"Long: {long_pct:.1f}% | Short: {short_pct:.1f}%\n"
                f"Ratio: {ratio:.3f} ({bias})"
            )
    except Exception:
        return ""


async def get_all_sentiment(symbol: str = "BTC") -> str:
    """Собрать все данные сентимента (параллельно)."""
    import asyncio
    results = await asyncio.gather(
        get_fear_greed_index(),
        get_funding_rate(symbol),
        get_open_interest(symbol),
        get_long_short_ratio(symbol),
        return_exceptions=True,
    )
    parts = []
    for r in results:
        if isinstance(r, str) and r:
            parts.append(r)
    return "\n\n".join(parts)
