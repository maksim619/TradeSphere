# ═══════════════════════════════════════════════════════════════
# TradeSphere — новостные сервисы
#
# Поддерживается 12 новостных API. Ключи задаются в разделе
# «НАСТРОЙКИ» → «НОВОСТНЫЕ СЕРВИСЫ» (хранятся в SQLite) или в .env
# как резервный вариант. Используется в «ПРОГНОЗЕ» и новостном
# контексте AI.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
import re
from typing import Any

import aiohttp

import app.settings_store as settings_store
from app.ai.http_client import get_session

SETTING_PROVIDER = "news_provider"
SETTING_KEY_PREFIX = "news_key_"

NEWS_PROVIDERS: list[dict] = [
    {
        "id": "newsapi",
        "label": "NewsAPI.org",
        "key_env": "NEWSAPI_KEY",
        "key_hint": "32-символьный ключ",
        "docs_url": "https://newsapi.org/register",
        "description": (
            "Крупный новостной поиск по всем темам. Бесплатно 100 запросов/день "
            "(Developer-план работает при локальном запуске на ПК). "
            "Регистрация: newsapi.org/register → скопируйте API Key."
        ),
    },
    {
        "id": "gnews",
        "label": "GNews",
        "key_env": "GNEWS_API_KEY",
        "key_hint": "API-токен",
        "docs_url": "https://gnews.io/",
        "description": (
            "Мировые новости с поиском по ключевым словам. Бесплатно 100 запросов/день. "
            "Вход через Google/GitHub на gnews.io → Dashboard → API Token."
        ),
    },
    {
        "id": "newsdata",
        "label": "NewsData.io",
        "key_env": "NEWSDATA_API_KEY",
        "key_hint": "pub_...",
        "docs_url": "https://newsdata.io/register",
        "description": (
            "Новости и финансовые сюжеты, поиск по запросу. Бесплатно 200 кредитов/день. "
            "Регистрация на newsdata.io → API Key в личном кабинете."
        ),
    },
    {
        "id": "marketaux",
        "label": "Marketaux",
        "key_env": "MARKETAUX_API_KEY",
        "key_hint": "API-токен",
        "docs_url": "https://www.marketaux.com/",
        "description": (
            "Финансовые новости с оценкой тональности по активам. Бесплатно 100 запросов/день. "
            "Регистрация на marketaux.com → Dashboard → API Token."
        ),
    },
    {
        "id": "finnhub",
        "label": "Finnhub",
        "key_env": "FINNHUB_API_KEY",
        "key_hint": "c...",
        "docs_url": "https://finnhub.io/register",
        "description": (
            "Новости рынков, компаний и крипты. Бесплатно 60 запросов/минуту. "
            "Регистрация на finnhub.io/register → Dashboard → API Key."
        ),
    },
    {
        "id": "alphavantage",
        "label": "Alpha Vantage",
        "key_env": "ALPHA_VANTAGE_API_KEY",
        "key_hint": "API-ключ",
        "docs_url": "https://www.alphavantage.co/support/#api-key",
        "description": (
            "Финансовые новости с тональностью (NEWS_SENTIMENT). Бесплатно 25 запросов/день. "
            "Форма получения бесплатного ключа на alphavantage.co/support/#api-key."
        ),
    },
    {
        "id": "polygon",
        "label": "Polygon.io",
        "key_env": "POLYGON_API_KEY",
        "key_hint": "API-ключ",
        "docs_url": "https://polygon.io/dashboard/signup",
        "description": (
            "Новости акций и рынков в реальном времени. Бесплатно 5 запросов/минуту. "
            "Регистрация на polygon.io → Dashboard → API Keys."
        ),
    },
    {
        "id": "currents",
        "label": "Currents API",
        "key_env": "CURRENTS_API_KEY",
        "key_hint": "API-ключ",
        "docs_url": "https://currentsapi.services/en/register",
        "description": (
            "Поиск новостей по ключевым словам. Бесплатно 600 запросов/день. "
            "Регистрация на currentsapi.services → API Key."
        ),
    },
    {
        "id": "mediastack",
        "label": "Mediastack",
        "key_env": "MEDIASTACK_API_KEY",
        "key_hint": "Access Key",
        "docs_url": "https://mediastack.com/signup",
        "description": (
            "Новостной агрегатор по миру. Бесплатно 500 запросов/месяц (без HTTPS). "
            "Регистрация на mediastack.com → Dashboard → Access Key."
        ),
    },
    {
        "id": "cryptopanic",
        "label": "CryptoPanic",
        "key_env": "CRYPTOPANIC_API_KEY",
        "key_hint": "auth_token",
        "docs_url": "https://cryptopanic.com/developers/api/",
        "description": (
            "Новости криптовалют с голосами сообщества. Есть бесплатный тариф. "
            "Раздел Developers API на cryptopanic.com → получить auth token."
        ),
    },
    {
        "id": "fmp",
        "label": "Financial Modeling Prep",
        "key_env": "FMP_API_KEY",
        "key_hint": "API-ключ",
        "docs_url": "https://site.financialmodelingprep.com/developer/docs",
        "description": (
            "Финансовые новости компаний и рынка. Бесплатно 250 запросов/день. "
            "Регистрация на financialmodelingprep.com → Dashboard → API Key."
        ),
    },
    {
        "id": "tiingo",
        "label": "Tiingo",
        "key_env": "TIINGO_API_KEY",
        "key_hint": "API-токен",
        "docs_url": "https://www.tiingo.com/account/api/token",
        "description": (
            "Новости рынков и аналитика. Бесплатно 1000 запросов/день. "
            "Регистрация на tiingo.com → Account → API Token."
        ),
    },
]

PROVIDERS_BY_ID = {p["id"]: p for p in NEWS_PROVIDERS}


class NewsError(ConnectionError):
    """Ошибка новостного сервиса."""


def _clean_key(value: str) -> str:
    value = (value or "").strip().strip("\"'")
    return "".join(value.split())


def mask_key(key: str) -> str:
    key = key or ""
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


def _settings_key(provider_id: str) -> str:
    return SETTING_KEY_PREFIX + provider_id


def get_provider_key(provider_id: str) -> tuple[str, str]:
    """Возвращает (ключ, источник): settings / env / пусто."""
    provider = PROVIDERS_BY_ID.get(provider_id)
    if not provider:
        return "", ""
    saved = ""
    try:
        saved = (settings_store.get_setting(_settings_key(provider_id), "") or "").strip()
    except Exception:
        saved = ""
    if saved:
        return saved, "settings"
    for env_name in (provider.get("key_env") or "", "AI_NEWS_API_KEY"):
        if env_name:
            env_val = _clean_key(os.getenv(env_name, ""))
            if env_val:
                return env_val, "env"
    return "", ""


def get_news_config() -> dict:
    provider_id = ""
    try:
        provider_id = (settings_store.get_setting(SETTING_PROVIDER, "") or "").strip().lower()
    except Exception:
        provider_id = ""
    if not provider_id:
        provider_id = (os.getenv("NEWS_PROVIDER", "") or "").strip().lower()
    if provider_id not in PROVIDERS_BY_ID:
        provider_id = ""
    configured: list[str] = []
    for p in NEWS_PROVIDERS:
        key, _src = get_provider_key(p["id"])
        if key:
            configured.append(p["id"])
    return {
        "provider": provider_id,
        "configured": configured,
        "configured_count": len(configured),
    }


def news_settings_state() -> dict:
    active = get_news_config()["provider"]
    providers = []
    for p in NEWS_PROVIDERS:
        key, source = get_provider_key(p["id"])
        providers.append({
            "id": p["id"],
            "label": p["label"],
            "description": p["description"],
            "docs_url": p["docs_url"],
            "key_hint": p["key_hint"],
            "has_key": bool(key),
            "key_source": source,
            "key_masked": mask_key(key),
        })
    return {
        "provider": active,
        "configured_count": sum(1 for p in providers if p["has_key"]),
        "providers": providers,
    }


def update_news_settings(payload: dict[str, Any]) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Некорректный формат настроек новостей")

    if "provider" in payload and payload.get("provider") is not None:
        provider_id = str(payload["provider"]).strip().lower()
        if provider_id and provider_id not in PROVIDERS_BY_ID:
            raise ValueError("Неизвестный новостной сервис: " + provider_id)
        settings_store.set_setting(SETTING_PROVIDER, provider_id)

    keys = payload.get("keys") or {}
    if isinstance(keys, dict):
        for provider_id, raw in keys.items():
            if provider_id not in PROVIDERS_BY_ID:
                raise ValueError("Неизвестный новостной сервис: " + str(provider_id))
            clean = _clean_key(str(raw or ""))
            if not clean:
                continue
            if "*" * 4 in clean and clean == mask_key(get_provider_key(provider_id)[0]):
                continue
            settings_store.set_setting(_settings_key(provider_id), clean)

    clear = payload.get("clear") or []
    if isinstance(clear, (list, tuple)):
        for provider_id in clear:
            if provider_id in PROVIDERS_BY_ID:
                settings_store.set_setting(_settings_key(str(provider_id)), "")

    return news_settings_state()


# ─── Запросы к новостным API ─────────────────────────────────

async def _get_json(url: str, params: dict, timeout: int = 12) -> Any:
    session = get_session()
    async with session.get(
        url, params=params, timeout=aiohttp.ClientTimeout(total=timeout),
    ) as resp:
        text = await resp.text()
        if resp.status != 200:
            raise NewsError(f"HTTP {resp.status}: {text[:160]}")
        return json.loads(text)


def _keywords(query: str) -> list[str]:
    words = re.findall(r"[A-Za-zА-Яа-я0-9]{3,}", (query or "").lower())
    stop = {
        "the", "and", "for", "with", "market", "news", "investment", "outlook",
        "2025", "2026", "2027", "top", "crypto", "stocks", "nft",
    }
    result = [w for w in words if w not in stop]
    return result[:5]


def _matches(text: str, query: str) -> bool:
    words = _keywords(query)
    if not words:
        return True
    low = (text or "").lower()
    return any(w in low for w in words)


def _filter_articles(articles: list[dict], query: str) -> list[dict]:
    matched = [a for a in articles if _matches(a.get("title", ""), query)]
    return matched or articles


def _format_articles(provider_label: str, articles: list[dict], count: int) -> str:
    if not articles:
        raise NewsError("результатов нет")
    parts = [f"[INTERNET CONTEXT · {provider_label}]"]
    seen = set()
    added = 0
    for a in articles:
        title = (a.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        desc = (a.get("description") or "").strip()
        if len(desc) > 260:
            desc = desc[:257] + "..."
        parts.append(f"- {title}: {desc}" if desc else f"- {title}")
        added += 1
        if added >= count:
            break
    if added == 0:
        raise NewsError("результатов нет")
    return "\n".join(parts)


async def _fetch_newsapi(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://newsapi.org/v2/everything",
        {
            "q": query, "language": "en", "pageSize": count,
            "sortBy": "publishedAt", "apiKey": key,
        },
    )
    return [
        {"title": a.get("title"), "description": a.get("description")}
        for a in (data.get("articles") or [])
    ]


async def _fetch_gnews(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://gnews.io/api/v4/search",
        {"q": query, "token": key, "lang": "en", "max": count},
    )
    return [
        {"title": a.get("title"), "description": a.get("description")}
        for a in (data.get("articles") or [])
    ]


async def _fetch_newsdata(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://newsdata.io/api/1/latest",
        {"apikey": key, "q": query, "language": "en"},
    )
    items = data.get("results") or []
    return [
        {"title": a.get("title"), "description": a.get("description")}
        for a in items[: count * 2]
    ]


async def _fetch_marketaux(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://api.marketaux.com/v1/news/all",
        {"api_token": key, "search": query, "language": "en", "limit": count},
    )
    return [
        {
            "title": a.get("title"),
            "description": a.get("snippet") or a.get("description"),
        }
        for a in (data.get("data") or [])
    ]


async def _fetch_finnhub(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://finnhub.io/api/v1/news",
        {"category": "general", "token": key},
    )
    items = data if isinstance(data, list) else []
    articles = [
        {"title": a.get("headline"), "description": a.get("summary")}
        for a in items
    ]
    return _filter_articles(articles, query)[: count * 2]


async def _fetch_alphavantage(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://www.alphavantage.co/query",
        {
            "function": "NEWS_SENTIMENT", "topics": "financial_markets",
            "sort": "LATEST", "limit": count * 2, "apikey": key,
        },
    )
    if isinstance(data, dict) and not data.get("feed") and (
        data.get("Note") or data.get("Information") or data.get("Error Message")
    ):
        raise NewsError(
            str(data.get("Note") or data.get("Information") or data.get("Error Message"))[:140]
        )
    return [
        {"title": a.get("title"), "description": a.get("summary")}
        for a in (data.get("feed") or [])
    ]


async def _fetch_polygon(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://api.polygon.io/v2/reference/news",
        {"limit": count * 2, "order": "desc", "apiKey": key},
    )
    articles = [
        {"title": a.get("title"), "description": a.get("description")}
        for a in (data.get("results") or [])
    ]
    return _filter_articles(articles, query)[: count * 2]


async def _fetch_currents(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://api.currentsapi.services/v1/search",
        {"keywords": query, "language": "en", "apiKey": key},
    )
    return [
        {"title": a.get("title"), "description": a.get("description")}
        for a in (data.get("news") or [])[: count * 2]
    ]


async def _fetch_mediastack(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "http://api.mediastack.com/v1/news",
        {
            "access_key": key, "keywords": query, "languages": "en",
            "limit": count, "sort": "published_desc",
        },
    )
    if isinstance(data, dict) and data.get("error"):
        raise NewsError(str(data["error"].get("message") or data["error"])[:140])
    return [
        {"title": a.get("title"), "description": a.get("description")}
        for a in (data.get("data") or [])
    ]


async def _fetch_cryptopanic(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://cryptopanic.com/api/v1/posts/",
        {"auth_token": key, "public": "true", "kind": "news"},
    )
    articles = [
        {"title": a.get("title"), "description": a.get("domain")}
        for a in (data.get("results") or [])
    ]
    return _filter_articles(articles, query)[: count * 2]


async def _fetch_fmp(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://financialmodelingprep.com/api/v3/stock_news",
        {"limit": count * 2, "apikey": key},
    )
    if isinstance(data, dict) and data.get("Error Message"):
        raise NewsError(str(data["Error Message"])[:140])
    items = data if isinstance(data, list) else []
    articles = [
        {"title": a.get("title"), "description": a.get("text")}
        for a in items
    ]
    return _filter_articles(articles, query)[: count * 2]


async def _fetch_tiingo(key: str, query: str, count: int) -> list[dict]:
    data = await _get_json(
        "https://api.tiingo.com/tiingo/news",
        {"token": key, "limit": count * 2},
        timeout=15,
    )
    items = data if isinstance(data, list) else []
    articles = [
        {"title": a.get("title"), "description": a.get("description")}
        for a in items
    ]
    return _filter_articles(articles, query)[: count * 2]


_FETCHERS = {
    "newsapi": _fetch_newsapi,
    "gnews": _fetch_gnews,
    "newsdata": _fetch_newsdata,
    "marketaux": _fetch_marketaux,
    "finnhub": _fetch_finnhub,
    "alphavantage": _fetch_alphavantage,
    "polygon": _fetch_polygon,
    "currents": _fetch_currents,
    "mediastack": _fetch_mediastack,
    "cryptopanic": _fetch_cryptopanic,
    "fmp": _fetch_fmp,
    "tiingo": _fetch_tiingo,
}


def _provider_order() -> list[str]:
    cfg = get_news_config()
    order: list[str] = []
    if cfg["provider"]:
        order.append(cfg["provider"])
    order.extend(cfg["configured"])
    for p in NEWS_PROVIDERS:
        if p["id"] not in order:
            order.append(p["id"])
    return order


async def search_news(query: str, count: int = 5) -> str:
    """Ищет новости через выбранный сервис (или первый доступный с ключом)."""
    query = (query or "financial markets").strip()
    order = _provider_order()
    last_error = "ключи не заданы"
    tried: set[str] = set()
    for provider_id in order:
        if provider_id in tried:
            continue
        tried.add(provider_id)
        key, _source = get_provider_key(provider_id)
        if not key:
            continue
        provider = PROVIDERS_BY_ID[provider_id]
        fetcher = _FETCHERS.get(provider_id)
        if not fetcher:
            continue
        try:
            articles = await fetcher(key, query, count)
            return _format_articles(provider["label"], articles, count)
        except Exception as exc:
            last_error = f"{provider['label']}: {exc}"
            continue
    return (
        "[Новости: не удалось получить данные — "
        f"{last_error}. Добавьте ключ новостного сервиса в разделе НАСТРОЙКИ.]"
    )
