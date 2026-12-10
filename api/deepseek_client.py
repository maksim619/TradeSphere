# ═══════════════════════════════════════════════════════════════
# TradeSphere — сканер сигналов
# Только DeepSeek. Ключ задаётся в .env: DEEPSEEK_API_KEY.
# ═══════════════════════════════════════════════════════════════

import asyncio
import os

import aiohttp

from api.http_client import get_session
from api.ai_limiter import ai_slot

MAX_RETRIES = 3
RETRY_DELAY_BASE = 0.5

DEEPSEEK_BASE = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL = (
    os.getenv("DEEPSEEK_DIRECT_MODEL", "").strip()
    or os.getenv("DEEPSEEK_MODEL", "").strip()
    or "deepseek-flash"
)
if "/" in DEEPSEEK_MODEL:
    DEEPSEEK_MODEL = "deepseek-flash"
EFFORT = os.getenv("DEEPSEEK_EFFORT", "low").strip().lower()


class AIClientError(ConnectionError):
    """Ошибка клиента (401/403/404), повторять бессмысленно."""


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(RETRY_DELAY_BASE * (2 ** attempt))


def _chat_url() -> str:
    base = DEEPSEEK_BASE
    if base.endswith("/chat/completions"):
        return base
    if not base.endswith("/v1"):
        base += "/v1"
    return base + "/chat/completions"


async def call_deepseek(system_prompt: str, user_text: str,
                        temperature: float = 0.1) -> str:
    async with ai_slot():
        return await _call_deepseek_unlocked(
            system_prompt, user_text, temperature=temperature
        )


async def _call_deepseek_unlocked(system_prompt: str, user_text: str, temperature: float = 0.1) -> str:
    """Вызов DeepSeek для фонового сканера с retry."""
    if not DEEPSEEK_KEY:
        raise ValueError(
            "DEEPSEEK_API_KEY не задан. Добавьте ключ DeepSeek в .env "
            "и перезапустите программу."
        )

    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "temperature": temperature,
        "max_tokens": 3000,
        "response_format": {"type": "json_object"},
    }
    if EFFORT in ("low", "high", "max"):
        payload["reasoning_effort"] = EFFORT

    session = get_session()
    last_error = ""
    attempt = 0
    max_attempts = MAX_RETRIES
    while attempt < max_attempts:
        try:
            async with session.post(
                _chat_url(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {DEEPSEEK_KEY}",
                },
                json=payload,
                timeout=aiohttp.ClientTimeout(total=90),
            ) as resp:
                if resp.status == 429:
                    last_error = "rate limited (429)"
                    attempt += 1
                    if attempt < max_attempts:
                        await _backoff(attempt)
                    continue
                if resp.status == 400 and "response_format" in payload:
                    await resp.read()
                    payload = {
                        k: v for k, v in payload.items() if k != "response_format"
                    }
                    max_attempts += 1
                    continue
                if resp.status != 200:
                    text = await resp.text()
                    message = f"DeepSeek вернул {resp.status}: {text[:300]}"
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
        f"Сканер DeepSeek недоступен после {max_attempts} попыток: {last_error}"
    )
