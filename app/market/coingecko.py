# ═══════════════════════════════════════════════════════════════
# CoinGecko API — рыночные данные (через общий HTTP клиент)
# ═══════════════════════════════════════════════════════════════

from app.ai.http_client import get_json

COIN_NAME_MAP = {
    "bitcoin": "bitcoin", "btc": "bitcoin",
    "ethereum": "ethereum", "eth": "ethereum",
    "solana": "solana", "sol": "solana",
    "ripple": "ripple", "xrp": "ripple",
    "dogecoin": "dogecoin", "doge": "dogecoin",
    "cardano": "cardano", "ada": "cardano",
    "polkadot": "polkadot", "dot": "polkadot",
    "avalanche": "avalanche-2", "avax": "avalanche-2",
    "chainlink": "chainlink", "link": "chainlink",
    "litecoin": "litecoin", "ltc": "litecoin",
    "tron": "tron", "trx": "tron",
    "toncoin": "the-open-network", "ton": "the-open-network",
    "sui": "sui",
    "pepe": "pepe",
    "shiba": "shiba-inu", "shib": "shiba-inu",
    "bnb": "binancecoin",
    "matic": "matic-network", "polygon": "matic-network",
    "arbitrum": "arbitrum",
}


def _resolve_coin_id(query: str) -> str:
    q = query.strip().lower()
    if q in COIN_NAME_MAP:
        return COIN_NAME_MAP[q]
    return q


async def get_crypto_snapshot(coin_id: str = "bitcoin") -> str:
    """Краткий срез рынка для одной монеты."""
    cid = _resolve_coin_id(coin_id)
    url = f"https://api.coingecko.com/api/v3/coins/{cid}"
    params = {
        "localization": "false",
        "tickers": "false",
        "community_data": "false",
        "developer_data": "false",
        "sparkline": "false",
    }
    data = await get_json(url, params=params)
    if not data:
        return f"[CoinGecko: {coin_id} не найден]"
    try:
        m = data.get("market_data", {})
        name = data.get("name", coin_id)
        symbol = (data.get("symbol") or "").upper()
        price = (m.get("current_price") or {}).get("usd", 0)
        vol = (m.get("total_volume") or {}).get("usd", 0)
        change = m.get("price_change_percentage_24h", 0) or 0
        mc = (m.get("market_cap") or {}).get("usd", 0)
        rank = data.get("market_cap_rank", "N/A")
        result_parts = [
            f"[COIN: {name} ({symbol})]",
            f"Price: ${price:,.2f} | Vol 24h: ${vol:,.2f}",
            f"24h Change: {change:.2f}% | MCap Rank: #{rank}",
        ]
        if isinstance(mc, (int, float)) and mc:
            result_parts.append(f"Market Cap: ${mc:,.2f}")
        return "\n".join(result_parts)
    except Exception:
        return f"[CoinGecko: ошибка обработки {coin_id}]"


async def get_multi_coins(coin_ids: list[str]) -> str:
    """Снимок нескольких монет за один запрос."""
    if not coin_ids:
        return ""
    resolved = [_resolve_coin_id(c) for c in coin_ids]
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "ids": ",".join(resolved),
        "order": "market_cap_desc",
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    }
    data = await get_json(url, params=params)
    if not data:
        return ""
    parts = ["[MULTI COIN SNAPSHOT]"]
    for c in data:
        name = c.get("name", "?")
        symbol = (c.get("symbol") or "").upper()
        price = c.get("current_price", 0)
        vol = c.get("total_volume", 0)
        ch24 = c.get("price_change_percentage_24h") or 0
        ch7d = (
            c.get("price_change_percentage_7d_in_currency")
            or c.get("price_change_percentage_7d")
            or 0
        )
        rank = c.get("market_cap_rank", "?")
        parts.append(
            f"{name} ({symbol}): ${price:,.2f} | 24h: {ch24:+.1f}% | 7d: {ch7d:+.1f}% | Vol: ${vol:,.0f} | Rank #{rank}"
        )
    return "\n".join(parts)


async def get_top_coins(n: int = 20) -> str:
    """Топ N монет по капитализации."""
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": n,
        "page": 1,
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    }
    data = await get_json(url, params=params)
    if not data:
        return ""
    parts = [f"[TOP {n} CRYPTO BY MARKET CAP]"]
    for c in data:
        name = c.get("name", "?")
        symbol = (c.get("symbol") or "").upper()
        price = c.get("current_price", 0)
        ch24 = c.get("price_change_percentage_24h") or 0
        ch7d = (
            c.get("price_change_percentage_7d_in_currency")
            or c.get("price_change_percentage_7d")
            or 0
        )
        parts.append(f"{name} ({symbol}): ${price:,.2f} | 24h: {ch24:+.1f}% | 7d: {ch7d:+.1f}%")
    return "\n".join(parts)


async def get_trending() -> str:
    """Трендовые монеты."""
    url = "https://api.coingecko.com/api/v3/search/trending"
    data = await get_json(url)
    if not data:
        return ""
    try:
        coins = data.get("coins", [])[:7]
        items = []
        for c in coins:
            item = c.get("item", {})
            items.append(f"{item.get('name', '?')} ({item.get('symbol', '?')})")
        return "Trending: " + ", ".join(items)
    except Exception:
        return ""
