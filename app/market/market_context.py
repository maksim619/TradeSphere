# TradeSphere — рыночный контекст (Yahoo Finance по HTTP, без yfinance)
from app.market.yahoo import get_market_snapshot_text


async def get_market_snapshot() -> str:
    """Сбор контекста с мировых рынков (индексы, commodities, BTC/ETH)."""
    try:
        return await get_market_snapshot_text()
    except Exception:
        return ""
