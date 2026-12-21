# ═══════════════════════════════════════════════════════════════
# TradeSphere — HTTP-адаптер для Android.
# На Android не собираем C-расширение aiohttp: предоставляем
# совместимый мини-API поверх requests (выполняется в потоке).
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import json as json_lib
import sys
import types
from typing import Any

import requests


class ClientError(Exception):
    pass


class ClientTimeout:
    def __init__(self, total: float | None = 30, **kwargs: Any):
        self.total = total
        self.kwargs = kwargs


class TCPConnector:
    def __init__(self, **kwargs: Any):
        self.kwargs = kwargs


class _Resp:
    def __init__(self, response: requests.Response):
        self._raw = response
        self.status = response.status_code
        self.headers = response.headers

    async def read(self) -> bytes:
        return self._raw.content

    async def text(self) -> str:
        return self._raw.text

    async def json(self) -> Any:
        return json_lib.loads(self._raw.text)


class _RequestContext:
    def __init__(self, method: str, url: str, timeout: Any, kwargs: dict):
        self.method = method
        self.url = url
        self.timeout = timeout
        self.kwargs = kwargs
        self._resp: _Resp | None = None

    def _run(self) -> _Resp:
        kwargs = dict(self.kwargs)
        timeout = self.timeout
        if isinstance(timeout, ClientTimeout):
            timeout = timeout.total
        if isinstance(timeout, (int, float)):
            kwargs["timeout"] = timeout
        elif timeout is None:
            kwargs.pop("timeout", None)
        # aiohttp: json=... ; requests uses json=... too
        if kwargs.get("data") is None:
            kwargs.pop("data", None)
        try:
            response = requests.request(self.method, self.url, **kwargs)
        except requests.RequestException as exc:
            raise ClientError(str(exc)) from exc
        return _Resp(response)

    async def __aenter__(self) -> _Resp:
        self._resp = await asyncio.to_thread(self._run)
        return self._resp

    async def __aexit__(self, *_exc) -> bool:
        return False


class ClientSession:
    def __init__(self, timeout: Any = None, connector: Any = None,
                 trust_env: bool = True, **kwargs: Any):
        self.timeout = timeout
        self.connector = connector
        self.trust_env = trust_env
        self.closed = False

    def request(self, method: str, url: str, *, timeout: Any = None,
                **kwargs: Any) -> _RequestContext:
        if timeout is None:
            timeout = self.timeout
        if self.connector is not None and self.trust_env:
            kwargs.setdefault("verify", True)
        return _RequestContext(method.upper(), url, timeout, kwargs)

    def get(self, url: str, **kwargs: Any) -> _RequestContext:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> _RequestContext:
        return self.request("POST", url, **kwargs)

    async def close(self) -> None:
        self.closed = True


def install_requests_shim() -> None:
    """Подменяет модуль aiohttp совместимым адаптером на requests."""
    if "aiohttp" in sys.modules:
        return
    module = types.ModuleType("aiohttp")
    module.ClientError = ClientError
    module.ClientTimeout = ClientTimeout
    module.TCPConnector = TCPConnector
    module.ClientSession = ClientSession
    module.ClientResponse = _Resp
    sys.modules["aiohttp"] = module
