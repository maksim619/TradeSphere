# ═══════════════════════════════════════════════════════════════
# NewsAPI — поиск новостей (бесплатно, 100 запр/день)
# Ключ: https://newsapi.org/register
# ═══════════════════════════════════════════════════════════════

import os
from dotenv import load_dotenv
from api.http_client import request_with_retry

load_dotenv()

API_URL = "https://newsapi.org/v2/everything"
API_KEY = os.getenv("NEWSAPI_KEY", "")


async def search_news(query: str, count: int = 5) -> str:
    if not API_KEY:
        return "[NewsAPI: ключ не задан. Получить бесплатно: https://newsapi.org/]"

    params = {
        "q": query,
        "language": "en",
        "pageSize": count,
        "sortBy": "publishedAt",
        "apiKey": API_KEY,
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
