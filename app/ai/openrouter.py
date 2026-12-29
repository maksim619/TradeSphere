# ═══════════════════════════════════════════════════════════════
# TradeSphere — AI-клиент
#
# Поддерживает выбранную в настройках нейросеть:
#   - OpenAI-совместимые API (DeepSeek, OpenAI, OpenRouter, Groq,
#     Mistral, xAI, Together, Perplexity и др.);
#   - Anthropic Messages API (Claude);
#   - Google Generative Language API (Gemini).
# Настройки хранятся в settings_store (раздел «НАСТРОЙКИ»).
# ═══════════════════════════════════════════════════════════════

import asyncio
import base64
import json
from io import BytesIO

import aiohttp
from PIL import Image

from app.ai.http_client import get_session
from app.ai.ai_limiter import ai_slot
from app.ai.utils import parse_json_response
from app.i18n import get_language
import app.ai.ai_providers as ai_providers

MAX_RETRIES = 3
RETRY_DELAY_BASE = 0.5

# Оптимальные размеры для vision-моделей.
_MIN_SIDE = 960
_MAX_SIDE = 1600


class AIClientError(ConnectionError):
    """Ошибка клиента (401/403/404), повторять бессмысленно."""


class _RetryableError(ConnectionError):
    """Временная ошибка (5xx, сеть, пустой ответ)."""


class _RateLimitError(_RetryableError):
    """429: запрос можно повторить после паузы."""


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


def _image_b64(image_bytes: bytes) -> str:
    block = _prepare_image(image_bytes)
    return block["image_url"]["url"].split(",", 1)[1]


def _chat_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base == "https://api.deepseek.com":
        base += "/v1"
    return base + "/chat/completions"


def _anthropic_url(base_url: str) -> str:
    base = (base_url or "https://api.anthropic.com").strip().rstrip("/")
    if base.endswith("/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _gemini_url(base_url: str, model: str, api_key: str) -> str:
    base = (base_url or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")
    if not base.endswith(("/v1beta", "/v1")):
        base += "/v1beta"
    model = (model or "").strip()
    if model.startswith("models/"):
        model = model[len("models/"):]
    return f"{base}/models/{model}:generateContent?key={api_key}"


def _require_configured(config: dict) -> None:
    provider = ai_providers.get_provider(config.get("provider"))
    if provider.get("key_required", True) and not config.get("api_key"):
        if config.get("vision"):
            raise AIClientError(
                f"Не указан API-ключ для Vision ({provider['label']}). "
                "Откройте «НАСТРОЙКИ» → «VISION · АНАЛИЗ СКРИНШОТОВ», "
                "вставьте ключ и сохраните."
            )
        raise AIClientError(
            f"Не указан API-ключ для {provider['label']}. "
            "Откройте раздел «НАСТРОЙКИ», выберите нейросеть и введите ключ."
        )
    if not config.get("base_url"):
        raise AIClientError(
            f"Не указан base URL для {provider['label']}. "
            "Проверьте настройки подключения."
        )


async def _with_retries(label: str, fn, retries: int = MAX_RETRIES) -> str:
    last_error = ""
    max_attempts = max(1, retries)
    attempt = 0
    while attempt < max_attempts:
        try:
            return await fn()
        except AIClientError:
            raise
        except _RateLimitError as exc:
            last_error = str(exc)
            attempt += 1
            if attempt < max_attempts:
                await _backoff(attempt)
        except _RetryableError as exc:
            last_error = str(exc)
            attempt += 1
            if attempt < max_attempts:
                await _backoff(attempt)
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
            last_error = str(exc)
            attempt += 1
            if attempt < max_attempts:
                await _backoff(attempt)
    raise ConnectionError(
        f"{label} недоступен после {max_attempts} попыток: {last_error}"
    )


async def _post(url: str, headers: dict, payload: dict, timeout: int,
                label: str) -> tuple[int, dict | str]:
    session = get_session()
    async with session.post(
        url,
        headers=headers,
        json=payload,
        timeout=aiohttp.ClientTimeout(total=timeout),
    ) as resp:
        text = await resp.text()
        status = resp.status
    if status == 200:
        try:
            return status, json.loads(text)
        except ValueError:
            raise _RetryableError(f"{label} вернул невалидный JSON")
    if status == 429:
        raise _RateLimitError("rate limited (429)")
    if status >= 500:
        raise _RetryableError(f"{label} вернул {status}: {text[:300]}")
    if status in (401, 403):
        raise AIClientError(
            f"{label}: доступ запрещён ({status}). Проверьте API-ключ "
            "в разделе «НАСТРОЙКИ»."
        )
    if status == 404:
        raise AIClientError(
            f"{label}: модель или endpoint не найдены ({status}): {text[:300]}"
        )
    if status == 400:
        return status, text
    raise AIClientError(f"{label} вернул {status}: {text[:300]}")


def _extract_openai(data: dict, label: str) -> str:
    try:
        choice = data["choices"][0]
    except (KeyError, IndexError, TypeError):
        raise _RetryableError(f"{label} вернул ответ без choices")
    content = (choice.get("message") or {}).get("content") or ""
    if not content:
        finish = choice.get("finish_reason")
        if finish == "length":
            raise AIClientError(
                f"{label} исчерпал max_tokens до ответа (finish_reason=length)"
            )
        raise _RetryableError(f"пустой content, finish_reason={finish}")
    return content


async def _call_openai(config: dict, system_prompt: str, user_text: str,
                       image_bytes: bytes | None, max_tokens: int,
                       timeout: int) -> str:
    label = config.get("label") or config.get("provider") or "AI"
    model = config.get("vision_model") if image_bytes else config.get("model")
    model = model or config.get("model")
    if image_bytes:
        # Формат как в документации DeepSeek/OpenAI Vision: сначала текст, затем изображение.
        user_content = [{"type": "text", "text": user_text}, _prepare_image(image_bytes)]
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
    else:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ]
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.15,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if config.get("provider") == "deepseek" and config.get("effort") in ("low", "high", "max"):
        payload["reasoning_effort"] = config["effort"]

    url = _chat_url(config["base_url"])
    headers = ai_providers.auth_headers(config)

    async def _attempt() -> str:
        status, data = await _post(url, headers, payload, timeout, label)
        if status == 400 and isinstance(data, str):
            if "response_format" in payload:
                fallback = {k: v for k, v in payload.items() if k != "response_format"}
                status2, data2 = await _post(url, headers, fallback, timeout, label)
                if status2 == 400 and isinstance(data2, str):
                    raise AIClientError(
                        f"{label} отклонил запрос (400): {data2[:300]}"
                    )
                return _extract_openai(data2, label)
            raise AIClientError(f"{label} отклонил запрос (400): {data[:300]}")
        return _extract_openai(data, label)

    return await _with_retries(label, _attempt)


async def _call_anthropic(config: dict, system_prompt: str, user_text: str,
                          image_bytes: bytes | None, max_tokens: int,
                          timeout: int) -> str:
    label = config.get("label") or "Anthropic"
    model = config.get("vision_model") if image_bytes else config.get("model")
    model = model or config.get("model")
    key = config.get("api_key") or ""
    content: list[dict] = [{"type": "text", "text": user_text}]
    if image_bytes:
        content.insert(0, {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": _image_b64(image_bytes),
            },
        })
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": 0.15,
        "system": system_prompt,
        "messages": [{"role": "user", "content": content}],
    }
    url = _anthropic_url(config["base_url"])
    headers = {
        "Content-Type": "application/json",
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
    }

    async def _attempt() -> str:
        status, data = await _post(url, headers, payload, timeout, label)
        if status == 400 and isinstance(data, str):
            raise AIClientError(f"{label} отклонил запрос (400): {data[:300]}")
        blocks = data.get("content") if isinstance(data, dict) else None
        if not blocks:
            raise _RetryableError(f"{label} вернул пустой ответ")
        text = "".join(
            block.get("text", "") for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not text:
            raise _RetryableError(f"{label} вернул пустой ответ")
        return text

    return await _with_retries(label, _attempt)


async def _call_gemini(config: dict, system_prompt: str, user_text: str,
                       image_bytes: bytes | None, max_tokens: int,
                       timeout: int) -> str:
    label = config.get("label") or "Google Gemini"
    model = config.get("vision_model") if image_bytes else config.get("model")
    model = model or config.get("model")
    key = config.get("api_key") or ""
    parts: list[dict] = [{"text": user_text}]
    if image_bytes:
        parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": _image_b64(image_bytes),
            }
        })
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.15,
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
        },
    }
    url = _gemini_url(config["base_url"], model, key)
    headers = {"Content-Type": "application/json"}

    async def _attempt() -> str:
        status, data = await _post(url, headers, payload, timeout, label)
        if status == 400 and isinstance(data, str):
            raise AIClientError(f"{label} отклонил запрос (400): {data[:300]}")
        candidates = data.get("candidates") if isinstance(data, dict) else None
        if not candidates:
            feedback = (data or {}).get("promptFeedback") if isinstance(data, dict) else None
            raise _RetryableError(f"{label} вернул пустой ответ: {feedback}")
        parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not text:
            finish = (candidates[0] or {}).get("finishReason")
            if finish == "MAX_TOKENS":
                raise AIClientError(f"{label} исчерпал max_tokens до ответа")
            raise _RetryableError(f"{label} вернул пустой ответ: {finish}")
        return text

    return await _with_retries(label, _attempt)


def _apply_output_language(system_prompt: str, user_text: str) -> tuple[str, str]:
    """При английском интерфейсе жёстко переключает язык ответа AI на английский."""
    if get_language() != "en":
        return system_prompt, user_text
    replacements = (
        ("(строго JSON, ВСЕ тексты на русском)",
         "(strict JSON, ALL texts in English)"),
        ("(строго JSON, текст на русском)",
         "(strict JSON, text in English)"),
        ("ФОРМАТ ОТВЕТА (строго JSON, текст НА РУССКОМ)",
         "RESPONSE FORMAT (strict JSON, text IN ENGLISH)"),
        ("ФОРМАТ ОТВЕТА (строго JSON, ВСЕ тексты на русском)",
         "RESPONSE FORMAT (strict JSON, ALL texts in English)"),
        ("(строго JSON, ВСЕ тексты на русском)",
         "(strict JSON, ALL texts in English)"),
        ("Подробное объяснение на русском языке с конкретными цифрами и формулами.",
         "Detailed explanation in English with specific figures and formulas."),
        ("Подробный ответ на русском языке с математическими обоснованиями, "
         "формулами, конкретными настройками индикаторов и примерами.",
         "Detailed answer in English with mathematical reasoning, formulas, "
         "specific indicator settings and examples."),
        ("15-30 мин", "15-30 min"),
        ("Отвечай на русском языке", "Answer in English"),
        ("на русском языке", "in English"),
        ("НА РУССКОМ", "IN ENGLISH"),
        ("на русском", "in English"),
        ("русском", "English"),
    )
    for old, new in replacements:
        system_prompt = system_prompt.replace(old, new)
    system_prompt += (
        "\n\nCRITICAL LANGUAGE RULE: The user's interface language is ENGLISH. "
        "Write every human-readable text value in the response strictly in ENGLISH "
        "(analysis, reasoning, explanation, risks, scenarios, comments, answers). "
        "Do NOT output Russian text. JSON keys, tickers, numbers, strategy codes "
        "and decision values BUY/SELL/WAIT remain as specified."
    )
    user_text += (
        "\n\nIMPORTANT: The user's interface language is English. "
        "Return the JSON with ALL human-readable values written in English."
    )
    return system_prompt, user_text


async def call_openrouter(system_prompt: str, user_text: str, image_bytes: bytes | None = None,
                          max_tokens: int = 2600) -> str:
    """Главный вызов AI через выбранную в настройках нейросеть."""
    system_prompt, user_text = _apply_output_language(system_prompt, user_text)
    config = (
        ai_providers.get_vision_config() if image_bytes
        else ai_providers.get_ai_config()
    )
    _require_configured(config)
    api = config.get("api") or "openai"
    timeout = 300 if (image_bytes or max_tokens >= 2000) else 180

    async with ai_slot():
        if api == "anthropic":
            content = await _call_anthropic(
                config, system_prompt, user_text, image_bytes, max_tokens, timeout
            )
        elif api == "gemini":
            content = await _call_gemini(
                config, system_prompt, user_text, image_bytes, max_tokens, timeout
            )
        else:
            content = await _call_openai(
                config, system_prompt, user_text, image_bytes, max_tokens, timeout
            )
    if not content:
        raise ConnectionError(f"{config.get('label')} вернул пустой ответ")
    return content


async def call_ai_json(system_prompt: str, user_text: str, image_bytes: bytes | None = None,
                       max_tokens: int = 2600, retries: int = 2) -> dict:
    """Вызов AI с гарантией валидного JSON.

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
            if get_language() == "en":
                user_text = (
                    user_text
                    + "\n\nIMPORTANT: the previous answer was not valid JSON or was "
                    "truncated. Return ONLY complete JSON without markdown and write "
                    "ALL human-readable text in English."
                )
            else:
                user_text = (
                    user_text
                    + "\n\nВАЖНО: предыдущий ответ не был валидным JSON "
                    "или оборвался. Верни ТОЛЬКО полный JSON без markdown."
                )
    raise last_error or ValueError("Не удалось получить JSON от AI")
