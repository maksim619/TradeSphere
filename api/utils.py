# ═══════════════════════════════════════════════════════════════
# TradeSphere — общие утилиты (парсинг JSON, вспомогательные)
# ═══════════════════════════════════════════════════════════════

import json


def parse_json_response(raw: str) -> dict:
    """Парсит JSON-ответ AI, удаляя markdown-обёртки и извлекая JSON."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        cleaned = cleaned.rsplit("```", 1)[0]
    try:
        return json.loads(cleaned.strip())
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                pass
        raise ValueError("Не удалось распарсить JSON из ответа")
