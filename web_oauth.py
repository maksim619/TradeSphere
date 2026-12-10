# ═══════════════════════════════════════════════════════════════
# TradeSphere — OAuth-вход: Google, Яндекс, ВКонтакте
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode

from api.http_client import get_session
from database import DB_PATH
from db_compat import connect as db_connect

STATE_TTL = 600
_LOCK = threading.RLock()
_schema_ready = False


class OAuthError(Exception):
    pass


PROVIDERS = {
    "google": {
        "name": "Google",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "openid email profile",
        "extra": {"access_type": "online", "prompt": "select_account"},
        "client_id_env": "GOOGLE_CLIENT_ID",
        "client_secret_env": "GOOGLE_CLIENT_SECRET",
    },
    "yandex": {
        "name": "Яндекс",
        "authorize": "https://oauth.yandex.ru/authorize",
        "token": "https://oauth.yandex.ru/token",
        "scope": "login:email login:info",
        "extra": {},
        "client_id_env": "YANDEX_CLIENT_ID",
        "client_secret_env": "YANDEX_CLIENT_SECRET",
    },
    "vk": {
        "name": "ВКонтакте",
        "authorize": "https://oauth.vk.com/authorize",
        "token": "https://oauth.vk.com/access_token",
        "scope": "email",
        "extra": {"v": "5.131"},
        "client_id_env": "VK_CLIENT_ID",
        "client_secret_env": "VK_CLIENT_SECRET",
    },
    "facebook": {
        "name": "Facebook",
        "authorize": "https://www.facebook.com/v21.0/dialog/oauth",
        "token": "https://graph.facebook.com/v21.0/oauth/access_token",
        "scope": "email,public_profile",
        "extra": {},
        "client_id_env": "FACEBOOK_CLIENT_ID",
        "client_secret_env": "FACEBOOK_CLIENT_SECRET",
    },
}


def _connect():
    return db_connect(DB_PATH)


def _now() -> int:
    return int(time.time())


def init_oauth_db() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with _LOCK:
        if _schema_ready:
            return
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS oauth_states (
                    state TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    next_url TEXT NOT NULL,
                    subscription_key TEXT,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True


def get_provider(provider: str) -> dict | None:
    key = (provider or "").strip().lower()
    config = PROVIDERS.get(key)
    if not config:
        return None
    client_id = os.getenv(config["client_id_env"], "").strip()
    client_secret = os.getenv(config["client_secret_env"], "").strip()
    if not client_id or not client_secret:
        return None
    return {
        "id": key,
        "name": config["name"],
        "client_id": client_id,
        "client_secret": client_secret,
        "authorize": config["authorize"],
        "token": config["token"],
        "scope": config["scope"],
        "extra": config["extra"],
    }


def enabled_providers() -> list[dict]:
    result = []
    for key in PROVIDERS:
        provider = get_provider(key)
        if provider:
            result.append({"id": key, "name": provider["name"]})
    return result


def supported_providers() -> list[dict]:
    result = []
    for key, config in PROVIDERS.items():
        result.append(
            {
                "id": key,
                "name": config["name"],
                "enabled": get_provider(key) is not None,
            }
        )
    return result


def create_state(
    provider: str, next_url: str, subscription_key: str = ""
) -> str:
    init_oauth_db()
    state = secrets.token_urlsafe(32)
    now = _now()
    conn = _connect()
    try:
        conn.execute(
            "DELETE FROM oauth_states WHERE expires_at <= ?", (now,)
        )
        conn.execute(
            "INSERT INTO oauth_states "
            "(state, provider, next_url, subscription_key, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                state,
                provider,
                next_url or "/app",
                subscription_key or "",
                now,
                now + STATE_TTL,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return state


def consume_state(state: str) -> dict | None:
    if not state:
        return None
    init_oauth_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM oauth_states WHERE state = ?", (state,)
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "DELETE FROM oauth_states WHERE state = ?", (state,)
        )
        conn.commit()
        data = dict(row)
    finally:
        conn.close()
    if int(data.get("expires_at") or 0) <= _now():
        return None
    return data


def authorize_url(provider: dict, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": provider["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": provider["scope"],
        "state": state,
    }
    params.update(provider.get("extra") or {})
    return provider["authorize"] + "?" + urlencode(params)


async def _request_json(method: str, url: str, **kwargs) -> dict:
    session = get_session()
    try:
        async with session.request(
            method, url, timeout=25, **kwargs
        ) as response:
            body = await response.text()
            if response.status != 200:
                raise OAuthError(
                    "Провайдер вернул HTTP {}: {}".format(
                        response.status, body[:200]
                    )
                )
            try:
                return json.loads(body)
            except ValueError:
                raise OAuthError("Провайдер вернул некорректный ответ")
    except OAuthError:
        raise
    except Exception as exc:
        raise OAuthError("Не удалось связаться с провайдером: {}".format(exc))


async def exchange_code(
    provider: dict, code: str, redirect_uri: str
) -> dict:
    if provider["id"] == "vk":
        data = await _request_json(
            "GET",
            provider["token"],
            params={
                "client_id": provider["client_id"],
                "client_secret": provider["client_secret"],
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
    else:
        data = await _request_json(
            "POST",
            provider["token"],
            data={
                "client_id": provider["client_id"],
                "client_secret": provider["client_secret"],
                "redirect_uri": redirect_uri,
                "code": code,
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
        )
    if not data.get("access_token"):
        raise OAuthError("Провайдер не вернул access_token")
    return data


async def fetch_profile(provider: dict, token: dict) -> dict:
    access_token = token["access_token"]
    pid = provider["id"]
    if pid == "google":
        data = await _request_json(
            "GET",
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": "Bearer " + access_token},
        )
        verified_raw = data.get("email_verified")
        verified = verified_raw is True or str(verified_raw).lower() == "true"
        return {
            "subject": str(data.get("sub") or ""),
            "email": data.get("email") or "",
            "email_verified": verified,
            "name": data.get("name") or "",
        }
    if pid == "yandex":
        data = await _request_json(
            "GET",
            "https://login.yandex.ru/info?format=json",
            headers={"Authorization": "Bearer " + access_token},
        )
        emails = data.get("emails") or []
        email = data.get("default_email") or (emails[0] if emails else "")
        return {
            "subject": str(data.get("id") or ""),
            "email": email,
            "email_verified": True,
            "name": data.get("display_name") or data.get("real_name")
            or data.get("login") or "",
        }
    if pid == "facebook":
        data = await _request_json(
            "GET",
            "https://graph.facebook.com/v21.0/me",
            params={
                "fields": "id,name,email",
                "access_token": access_token,
            },
        )
        email = data.get("email") or ""
        return {
            "subject": str(data.get("id") or ""),
            "email": email,
            "email_verified": bool(email),
            "name": data.get("name") or "",
        }
    if pid == "vk":
        user_id = str(
            token.get("user_id")
            or (await _request_json(
                "GET",
                "https://api.vk.com/method/users.get",
                params={
                    "access_token": access_token,
                    "v": "5.131",
                },
            )).get("response", [{}])[0].get("id", "")
        )
        data = await _request_json(
            "GET",
            "https://api.vk.com/method/users.get",
            params={
                "user_ids": user_id,
                "fields": "first_name,last_name",
                "access_token": access_token,
                "v": "5.131",
            },
        )
        rows = data.get("response") or []
        row = rows[0] if rows else {}
        name = " ".join(
            part for part in [
                row.get("first_name", ""),
                row.get("last_name", ""),
            ] if part
        )
        return {
            "subject": user_id,
            "email": token.get("email") or "",
            "email_verified": True,
            "name": name,
        }
    raise OAuthError("Неизвестный провайдер")
