# TradeSphere — менеджер базы знаний: чанкинг, сохранение, поиск
import re
from typing import List

from database import (
    add_knowledge_chunks, get_all_knowledge, get_all_knowledge_flat,
    delete_knowledge, clear_knowledge, count_knowledge,
)

CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Разбивает текст на смысловые фрагменты с перекрытием."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            last_period = text.rfind(". ", start + chunk_size // 2, end)
            if last_period != -1:
                end = last_period + 1
        chunks.append(text[start:end])
        start = max(end - overlap, start + chunk_size // 2)
        if start >= end:
            start = end
    return chunks


def save_text_to_knowledge(source: str, text: str, title: str = "") -> int:
    """Сохраняет текст в базу знаний, возвращает число фрагментов."""
    chunks = chunk_text(text)
    if not chunks:
        return 0
    add_knowledge_chunks(source, chunks, title=title or source)
    return len(chunks)


def get_knowledge_stats() -> dict:
    return {"count": count_knowledge()}


def remove_knowledge(chunk_id: int) -> None:
    delete_knowledge(chunk_id)


def wipe_knowledge() -> None:
    clear_knowledge()


def list_knowledge() -> list:
    return get_all_knowledge()
