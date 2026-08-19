# ═══════════════════════════════════════════════════════════════
# TradeSphere — валидация и санитизация пользовательского ввода
# Защита от prompt injection при передаче в AI
# ═══════════════════════════════════════════════════════════════

import re

# Опасные паттерны prompt injection
_INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above|below|earlier).*instructions",
    r"(?i)forget\s+(all\s+)?(previous|prior).*(instruction|prompt|context)",
    r"(?i)you\s+are\s+now\s+",
    r"(?i)pretend\s+(to\s+be|you\s+are)",
    r"(?i)disregard\s+",
    r"(?i)system\s*:",
    r"(?i)developer\s*:",
    r"(?i)do\s+not\s+follow\s+",
    r"(?i)reveal\s+(your\s+)?(prompt|system|instructions)",
    r"(?i)new\s+instructions\s*:",
    r"(?i)role\s*:\s*system",
]

_COMPILED = [re.compile(p) for p in _INJECTION_PATTERNS]

MAX_INPUT_LENGTH = 2000


def sanitize_input(text: str) -> str:
    """Очищает пользовательский ввод от опасных паттернов.

    Удаляет строки, содержащие паттерны prompt injection,
    ограничивает длину. Возвращает безопасную строку.
    """
    if not text:
        return text

    # Ограничение длины
    text = text[:MAX_INPUT_LENGTH]

    lines = []
    for line in text.split("\n"):
        if any(p.search(line) for p in _COMPILED):
            continue  # отбрасываем подозрительную строку
        lines.append(line)

    return "\n".join(lines).strip()


def is_suspicious(text: str) -> bool:
    """Проверяет, содержит ли текст паттерны prompt injection."""
    if not text:
        return False
    return any(p.search(text) for p in _COMPILED)


def sanitize_url(url: str) -> str:
    """Проверка и нормализация URL для парсинга статей.

    Защита от SSRF: разрешаем только http/https и запрещаем
    обращение к локальным адресам.
    """
    if not url:
        return ""
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        return ""
    # Запрет локальных адресов (SSRF)
    low = url.lower()
    if re.search(r"://(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.)", low):
        return ""
    if low.startswith(("http://localhost", "https://localhost")):
        return ""
    return url
