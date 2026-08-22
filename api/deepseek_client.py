# ═══════════════════════════════════════════════════════════════
# TradeSphere — DeepSeek клиент через OpenRouter
# Быстрая и дешёвая модель для сканирования рынка
# ═══════════════════════════════════════════════════════════════

import asyncio
import os

import aiohttp
from dotenv import load_dotenv

from api.http_client import get_session

load_dotenv()

OPENROUTER_API_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai") + "/api/v1/chat/completions"
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

# Модель через OpenRouter (настраивается через DEEPSEEK_MODEL в .env)
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek/deepseek-chat-v3-0324")

MAX_RETRIES = 3
RETRY_DELAY_BASE = 0.5


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(RETRY_DELAY_BASE * (2 ** attempt))


async def call_deepseek(system_prompt: str, user_text: str, temperature: float = 0.1) -> str:
    """Вызов DeepSeek через OpenRouter с retry."""
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY не задан в .env")

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "HTTP-Referer": "https://tradesphere.app",
        "X-Title": "TradeSphere Scanner",
        "Content-Type": "application/json",
    }
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "temperature": temperature,
        "max_tokens": 800,
    }

    session = get_session()
    last_error = ""
    for attempt in range(MAX_RETRIES):
        try:
            async with session.post(
                OPENROUTER_API_URL, headers=headers, json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status == 429:
                    last_error = "rate limited (429)"
                    if attempt < MAX_RETRIES - 1:
                        await _backoff(attempt)
                    continue
                if resp.status != 200:
                    text = await resp.text()
                    raise ConnectionError(f"OpenRouter error {resp.status}: {text[:200]}")
                data = await resp.json()
                return data["choices"][0]["message"]["content"]
        except (ConnectionError, OSError, aiohttp.ClientError) as e:
            last_error = str(e)
            if attempt < MAX_RETRIES - 1:
                await _backoff(attempt)
    raise ConnectionError(f"OpenRouter недоступен после {MAX_RETRIES} попыток: {last_error}")
