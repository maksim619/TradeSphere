# ═══════════════════════════════════════════════════════════════
# OpenRouter API — вызов мультимодальных моделей (с retry)
# ═══════════════════════════════════════════════════════════════

import asyncio
import base64
import os
from io import BytesIO

import aiohttp
from PIL import Image
from dotenv import load_dotenv

from api.http_client import get_session

load_dotenv()

API_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai") + "/api/v1/chat/completions"
API_KEY = os.getenv("OPENROUTER_API_KEY", "")
MODEL = os.getenv("MODEL_NAME", "anthropic/claude-3.5-sonnet")

MAX_RETRIES = 3
RETRY_DELAY_BASE = 0.5

# Оптимальные размеры для vision-моделей: мелкие скриншоты увеличиваем (лучше OCR),
# крупные — уменьшаем (меньше токенов → быстрее ответ).
_MIN_SIDE = 960
_MAX_SIDE = 1600


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(RETRY_DELAY_BASE * (2 ** attempt))


def _prepare_image(image_bytes: bytes) -> dict:
    """Подготовка изображения для vision-модели: нормализация размера, контраста, резкости."""
    from PIL import ImageEnhance

    img = Image.open(BytesIO(image_bytes))
    if img.mode in ("RGBA", "P", "LA"):
        img = img.convert("RGB")

    max_side = max(img.width, img.height)
    if max_side < _MIN_SIDE:
        scale = _MIN_SIDE / max_side
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    elif max_side > _MAX_SIDE:
        scale = _MAX_SIDE / max_side
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)

    # Улучшение читаемости графика: контраст + резкость (OCR цифр со скриншота)
    img = ImageEnhance.Contrast(img).enhance(1.2)
    img = ImageEnhance.Sharpness(img).enhance(1.5)
    img = ImageEnhance.Brightness(img).enhance(1.05)

    buf = BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True, progressive=True)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
    }


async def call_openrouter(system_prompt: str, user_text: str, image_bytes: bytes | None = None,
                          max_tokens: int = 2600) -> str:
    """Вызов OpenRouter с текстом и опциональным изображением.

    max_tokens: лимит ответа. Для vision-анализа скриншота передавайте ≥3000,
    т.к. detailed_analysis + screenshot_reading занимают заметную часть вывода.
    """
    if not API_KEY:
        raise ValueError("OPENROUTER_API_KEY не задан в .env")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "HTTP-Referer": "https://tradesphere.app",
        "X-Title": "TradeSphere",
        "Content-Type": "application/json",
    }

    messages = [
        {"role": "system", "content": [{"type": "text", "text": system_prompt}]},
    ]

    user_content = []

    if image_bytes:
        user_content.append(_prepare_image(image_bytes))

    user_content.append({"type": "text", "text": user_text})
    messages.append({"role": "user", "content": user_content})

    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0.15,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }

    session = get_session()
    last_error = ""
    for attempt in range(MAX_RETRIES):
        try:
            async with session.post(API_URL, headers=headers, json=payload,
                                    timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status == 429:
                    last_error = "rate limited (429)"
                    if attempt < MAX_RETRIES - 1:
                        await _backoff(attempt)
                    continue
                if resp.status != 200:
                    text = await resp.text()
                    raise ConnectionError(f"OpenRouter вернул {resp.status}: {text[:200]}")
                data = await resp.json()
                return data["choices"][0]["message"]["content"]
        except (ConnectionError, OSError, aiohttp.ClientError) as e:
            last_error = str(e)
            if attempt < MAX_RETRIES - 1:
                await _backoff(attempt)
    raise ConnectionError(f"OpenRouter недоступен после {MAX_RETRIES} попыток: {last_error}")
