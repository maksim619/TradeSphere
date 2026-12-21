# ═══════════════════════════════════════════════════════════════
# TradeSphere — общие утилиты (парсинг JSON, вспомогательные)
# ═══════════════════════════════════════════════════════════════

import json
import re


def parse_json_response(raw: str) -> dict:
    """Парсит JSON-ответ AI, удаляя markdown-обёртки и служебные токены."""
    cleaned = raw.strip()
    # DeepSeek иногда вставляет служебные токены вида <|endoftext|>.
    cleaned = cleaned.replace("<|endoftext|>", "")
    cleaned = re.sub(r"<\|[^|]{1,30}\|>", "", cleaned)
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        cleaned = cleaned.rsplit("```", 1)[0]
    try:
        # strict=False разрешает literal control chars внутри строк.
        return json.loads(cleaned.strip(), strict=False)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1], strict=False)
            except json.JSONDecodeError:
                pass
        raise ValueError("Не удалось распарсить JSON из ответа")
