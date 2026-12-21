# TradeSphere — поиск релевантных знаний для подстановки в промпт
from typing import List

from app.storage.database import count_knowledge, search_knowledge, get_recent_knowledge


def _format_chunks(chunks: List[dict]) -> str:
    parts = ["[RELEVANT KNOWLEDGE]"]
    for item in chunks:
        parts.append(f"Source: {item['source']}")
        parts.append(f"Content: {item['content'][:800]}")
        parts.append("---")
    return "\n".join(parts)


def retrieve_relevant_knowledge(query: str, top_n: int = 3) -> str:
    """
    Ищет фрагменты базы знаний, релевантные запросу.
    Если совпадений нет — возвращает свежие фрагменты (аналитик всегда
    использует выученный материал). Пустая строка — только если база пуста.
    """
    if count_knowledge() == 0:
        return ""

    results = search_knowledge(query, top_n=top_n)
    if results:
        return _format_chunks(results)

    # Fallback: последние добавленные знания
    recent = get_recent_knowledge(top_n)
    if recent:
        return _format_chunks(recent)

    return ""
