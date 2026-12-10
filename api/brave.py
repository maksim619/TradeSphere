# ═══════════════════════════════════════════════════════════════
# NewsAPI — поиск новостей (бесплатно, 100 запр/день)
# Ключ задаётся в .env: NEWSAPI_KEY.
# ═══════════════════════════════════════════════════════════════

import os

from api.http_client import request_with_retry

API_URL = "https://newsapi.org/v2/everything"


def _api_key() -> str:
    return os.getenv("NEWSAPI_KEY", "").strip()


async def search_news(query: str, count: int = 5) -> str:
    api_key = _api_key()
    if not api_key:
        return "[NewsAPI: ключ не задан. Добавьте NEWSAPI_KEY в .env.]"

    params = {
        "q": query,
        "language": "en",
        "pageSize": count,
        "sortBy": "publishedAt",
        "apiKey": api_key,
    }

    try:
        resp = await request_with_retry("GET", API_URL, params=params)
        if resp is None or resp.status != 200:
            return "[NewsAPI: ошибка запроса]"
        data = await resp.json()
        articles = data.get("articles", [])
    except Exception:
        return "[NewsAPI: сетевой сбой]"

    if not articles:
        return "[NewsAPI: результатов нет]"

    parts = ["[INTERNET CONTEXT]"]
    for a in articles[:count]:
        title = a.get("title", "")
        desc = a.get("description", "")
        parts.append(f"- {title}: {desc}" if desc else f"- {title}")
    return "\n".join(parts)
