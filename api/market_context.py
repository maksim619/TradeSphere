# TradeSphere — рыночные данные через yfinance (индексы, акции, крипта)
import asyncio


async def get_market_snapshot() -> str:
    """Сбор контекста с мировых рынков (индексы, commodities, BTC)."""
    return await asyncio.to_thread(_get_market_snapshot_sync)


def _get_market_snapshot_sync() -> str:
    """Синхронная версия для запуска в отдельном потоке.
    Использует batch-загрузку вместо последовательных запросов."""
    import yfinance as yf

    tickers = {
        "^GSPC": "S&P 500",
        "^IXIC": "NASDAQ",
        "^DJI": "Dow Jones",
        "BTC-USD": "Bitcoin",
        "ETH-USD": "Ethereum",
        "GC=F": "Gold",
        "CL=F": "Oil",
    }
    parts = ["[MARKET CONTEXT from Investing.com via yfinance]"]

    try:
        # Один batch-запрос вместо 7 последовательных
        data = yf.download(
            list(tickers.keys()),
            period="2d",
            group_by="ticker",
            threads=True,
            progress=False,
        )
        for symbol, name in tickers.items():
            try:
                if len(tickers) == 1:
                    series = data["Close"]
                else:
                    series = data[symbol]["Close"]
                series = series.dropna()
                if len(series) == 0:
                    continue
                last = float(series.iloc[-1])
                prev = float(series.iloc[-2]) if len(series) > 1 else last
                change = ((last - prev) / prev) * 100
                arrow = "+" if change >= 0 else ""
                parts.append(f"{name}: ${last:,.2f} ({arrow}{change:.2f}%)")
            except Exception:
                pass
    except Exception:
        # Фоллбэк: поштучная загрузка
        for symbol, name in tickers.items():
            try:
                ticker = yf.Ticker(symbol)
                hist = ticker.history(period="2d")
                if hist.empty:
                    continue
                last = hist["Close"].iloc[-1]
                prev = hist["Close"].iloc[-2] if len(hist) > 1 else last
                change = ((last - prev) / prev) * 100
                arrow = "+" if change >= 0 else ""
                parts.append(f"{name}: ${last:,.2f} ({arrow}{change:.2f}%)")
            except Exception:
                pass

    return "\n".join(parts)

