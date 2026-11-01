# ═══════════════════════════════════════════════════════════════
# TradeSphere — единый aiohttp клиент + ретраи
# Один ClientSession для всех API, retry с exponential backoff
# ═══════════════════════════════════════════════════════════════

import asyncio
import logging
from typing import Any, Optional

import aiohttp

logger = logging.getLogger("tradesphere.http")

# Единая сессия для всех HTTP-запросов проекта
_session: Optional[aiohttp.ClientSession] = None
_session_loop: Optional[asyncio.AbstractEventLoop] = None

MAX_RETRIES = 3
RETRY_DELAY_BASE = 1.0

# Статусы, при которых стоит повторить запрос
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _current_loop() -> Optional[asyncio.AbstractEventLoop]:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def get_session() -> aiohttp.ClientSession:
    """Возвращает глобальную aiohttp сессию (создаёт при первом вызове).

    Сессия aiohttp принадлежит event loop, в котором была создана.
    При смене loop (новый asyncio.run, другой поток) старая сессия
    отбрасывается и создаётся новая — иначе все запросы падают.
    """
    global _session, _session_loop
    loop = _current_loop()
    if _session is not None and not _session.closed and _session_loop is not loop:
        # Сессия из другого loop: закрыть её из текущего нельзя, отбрасываем.
        _session = None
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30),
            connector=aiohttp.TCPConnector(limit=50, ttl_dns_cache=300),
        )
        _session_loop = loop
    return _session


async def close_session() -> None:
    """Закрывает глобальную aiohttp сессию (при завершении приложения)."""
    global _session, _session_loop
    if _session and not _session.closed and _session_loop is _current_loop():
        await _session.close()
    _session = None
    _session_loop = None


async def request_with_retry(
    method: str,
    url: str,
    *,
    params: Optional[dict] = None,
    json: Optional[dict] = None,
    data: Optional[Any] = None,
    headers: Optional[dict] = None,
    retries: int = MAX_RETRIES,
    **kwargs: Any,
) -> Optional[aiohttp.ClientResponse]:
    """HTTP-запрос с retry при rate-limit и временных ошибках.

    Возвращает None, если все попытки провалились или статус не-ok.
    Использует общую сессию. Соединение создаётся один раз.
    """
    session = get_session()
    for attempt in range(retries):
        try:
            async with session.request(method, url, params=params, json=json,
                                       data=data, headers=headers, **kwargs) as resp:
                if resp.status in _RETRYABLE_STATUS and attempt < retries - 1:
                    delay = RETRY_DELAY_BASE * (2 ** attempt)
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        delay = float(retry_after)
                    await asyncio.sleep(delay)
                    continue
                return resp
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            if attempt >= retries - 1:
                logger.warning("Request %s %s failed after %d attempts: %s",
                               method, url, retries, e)
                return None
            await asyncio.sleep(RETRY_DELAY_BASE * (2 ** attempt))
    return None


async def get_json(url: str, **kwargs: Any) -> Optional[Any]:
    """GET запрос, возвращает JSON (или None при ошибке)."""
    resp = await request_with_retry("GET", url, **kwargs)
    if resp is None or resp.status != 200:
        return None
    try:
        return await resp.json()
    except (aiohttp.ClientError, ValueError):
        return None


async def post_json(url: str, *, json: Optional[dict] = None, headers: Optional[dict] = None,
                    **kwargs: Any) -> Optional[Any]:
    """POST запрос с JSON, возвращает JSON (или None при ошибке)."""
    resp = await request_with_retry("POST", url, json=json, headers=headers, **kwargs)
    if resp is None or resp.status != 200:
        return None
    try:
        return await resp.json()
    except (aiohttp.ClientError, ValueError):
        return None
