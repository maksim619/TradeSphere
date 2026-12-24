# ═══════════════════════════════════════════════════════════════
# CoinGecko API — рыночные данные (через общий HTTP клиент)
# ═══════════════════════════════════════════════════════════════

import asyncio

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
    "bnb": "binancecoin", "binancecoin": "binancecoin",
    "matic": "matic-network", "polygon": "polygon-ecosystem-token",
    "arbitrum": "arbitrum", "arb": "arbitrum",
    "optimism": "optimism", "op": "optimism",
    "near": "near", "nearprotocol": "near",
    "aptos": "aptos", "apt": "aptos",
    "bch": "bitcoin-cash", "bitcoincash": "bitcoin-cash",
    "xlm": "stellar", "stellar": "stellar",
    "uni": "uniswap", "uniswap": "uniswap",
    "atom": "cosmos", "cosmos": "cosmos",
    "fil": "filecoin", "filecoin": "filecoin",
    "etc": "ethereum-classic",
    "algo": "algorand", "icp": "internet-computer",
    "vet": "vechain", "aave": "aave", "mkr": "maker",
    "inj": "injective-protocol", "sei": "sei-network",
    "tia": "celestia", "stx": "blockstack",
    "hbar": "hedera-hashgraph", "crv": "curve-dao-token",
    "ldo": "lido-dao", "grt": "the-graph", "fet": "fetch-ai",
    "wld": "worldcoin-wld", "rune": "thorchain",
    "zec": "zcash", "dash": "dash", "egld": "elrond-erd-2",
    "sand": "the-sandbox", "mana": "decentraland",
    "bonk": "bonk", "wif": "dogwifcoin", "floki": "floki",
    "bome": "book-of-meme",
}


async def _resolve_coin_id_async(query: str) -> str:
    q = (query or "").strip()
    resolved = _resolve_coin_id(q)
    if resolved in set(COIN_NAME_MAP.values()):
        return resolved
    try:
        data = await get_json(
            "https://api.coingecko.com/api/v3/search",
            params={"query": q}, timeout=10, retries=1,
        )
        coins = (data or {}).get("coins") or []
        if coins:
            coin_id = coins[0].get("id")
            if coin_id:
                return str(coin_id)
    except Exception:
        pass
    return resolved


def _resolve_coin_id(query: str) -> str:
    q = query.strip().lower()
    if q in COIN_NAME_MAP:
        return COIN_NAME_MAP[q]
    return q


async def get_crypto_snapshot(coin_id: str = "bitcoin") -> str:
    """Краткий срез рынка для одной монеты."""
    cid = await _resolve_coin_id_async(coin_id)
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "ids": cid,
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    }
    try:
        data = await asyncio.wait_for(
            get_json(url, params=params, timeout=12, retries=2), timeout=14,
        )
    except Exception:
        data = None
    if isinstance(data, list) and data:
        try:
            c = data[0]
            name = c.get("name", coin_id)
            symbol = (c.get("symbol") or "").upper()
            price = c.get("current_price") or 0
            vol = c.get("total_volume") or 0
            change = c.get("price_change_percentage_24h") or 0
            ch7 = (
                c.get("price_change_percentage_7d_in_currency")
                or c.get("price_change_percentage_7d")
                or 0
            )
            mc = c.get("market_cap") or 0
            rank = c.get("market_cap_rank", "N/A")
            result_parts = [
                f"[COIN: {name} ({symbol})]",
                f"Price: ${price:,.2f} | Vol 24h: ${vol:,.2f}",
                f"24h Change: {change:.2f}% | 7d Change: {ch7:.2f}% | MCap Rank: #{rank}",
            ]
            if isinstance(mc, (int, float)) and mc:
                result_parts.append(f"Market Cap: ${mc:,.2f}")
            return "\n".join(result_parts)
        except Exception:
            pass
    return f"[CoinGecko: {coin_id} не найден]"


async def get_multi_coins(coin_ids: list[str]) -> str:
    """Снимок нескольких монет за один запрос."""
    if not coin_ids:
        return ""
    resolved = list(await asyncio.gather(*[
        _resolve_coin_id_async(c) for c in coin_ids
    ]))
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "ids": ",".join(resolved),
        "order": "market_cap_desc",
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    }
    try:
        data = await asyncio.wait_for(
            get_json(url, params=params, timeout=12, retries=2), timeout=14,
        )
    except Exception:
        data = None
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


async def get_nft_snapshot(limit: int = 10) -> str:
    """Топ NFT-коллекций по капитализации с ценой пола и объёмом."""
    url = "https://api.coingecko.com/api/v3/nfts/list"
    params = {
        "order": "market_cap_usd_desc",
        "per_page": limit,
        "page": 1,
    }
    try:
        data = await asyncio.wait_for(
            get_json(url, params=params, timeout=8, retries=2), timeout=9,
        )
    except Exception:
        data = None
    if not isinstance(data, list) or not data:
        return ""
    ids = [str(item.get("id")) for item in data if item.get("id")][:4]

    async def _detail(nft_id: str) -> str | None:
        try:
            info = await get_json(
                f"https://api.coingecko.com/api/v3/nfts/{nft_id}",
                timeout=6, retries=1,
            )
            if not isinstance(info, dict):
                return None
            name = info.get("name") or nft_id
            symbol = (info.get("symbol") or "").upper()
            floor = info.get("floor_price")
            floor_cur = (info.get("native_currency") or "ETH").upper()
            market_cap = info.get("market_cap_usd")
            volume = info.get("volume_24h_usd")
            change = info.get("floor_price_24h_percentage_change")
            if change is None:
                change = info.get("floor_price_in_usd_24h_percentage_change")
            parts = [f"{name} ({symbol})"]
            if floor is not None:
                parts.append(f"floor {floor} {floor_cur}")
            if market_cap is not None:
                parts.append(f"mcap ${market_cap:,.0f}")
            if volume is not None:
                parts.append(f"vol24h ${volume:,.0f}")
            if change is not None:
                parts.append(f"24h {float(change):+.1f}%")
            return " | ".join(parts)
        except Exception:
            return None

    rows: list[str] = []
    try:
        details = await asyncio.wait_for(
            asyncio.gather(*[_detail(nft_id) for nft_id in ids]), timeout=10,
        )
        rows = [row for row in details if row]
    except Exception:
        rows = []
    if not rows:
        rows = [
            f"{item.get('name', '?')} ({item.get('symbol', '?')})"
            for item in data[:limit]
            if item.get("name")
        ]
    if not rows:
        return ""
    return "[NFT MARKET SNAPSHOT]\n" + "\n".join(rows)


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
