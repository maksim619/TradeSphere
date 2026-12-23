# ═══════════════════════════════════════════════════════════════
# TradeSphere — HTTP-адаптер для Android.
# Не собираем C-расширение aiohttp на Android: предоставляем
# совместимый мини-API поверх стандартного urllib.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import json as json_lib
import sys
import types
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.net_ssl import create_ssl_context


class ClientError(Exception):
    pass


class ClientTimeout:
    def __init__(self, total: float | None = 30, **kwargs: Any):
        self.total = total
        self.kwargs = kwargs


class TCPConnector:
    def __init__(self, **kwargs: Any):
        self.kwargs = kwargs


class _RawResponse:
    def __init__(self, status: int, headers: dict, content: bytes, charset: str | None):
        self.status_code = status
        self.headers = headers
        self._content = content
        self._charset = charset

    @property
    def content(self) -> bytes:
        return self._content

    @property
    def text(self) -> str:
        encoding = self._charset or "utf-8"
        try:
            return self._content.decode(encoding, errors="replace")
        except LookupError:
            return self._content.decode("utf-8", errors="replace")


class _Resp:
    def __init__(self, response: _RawResponse):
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

    def _run(self) -> _Resp:
        kwargs = dict(self.kwargs)
        url = self.url
        params = kwargs.pop("params", None)
        if params:
            query = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}
            )
            url = url + ("&" if "?" in url else "?") + query

        headers = dict(kwargs.pop("headers", None) or {})
        body = kwargs.pop("data", None)
        json_body = kwargs.pop("json", None)
        if json_body is not None:
            body = json_lib.dumps(json_body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        if isinstance(body, str):
            body = body.encode("utf-8")
        headers.setdefault("Accept-Encoding", "identity")

        timeout = self.timeout
        if isinstance(timeout, ClientTimeout):
            timeout = timeout.total
        if not isinstance(timeout, (int, float)):
            timeout = 30

        request = urllib.request.Request(
            url, data=body, headers=headers, method=self.method.upper(),
        )
        context = create_ssl_context()
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=context) as resp:
                content = resp.read()
                status = resp.status
                resp_headers = dict(resp.headers.items())
                charset = resp.headers.get_content_charset()
        except urllib.error.HTTPError as exc:
            content = exc.read()
            status = exc.code
            resp_headers = dict(exc.headers.items()) if exc.headers else {}
            charset = exc.headers.get_content_charset() if exc.headers else None
        except Exception as exc:  # noqa: BLE001
            raise ClientError(str(exc)) from exc
        return _Resp(_RawResponse(status, resp_headers, content, charset))

    async def __aenter__(self) -> _Resp:
        return await asyncio.to_thread(self._run)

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
        return _RequestContext(method.upper(), url, timeout, kwargs)

    def get(self, url: str, **kwargs: Any) -> _RequestContext:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> _RequestContext:
        return self.request("POST", url, **kwargs)

    async def close(self) -> None:
        self.closed = True


def install_requests_shim() -> None:
    """Подменяет модуль aiohttp совместимым адаптером на urllib."""
    if "aiohttp" in sys.modules:
        return
    module = types.ModuleType("aiohttp")
    module.ClientError = ClientError
    module.ClientTimeout = ClientTimeout
    module.TCPConnector = TCPConnector
    module.ClientSession = ClientSession
    module.ClientResponse = _Resp
    sys.modules["aiohttp"] = module
