# ═══════════════════════════════════════════════════════════════
# TradeSphere — ядро настольной программы
# Прямые вызовы к биржам, индикаторам, базе знаний и AI.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path

import aiohttp

from app.logging_config import get_logger
from app.prompts import (
    CHART_VISION_PROMPT,
    CONSULTANT_PROMPT,
    RECOMMENDATION_PROMPT,
    SIGNAL_AGENT_PROMPT,
)
from app.ai.openrouter import call_ai_json
from app.market.news import search_news
from app.market.coingecko import (
    get_crypto_snapshot,
    get_multi_coins,
    get_nft_snapshot,
    get_top_coins,
    get_trending,
)
from app.market.market_context import get_market_snapshot
from app.market.web_reader import fetch_text_from_url
from app.market.pdf_reader import extract_text_from_pdf
from app.market.exchange import (
    EXCHANGE_LABELS,
    fetch_candles_for_analysis,
    fetch_candles_for_platform,
    format_candles_summary,
    fetch_exchange_prices,
    summarize_prices,
    format_price_comparison,
)
from app.market.indicators import calculate_all, format_indicators_report
from app.ai.security import sanitize_input, sanitize_url
from app.market.market_cache import get_cached_market_data
from app.market.response_cache import TTLCache
from app.ai.http_client import get_session
from app.storage.knowledge_manager import save_text_to_knowledge, list_knowledge, remove_knowledge, wipe_knowledge
from app.storage.knowledge_retriever import retrieve_relevant_knowledge
from app.storage.database import save_to_history, init_db
from app.i18n import get_language

logger = get_logger("tradesphere.core")

CHART_CACHE = TTLCache(ttl=600, maxsize=32)
RECOMMEND_CACHE = TTLCache(ttl=300, maxsize=32)
CONSULT_CACHE = TTLCache(ttl=1800, maxsize=64)
SIGNAL_CACHE = TTLCache(ttl=60, maxsize=64)

EXCHANGE_PROFILES = {
    "auto":        {"label": "Авто",             "type": "auto"},
    "binance":     {"label": "Binance",          "type": "crypto"},
    "bybit":       {"label": "Bybit",            "type": "crypto"},
    "okx":         {"label": "OKX",              "type": "crypto"},
    "bitget":      {"label": "Bitget",           "type": "crypto"},
    "kucoin":      {"label": "KuCoin",           "type": "crypto"},
    "gate":        {"label": "Gate.io",          "type": "crypto"},
    "htx":         {"label": "HTX",              "type": "crypto"},
    "bitmex":      {"label": "BitMEX",           "type": "crypto"},
    "mt5":         {"label": "MetaTrader 5",     "type": "forex"},
    "mt4":         {"label": "MetaTrader 4",     "type": "forex"},
    "tradingview": {"label": "TradingView",      "type": "chart"},
    "deriv":       {"label": "Deriv",            "type": "binary"},
    "pocket":      {"label": "Pocket Option",    "type": "binary"},
    "quotex":      {"label": "Quotex",           "type": "binary"},
    "olymp":       {"label": "Olymp Trade",      "type": "binary"},
    "binomo":      {"label": "Binomo",           "type": "binary"},
    "other":       {"label": "Другое",           "type": "other"},
}

EXCHANGE_TYPE_HINTS = {
    "crypto": "Криптобиржа: учти funding rate, open interest, ордербук, тип контракта (спот/перпетуал/фьючерс), тикер вида BTCUSDT.",
    "forex": "Форекс-терминал (MT4/MT5): учти Bid/Ask спред, торговые сессии (Азия/Европа/Америка), серверное время брокера, символы вида EURUSD, XAUUSD. Свечи H1/H4 важнее мелких ТФ из-за спреда и свопов.",
    "chart": "TradingView-график: учти, что данные агрегированы, время может быть в UTC/локальном, доступны объекты рисунка (трендлайны, фибоначчи).",
    "binary": "Бинарные опционы: вход только по экспайру, рекомендуй экспайр = 3-5 свечей текущего TF, учитывай % выплат и OTC-котировки (OTC торгуется вне реального рынка). Обязательно заполни binary_setup.",
    "auto": "Платформа не указана — определи биржу по интерфейсу скриншота и учти её особенности.",
    "other": "Платформа нестандартная — определи по интерфейсу скриншота.",
}

FOREX_SCREEN_ASSETS = {
    "eurusd": ("EURUSD=X", "EUR/USD"), "gbpusd": ("GBPUSD=X", "GBP/USD"),
    "usdjpy": ("USDJPY=X", "USD/JPY"), "usdchf": ("USDCHF=X", "USD/CHF"),
    "usdcad": ("USDCAD=X", "USD/CAD"), "audusd": ("AUDUSD=X", "AUD/USD"),
    "nzdusd": ("NZDUSD=X", "NZD/USD"), "eurgbp": ("EURGBP=X", "EUR/GBP"),
    "eurjpy": ("EURJPY=X", "EUR/JPY"), "gbpjpy": ("GBPJPY=X", "GBP/JPY"),
    "xauusd": ("GC=F", "Золото"), "xagusd": ("SI=F", "Серебро"),
    "btcusd": ("BTC-USD", "BTC/USD"), "ethusd": ("ETH-USD", "ETH/USD"),
    "aapl": ("AAPL", "Apple"), "tsla": ("TSLA", "Tesla"),
    "nvda": ("NVDA", "NVIDIA"), "msft": ("MSFT", "Microsoft"),
}

ASSET_CATEGORIES = {
    "crypto": {
        "label": "Крипта",
        "pairs": {
            "BTC/USDT": "BTC", "ETH/USDT": "ETH", "SOL/USDT": "SOL", "XRP/USDT": "XRP", "DOGE/USDT": "DOGE", "ADA/USDT": "ADA", "DOT/USDT": "DOT", "AVAX/USDT": "AVAX", "LINK/USDT": "LINK", "LTC/USDT": "LTC", "TRX/USDT": "TRX", "TON/USDT": "TON", "SUI/USDT": "SUI", "BNB/USDT": "BNB", "PEPE/USDT": "PEPE", "SHIB/USDT": "SHIB", "ARB/USDT": "ARB", "OP/USDT": "OP", "NEAR/USDT": "NEAR", "APT/USDT": "APT", "ATOM/USDT": "ATOM", "FIL/USDT": "FIL", "ETC/USDT": "ETC", "ALGO/USDT": "ALGO", "ICP/USDT": "ICP", "VET/USDT": "VET", "AAVE/USDT": "AAVE", "MKR/USDT": "MKR", "INJ/USDT": "INJ", "SEI/USDT": "SEI", "TIA/USDT": "TIA", "STX/USDT": "STX", "HBAR/USDT": "HBAR", "POL/USDT": "POL", "CRV/USDT": "CRV", "LDO/USDT": "LDO", "GRT/USDT": "GRT", "FET/USDT": "FET", "WLD/USDT": "WLD", "RENDER/USDT": "RENDER", "ZEC/USDT": "ZEC", "DASH/USDT": "DASH", "EGLD/USDT": "EGLD", "SAND/USDT": "SAND", "MANA/USDT": "MANA", "BONK/USDT": "BONK", "WIF/USDT": "WIF", "FLOKI/USDT": "FLOKI", "BOME/USDT": "BOME", "XLM/USDT": "XLM", "UNI/USDT": "UNI", "BCH/USDT": "BCH", "EOS/USDT": "EOS", "XTZ/USDT": "XTZ", "NEO/USDT": "NEO", "IOTA/USDT": "IOTA", "QTUM/USDT": "QTUM", "ZIL/USDT": "ZIL", "THETA/USDT": "THETA", "AXS/USDT": "AXS", "CHZ/USDT": "CHZ", "ENJ/USDT": "ENJ", "BAT/USDT": "BAT", "COMP/USDT": "COMP", "SNX/USDT": "SNX", "YFI/USDT": "YFI", "SUSHI/USDT": "SUSHI", "1INCH/USDT": "1INCH", "DYDX/USDT": "DYDX", "IMX/USDT": "IMX", "BLUR/USDT": "BLUR", "JUP/USDT": "JUP", "PYTH/USDT": "PYTH", "W/USDT": "W", "STRK/USDT": "STRK", "ZK/USDT": "ZK", "ENA/USDT": "ENA", "ETHFI/USDT": "ETHFI", "ORDI/USDT": "ORDI", "TAO/USDT": "TAO", "JASMY/USDT": "JASMY", "GALA/USDT": "GALA", "APE/USDT": "APE", "GMT/USDT": "GMT", "LRC/USDT": "LRC", "ANKR/USDT": "ANKR", "CELO/USDT": "CELO", "KAVA/USDT": "KAVA", "ROSE/USDT": "ROSE", "MASK/USDT": "MASK", "AR/USDT": "AR", "LPT/USDT": "LPT", "SKL/USDT": "SKL", "STORJ/USDT": "STORJ", "BAND/USDT": "BAND", "KSM/USDT": "KSM", "GLMR/USDT": "GLMR", "ASTR/USDT": "ASTR", "FLOW/USDT": "FLOW", "CFX/USDT": "CFX",
        },
    },
    "forex": {
        "label": "Валюты",
        "pairs": {
            "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
            "USD/CHF": "USDCHF=X", "USD/CAD": "USDCAD=X", "AUD/USD": "AUDUSD=X",
            "NZD/USD": "NZDUSD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
            "EUR/CHF": "EURCHF=X", "EUR/AUD": "EURAUD=X", "EUR/CAD": "EURCAD=X",
            "EUR/NZD": "EURNZD=X", "GBP/JPY": "GBPJPY=X", "GBP/CHF": "GBPCHF=X",
            "GBP/AUD": "GBPAUD=X", "GBP/CAD": "GBPCAD=X", "GBP/NZD": "GBPNZD=X",
            "AUD/JPY": "AUDJPY=X", "AUD/CAD": "AUDCAD=X", "AUD/CHF": "AUDCHF=X",
            "AUD/NZD": "AUDNZD=X", "NZD/JPY": "NZDJPY=X", "NZD/CAD": "NZDCAD=X",
            "NZD/CHF": "NZDCHF=X", "CAD/JPY": "CADJPY=X", "CAD/CHF": "CADCHF=X",
            "CHF/JPY": "CHFJPY=X", "USD/MXN": "MXN=X", "USD/PLN": "PLN=X",
            "USD/RUB": "RUB=X", "USD/TRY": "TRY=X", "USD/ZAR": "ZAR=X",
            "USD/SGD": "SGD=X", "USD/HKD": "HKD=X", "USD/CNH": "CNH=X",
            "USD/DKK": "DKK=X", "USD/SEK": "SEK=X", "USD/NOK": "NOK=X",
            "USD/THB": "THB=X", "EUR/TRY": "EURTRY=X", "EUR/SEK": "EURSEK=X",
            "EUR/NOK": "EURNOK=X", "EUR/DKK": "EURDKK=X", "EUR/PLN": "EURPLN=X",
            "EUR/MXN": "EURMXN=X", "EUR/ZAR": "EURZAR=X", "GBP/TRY": "GBPTRY=X",
            "GBP/ZAR": "GBPZAR=X", "GBP/MXN": "GBPMXN=X", "GBP/NOK": "GBPNOK=X",
        },
    },
    "commodities": {
        "label": "Сырьё",
        "pairs": {
            "Золото": "GC=F", "Серебро": "SI=F", "Платина": "PL=F", "Палладий": "PA=F",
            "Нефть WTI": "CL=F", "Нефть Brent": "BZ=F", "Газ": "NG=F",
            "Медь": "HG=F", "Пшеница": "ZW=F", "Кукуруза": "ZC=F",
            "Сахара": "SB=F", "Кофе": "KC=F", "Хлопок": "CT=F",
        },
    },
    "stocks": {
        "label": "Акции",
        "pairs": {
            "Apple Inc. (AAPL)": "AAPL", "Microsoft Corporation (MSFT)": "MSFT", "NVIDIA Corporation (NVDA)": "NVDA", "Tesla, Inc. (TSLA)": "TSLA", "Amazon.com, Inc. (AMZN)": "AMZN", "Alphabet Inc. (GOOGL)": "GOOGL", "Meta Platforms, Inc. (META)": "META", "Advanced Micro Devices, Inc. (AMD)": "AMD", "Netflix, Inc. (NFLX)": "NFLX", "The Boeing Company (BA)": "BA", "JPMorgan Chase & Co. (JPM)": "JPM", "Visa Inc. (V)": "V", "Mastercard Incorporated (MA)": "MA", "PayPal Holdings, Inc. (PYPL)": "PYPL", "Coinbase Global, Inc. (COIN)": "COIN", "NIO Inc. (NIO)": "NIO", "Palantir Technologies Inc. (PLTR)": "PLTR", "Intel Corporation (INTC)": "INTC", "Taiwan Semiconductor Manufacturing (TSM)": "TSM", "Broadcom Inc. (AVGO)": "AVGO", "Oracle Corporation (ORCL)": "ORCL", "Salesforce, Inc. (CRM)": "CRM", "Adobe Inc. (ADBE)": "ADBE", "Cisco Systems, Inc. (CSCO)": "CSCO", "QUALCOMM Incorporated (QCOM)": "QCOM", "Texas Instruments Incorporated (TXN)": "TXN", "Micron Technology, Inc. (MU)": "MU", "Applied Materials, Inc. (AMAT)": "AMAT", "ASML Holding N.V. (ASML)": "ASML", "Arm Holdings plc (ARM)": "ARM", "Super Micro Computer, Inc. (SMCI)": "SMCI", "Dell Technologies Inc. (DELL)": "DELL", "HP Inc. (HPQ)": "HPQ", "International Business Machines (IBM)": "IBM", "SAP SE (SAP)": "SAP", "Shopify Inc. (SHOP)": "SHOP", "Uber Technologies, Inc. (UBER)": "UBER", "Lyft, Inc. (LYFT)": "LYFT", "Airbnb, Inc. (ABNB)": "ABNB", "Booking Holdings Inc. (BKNG)": "BKNG", "The Walt Disney Company (DIS)": "DIS", "Comcast Corporation (CMCSA)": "CMCSA", "AT&T Inc. (T)": "T", "Verizon Communications Inc. (VZ)": "VZ", "T-Mobile US, Inc. (TMUS)": "TMUS", "The Coca-Cola Company (KO)": "KO", "PepsiCo, Inc. (PEP)": "PEP", "McDonald's Corporation (MCD)": "MCD", "Starbucks Corporation (SBUX)": "SBUX", "NIKE, Inc. (NKE)": "NKE", "Lululemon Athletica Inc. (LULU)": "LULU", "Walmart Inc. (WMT)": "WMT", "Costco Wholesale Corporation (COST)": "COST", "Target Corporation (TGT)": "TGT", "The Home Depot, Inc. (HD)": "HD", "Lowe's Companies, Inc. (LOW)": "LOW", "The Procter & Gamble Company (PG)": "PG", "Johnson & Johnson (JNJ)": "JNJ", "Pfizer Inc. (PFE)": "PFE", "Merck & Co., Inc. (MRK)": "MRK", "AbbVie Inc. (ABBV)": "ABBV", "Eli Lilly and Company (LLY)": "LLY", "UnitedHealth Group Incorporated (UNH)": "UNH", "CVS Health Corporation (CVS)": "CVS", "Thermo Fisher Scientific Inc. (TMO)": "TMO", "Gilead Sciences, Inc. (GILD)": "GILD", "Bristol-Myers Squibb Company (BMY)": "BMY", "Amgen Inc. (AMGN)": "AMGN", "Moderna, Inc. (MRNA)": "MRNA", "Alibaba Group Holding Limited (BABA)": "BABA", "JD.com, Inc. (JD)": "JD", "PDD Holdings Inc. (PDD)": "PDD", "Baidu, Inc. (BIDU)": "BIDU", "Sony Group Corporation (SONY)": "SONY", "Spotify Technology S.A. (SPOT)": "SPOT", "Roblox Corporation (RBLX)": "RBLX", "Snap Inc. (SNAP)": "SNAP", "Pinterest, Inc. (PINS)": "PINS", "Datadog, Inc. (DDOG)": "DDOG", "CrowdStrike Holdings, Inc. (CRWD)": "CRWD", "Palo Alto Networks, Inc. (PANW)": "PANW", "Zscaler, Inc. (ZS)": "ZS", "Cloudflare, Inc. (NET)": "NET", "Snowflake Inc. (SNOW)": "SNOW", "MongoDB, Inc. (MDB)": "MDB", "Atlassian Corporation (TEAM)": "TEAM", "Workday, Inc. (WDAY)": "WDAY", "ServiceNow, Inc. (NOW)": "NOW", "Intuit Inc. (INTU)": "INTU", "Autodesk, Inc. (ADSK)": "ADSK", "Bank of America Corporation (BAC)": "BAC", "Wells Fargo & Company (WFC)": "WFC", "Citigroup Inc. (C)": "C", "The Goldman Sachs Group, Inc. (GS)": "GS", "Morgan Stanley (MS)": "MS", "The Charles Schwab Corporation (SCHW)": "SCHW", "BlackRock, Inc. (BLK)": "BLK", "American Express Company (AXP)": "AXP", "Berkshire Hathaway Inc. (BRK-B)": "BRK-B", "Exxon Mobil Corporation (XOM)": "XOM", "Chevron Corporation (CVX)": "CVX", "ConocoPhillips (COP)": "COP", "Schlumberger Limited (SLB)": "SLB", "Occidental Petroleum Corporation (OXY)": "OXY", "Caterpillar Inc. (CAT)": "CAT", "Deere & Company (DE)": "DE", "GE Aerospace (GE)": "GE", "Honeywell International Inc. (HON)": "HON", "Lockheed Martin Corporation (LMT)": "LMT", "RTX Corporation (RTX)": "RTX", "Northrop Grumman Corporation (NOC)": "NOC", "United Parcel Service, Inc. (UPS)": "UPS", "FedEx Corporation (FDX)": "FDX", "Union Pacific Corporation (UNP)": "UNP", "Ford Motor Company (F)": "F", "General Motors Company (GM)": "GM", "Rivian Automotive, Inc. (RIVN)": "RIVN", "Lucid Group, Inc. (LCID)": "LCID",
        },
    },
}

YF_INTERVAL_MAP = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "4h": "1h", "1d": "1d",
}
YF_PERIOD_MAP = {
    "1m": "7d", "5m": "30d", "15m": "60d", "30m": "60d",
    "1h": "730d", "4h": "730d", "1d": "max",
}

COMPARE_COINS = [
    "BTC", "ETH", "BNB", "SOL", "XRP", "DOGE", "ADA", "TON", "TRX", "SUI",
    "SHIB", "PEPE", "LINK", "AVAX", "DOT", "LTC", "BCH", "XLM",
    "UNI", "NEAR", "APT", "ARB", "OP", "ATOM", "FIL", "ETC", "ALGO", "ICP",
    "VET", "AAVE", "MKR", "INJ", "SEI", "TIA", "STX", "HBAR", "POL", "CRV",
    "LDO", "GRT", "FET", "WLD", "RUNE", "ZEC", "DASH", "EGLD", "SAND", "MANA",
    "BONK", "WIF", "FLOKI", "BOME",
]

TF_OPTIONS = ["Авто", "S5", "S10", "S15", "S30", "M1", "M5", "M15", "M30", "H1", "H4", "D1"]


def init_core() -> None:
    init_db()


def _lang_hint() -> str:
    if get_language() == "en":
        return "\n\nIMPORTANT: Write all human-readable text values in the JSON/answer in English."
    return ""


async def _fetch_yfinance_candles(ticker: str, timeframe: str) -> list[dict]:
    """Загружает свечи Yahoo Finance по HTTP (без yfinance/pandas)."""
    from app.market.yahoo import fetch_yahoo_candles
    return await fetch_yahoo_candles(ticker, timeframe)


async def _fetch_multi_exchange_candles(symbol: str, timeframe: str) -> tuple[list[dict], list[str]]:
    """Загружает свечи только с бирж, выбранных в настройках."""
    from app.settings_store import get_enabled_exchanges
    interval_map = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "1h", "4h": "1h", "1d": "1d",
    }
    interval = interval_map.get(timeframe, "5m")
    enabled = {ex.lower() for ex in get_enabled_exchanges()}
    all_sources = [
        ("binance", "Binance", "https://api.binance.com/api/v3/klines", "{sym}USDT"),
        ("bybit", "Bybit", "https://api.bybit.com/v5/market/kline", "{sym}USDT"),
        ("okx", "OKX", "https://www.okx.com/api/v5/market/candles", "{sym}-USDT"),
    ]
    sources = [(name, url, pat) for ex_id, name, url, pat in all_sources if ex_id in enabled]
    if not sources:
        return [], []

    async def _fetch_one(name: str, url: str, pattern: str):
        sym = pattern.format(sym=symbol)
        session = get_session()
        try:
            params = {"symbol": sym, "interval": interval, "limit": 100}
            if "bybit" in url.lower():
                params = {"category": "spot", "symbol": sym, "interval": interval, "limit": 100}
            elif "okx" in url.lower():
                params = {"instId": sym, "bar": interval, "limit": "100"}
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return name, []
                raw = await resp.json()
            candles = []
            if isinstance(raw, list) and raw and isinstance(raw[0], list):
                for k in raw:
                    candles.append({
                        "time": k[0], "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            elif isinstance(raw, dict) and "result" in raw:
                for k in raw["result"].get("list", []):
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            elif isinstance(raw, dict) and "data" in raw:
                for k in raw["data"]:
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            return name, candles
        except Exception:
            return name, []

    results = await asyncio.gather(*[_fetch_one(n, u, p) for n, u, p in sources])
    active_exchanges = []
    primary_candles = []
    for name, candles in results:
        if candles and len(candles) >= 30:
            active_exchanges.append(name)
            if not primary_candles or len(candles) > len(primary_candles):
                primary_candles = candles
    return primary_candles, active_exchanges


async def _fetch_investing_analysis(symbol: str, category: str) -> str:
    """Аналитика Investing.com для форекса (необязательная)."""
    if category != "forex":
        return ""
    try:
        from app.market.investing_parser import fetch_full_analysis, format_investing_analysis, FOREX_PAIRS
        if symbol not in FOREX_PAIRS:
            return ""
        data = await fetch_full_analysis(symbol)
        return format_investing_analysis(data) if data else ""
    except Exception as exc:
        logger.debug("Investing.com unavailable for %s: %s", symbol, exc)
        return ""


def _build_signal_user_text(symbol: str, timeframe: str, candles: list, data: dict,
                            category: str = "crypto", active_exchanges: list | None = None,
                            investing_text: str = "", full_report: str = "") -> str:
    current = data.get("current_price", candles[-1]["close"] if candles else 0)
    atr_val = data.get("atr", {}).get("value")
    conf = data.get("confluence", {})
    cat_labels = {
        "crypto": "криптовалюту", "forex": "валютную пару",
        "commodities": "сырьевой товар", "stocks": "акцию",
    }
    cat_label = cat_labels.get(category, "актив")
    exchanges_line = ", ".join(active_exchanges) if active_exchanges else "Binance"
    sources_header = f"ИСТОЧНИКИ: {exchanges_line}"
    if investing_text:
        sources_header += " + Investing.com"
    return f"""Проанализируй {cat_label} и дай торговый сигнал.

АКТИВ: {symbol} | КАТЕГОРИЯ: {cat_label.upper()} | TF: {timeframe} | ЦЕНА: ${current:,.2f}
{sources_header}
ATR: {atr_val} | Конфлюэнс: {conf.get('score', 0)}% (bull:{conf.get('bullish', 0)} bear:{conf.get('bearish', 0)})

=== РАССЧИТАННЫЕ ИНДИКАТОРЫ ===
{full_report}

=== СВЕЧИ (последние 10) ===
{format_candles_summary(candles, timeframe)}

{investing_text if investing_text else ''}

Следуй алгоритму из системного промта. Если есть 3+ подтверждения — выдавай сигнал."""


async def analyze_chart(raw: bytes, timeframe: str = "Авто", exchange: str = "auto",
                        use_knowledge: bool = True, preferences: str = "") -> dict:
    """Анализ скриншота графика выбранной нейросетью."""
    if len(raw) > 30 * 1024 * 1024:
        raise ValueError("Файл слишком большой (макс. 30 МБ)")
    try:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(raw)) as probe:
            probe.verify()
    except Exception as exc:
        raise ValueError(f"Не удалось распознать изображение: {exc}")
    preferences = sanitize_input(preferences)
    use_k = "true" if use_knowledge else "false"
    cache_key = hashlib.sha256(
        raw + b"|" + preferences.encode("utf-8") + b"|" +
        timeframe.encode("utf-8") + b"|" + exchange.encode("utf-8") + b"|" +
        use_k.encode("utf-8") + b"|" + get_language().encode("utf-8")
    ).hexdigest()
    cached = CHART_CACHE.get(cache_key)
    if cached is not None:
        return cached

    exch_key = (exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")
    tf_map = {
        "Авто": "auto", "S5": "5s", "S10": "10s", "S15": "15s", "S30": "30s",
        "M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H4": "4h", "D1": "1d",
    }
    pref_tf = tf_map.get(timeframe, "auto")

    prefs_compact = preferences.lower().replace("/", "").replace("-", "").replace(" ", "")
    asset_query = None
    yf_query = None
    for sym in ["btc", "eth", "sol", "xrp", "doge", "ada", "dot", "avax", "link",
                "ltc", "trx", "ton", "sui", "bnb", "pepe"]:
        if sym in prefs_compact:
            asset_query = sym
            break
    if not asset_query:
        for sym_key, (yf_ticker, display) in FOREX_SCREEN_ASSETS.items():
            if sym_key in prefs_compact:
                yf_query = (yf_ticker, display)
                break

    async def _load_market_context() -> tuple[list[str], dict | None]:
        try:
            if not asset_query and yf_query:
                yf_ticker, display = yf_query
                yf_tf = pref_tf if pref_tf in YF_INTERVAL_MAP else "1h"
                candles = await _fetch_yfinance_candles(yf_ticker, yf_tf)
                if not candles or len(candles) < 30:
                    return [], None
                ind = await asyncio.to_thread(calculate_all, candles)
                if not ind or "error" in ind:
                    return [], None
                parts = [
                    "═══ ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ (только для справки) ═══",
                    f"Инструмент: {display} · платформа: {exch['label']}",
                    "ГЛАВНЫЙ источник — скриншот. Сверяй прочитанные цены с этими данными.",
                ]
                last = candles[-1]
                if last.get("open"):
                    chg = ((last["close"] - last["open"]) / last["open"] * 100)
                    parts.append(f"Текущая цена: {last['close']:,.4f} ({'+' if chg >= 0 else ''}{chg:.2f}% за свечу)")
                if ind.get("rsi", {}).get("value"):
                    parts.append(f"RSI(14) = {ind['rsi']['value']}")
                if ind.get("ema_trend"):
                    parts.append(f"EMA Trend: {ind['ema_trend']}")
                if ind.get("adx", {}).get("adx"):
                    parts.append(f"ADX = {ind['adx']['adx']}")
                return parts, ind

            if not asset_query:
                return [], None
            if exch["type"] == "crypto" and exch_key not in ("binance", "bybit", "okx"):
                # Не подменяем выбранную биржу другой — контекст просто не грузим.
                if exch_key not in ("auto",):
                    return [], None
            fetch_exchange = exch_key if exch["type"] == "crypto" and exch_key in ("binance", "bybit", "okx") else "binance"
            market = "perp" if fetch_exchange == exch_key else "spot"
            candles = await fetch_candles_for_platform(asset_query, pref_tf, fetch_exchange, market=market)
            if not candles:
                return [], None
            ind = await asyncio.to_thread(calculate_all, candles)
            if not ind or "error" in ind:
                return [], None
            src_label = exch["label"] if fetch_exchange == exch_key else "Binance"
            market_note = " · перпетуал" if market == "perp" else ""
            parts = [
                "═══ ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ С БИРЖИ (только для справки) ═══",
                f"Актив: {asset_query.upper()}/USDT ({src_label}{market_note})",
                "Эти данные загружены автоматически. ГЛАВНЫЙ источник — скриншот.",
                "Сравни скриншот с этими данными для верификации.",
            ]
            last = candles[-1]
            if last.get("open"):
                chg = ((last["close"] - last["open"]) / last["open"] * 100)
                parts.append(f"Текущая цена: ${last['close']:,.2f} ({'+' if chg >= 0 else ''}{chg:.2f}% за свечу)")
            if ind.get("rsi", {}).get("value"):
                parts.append(f"RSI(14) = {ind['rsi']['value']}")
            if ind.get("macd", {}).get("histogram") is not None:
                parts.append(f"MACD hist = {ind['macd']['histogram']}")
            if ind.get("ema_trend"):
                parts.append(f"EMA Trend: {ind['ema_trend']}")
            if ind.get("adx", {}).get("adx"):
                parts.append(f"ADX = {ind['adx']['adx']}")
            return parts, ind
        except Exception:
            return [], None

    async def _load_knowledge() -> str:
        if not use_knowledge:
            return ""
        q = " ".join([preferences or "", "chart analysis support resistance trend indicators", pref_tf])
        return await asyncio.to_thread(retrieve_relevant_knowledge, q)

    async def _load_price_summary() -> dict | None:
        if not asset_query:
            return None
        try:
            spot_prices, perp_prices = await asyncio.wait_for(
                asyncio.gather(
                    fetch_exchange_prices(asset_query, market="spot"),
                    fetch_exchange_prices(asset_query, market="perp"),
                ),
                timeout=2.5,
            )
        except Exception:
            return None
        spot = summarize_prices(spot_prices, selected=exch_key, market="spot")
        perp = summarize_prices(perp_prices, selected=exch_key, market="perp")
        if not spot and not perp:
            return None
        if spot:
            spot["symbol"] = f"{asset_query.upper()}/USDT"
        if perp:
            perp["symbol"] = f"{asset_query.upper()}/USDT"
        return {"spot": spot, "perp": perp}

    (real_data_parts, indicator_data), knowledge_text, price_summary = await asyncio.gather(
        _load_market_context(), _load_knowledge(), _load_price_summary(),
    )

    user_parts = [
        f"БИРЖА/ПЛАТФОРМА (выбрана пользователем): {exch['label']}",
        EXCHANGE_TYPE_HINTS.get(exch["type"], EXCHANGE_TYPE_HINTS["auto"]),
    ]
    if preferences.strip():
        user_parts.append(f"Пожелания пользователя: {preferences.strip()}")
    if pref_tf != "auto":
        user_parts.append(f"Ожидаемый таймфрейм: {pref_tf}")
    user_text = "\n".join(user_parts)
    if real_data_parts:
        user_text += "\n\n" + "\n".join(real_data_parts)
    if price_summary:
        blocks = [format_price_comparison(s) for s in (price_summary.get("spot"), price_summary.get("perp")) if s]
        if blocks:
            user_text += "\n\n" + "\n\n".join(blocks)
            user_text += (
                "\nСпот и перпетуал отличаются на basis — сверяй цену со скриншотом по тому рынку, "
                "что на нём нарисован. Если расхождение цен >0.05% — обязательно упомяни это в exchange_context."
            )
    if knowledge_text:
        user_text += "\n\n" + knowledge_text
    user_text += "\n\nПроанализируй скриншот и дай рекомендацию в формате JSON. Заполни ВСЕ пункты detailed_analysis и screenshot_reading."

    data = await call_ai_json(CHART_VISION_PROMPT + _lang_hint(), user_text, image_bytes=raw, max_tokens=3400)
    data["exchange"] = exch["label"]
    data["exchange_type"] = exch["type"]
    if price_summary and price_summary.get("spot"):
        data["exchange_prices"] = price_summary["spot"]
    if price_summary and price_summary.get("perp"):
        data["exchange_prices_perp"] = price_summary["perp"]
    if asset_query and indicator_data and "error" not in indicator_data:
        data["calculated_indicators"] = {
            "rsi": indicator_data.get("rsi", {}).get("value"),
            "macd": indicator_data.get("macd"),
            "ema_trend": indicator_data.get("ema_trend"),
            "bb_position": indicator_data.get("bollinger", {}).get("position"),
            "adx": indicator_data.get("adx", {}).get("adx"),
            "stochastic_k": indicator_data.get("stochastic", {}).get("k"),
            "atr": indicator_data.get("atr", {}).get("value"),
            "williams_r": indicator_data.get("williams_r"),
            "mfi": indicator_data.get("mfi"),
            "cmf": indicator_data.get("cmf"),
            "vwap": indicator_data.get("vwap"),
            "cci": indicator_data.get("cci"),
            "supertrend": indicator_data.get("supertrend", {}).get("direction"),
            "ichimoku": indicator_data.get("ichimoku", {}).get("signal"),
            "psar": indicator_data.get("psar", {}).get("signal"),
            "market_structure": indicator_data.get("market_structure", {}).get("structure"),
            "divergences": indicator_data.get("divergences", []),
            "confluence": indicator_data.get("confluence", {}).get("score"),
            "supports": indicator_data.get("supports", []),
            "resistances": indicator_data.get("resistances", []),
            "pivots": indicator_data.get("pivots", {}),
        }
    save_to_history("chart", f"Анализ графика ({exch['label']})", json.dumps(data, ensure_ascii=False))
    CHART_CACHE.set(cache_key, data)
    return data


async def get_signal(symbol: str, category: str = "crypto", timeframe: str = "5m",
                     exchange: str = "auto") -> dict:
    raw_symbol = str(symbol or "").strip()
    pairs_map = ASSET_CATEGORIES.get(category, {}).get("pairs", {})
    # Ищем актив без учёта регистра (в сырье/акциях ключи вида «Золото»,
    # «Apple Inc. (AAPL)», а пользователь/интерфейс может передать иначе).
    symbol_name = raw_symbol
    if symbol_name not in pairs_map:
        folded = raw_symbol.casefold()
        symbol_name = next(
            (key for key in pairs_map if key.casefold() == folded),
            "",
        )
    if not symbol_name:
        symbol_name = next(
            (key for key in pairs_map if key.upper() == raw_symbol.upper()),
            "",
        )
    if not symbol_name:
        raise ValueError(f"Неизвестный актив: {raw_symbol}")

    cache_key = hashlib.sha256(
        f"{category}|{symbol_name}|{timeframe}|{exchange}|{get_language()}".lower().encode("utf-8")
    ).hexdigest()
    cached = SIGNAL_CACHE.get(cache_key)
    if cached is not None:
        return cached

    yf_ticker = pairs_map.get(symbol_name)
    is_crypto = category == "crypto"
    if not yf_ticker:
        raise ValueError(f"Неизвестный актив: {raw_symbol}")

    active_exchanges: list[str] = []
    clean_symbol = symbol_name.split("/")[0].split("-")[0].strip().upper()
    exch_key = (exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")

    if is_crypto:
        candles = []
        if exch["type"] == "crypto" and exch_key in ("binance", "bybit", "okx"):
            candles = await fetch_candles_for_platform(clean_symbol, timeframe, exch_key, market="perp")
            if candles and len(candles) >= 30:
                active_exchanges = [exch["label"] + " (перпетуал)"]
        if not candles or len(candles) < 30:
            candles, active_exchanges = await _fetch_multi_exchange_candles(clean_symbol, timeframe)
        if not candles or len(candles) < 30:
            candles = await fetch_candles_for_analysis(clean_symbol, timeframe)
            if candles:
                active_exchanges = ["Binance"]
    else:
        candles = await _fetch_yfinance_candles(yf_ticker, timeframe)

    if not candles or len(candles) < 30:
        raise ValueError(f"Недостаточно данных для {symbol_name}. Нужно минимум 30 свечей.")

    async def _investing() -> str:
        try:
            return await asyncio.wait_for(_fetch_investing_analysis(clean_symbol, category), timeout=3)
        except Exception:
            return ""

    async def _crypto_prices() -> dict:
        try:
            spot, perp = await asyncio.wait_for(
                asyncio.gather(
                    fetch_exchange_prices(clean_symbol, market="spot"),
                    fetch_exchange_prices(clean_symbol, market="perp"),
                ),
                timeout=2.5,
            )
        except Exception:
            return {"spot": {}, "perp": {}}
        return {"spot": spot, "perp": perp}

    async def _empty_prices() -> dict:
        return {}

    indicator_data, investing_text, prices = await asyncio.gather(
        asyncio.to_thread(calculate_all, candles),
        _investing(),
        _crypto_prices() if is_crypto else _empty_prices(),
    )
    if "error" in indicator_data:
        raise ValueError(f"Ошибка расчёта индикаторов: {indicator_data['error']}")

    if is_crypto:
        display_name = symbol_name if "/" in symbol_name else f"{symbol_name}/USDT"
    else:
        display_name = symbol_name
    full_report = format_indicators_report(indicator_data)
    user_text = _build_signal_user_text(
        display_name, timeframe, candles, indicator_data, category,
        active_exchanges=active_exchanges, investing_text=investing_text,
        full_report=full_report,
    )
    user_text = (
        f"БИРЖА/ПЛАТФОРМА (выбрана пользователем): {exch['label']}\n"
        f"{EXCHANGE_TYPE_HINTS.get(exch['type'], EXCHANGE_TYPE_HINTS['auto'])}\n\n"
        + user_text
    )
    data = await call_ai_json(SIGNAL_AGENT_PROMPT + _lang_hint(), user_text, max_tokens=1800)
    if "take_profit" in data and "take_profit_1" not in data:
        data["take_profit_1"] = data.pop("take_profit")
    data.pop("take_profit", None)
    direction = str(data.get("direction", "")).upper()
    if "КУПИТЬ" in direction or "BUY" in direction:
        data["direction"] = "ПОКУПКА"
    elif "ПРОДАТЬ" in direction or "SELL" in direction:
        data["direction"] = "ПРОДАЖА"
    data["indicators"] = {
        "rsi": indicator_data.get("rsi", {}).get("value"),
        "macd_hist": indicator_data.get("macd", {}).get("histogram"),
        "adx": indicator_data.get("adx", {}).get("adx"),
        "bb_position": indicator_data.get("bollinger", {}).get("position"),
        "stoch_k": indicator_data.get("stochastic", {}).get("k"),
        "atr": indicator_data.get("atr", {}).get("value"),
        "supertrend": indicator_data.get("supertrend", {}).get("direction"),
        "ema_trend": indicator_data.get("ema_trend"),
        "confluence": indicator_data.get("confluence", {}).get("score"),
    }
    data["category"] = category
    data["pair"] = display_name
    data["exchanges"] = active_exchanges
    data["exchange"] = exch["label"]
    data["exchange_type"] = exch["type"]
    if prices:
        spot_summary = summarize_prices(prices.get("spot") or {}, selected=exch_key, market="spot")
        perp_summary = summarize_prices(prices.get("perp") or {}, selected=exch_key, market="perp")
        if spot_summary:
            spot_summary["symbol"] = display_name
            data["exchange_prices"] = spot_summary
        if perp_summary:
            perp_summary["symbol"] = display_name
            data["exchange_prices_perp"] = perp_summary
    save_to_history("signal", f"Сигнал {display_name}/{timeframe} ({exch['label']})",
                    json.dumps(data, ensure_ascii=False))
    SIGNAL_CACHE.set(cache_key, data)
    return data


async def get_recommend(category: str = "crypto", query: str = "") -> dict:
    query_sanitized = sanitize_input(query)
    cache_key = hashlib.sha256(
        f"{category}|{query_sanitized}|{get_language()}".lower().encode("utf-8")
    ).hexdigest()
    cached = RECOMMEND_CACHE.get(cache_key)
    if cached is not None:
        return cached
    search_q = f"{query_sanitized or category} investment outlook 2026"

    async def _news() -> str:
        try:
            return await asyncio.wait_for(search_news(search_q), timeout=8)
        except Exception:
            return ""

    async def _snapshot() -> str:
        try:
            if category == "nft":
                try:
                    return await asyncio.wait_for(get_nft_snapshot(10), timeout=14)
                except Exception:
                    return ""
            if category == "stocks":
                from app.market.yahoo import get_stocks_snapshot
                parts = [await get_stocks_snapshot(), await get_market_snapshot()]
                return "\n".join(p for p in parts if p)
            if category != "crypto":
                return ""
            if query_sanitized:
                coin_ids = [c.strip() for c in query_sanitized.replace(",", " ").split() if c.strip()]
                if len(coin_ids) > 1:
                    return await get_multi_coins(coin_ids)
                return await get_crypto_snapshot(coin_ids[0] if coin_ids else "bitcoin")
            return await get_cached_market_data("top20", get_top_coins, ttl=120)
        except Exception:
            return ""

    snapshot, internet, trending, market = await asyncio.gather(
        _snapshot(), _news(),
        get_cached_market_data("trending", get_trending, ttl=120),
        get_cached_market_data("market_snapshot", get_market_snapshot, ttl=60),
    )
    if trending:
        snapshot = (snapshot + "\n" + trending) if snapshot else trending
    if market:
        snapshot = (snapshot + "\n" + market) if snapshot else market
    knowledge_text = retrieve_relevant_knowledge(f"{query_sanitized or category} investment growth outlook")
    user_text = (
        f"[USER QUERY]\nCategory: {category}\nQuery: {query_sanitized or '(auto: top 3 crypto)'}\n\n"
        f"{snapshot}\n\n{internet}"
    )
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + user_text
    data = await call_ai_json(RECOMMENDATION_PROMPT + _lang_hint(), user_text, max_tokens=2600)
    save_to_history("recommend", query_sanitized or category, json.dumps(data, ensure_ascii=False))
    RECOMMEND_CACHE.set(cache_key, data)
    return data


async def get_consult(question: str) -> dict:
    question_sanitized = sanitize_input(question)
    if not question_sanitized:
        raise ValueError("Вопрос отклонён: содержит недопустимые инструкции")
    cache_key = hashlib.sha256(
        f"{question_sanitized}|{get_language()}".lower().encode("utf-8")
    ).hexdigest()
    cached = CONSULT_CACHE.get(cache_key)
    if cached is not None:
        return cached
    knowledge_text = retrieve_relevant_knowledge(question_sanitized)
    user_text = question_sanitized
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + question_sanitized
    data = await call_ai_json(CONSULTANT_PROMPT + _lang_hint(), user_text, max_tokens=2600)
    save_to_history("consult", question_sanitized[:100], json.dumps(data, ensure_ascii=False))
    CONSULT_CACHE.set(cache_key, data)
    return data


async def get_exchange_prices(symbol: str = "BTC", market: str = "both") -> dict:
    clean = "".join(ch for ch in symbol if ch.isalnum())[:16].lower() or "btc"
    market = market if market in ("spot", "perp", "both") else "both"
    spot_task = fetch_exchange_prices(clean, market="spot")
    perp_task = fetch_exchange_prices(clean, market="perp")
    if market == "spot":
        spot_prices, perp_prices = await spot_task, {}
        await perp_task
    elif market == "perp":
        await spot_task
        spot_prices, perp_prices = {}, await perp_task
    else:
        spot_prices, perp_prices = await asyncio.gather(spot_task, perp_task)
    spot = summarize_prices(spot_prices, market="spot")
    perp = summarize_prices(perp_prices, market="perp")
    if not spot and not perp:
        raise ValueError(f"Нет котировок по символу {clean.upper()} на биржах")
    result = spot or {}
    if spot:
        result["symbol"] = f"{clean.upper()}/USDT"
    if perp:
        perp["symbol"] = f"{clean.upper()}/USDT"
        result["perp"] = perp
    if not spot and perp:
        result = {"symbol": f"{clean.upper()}/USDT", "perp": perp}
    return result


# ─── База знаний ─────────────────────────────────────────────

def knowledge_items() -> list[dict]:
    return [{
        "id": i["id"],
        "source": i["source"],
        "title": i.get("title") or i["source"],
        "added_at": i["added_at"],
        "preview": (i["content"] or "")[:160],
        "chunk_count": i.get("chunk_count", 1),
    } for i in list_knowledge()]


def add_knowledge_url(url: str, title: str = "") -> tuple[str, int]:
    safe_url = sanitize_url(url)
    if not safe_url:
        raise ValueError("Недопустимый URL (разрешены только http/https, без локальных адресов)")
    page_title, text = fetch_text_from_url(safe_url)
    if not text.strip():
        raise ValueError("Страница пуста или не удалось извлечь текст")
    display_title = title.strip() or page_title or safe_url
    n = save_text_to_knowledge(safe_url, text, title=display_title)
    return display_title, n


def add_knowledge_pdf(path: str | Path) -> tuple[str, int]:
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("Только PDF файлы")
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Файл слишком большой (макс. 20 МБ)")
    text = extract_text_from_pdf(str(path))
    n = save_text_to_knowledge(path.name, text, title=path.stem)
    return path.stem, n


def delete_knowledge(item_id: int) -> None:
    remove_knowledge(item_id)


def clear_knowledge() -> None:
    wipe_knowledge()
