# ═══════════════════════════════════════════════════════════════
# TradeSphere — AI-клиент
#
# Только DeepSeek. OpenRouter отключён.
# Текст, сигналы, идеи, консультант и сканер — DeepSeek.
# Скриншоты — DeepSeek vision-модель, если она поддерживается
# выбранной моделью. Ключ задаётся в .env: DEEPSEEK_API_KEY.
# ═══════════════════════════════════════════════════════════════

import asyncio
import base64
import os
from io import BytesIO

import aiohttp
from PIL import Image

from api.http_client import get_session
from api.ai_limiter import ai_slot
from api.utils import parse_json_response

MAX_RETRIES = 3
RETRY_DELAY_BASE = 0.5

DEEPSEEK_BASE = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
TEXT_MODEL = (
    os.getenv("DEEPSEEK_DIRECT_MODEL", "").strip()
    or os.getenv("DEEPSEEK_MODEL", "").strip()
    or "deepseek-flash"
)
# Старый OpenRouter-ID вида deepseek/deepseek-v4-flash
# для прямого API DeepSeek не подходит.
if "/" in TEXT_MODEL:
    TEXT_MODEL = "deepseek-flash"
VISION_MODEL = (
    os.getenv("DEEPSEEK_VISION_MODEL", "").strip()
    or TEXT_MODEL
)
EFFORT = os.getenv("DEEPSEEK_EFFORT", "").strip().lower()

# Оптимальные размеры для vision-моделей.
_MIN_SIDE = 960
_MAX_SIDE = 1600


class AIClientError(ConnectionError):
    """Ошибка клиента (401/403/404), повторять бессмысленно."""


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(RETRY_DELAY_BASE * (2 ** attempt))


def _prepare_image(image_bytes: bytes) -> dict:
    """Подготовка изображения: нормализация размера, контраста, резкости."""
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


def _chat_url() -> str:
    base = DEEPSEEK_BASE
    if base.endswith("/chat/completions"):
        return base
    if not base.endswith("/v1"):
        base += "/v1"
    return base + "/chat/completions"


def _backend(image: bool) -> dict:
    if not DEEPSEEK_KEY:
        raise ValueError(
            "DEEPSEEK_API_KEY не задан. Добавьте ключ DeepSeek в .env "
            "и перезапустите программу."
        )
    return {
        "url": _chat_url(),
        "key": DEEPSEEK_KEY,
        "model": VISION_MODEL if image else TEXT_MODEL,
    }


def _headers(key: str) -> dict:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }


async def _post_chat(backend: dict, payload: dict, timeout: int = 180,
                     retries: int = MAX_RETRIES, image: bool = False) -> str:
    async with ai_slot():
        return await _post_chat_unlocked(
            backend, payload, timeout=timeout, retries=retries, image=image
        )


async def _post_chat_unlocked(backend: dict, payload: dict, timeout: int = 180,
                               retries: int = MAX_RETRIES, image: bool = False) -> str:
    session = get_session()
    last_error = ""
    attempt = 0
    max_attempts = max(1, retries)

    while attempt < max_attempts:
        try:
            async with session.post(
                backend["url"],
                headers=_headers(backend["key"]),
                json=payload,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 429:
                    last_error = "rate limited (429)"
                    attempt += 1
                    if attempt < max_attempts:
                        await _backoff(attempt)
                    continue
                if resp.status == 400 and "response_format" in payload:
                    # DeepSeek может не поддерживать JSON mode для vision.
                    await resp.read()
                    payload = {
                        k: v for k, v in payload.items() if k != "response_format"
                    }
                    max_attempts += 1
                    continue
                if resp.status != 200:
                    text = await resp.text()
                    message = f"DeepSeek вернул {resp.status}: {text[:300]}"
                    if image and resp.status in (400, 422):
                        message += (
                            " Модель DeepSeek не приняла изображение. "
                            "Укажите DEEPSEEK_VISION_MODEL с поддержкой vision "
                            "или анализируйте актив текстом."
                        )
                    if 400 <= resp.status < 500 and resp.status != 429:
                        raise AIClientError(message)
                    raise ConnectionError(message)
                data = await resp.json()
                choice = data["choices"][0]
                content = (choice.get("message") or {}).get("content") or ""
                if not content:
                    finish = choice.get("finish_reason")
                    if finish == "length":
                        raise AIClientError(
                            "DeepSeek исчерпал max_tokens до ответа "
                            "(finish_reason=length)"
                        )
                    last_error = f"пустой content, finish_reason={finish}"
                    attempt += 1
                    if attempt < max_attempts:
                        await _backoff(attempt)
                        continue
                    raise ConnectionError(f"DeepSeek вернул пустой ответ: {last_error}")
                return content
        except AIClientError:
            raise
        except (ConnectionError, OSError, aiohttp.ClientError, KeyError, IndexError) as exc:
            last_error = str(exc)
            attempt += 1
            if attempt < max_attempts:
                await _backoff(attempt)

    raise ConnectionError(
        f"DeepSeek недоступен после {max_attempts} попыток: {last_error}"
    )


async def call_openrouter(system_prompt: str, user_text: str, image_bytes: bytes | None = None,
                          max_tokens: int = 2600) -> str:
    """Главный вызов AI. Только DeepSeek.

    Без изображения — текстовая модель DeepSeek.
    С изображением — DEEPSEEK_VISION_MODEL, если она поддерживает vision.
    """
    backend = _backend(image=bool(image_bytes))

    messages = [
        {"role": "system", "content": [{"type": "text", "text": system_prompt}]},
    ]
    user_content = []
    if image_bytes:
        user_content.append(_prepare_image(image_bytes))
    user_content.append({"type": "text", "text": user_text})
    messages.append({"role": "user", "content": user_content})

    payload = {
        "model": backend["model"],
        "messages": messages,
        "temperature": 0.15,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if EFFORT in ("low", "high", "max"):
        payload["reasoning_effort"] = EFFORT

    timeout = 300 if (image_bytes or max_tokens >= 2000) else 180
    content = await _post_chat(
        backend, payload, timeout=timeout, image=bool(image_bytes)
    )
    if not content:
        raise ConnectionError("DeepSeek вернул пустой ответ")
    return content


async def call_ai_json(system_prompt: str, user_text: str, image_bytes: bytes | None = None,
                       max_tokens: int = 2600, retries: int = 2) -> dict:
    """Вызов DeepSeek с гарантией валидного JSON.

    Если ответ обрезан по max_tokens или содержит невалидный JSON,
    делается одна повторная попытка с увеличенным лимитом.
    """
    last_error: Exception | None = None
    for attempt in range(max(1, retries)):
        limit = max_tokens if attempt == 0 else max(max_tokens * 2, 3600)
        try:
            raw = await call_openrouter(
                system_prompt, user_text, image_bytes=image_bytes, max_tokens=limit
            )
            return parse_json_response(raw)
        except Exception as exc:
            last_error = exc
            if attempt >= retries - 1:
                break
            user_text = (
                user_text
                + "\n\nВАЖНО: предыдущий ответ не был валидным JSON "
                "или оборвался. Верни ТОЛЬКО полный JSON без markdown."
            )
    raise last_error or ValueError("Не удалось получить JSON от DeepSeek")
