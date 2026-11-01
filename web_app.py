# ═══════════════════════════════════════════════════════════════
# TradeSphere — FastAPI веб-сервер
# Запуск: python web_app.py
# Открыть: http://localhost:8000
# ═══════════════════════════════════════════════════════════════

import os
import sys
import json
import tempfile
import logging
from pathlib import Path

import aiohttp
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import asyncio

from logging_config import get_logger, setup_logging
setup_logging()
logger = get_logger("tradesphere")

from prompts import (
    CHART_VISION_PROMPT, RECOMMENDATION_PROMPT,
    CONSULTANT_PROMPT, SIGNAL_AGENT_PROMPT,
)
from api.openrouter import call_openrouter
from api.brave import search_news
from api.coingecko import get_crypto_snapshot, get_trending, get_multi_coins, get_top_coins
from api.market_context import get_market_snapshot
from api.web_reader import fetch_text_from_url
from api.pdf_reader import extract_text_from_pdf
from api.exchange import (
    fetch_candles_for_analysis, fetch_candles_for_platform, format_candles_summary,
    fetch_exchange_prices, summarize_prices, format_price_comparison,
)
from api.indicators import calculate_all, format_indicators_report
from api.utils import parse_json_response
from api.security import sanitize_input, sanitize_url
from api.market_cache import get_cached_market_data
from knowledge_manager import save_text_to_knowledge, list_knowledge, remove_knowledge, wipe_knowledge
from knowledge_retriever import retrieve_relevant_knowledge
from database import (
    init_db, save_to_history, get_history, clear_history,
    rate_allow, count_history,
)

init_db()

STATIC_DIR = Path(__file__).parent / "web_static"

from contextlib import asynccontextmanager
from api.http_client import close_session, get_session


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # Фоновое сканирование рынка каждые 5 минут
    scan_task = asyncio.create_task(_background_scan_loop())
    yield
    # При остановке отменяем фоновую задачу и закрываем сессию
    scan_task.cancel()
    try:
        await scan_task
    except asyncio.CancelledError:
        pass
    await close_session()


SCAN_INTERVAL = 300  # 5 минут


async def _background_scan_loop():
    """Фоновое сканирование рынка: ищет сигналы с 90%+ конфлюэнсом."""
    from api.signal_scanner import run_full_scan
    from api.signal_cache import save_signal_history
    await asyncio.sleep(60)  # ждём полного старта сервера + первый запрос
    while True:
        try:
            logger.info("Background scan started")
            signals = await run_full_scan()
            for sig in signals:
                if sig.get("confidence", 0) >= 85:
                    save_signal_history(sig)
                    logger.info("Auto-scan signal: %s %s conf=%s%%",
                                sig.get("direction"), sig.get("pair"), sig.get("confidence"))
            logger.info("Background scan complete: %d signals", len(signals))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Background scan error: %s", e)
        await asyncio.sleep(SCAN_INTERVAL)


app = FastAPI(title="TradeSphere Web", version="0.4.0", lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _no_cache_static(request: Request, call_next):
    """Запрет кэша для HTML/статики: иначе браузер держит старый app.js
    после обновления интерфейса (версия в query не спасает без ревалидации)."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


# ─── Rate Limiter (persistent, через SQLite) ─────────────────

RATE_MAX = 15
RATE_WINDOW = 60


def _client_key(request: Request) -> str:
    """Определяет ключ клиента: X-Forwarded-For от туннеля, иначе IP."""
    # Через Cloudflare tunnel все запросы приходят с одного IP,
    # поэтому учитываем реальный IP клиента из заголовка.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    return request.client.host if request.client else "unknown"


def _check_rate(request: Request):
    key = _client_key(request)
    if not rate_allow(key, RATE_MAX, RATE_WINDOW):
        raise HTTPException(429, "Слишком много запросов. Подождите немного.")


# ─── Health Check ────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "version": "0.4.0",
        "knowledge_chunks": len(list_knowledge()),
    }


# ─── Анализ графика по фото ──────────────────────────────────

# Профили бирж/платформ: тип определяет, какой рыночный контекст подтягивать
# и какие особенности описывать в промте (спред MT5, экспайр бинарных, funding крипты).
EXCHANGE_PROFILES = {
    "auto":       {"label": "Автоопределение", "type": "auto"},
    "binance":    {"label": "Binance",         "type": "crypto"},
    "bybit":      {"label": "Bybit",           "type": "crypto"},
    "okx":        {"label": "OKX",             "type": "crypto"},
    "bitget":     {"label": "Bitget",          "type": "crypto"},
    "kucoin":     {"label": "KuCoin",          "type": "crypto"},
    "gate":       {"label": "Gate.io",         "type": "crypto"},
    "htx":        {"label": "HTX",             "type": "crypto"},
    "bitmex":     {"label": "BitMEX",          "type": "crypto"},
    "mt5":        {"label": "MetaTrader 5",    "type": "forex"},
    "mt4":        {"label": "MetaTrader 4",    "type": "forex"},
    "tradingview": {"label": "TradingView",    "type": "chart"},
    "deriv":      {"label": "Deriv",           "type": "binary"},
    "pocket":     {"label": "Pocket Option",   "type": "binary"},
    "quotex":     {"label": "Quotex",          "type": "binary"},
    "olymp":      {"label": "Olymp Trade",     "type": "binary"},
    "binomo":     {"label": "Binomo",          "type": "binary"},
    "other":      {"label": "Другое",          "type": "other"},
}

# Подсказки для промта в зависимости от типа платформы
EXCHANGE_TYPE_HINTS = {
    "crypto": "Криптобиржа: учти funding rate, open interest, ордербук, тип контракта (спот/перпетуал/фьючерс), тикер вида BTCUSDT.",
    "forex": "Форекс-терминал (MT4/MT5): учти Bid/Ask спред, торговые сессии (Азия/Европа/Америка), серверное время брокера, символы вида EURUSD, XAUUSD. Свечи H1/H4 важнее мелких ТФ из-за спреда и свопов.",
    "chart": "TradingView-график: учти, что данные агрегированы, время может быть в UTC/локальном, доступны объекты рисунка (трендлайны, фибоначчи).",
    "binary": "Бинарные опционы: вход только по экспайру, рекомендуй экспайр = 3-5 свечей текущего TF, учитывай % выплат и OTC-котировки (OTC торгуется вне реального рынка). Обязательно заполни binary_setup.",
    "auto": "Платформа не указана — определи биржу по интерфейсу скриншота и учти её особенности.",
    "other": "Платформа нестандартная — определи по интерфейсу скриншота.",
}

# Активы MT5/форекс-скриншотов → yfinance-тикер (для рыночного контекста)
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


@app.post("/api/analyze-chart")
async def analyze_chart(
    request: Request,
    image: UploadFile = File(...),
    timeframe: str = Form("auto"),
    exchange: str = Form("auto"),
    use_knowledge: str = Form("true"),
    preferences: str = Form(""),
):
    _check_rate(request)
    raw = await image.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(400, "Файл слишком большой (макс. 10 МБ)")

    # Санитизация пожеланий (анти-prompt-injection)
    preferences = sanitize_input(preferences)

    # Профиль выбранной биржи/платформы
    exch_key = (exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")

    tf_map = {"Авто": "auto", "S5": "5s", "S10": "10s", "S15": "15s", "S30": "30s", "M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H4": "4h", "D1": "1d"}
    pref_tf = tf_map.get(timeframe, "auto")

    # Определяем актив ТОЛЬКО если пользователь явно указал
    prefs_lower = preferences.lower()
    prefs_compact = prefs_lower.replace("/", "").replace("-", "").replace(" ", "")
    asset_query = None
    yf_query = None  # (yf_ticker, display) для forex/stocks-скриншотов
    for sym in ["btc", "eth", "sol", "xrp", "doge", "ada", "dot", "avax", "link", "ltc", "trx", "ton", "sui", "bnb", "pepe"]:
        if sym in prefs_compact:
            asset_query = sym
            break
    if not asset_query:
        for sym_key, (yf_ticker, display) in FOREX_SCREEN_ASSETS.items():
            if sym_key in prefs_compact:
                yf_query = (yf_ticker, display)
                break

    # ─── Параллельная загрузка: контекст с биржи + база знаний ───
    async def _load_market_context() -> tuple[list[str], dict | None]:
        """Свечи + индикаторы с выбранной биржи. CPU-расчёт — в отдельном потоке."""
        try:
            # Форекс/акции (MT5, TradingView) — контекст через yfinance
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
                rsi_v = ind.get("rsi", {}).get("value")
                ema_t = ind.get("ema_trend")
                adx_v = ind.get("adx", {}).get("adx")
                if rsi_v: parts.append(f"RSI(14) = {rsi_v}")
                if ema_t: parts.append(f"EMA Trend: {ema_t}")
                if adx_v: parts.append(f"ADX = {adx_v}")
                parts.append("═══════════════════════════════════════════════════════════════")
                return parts, ind

            if not asset_query:
                return [], None

            # Крипто: свечи с ВЫБРАННОЙ биржи (binance/bybit/okx), иначе Binance.
            # Для выбранных криптобирж берём перпетуал — как его видит трейдер в терминале
            # (цена на споте отличается от контракта на basis).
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
            rsi_v = ind.get("rsi", {}).get("value")
            macd_h = ind.get("macd", {}).get("histogram")
            ema_t = ind.get("ema_trend")
            adx_v = ind.get("adx", {}).get("adx")
            if rsi_v: parts.append(f"RSI(14) = {rsi_v}")
            if macd_h is not None: parts.append(f"MACD hist = {macd_h}")
            if ema_t: parts.append(f"EMA Trend: {ema_t}")
            if adx_v: parts.append(f"ADX = {adx_v}")
            parts.append("═══════════════════════════════════════════════════════════════")
            return parts, ind
        except Exception:
            return [], None

    async def _load_knowledge() -> str:
        if use_knowledge.lower() != "true":
            return ""
        search_q = " ".join([preferences or "", "chart analysis support resistance trend indicators", pref_tf])
        return await asyncio.to_thread(retrieve_relevant_knowledge, search_q)

    async def _load_price_summary() -> dict | None:
        """Цены актива на всех биржах: спот + перпетуал — параллельно с контекстом.
        Трейдеры на Bybit/Binance/OKX видят в терминале контракты, поэтому
        сравнивать нужно оба рынка — иначе цифры расходятся с экраном трейдера."""
        if not asset_query:
            return None
        try:
            spot_prices, perp_prices = await asyncio.gather(
                fetch_exchange_prices(asset_query, market="spot"),
                fetch_exchange_prices(asset_query, market="perp"),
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

    # Компактный user-текст: детальная инструкция чтения уже в CHART_VISION_PROMPT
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
            user_text += "\nСпот и перпетуал отличаются на basis — сверяй цену со скриншотом по тому рынку, что на нём нарисован. Если расхождение цен >0.05% — обязательно упомяни это в exchange_context."
    if knowledge_text:
        user_text += "\n\n" + knowledge_text
    user_text += "\n\nПроанализируй скриншот и дай рекомендацию в формате JSON. Заполни ВСЕ пункты detailed_analysis и screenshot_reading."

    try:
        raw_out = await call_openrouter(CHART_VISION_PROMPT, user_text, raw, max_tokens=3400)
        data = parse_json_response(raw_out)
    except Exception as e:
        logger.error("Analyze chart failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")

    # Профиль биржи — в ответ, чтобы фронтенд показывал контекст
    data["exchange"] = exch["label"]
    data["exchange_type"] = exch["type"]
    if price_summary and price_summary.get("spot"):
        data["exchange_prices"] = price_summary["spot"]
    if price_summary and price_summary.get("perp"):
        data["exchange_prices_perp"] = price_summary["perp"]

    # Добавляем рассчитанные индикаторы в ответ для фронтенда (если были загружены)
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
    logger.info("Chart analyzed: exchange=%s tf=%s confidence=%s", exch["label"], pref_tf, data.get("confidence"))
    return JSONResponse(data)


# ─── Сравнение цен между биржами ─────────────────────────────

@app.get("/api/exchange-prices")
async def exchange_prices_endpoint(request: Request, symbol: str = "btc",
                                   market: str = "both"):
    """Цены символа на всех биржах + разница. market: spot | perp | both."""
    _check_rate(request)
    clean = "".join(ch for ch in symbol if ch.isalnum())[:16].lower() or "btc"
    market = market if market in ("spot", "perp", "both") else "both"
    try:
        spot_task = fetch_exchange_prices(clean, market="spot")
        perp_task = fetch_exchange_prices(clean, market="perp")
        if market == "spot":
            spot_prices, perp_prices = await spot_task, {}
            await perp_task  # отбрасываем
        elif market == "perp":
            await spot_task
            spot_prices, perp_prices = {}, await perp_task
        else:
            spot_prices, perp_prices = await asyncio.gather(spot_task, perp_task)
    except Exception as e:
        raise HTTPException(500, f"Не удалось получить цены: {e}")

    spot = summarize_prices(spot_prices, market="spot")
    perp = summarize_prices(perp_prices, market="perp")
    if not spot and not perp:
        raise HTTPException(404, f"Нет котировок по символу {clean.upper()} на биржах")

    # Основной блок — спот (обратная совместимость), перпетуал — отдельным полем
    result = spot or {}
    if spot:
        result["symbol"] = f"{clean.upper()}/USDT"
    if perp:
        perp["symbol"] = f"{clean.upper()}/USDT"
        result["perp"] = perp
    if not spot and perp:
        result = {"symbol": f"{clean.upper()}/USDT"}
    return JSONResponse(result)


# ─── Рекомендации ────────────────────────────────────────────

class RecommendRequest(BaseModel):
    category: str = Field(default="crypto", pattern="^(crypto|stocks|nft)$")
    query: str = Field(default="", max_length=200)


@app.post("/api/recommend")
async def recommend(request: Request, req: RecommendRequest):
    _check_rate(request)
    query_sanitized = sanitize_input(req.query)
    search_q = f"{query_sanitized or req.category} investment outlook 2026"
    internet = await search_news(search_q)

    snapshot = ""
    trending = await get_cached_market_data("trending", get_trending, ttl=120)
    market = await get_cached_market_data("market_snapshot", get_market_snapshot, ttl=60)

    if req.category == "crypto":
        if query_sanitized:
            coin_ids = [c.strip() for c in query_sanitized.replace(",", " ").split() if c.strip()]
            if len(coin_ids) > 1:
                snapshot = await get_multi_coins(coin_ids)
            else:
                snapshot = await get_crypto_snapshot(coin_ids[0] if coin_ids else "bitcoin")
        else:
            snapshot = await get_cached_market_data("top20", get_top_coins, ttl=120)

    if trending:
        snapshot += "\n" + trending
    if market:
        snapshot += "\n" + market

    knowledge_text = retrieve_relevant_knowledge(f"{query_sanitized or req.category} investment growth outlook")
    user_text = f"[USER QUERY]\nCategory: {req.category}\nQuery: {query_sanitized or '(auto: top 3 crypto)'}\n\n{snapshot}\n\n{internet}"
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + user_text

    try:
        raw_out = await call_openrouter(RECOMMENDATION_PROMPT, user_text)
        data = parse_json_response(raw_out)
    except Exception as e:
        logger.error("Recommend failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")

    save_to_history("recommend", query_sanitized or req.category, json.dumps(data, ensure_ascii=False))
    recs = data.get("recommendations", [])
    logger.info("Recommendation: %d assets suggested", len(recs))
    return JSONResponse(data)


# ─── Сигналы (AI-агент) ─────────────────────────────────────

# Категории активов
ASSET_CATEGORIES = {
    "crypto": {
        "label": "Криптовалюты",
        "pairs": {
            "BTC/USDT": "BTC", "ETH/USDT": "ETH", "SOL/USDT": "SOL", "XRP/USDT": "XRP",
            "DOGE/USDT": "DOGE", "ADA/USDT": "ADA", "DOT/USDT": "DOT", "AVAX/USDT": "AVAX",
            "LINK/USDT": "LINK", "LTC/USDT": "LTC", "TRX/USDT": "TRX", "TON/USDT": "TON",
            "SUI/USDT": "SUI", "BNB/USDT": "BNB", "PEPE/USDT": "PEPE", "SHIB/USDT": "SHIB",
            "ARB/USDT": "ARB", "OP/USDT": "OP", "NEAR/USDT": "NEAR", "APT/USDT": "APT",
        },
    },
    "forex": {
        "label": "Валютные пары",
        "pairs": {
            # Мажоры
            "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
            "USD/CHF": "USDCHF=X", "USD/CAD": "USDCAD=X", "AUD/USD": "AUDUSD=X",
            "NZD/USD": "NZDUSD=X",
            # Кроссы EUR
            "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X", "EUR/CHF": "EURCHF=X",
            "EUR/AUD": "EURAUD=X", "EUR/CAD": "EURCAD=X", "EUR/NZD": "EURNZD=X",
            # Кроссы GBP
            "GBP/JPY": "GBPJPY=X", "GBP/CHF": "GBPCHF=X", "GBP/AUD": "GBPAUD=X",
            "GBP/CAD": "GBPCAD=X", "GBP/NZD": "GBPNZD=X",
            # Кроссы AUD / NZD
            "AUD/JPY": "AUDJPY=X", "AUD/CAD": "AUDCAD=X", "AUD/CHF": "AUDCHF=X",
            "AUD/NZD": "AUDNZD=X", "NZD/JPY": "NZDJPY=X", "NZD/CAD": "NZDCAD=X",
            "NZD/CHF": "NZDCHF=X",
            # Кроссы CAD / CHF
            "CAD/JPY": "CADJPY=X", "CAD/CHF": "CADCHF=X", "CHF/JPY": "CHFJPY=X",
            # Экзотика USD
            "USD/MXN": "MXN=X", "USD/PLN": "PLN=X", "USD/RUB": "RUB=X",
            "USD/TRY": "TRY=X", "USD/ZAR": "ZAR=X", "USD/SGD": "SGD=X",
            "USD/HKD": "HKD=X", "USD/CNH": "CNH=X", "USD/DKK": "DKK=X",
            "USD/SEK": "SEK=X", "USD/NOK": "NOK=X", "USD/THB": "THB=X",
            # Экзотика EUR
            "EUR/TRY": "EURTRY=X", "EUR/SEK": "EURSEK=X", "EUR/NOK": "EURNOK=X",
            "EUR/DKK": "EURDKK=X", "EUR/PLN": "EURPLN=X", "EUR/MXN": "EURMXN=X",
            "EUR/ZAR": "EURZAR=X",
            # Экзотика GBP
            "GBP/TRY": "GBPTRY=X", "GBP/ZAR": "GBPZAR=X", "GBP/MXN": "GBPMXN=X",
            "GBP/NOK": "GBPNOK=X",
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
            "Apple Inc. (AAPL)": "AAPL", "Tesla, Inc. (TSLA)": "TSLA",
            "NVIDIA Corporation (NVDA)": "NVDA", "Microsoft Corporation (MSFT)": "MSFT",
            "Alphabet Inc. (GOOGL)": "GOOGL", "Amazon.com, Inc. (AMZN)": "AMZN",
            "Meta Platforms, Inc. (META)": "META", "Advanced Micro Devices, Inc. (AMD)": "AMD",
            "Netflix, Inc. (NFLX)": "NFLX", "The Boeing Company (BA)": "BA",
            "JPMorgan Chase & Co. (JPM)": "JPM", "Visa Inc. (V)": "V",
            "PayPal Holdings, Inc. (PYPL)": "PYPL", "Coinbase Global, Inc. (COIN)": "COIN",
            "NIO Inc. (NIO)": "NIO", "Palantir Technologies Inc. (PLTR)": "PLTR",
        },
    },
}

SUPPORTED_TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]

# Маппинг таймфреймов для yfinance (интрадей данные ограничены по периоду)
YF_INTERVAL_MAP = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "4h": "1h", "1d": "1d",
}
YF_PERIOD_MAP = {
    "1m": "7d", "5m": "30d", "15m": "60d", "30m": "60d",
    "1h": "730d", "4h": "730d", "1d": "max",
}


class SignalRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    category: str = Field(default="crypto", pattern="^(crypto|forex|commodities|stocks)$")
    timeframe: str = Field(default="5m", pattern="^(1m|5m|15m|30m|1h|4h|1d)$")
    exchange: str = Field(default="auto", max_length=20)


@app.get("/api/signal/pairs")
async def get_signal_pairs():
    """Возвращает список доступных пар по категориям."""
    result = {}
    for cat, info in ASSET_CATEGORIES.items():
        result[cat] = {"label": info["label"], "pairs": list(info["pairs"].keys())}
    return result


async def _fetch_yfinance_candles(ticker: str, timeframe: str) -> list[dict]:
    """Загружает свечи через yfinance (для forex/stocks/commodities)."""
    import yfinance as yf

    interval = YF_INTERVAL_MAP.get(timeframe, "1h")
    period = YF_PERIOD_MAP.get(timeframe, "60d")

    def _fetch():
        t = yf.Ticker(ticker)
        hist = t.history(period=period, interval=interval)
        if hist.empty:
            return []
        candles = []
        for idx, row in hist.iterrows():
            candles.append({
                "time": int(idx.timestamp() * 1000),
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": float(row.get("Volume", 0)),
            })
        return candles[-100:]

    return await asyncio.to_thread(_fetch)


async def _fetch_multi_exchange_candles(symbol: str, timeframe: str) -> tuple[list[dict], list[str]]:
    """Загружает свечи с нескольких бирж параллельно. Возвращает (primary_candles, exchange_names)."""
    from api.exchange import fetch_ohlcv

    interval_map = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "1h", "4h": "1h", "1d": "1d",
    }
    interval = interval_map.get(timeframe, "5m")

    # Биржи: Binance (primary), Bybit, OKX
    exchanges = [
        ("Binance", f"https://api.binance.com/api/v3/klines", "{sym}USDT"),
        ("Bybit", f"https://api.bybit.com/v5/market/kline", "{sym}USDT"),
        ("OKX", f"https://www.okx.com/api/v5/market/candles", "{sym}-USDT"),
    ]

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
                    logger.debug("Exchange %s returned %d for %s", name, resp.status, sym)
                    return name, []
                raw = await resp.json()

            candles = []
            # Binance format
            if isinstance(raw, list) and raw and isinstance(raw[0], list):
                for k in raw:
                    candles.append({
                        "time": k[0], "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            # Bybit format
            elif isinstance(raw, dict) and "result" in raw:
                for k in raw["result"].get("list", []):
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            # OKX format
            elif isinstance(raw, dict) and "data" in raw:
                for k in raw["data"]:
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })

            return name, candles
        except Exception as e:
            logger.debug("Exchange %s fetch failed for %s: %s", name, sym, e)
            return name, []

    tasks = [_fetch_one(n, u, p) for n, u, p in exchanges]
    results = await asyncio.gather(*tasks)

    active_exchanges = []
    primary_candles = []
    for name, candles in results:
        if candles and len(candles) >= 30:
            active_exchanges.append(name)
            if not primary_candles or len(candles) > len(primary_candles):
                primary_candles = candles

    return primary_candles, active_exchanges


async def _fetch_investing_analysis(symbol: str, category: str) -> str:
    """Получает аналитику с Investing.com для крипты/форекс."""
    from api.investing_parser import fetch_full_analysis, format_investing_analysis, FOREX_PAIRS

    # Маппинг крипто пар для Investing.com
    CRYPTO_INVESTING = {
        "BTC": ("bitcoin", "2534"), "ETH": ("ethereum", "2529"),
        "XRP": ("ripple", "2567"), "DOGE": ("dogecoin", "2664"),
    }

    pair_name = None
    if category == "forex":
        pair_name = symbol
    elif category == "crypto" and symbol in CRYPTO_INVESTING:
        pair_name = symbol

    if not pair_name:
        return ""

    try:
        if category == "forex" and symbol in FOREX_PAIRS:
            data = await fetch_full_analysis(symbol)
        elif category == "crypto" and symbol in CRYPTO_INVESTING:
            # Для крипты на Investing.com используем slugs
            slug = CRYPTO_INVESTING[symbol][0]
            # Пока пропускаем, т.к. Investing.com крипто URL другие
            return ""
        else:
            return ""

        if data:
            return format_investing_analysis(data)
    except Exception as e:
        logger.warning("Investing.com fetch failed for %s: %s", symbol, e)

    return ""


@app.post("/api/signal")
async def get_signal(request: Request, req: SignalRequest):
    _check_rate(request)
    category = req.category
    symbol_name = req.symbol
    timeframe = req.timeframe

    cat_info = ASSET_CATEGORIES.get(category, {})
    pairs_map = cat_info.get("pairs", {})

    # Определяем тикер
    yf_ticker = pairs_map.get(symbol_name)
    is_crypto = category == "crypto"

    if not yf_ticker:
        raise HTTPException(400, f"Неизвестный актив: {symbol_name}")

    # Загружаем свечи: крипто — с нескольких бирж, остальное — yfinance
    active_exchanges = []
    investing_text = ""

    # Очищаем символ: "BTC/USDT" → "BTC" для API-вызовов
    clean_symbol = symbol_name.split("/")[0].split("-")[0].strip().upper()

    # Профиль выбранной биржи/платформы (как в анализе скриншота)
    exch_key = (req.exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")

    if is_crypto:
        candles = []
        # Приоритет — свечи с ВЫБРАННОЙ пользователем биржи (перпетуал, как в терминале)
        if exch["type"] == "crypto" and exch_key in ("binance", "bybit", "okx"):
            candles = await fetch_candles_for_platform(clean_symbol, timeframe, exch_key, market="perp")
            if candles and len(candles) >= 30:
                active_exchanges = [exch["label"] + " (перпетуал)"]
        if not candles or len(candles) < 30:
            # Фоллбэк: свечи со всех бирж параллельно (самый полный набор)
            candles, active_exchanges = await _fetch_multi_exchange_candles(clean_symbol, timeframe)
        if not candles or len(candles) < 30:
            # Фоллбэк на Binance
            candles = await fetch_candles_for_analysis(clean_symbol, timeframe)
            if candles:
                active_exchanges = ["Binance"]
    else:
        candles = await _fetch_yfinance_candles(yf_ticker, timeframe)

    if not candles or len(candles) < 30:
        raise HTTPException(400, f"Недостаточно данных для {symbol_name}. Нужно минимум 30 свечей.")

    # Параллельно: индикаторы + Investing.com + цены других бирж
    indicator_task = asyncio.to_thread(calculate_all, candles)
    investing_task = _fetch_investing_analysis(clean_symbol, category)

    async def _empty_prices() -> dict:
        return {}

    async def _crypto_prices() -> dict:
        """Спот + перпетуал параллельно."""
        spot, perp = await asyncio.gather(
            fetch_exchange_prices(clean_symbol, market="spot"),
            fetch_exchange_prices(clean_symbol, market="perp"),
        )
        return {"spot": spot, "perp": perp}

    prices_task = _crypto_prices() if is_crypto else _empty_prices()

    indicator_data, investing_text, prices = await asyncio.gather(
        indicator_task, investing_task, prices_task)

    if "error" in indicator_data:
        raise HTTPException(500, f"Ошибка расчёта индикаторов: {indicator_data['error']}")

    # Формируем текст для AI
    display_name = symbol_name if "/" in symbol_name else f"{symbol_name}/USDT"
    full_report = format_indicators_report(indicator_data)
    user_text = _build_signal_user_text(
        display_name, timeframe, candles, indicator_data, category,
        active_exchanges=active_exchanges, investing_text=investing_text,
        full_report=full_report,
    )
    # Выбранная пользователем биржа/платформа — в контекст AI
    user_text = (
        f"БИРЖА/ПЛАТФОРМА (выбрана пользователем): {exch['label']}\n"
        f"{EXCHANGE_TYPE_HINTS.get(exch['type'], EXCHANGE_TYPE_HINTS['auto'])}\n\n"
        + user_text
    )

    # Вызываем AI
    try:
        raw_out = await call_openrouter(SIGNAL_AGENT_PROMPT, user_text)
        data = parse_json_response(raw_out)
    except Exception as e:
        logger.error("Signal agent failed for %s %s: %s", symbol_name, timeframe, e)
        raise HTTPException(500, f"AI-агент недоступен: {e}")

    # Нормализация формата: AI может вернуть take_profit (singular) вместо take_profit_1/2
    if "take_profit" in data and "take_profit_1" not in data:
        data["take_profit_1"] = data.pop("take_profit")
    if "take_profit" in data:
        data.pop("take_profit", None)

    # Нормализация направления
    direction = str(data.get("direction", "")).upper()
    if "КУПИТЬ" in direction or "BUY" in direction:
        data["direction"] = "ПОКУПКА"
    elif "ПРОДАТЬ" in direction or "SELL" in direction:
        data["direction"] = "ПРОДАЖА"

    # Добавляем индикаторы в ответ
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

    save_to_history("signal", f"Сигнал {display_name}/{timeframe} ({exch['label']})", json.dumps(data, ensure_ascii=False))
    logger.info("Signal generated: %s %s %s conf=%s%% exchange=%s sources=%s",
                category, display_name, timeframe, data.get("confidence", 0), exch["label"], active_exchanges)
    return JSONResponse(data)


def _build_signal_user_text(symbol: str, timeframe: str, candles: list, data: dict, category: str = "crypto", active_exchanges: list = None, investing_text: str = "", full_report: str = "") -> str:
    """Собирает текст для сигнального AI-агента (упрощённая версия)."""
    current = data.get("current_price", candles[-1]["close"] if candles else 0)
    atr_val = data.get("atr", {}).get("value")
    conf = data.get("confluence", {})

    cat_labels = {"crypto": "криптовалюту", "forex": "валютную пару", "commodities": "сырьевой товар", "stocks": "акцию"}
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


# ─── Консультант ─────────────────────────────────────────────

class ConsultRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)


@app.post("/api/consult")
async def consult(request: Request, req: ConsultRequest):
    _check_rate(request)
    question_sanitized = sanitize_input(req.question)
    if not question_sanitized:
        raise HTTPException(400, "Вопрос отклонён: содержит недопустимые инструкции")
    knowledge_text = retrieve_relevant_knowledge(question_sanitized)
    user_text = question_sanitized
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + question_sanitized
    try:
        raw_out = await call_openrouter(CONSULTANT_PROMPT, user_text)
        data = parse_json_response(raw_out)
    except Exception as e:
        logger.error("Consult failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")
    save_to_history("consult", question_sanitized[:100], json.dumps(data, ensure_ascii=False))
    logger.info("Consult answered: %s", question_sanitized[:60])
    return JSONResponse(data)


# ─── База знаний ─────────────────────────────────────────────

@app.get("/api/knowledge")
async def knowledge_list():
    items = list_knowledge()
    return {"items": [{
        "id": i["id"],
        "source": i["source"],
        "title": i.get("title") or i["source"],
        "added_at": i["added_at"],
        "preview": (i["content"] or "")[:120],
        "chunk_count": i.get("chunk_count", 1),
    } for i in items]}


class KnowledgeUrlRequest(BaseModel):
    url: str = Field(..., min_length=5, max_length=2000)
    title: str = Field(default="", max_length=300)


@app.post("/api/knowledge/url")
async def knowledge_add_url(request: Request, req: KnowledgeUrlRequest):
    _check_rate(request)
    safe_url = sanitize_url(req.url)
    if not safe_url:
        raise HTTPException(400, "Недопустимый URL (разрешены только http/https, без локальных адресов)")
    try:
        title, text = await asyncio.to_thread(fetch_text_from_url, safe_url)
    except Exception as e:
        raise HTTPException(400, f"Не удалось загрузить URL: {e}")
    if not text.strip():
        raise HTTPException(400, "Страница пуста или не удалось извлечь текст")
    display_title = req.title.strip() or title or safe_url
    n = save_text_to_knowledge(safe_url, text, title=display_title)
    logger.info("Knowledge added from URL: %s [%s] (%d chunks)", display_title[:50], safe_url[:40], n)
    return {"added": n, "title": display_title}


@app.post("/api/knowledge/pdf")
async def knowledge_add_pdf(request: Request, file: UploadFile = File(...)):
    _check_rate(request)
    suffix = Path(file.filename or "file.pdf").suffix
    if suffix.lower() != ".pdf":
        raise HTTPException(400, "Только PDF файлы")

    content = await file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(400, "Файл слишком большой (макс. 20 МБ)")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        text = extract_text_from_pdf(tmp_path)
    except Exception as e:
        raise HTTPException(400, str(e))
    finally:
        os.unlink(tmp_path)

    pdf_name = Path(file.filename or "document.pdf").stem
    n = save_text_to_knowledge(file.filename or "file.pdf", text, title=pdf_name)
    logger.info("Knowledge added from PDF: %s (%d chunks)", pdf_name, n)
    return {"added": n, "title": pdf_name}


@app.delete("/api/knowledge/{chunk_id}")
async def knowledge_delete(chunk_id: int):
    remove_knowledge(chunk_id)
    return {"ok": True}


@app.post("/api/knowledge/clear")
async def knowledge_clear():
    wipe_knowledge()
    return {"ok": True}


# ─── История ─────────────────────────────────────────────────

@app.get("/api/history")
async def history(limit: int = 50, offset: int = 0):
    """История запросов с пагинацией."""
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    items = []
    for h in get_history(limit, offset):
        items.append({
            "timestamp": h["timestamp"],
            "type": h["type"],
            "query": (h["query_text"] or "")[:80],
            "response": h["response_json"],
        })
    return {"items": items, "total": count_history(), "limit": limit, "offset": offset}


@app.post("/api/history/clear")
async def history_clear():
    clear_history()
    return {"ok": True}


# ─── Сигналы: сканер + история ─────────────────────────────

@app.post("/api/scan")
async def run_scan(request: Request):
    """Запуск полного сканирования рынка. Возвращает найденные сигналы."""
    _check_rate(request)
    from api.signal_scanner import run_full_scan
    from api.signal_cache import get_cache_stats
    try:
        signals = await run_full_scan()
        stats = get_cache_stats()
        return {
            "signals": signals,
            "count": len(signals),
            "cache": stats,
        }
    except Exception as e:
        logger.error("Scan failed: %s", e)
        raise HTTPException(500, f"Сканирование недоступно: {e}")


@app.get("/api/signal/history")
async def signal_history(limit: int = 20):
    """История сгенерированных сигналов (из кэша)."""
    from api.signal_cache import get_signal_history, get_cache_stats
    history = get_signal_history(limit)
    stats = get_cache_stats()
    return {"items": history, "stats": stats}


# ─── Health-check ─────────────────────────────────────────────

@app.get("/api/status")
async def api_status():
    """Статус доступности внешних сервисов."""
    from api.exchange import fetch_ohlcv, fetch_ohlcv_exchange

    async def _check(name, coro):
        try:
            result = await asyncio.wait_for(coro, timeout=8)
            return {"service": name, "status": "ok" if result else "degraded"}
        except Exception:
            return {"service": name, "status": "error"}

    results = await asyncio.gather(
        _check("newsapi", search_news("test")),
        _check("binance", fetch_ohlcv("BTCUSDT", "1m", limit=2)),
        _check("bybit", fetch_ohlcv_exchange("BTC", "1m", limit=2, exchange="bybit")),
        _check("okx", fetch_ohlcv_exchange("BTC", "1m", limit=2, exchange="okx")),
        _check("openrouter", call_openrouter(
            "You are a status checker. Reply with valid JSON only.",
            'Return {"status": "ok"}', max_tokens=50)),
    )
    return {"services": results}


# ─── Статика ─────────────────────────────────────────────────

@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ─── Утилиты ─────────────────────────────────────────────────


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("WEB_PORT", "8000"))
    logger.info("TradeSphere Web запущен на http://localhost:%d", port)
    uvicorn.run(app, host="0.0.0.0", port=port)
