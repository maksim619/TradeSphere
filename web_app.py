# ═══════════════════════════════════════════════════════════════
# TradeSphere — FastAPI веб-сервер
# Запуск: python web_app.py
# Сайт:     http://localhost:8000
# Терминал: http://localhost:8000/app
# ═══════════════════════════════════════════════════════════════

import hashlib
import io
import os
import re
import secrets
import sys
import json
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

import aiohttp
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field

import asyncio

from logging_config import get_logger, setup_logging
setup_logging()
logger = get_logger("tradesphere")

from prompts import (
    CHART_VISION_PROMPT, RECOMMENDATION_PROMPT,
    CONSULTANT_PROMPT, SIGNAL_AGENT_PROMPT,
)
from api.openrouter import call_ai_json, call_openrouter
from api.brave import search_news
from api.coingecko import get_crypto_snapshot, get_trending, get_multi_coins, get_top_coins
from api.market_context import get_market_snapshot
from api.web_reader import fetch_text_from_url
from api.pdf_reader import extract_text_from_pdf
from api.exchange import (
    EXCHANGE_LABELS,
    fetch_candles_for_analysis, fetch_candles_for_platform, format_candles_summary,
    fetch_exchange_prices, summarize_prices, format_price_comparison,
)
from api.indicators import calculate_all, format_indicators_report
from api.security import sanitize_input, sanitize_url
from api.market_cache import get_cached_market_data
from knowledge_manager import save_text_to_knowledge, list_knowledge, remove_knowledge, wipe_knowledge
from knowledge_retriever import retrieve_relevant_knowledge
from database import (
    init_db, save_to_history, get_history, clear_history,
    rate_allow, count_history,
)
from settings_store import (
    exchange_state,
    get_enabled_exchanges,
    init_settings_db,
    set_enabled_exchanges,
)
from api.response_cache import TTLCache
from api.market_digest import get_market_digest
from payments import (
    PaymentError,
    available_providers,
    create_payment as create_payment_order,
    fetch_yookassa_payment,
    verify_cloudpayments,
    verify_freekassa,
    verify_payeer,
    verify_robokassa,
    supported_providers,
)
from web_payments import (
    claim_issued_key,
    create_payment_record,
    fulfill_payment,
    init_payments_db,
)
from subscriptions import (
    COOKIE_NAME as SUBSCRIPTION_COOKIE,
    KEY_HEADER as SUBSCRIPTION_HEADER,
    PLANS as SUBSCRIPTION_PLANS,
    activate_subscription,
    consume_ai_usage,
    create_request,
    create_subscription,
    get_subscription_by_key,
    get_subscription_for_user,
    init_subscriptions_db,
    issue_request,
    link_subscription,
    list_requests,
    list_subscriptions,
    normalize_key,
    plans_payload,
    revoke_subscription,
    subscription_payload,
)
from web_accounts import (
    SESSION_COOKIE,
    SESSION_DAYS,
    SESSION_HEADER,
    authenticate,
    create_session,
    create_user,
    delete_session,
    find_or_create_oauth_user,
    get_user_by_session,
    init_accounts_db,
    user_payload,
)
from web_oauth import (
    OAuthError,
    authorize_url,
    consume_state,
    create_state,
    enabled_providers,
    exchange_code,
    fetch_profile,
    get_provider,
    init_oauth_db,
    supported_providers as supported_oauth_providers,
)

init_db()
init_settings_db()
init_subscriptions_db()
init_accounts_db()
init_oauth_db()
init_payments_db()

CHART_CACHE = TTLCache(ttl=600, maxsize=64)
RECOMMEND_CACHE = TTLCache(ttl=300, maxsize=64)
CONSULT_CACHE = TTLCache(ttl=1800, maxsize=128)
SIGNAL_CACHE = TTLCache(ttl=60, maxsize=128)

STATIC_DIR = Path(__file__).parent / "web_static"
WINDOWS_DIR = Path(__file__).parent / "assets" / "windows"

from contextlib import asynccontextmanager
from api.http_client import close_session, get_session


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # В кластере сканер запускается отдельным worker-процессом.
    run_scanner = os.getenv("RUN_BACKGROUND_TASKS", "true").lower() in (
        "1", "true", "yes", "on",
    )
    scan_task = asyncio.create_task(_background_scan_loop()) if run_scanner else None
    # Прогрев DNS/TLS до DeepSeek: первый запрос пользователя не ждёт 15-20 секунд.
    warm_task = asyncio.create_task(_warm_up_deepseek())
    yield
    # При остановке отменяем фоновые задачи и закрываем сессию
    for task in (scan_task, warm_task):
        if not task:
            continue
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    await close_session()


async def _warm_up_deepseek() -> None:
    """Бесплатный прогрев соединения с DeepSeek (без генерации токенов)."""
    await asyncio.sleep(3)
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return
    try:
        session = get_session()
        async with session.get(
            "https://api.deepseek.com/v1/models",
            headers={"Authorization": f"Bearer {key}"},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            await resp.read()
        logger.info("DeepSeek connection warmed up")
    except Exception as exc:
        logger.info("DeepSeek warmup skipped: %s", type(exc).__name__)


SCAN_INTERVAL = 300  # 5 минут


async def _background_scan_loop():
    """Фоновое сканирование рынка: ищет сигналы с 90%+ конфлюэнсом."""
    from api.signal_scanner import run_full_scan
    from api.signal_cache import save_signal_history
    await asyncio.sleep(60)  # ждём полного старта сервера + первый запрос
    while True:
        try:
            logger.info("Background scan started")
            signals = await run_full_scan()
            for sig in signals:
                if sig.get("confidence", 0) >= 85:
                    save_signal_history(sig)
                    logger.info("Auto-scan signal: %s %s conf=%s%%",
                                sig.get("direction"), sig.get("pair"), sig.get("confidence"))
            logger.info("Background scan complete: %d signals", len(signals))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Background scan error: %s", e)
        await asyncio.sleep(SCAN_INTERVAL)


app = FastAPI(
    title="TradeSphere Web",
    version="0.7.0",
    lifespan=_lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# Сжатие ответов: app.js 62КБ → ~15КБ (критично для медленного туннеля)
app.add_middleware(GZipMiddleware, minimum_size=500)

_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000,http://localhost:8001",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Session-Token",
        "X-Subscription-Key",
    ],
)


@app.middleware("http")
async def _no_cache_static(request: Request, call_next):
    """HTML и service worker — без кэша, статика — с кэшем."""
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/app", "/terminal", "/auth", "/login", "/register"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    elif path in ("/sw.js", "/manifest.webmanifest"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    elif path.startswith("/static"):
        response.headers["Cache-Control"] = "public, max-age=600"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return response


# ─── Публичный веб-доступ, аккаунты и подписка ───────────────

REQUIRE_AUTH = os.getenv("REQUIRE_AUTH", "true").lower() in (
    "1", "true", "yes", "on",
)
REQUIRE_SUBSCRIPTION = os.getenv("REQUIRE_SUBSCRIPTION", "false").lower() in (
    "1", "true", "yes", "on",
)
PUBLIC_API = {
    "/api/health",
    "/api/auth/config",
    "/api/auth/me",
    "/api/auth/register",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/plan",
    "/api/subscription",
    "/api/subscription/plans",
    "/api/subscription/activate",
    "/api/subscription/logout",
    "/api/subscription/request",
    "/api/payments/providers",
    "/api/payments/create",
    "/api/payments/key",
    "/api/payments/yookassa",
    "/api/payments/robokassa",
    "/api/payments/cloudpayments",
    "/api/payments/payeer",
    "/api/payments/freekassa",
}
PUBLIC_API_PREFIXES = ("/api/admin/", "/api/auth/oauth/")


def _request_subscription(request: Request) -> dict | None:
    raw = (
        request.cookies.get(SUBSCRIPTION_COOKIE)
        or request.headers.get(SUBSCRIPTION_HEADER, "")
    )
    if not raw:
        return None
    try:
        sub = get_subscription_by_key(raw)
    except Exception:
        logger.warning("Не удалось проверить подписку", exc_info=True)
        return None
    if not sub or not sub.get("active"):
        return None
    return sub


def _request_session_token(request: Request) -> str:
    return (
        request.cookies.get(SESSION_COOKIE)
        or request.headers.get(SESSION_HEADER, "")
    )


@app.middleware("http")
async def web_access(request: Request, call_next):
    """Проверяет аккаунт, подписку и закрывает API без доступа."""
    path = request.url.path
    account = None
    if path.startswith("/api/") or path in ("/", "/app", "/terminal", "/auth"):
        token = _request_session_token(request)
        if token:
            try:
                account = get_user_by_session(token)
            except Exception:
                logger.warning("Не удалось проверить сессию", exc_info=True)
    request.state.account = account
    request.state.user = user_payload(account)

    sub = None
    linked_key = False
    if account:
        try:
            candidate = get_subscription_for_user(account["id"])
        except Exception:
            logger.warning("Не удалось проверить подписку", exc_info=True)
            candidate = None
        if candidate and candidate.get("active"):
            sub = candidate
        else:
            key_sub = _request_subscription(request)
            if key_sub:
                try:
                    sub = link_subscription(account["id"], key_sub["id"])
                    linked_key = True
                except ValueError:
                    sub = None

    if not sub and not REQUIRE_AUTH and not account:
        sub = _request_subscription(request)

    request.state.subscription = sub
    if sub:
        request.state.plan = sub["plan"]
    elif REQUIRE_SUBSCRIPTION:
        request.state.plan = "free"
    else:
        request.state.plan = "premium"

    if request.method == "OPTIONS":
        response = await call_next(request)
        if linked_key:
            response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
        return response

    protected = (
        path.startswith("/api/")
        and path not in PUBLIC_API
        and not path.startswith(PUBLIC_API_PREFIXES)
    )
    if protected and REQUIRE_AUTH and not account:
        return JSONResponse(
            {
                "detail": "Войдите или зарегистрируйтесь",
                "code": "auth_required",
                "auth_url": "/auth?next=/app",
            },
            status_code=401,
        )
    if protected and REQUIRE_SUBSCRIPTION and not sub:
        return JSONResponse(
            {
                "detail": "Требуется активная подписка",
                "code": "subscription_required",
                "plans_url": "/api/subscription/plans",
            },
            status_code=402,
        )

    response = await call_next(request)
    if linked_key:
        response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
    return response


# ─── Rate Limiter (persistent, через SQLite) ─────────────────

RATE_MAX = int(os.getenv("RATE_MAX", "60"))
RATE_WINDOW = int(os.getenv("RATE_WINDOW", "60"))

# Доверять X-Forwarded-For можно только за своим reverse-proxy.
# По умолчанию заголовок игнорируется — иначе лимит обходится одним запросом.
TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "false").lower() in (
    "1", "true", "yes", "on",
)


def _request_ip(request: Request) -> str:
    if TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first_ip = forwarded.split(",")[0].strip()
            if first_ip:
                return first_ip
    return request.client.host if request.client else "unknown"


def _client_key(request: Request) -> str:
    return _request_ip(request)


def _check_rate(request: Request):
    key = _client_key(request)
    if not rate_allow(key, RATE_MAX, RATE_WINDOW):
        raise HTTPException(429, "Слишком много запросов. Подождите немного.")


def _check_auth_rate(request: Request):
    key = "auth:" + _client_key(request)
    if not rate_allow(key, 10, 60):
        raise HTTPException(
            429, "Слишком много попыток входа. Подождите минуту."
        )


def _check_ai_quota(request: Request) -> None:
    """Списывает один AI-запрос с дневного лимита подписки."""
    sub = getattr(request.state, "subscription", None)
    if not sub:
        return
    allowed, used, limit = consume_ai_usage(sub["id"], sub["plan"])
    if not allowed:
        raise HTTPException(
            429,
            f"Дневной лимит AI-запросов исчерпан ({used}/{limit}). "
            "Лимит обновится через несколько часов.",
        )


# ─── Выбор бирж ───────────────────────────────────────────────

class ExchangesUpdateRequest(BaseModel):
    exchanges: list[str] = Field(default_factory=list)


@app.get("/api/settings")
async def settings_get():
    """Доступные биржи и текущий выбор."""
    return exchange_state(EXCHANGE_LABELS)


@app.put("/api/settings")
async def settings_update(req: ExchangesUpdateRequest):
    """Сохраняет выбранные биржи."""
    try:
        enabled = set_enabled_exchanges(req.exchanges)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    state = exchange_state(EXCHANGE_LABELS)
    state["ok"] = True
    state["enabled"] = enabled
    return state


# ─── Веб-доступ ──────────────────────────────────────────────

def _cookie_secure(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    return request.url.scheme == "https" or proto == "https"


def _set_session_cookie(response, request: Request, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=max(3600, SESSION_DAYS * 86400),
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
        path="/",
    )


def _link_key_cookie(request: Request, user_id: int) -> dict | None:
    raw = (
        request.cookies.get(SUBSCRIPTION_COOKIE)
        or request.headers.get(SUBSCRIPTION_HEADER, "")
    )
    if not raw:
        return None
    try:
        sub = get_subscription_by_key(raw)
    except Exception:
        return None
    if not sub or not sub.get("active"):
        return None
    try:
        return link_subscription(user_id, sub["id"])
    except ValueError:
        return None


_UNSET = object()


def _account_state(request: Request, sub=_UNSET) -> dict:
    account = getattr(request.state, "account", None)
    if sub is _UNSET:
        active_sub = getattr(request.state, "subscription", None)
    else:
        active_sub = sub
    plan = active_sub["plan"] if active_sub else (
        "premium" if not REQUIRE_SUBSCRIPTION else "free"
    )
    return {
        "authenticated": bool(account),
        "account": user_payload(account),
        "plan": plan,
        "pro": plan in ("pro", "premium"),
        "web_mode": True,
        "auth_required": REQUIRE_AUTH,
        "subscription_required": REQUIRE_SUBSCRIPTION,
        "subscribed": bool(active_sub),
        "full_access": bool(active_sub) or not REQUIRE_SUBSCRIPTION,
        "subscription": subscription_payload(active_sub) if active_sub else None,
    }


@app.get("/api/auth/config")
async def auth_config():
    """Публичная конфигурация сайта."""
    return {
        "web_mode": True,
        "telegram_required": False,
        "telegram_enabled": False,
        "auth_required": REQUIRE_AUTH,
        "registration_enabled": True,
        "oauth_providers": enabled_providers(),
        "oauth_supported": supported_oauth_providers(),
        "subscription_required": REQUIRE_SUBSCRIPTION,
        "app_url": "/app",
        "plans_url": "/api/subscription/plans",
    }


class RegisterRequest(BaseModel):
    email: str = Field(..., max_length=200)
    password: str = Field(..., max_length=200)
    name: str = Field(default="", max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=200)
    password: str = Field(..., max_length=200)


@app.post("/api/auth/register")
async def auth_register(request: Request, req: RegisterRequest):
    _check_auth_rate(request)
    old_token = _request_session_token(request)
    if old_token:
        delete_session(old_token)
    try:
        user = create_user(req.email, req.password, req.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    token = create_session(user["id"])
    sub = _link_key_cookie(request, user["id"])
    if sub is None:
        sub = get_subscription_for_user(user["id"])
    request.state.account = user
    request.state.user = user_payload(user)
    payload = _account_state(request, sub)
    payload["user"] = user_payload(user)
    response = JSONResponse(payload)
    _set_session_cookie(response, request, token)
    response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
    return response


@app.post("/api/auth/login")
async def auth_login(request: Request, req: LoginRequest):
    _check_auth_rate(request)
    user = authenticate(req.email, req.password)
    if not user:
        raise HTTPException(401, "Неверный email или пароль")
    old_token = _request_session_token(request)
    if old_token:
        delete_session(old_token)
    token = create_session(user["id"])
    sub = _link_key_cookie(request, user["id"])
    if sub is None:
        sub = get_subscription_for_user(user["id"])
    request.state.account = user
    request.state.user = user_payload(user)
    payload = _account_state(request, sub)
    payload["user"] = user_payload(user)
    response = JSONResponse(payload)
    _set_session_cookie(response, request, token)
    response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
    return response


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    token = _request_session_token(request)
    if token:
        delete_session(token)
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


def _safe_next(value: str) -> str:
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/app"
    if value.startswith("/api/") or value.startswith("/auth"):
        return "/app"
    return value


def _oauth_redirect_uri(request: Request, provider: str) -> str:
    return "{}/api/auth/oauth/{}/callback".format(
        _public_base_url(request), provider
    )


@app.get("/api/auth/oauth/{provider}/start")
async def oauth_start(
    request: Request,
    provider: str,
    next: str = "/app",
    key: str = "",
):
    _check_auth_rate(request)
    config = get_provider(provider)
    if not config:
        raise HTTPException(
            404, "Вход через этого провайдера не настроен"
        )
    next_url = _safe_next(next)
    state = create_state(provider, next_url, key.strip()[:64])
    return RedirectResponse(
        authorize_url(
            config, _oauth_redirect_uri(request, provider), state
        ),
        status_code=302,
    )


@app.get("/api/auth/oauth/{provider}/callback")
async def oauth_callback(
    request: Request,
    provider: str,
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
):
    next_url = "/app"
    try:
        if error:
            raise OAuthError(error_description or error)
        data = consume_state(state)
        if not data or data.get("provider") != provider:
            raise OAuthError("Сессия входа истекла. Попробуйте снова.")
        next_url = _safe_next(data.get("next_url") or "/app")
        config = get_provider(provider)
        if not config:
            raise OAuthError("Провайдер не настроен")
        if not code:
            raise OAuthError("Провайдер не вернул код авторизации")
        token = await exchange_code(
            config, code, _oauth_redirect_uri(request, provider)
        )
        profile = await fetch_profile(config, token)
        subject = str(profile.get("subject") or "")
        if not subject:
            raise OAuthError("Провайдер не вернул идентификатор аккаунта")
        user = find_or_create_oauth_user(
            provider,
            subject,
            profile.get("email") or "",
            profile.get("name") or "",
            bool(profile.get("email_verified")),
        )

        key = (data.get("subscription_key") or "").strip()
        if key:
            try:
                sub = activate_subscription(key)
                if sub:
                    link_subscription(user["id"], sub["id"])
            except Exception:
                logger.warning("OAuth: не удалось активировать ключ")

        old_token = _request_session_token(request)
        if old_token:
            delete_session(old_token)
        token_session = create_session(user["id"])
        response = RedirectResponse(next_url, status_code=303)
        _set_session_cookie(response, request, token_session)
        response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
        return response
    except OAuthError as exc:
        logger.warning("OAuth %s error: %s", provider, exc)
        message = quote(str(exc)[:240], safe="")
        target = "/auth?oauth_error={}&next={}".format(
            message, quote(next_url, safe="")
        )
        return RedirectResponse(target, status_code=303)
    except Exception:
        logger.exception("OAuth %s failed", provider)
        target = "/auth?oauth_error={}&next={}".format(
            quote("Не удалось войти через соцсеть", safe=""),
            quote(next_url, safe=""),
        )
        return RedirectResponse(target, status_code=303)


@app.get("/api/auth/me")
async def auth_me(request: Request):
    return _account_state(request)


@app.get("/api/plan")
async def plan_info(request: Request):
    return _account_state(request)


class SubscriptionActivateRequest(BaseModel):
    key: str = Field(..., min_length=4, max_length=64)


class SubscriptionRequestBody(BaseModel):
    email: str = Field(..., max_length=200)
    plan: str = Field(default="pro", max_length=20)
    note: str = Field(default="", max_length=500)


@app.get("/api/subscription/plans")
async def subscription_plans():
    return {"plans": plans_payload()}


@app.get("/api/subscription")
async def subscription_info(request: Request):
    sub = getattr(request.state, "subscription", None)
    account = getattr(request.state, "account", None)
    if sub:
        payload = subscription_payload(sub)
        payload["authenticated"] = bool(account)
        payload["account"] = user_payload(account)
        return payload
    return {
        "active": False,
        "authenticated": bool(account),
        "account": user_payload(account),
        "plan": "premium" if not REQUIRE_SUBSCRIPTION else "free",
        "full_access": not REQUIRE_SUBSCRIPTION,
        "subscription_required": REQUIRE_SUBSCRIPTION,
        "free_plan": {
            "id": "free",
            "name": "FREE",
            "price": 0,
            "currency": "RUB",
            "daily_ai": 5,
        },
    }


@app.post("/api/subscription/activate")
async def subscription_activate(
    request: Request, req: SubscriptionActivateRequest
):
    _check_rate(request)
    raw_key = normalize_key(req.key)
    sub = activate_subscription(raw_key)
    if not sub:
        raise HTTPException(
            400, "Ключ не найден, отозван или срок подписки истёк"
        )

    account = getattr(request.state, "account", None)
    if account:
        try:
            linked = link_subscription(account["id"], sub["id"])
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        payload = subscription_payload(linked)
        payload["authenticated"] = True
        payload["account"] = user_payload(account)
        return JSONResponse(payload)

    if REQUIRE_AUTH:
        auth_url = (
            "/auth?key=" + quote(raw_key, safe="") + "&next=/app"
        )
        return JSONResponse(
            {
                "detail": "Сначала войдите или зарегистрируйтесь",
                "code": "auth_required",
                "auth_url": auth_url,
            },
            status_code=401,
        )

    response = JSONResponse(subscription_payload(sub))
    response.set_cookie(
        key=SUBSCRIPTION_COOKIE,
        value=raw_key,
        max_age=max(60, int(sub["days_left"]) * 86400),
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
        path="/",
    )
    return response


@app.post("/api/subscription/logout")
async def subscription_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(SUBSCRIPTION_COOKIE, path="/")
    return response


@app.post("/api/subscription/request")
async def subscription_request(
    request: Request, req: SubscriptionRequestBody
):
    _check_rate(request)
    try:
        request_id = create_request(req.email, req.plan, req.note)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {
        "ok": True,
        "request_id": request_id,
        "message": (
            "Заявка принята. После подтверждения оплаты вы получите "
            "ключ доступа на указанный email."
        ),
    }


# ─── Администрирование подписок ──────────────────────────────

def _require_admin(request: Request) -> None:
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(403, "ADMIN_TOKEN не задан на сервере")
    supplied = request.headers.get("x-admin-token", "")
    if not secrets.compare_digest(expected, supplied):
        raise HTTPException(403, "Неверный ADMIN_TOKEN")


class AdminSubscriptionCreate(BaseModel):
    email: str = Field(default="", max_length=200)
    plan: str = Field(default="pro", max_length=20)
    days: int | None = Field(default=None, ge=1, le=3650)
    note: str = Field(default="", max_length=500)


class AdminIssueRequest(BaseModel):
    days: int | None = Field(default=None, ge=1, le=3650)


@app.get("/api/admin/subscriptions")
async def admin_subscriptions(request: Request):
    _require_admin(request)
    return {"subscriptions": list_subscriptions()}


@app.post("/api/admin/subscriptions")
async def admin_create_subscription(
    request: Request, req: AdminSubscriptionCreate
):
    _require_admin(request)
    try:
        key, sub = create_subscription(
            req.email, req.plan, days=req.days, note=req.note
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"key": key, "subscription": subscription_payload(sub)}


@app.post("/api/admin/subscriptions/{sub_id}/revoke")
async def admin_revoke_subscription(request: Request, sub_id: int):
    _require_admin(request)
    if not revoke_subscription(sub_id):
        raise HTTPException(404, "Подписка не найдена")
    return {"ok": True}


@app.get("/api/admin/subscription-requests")
async def admin_subscription_requests(
    request: Request, status: str = "", limit: int = 100
):
    _require_admin(request)
    return {
        "requests": list_requests(
            limit=max(1, min(limit, 500)), status=status or None
        )
    }


@app.post("/api/admin/subscription-requests/{request_id}/issue")
async def admin_issue_request(
    request: Request, request_id: int, req: AdminIssueRequest | None = None
):
    _require_admin(request)
    try:
        key, sub = issue_request(
            request_id, days=req.days if req else None
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"key": key, "subscription": subscription_payload(sub)}


class PaymentCreateRequest(BaseModel):
    provider: str = Field(..., max_length=32)
    plan: str = Field(..., max_length=20)


@app.get("/api/payments/providers")
async def payments_providers():
    return {
        "providers": available_providers(),
        "supported": supported_providers(),
    }


@app.post("/api/payments/create")
async def payments_create(request: Request, req: PaymentCreateRequest):
    account = getattr(request.state, "account", None)
    if not account:
        return JSONResponse(
            {
                "detail": "Войдите или зарегистрируйтесь",
                "code": "auth_required",
                "auth_url": "/auth?next=/app",
            },
            status_code=401,
        )
    if req.plan not in SUBSCRIPTION_PLANS:
        raise HTTPException(400, "Неизвестный тариф")
    _check_rate(request)
    try:
        payment = await create_payment_order(
            req.provider,
            account["id"],
            req.plan,
            _public_base_url(request),
        )
    except PaymentError as exc:
        raise HTTPException(400, str(exc))
    try:
        create_payment_record(
            payment["provider"],
            payment["external_id"],
            account["id"],
            req.plan,
            payment["amount"],
            payment.get("currency", "RUB"),
            payment.get("raw", ""),
        )
    except PaymentError as exc:
        logger.error("Payment record failed: %s", exc)
        raise HTTPException(500, "Не удалось создать платёж")
    logger.info(
        "Payment created: %s %s user=%s plan=%s",
        payment["provider"], payment["external_id"], account["id"], req.plan,
    )
    return {
        "ok": True,
        "provider": payment["provider"],
        "payment_id": payment["external_id"],
        "url": payment["url"],
        "amount": payment["amount"],
        "currency": payment.get("currency", "RUB"),
    }


@app.get("/api/payments/key")
async def payments_key(request: Request):
    account = getattr(request.state, "account", None)
    if not account:
        return JSONResponse(
            {
                "detail": "Войдите или зарегистрируйтесь",
                "code": "auth_required",
                "auth_url": "/auth?next=/app",
            },
            status_code=401,
        )
    result = claim_issued_key(account["id"])
    if result is None:
        return JSONResponse(
            {"detail": "Ключ уже выдан или оплаченных платежей нет"},
            status_code=404,
        )
    return JSONResponse(
        result,
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/payments/yookassa")
async def payments_yookassa_webhook(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False}, status_code=400)
    payment_id = (body.get("object") or {}).get("id")
    if not payment_id:
        return {"ok": False}
    try:
        data = await fetch_yookassa_payment(payment_id)
        if data.get("status") == "succeeded":
            amount_data = data.get("amount") or {}
            if str(amount_data.get("currency") or "RUB") != "RUB":
                raise PaymentError("Неверная валюта платежа")
            amount = float(amount_data.get("value") or 0)
            fulfill_payment("yookassa", payment_id, amount)
            logger.info("YooKassa paid: %s", payment_id)
    except (PaymentError, ValueError) as exc:
        logger.warning("YooKassa webhook: %s", exc)
        return {"ok": False}
    return {"ok": True}


@app.post("/api/payments/robokassa")
async def payments_robokassa_webhook(request: Request):
    try:
        form = await request.form()
    except Exception:
        return PlainTextResponse("bad request", status_code=400)
    out_sum = str(form.get("OutSum", ""))
    inv_id = str(form.get("InvId", ""))
    signature = str(form.get("SignatureValue", ""))
    if not verify_robokassa(out_sum, inv_id, signature):
        return PlainTextResponse("bad sign", status_code=400)
    try:
        fulfill_payment("robokassa", inv_id, float(out_sum))
        logger.info("Robokassa paid: %s", inv_id)
    except PaymentError as exc:
        logger.warning("Robokassa webhook: %s", exc)
        return PlainTextResponse("error", status_code=400)
    return PlainTextResponse(f"OK{inv_id}")


@app.post("/api/payments/cloudpayments")
async def payments_cloudpayments_webhook(request: Request):
    raw = await request.body()
    if not verify_cloudpayments(raw, request.headers.get("Content-HMAC", "")):
        return JSONResponse({"code": 13}, status_code=401)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JSONResponse({"code": 13}, status_code=400)
    if data.get("Status") in ("Completed", "Success"):
        invoice_id = data.get("InvoiceId") or data.get("invoiceId")
        try:
            amount = float(data.get("Amount") or 0)
            if invoice_id:
                fulfill_payment("cloudpayments", str(invoice_id), amount)
                logger.info("CloudPayments paid: %s", invoice_id)
        except PaymentError as exc:
            logger.warning("CloudPayments webhook: %s", exc)
            return JSONResponse({"code": 10, "message": str(exc)})
    return {"code": 0}


@app.post("/api/payments/payeer")
async def payments_payeer_webhook(request: Request):
    try:
        form = await request.form()
        params = {key: str(value) for key, value in form.items()}
    except Exception:
        params = dict(request.query_params)
    if not verify_payeer(params):
        return PlainTextResponse("NO", status_code=400)
    if str(params.get("m_status", "")).lower() != "success":
        return PlainTextResponse("NO", status_code=400)
    if str(params.get("m_curr", "RUB")).upper() != "RUB":
        return PlainTextResponse("NO", status_code=400)
    try:
        fulfill_payment(
            "payeer", params["m_orderid"], float(params.get("m_amount") or 0)
        )
        logger.info("Payeer paid: %s", params["m_orderid"])
    except (PaymentError, ValueError) as exc:
        logger.warning("Payeer webhook: %s", exc)
        return PlainTextResponse("NO", status_code=400)
    return PlainTextResponse("YES")


@app.post("/api/payments/freekassa")
async def payments_freekassa_webhook(request: Request):
    try:
        form = await request.form()
        params = {key: str(value) for key, value in form.items()}
    except Exception:
        params = dict(request.query_params)
    if not verify_freekassa(params):
        return PlainTextResponse("NO", status_code=400)
    try:
        amount = float(params.get("AMOUNT") or 0)
        fulfill_payment(
            "freekassa", str(params.get("MERCHANT_ORDER_ID") or ""), amount
        )
        logger.info("FreeKassa paid: %s", params.get("MERCHANT_ORDER_ID"))
    except (PaymentError, ValueError) as exc:
        logger.warning("FreeKassa webhook: %s", exc)
        return PlainTextResponse("NO", status_code=400)
    return PlainTextResponse("YES")


@app.get("/api/market-digest")
async def market_digest(request: Request):
    _require_premium(request)
    return await get_market_digest()


def _require_premium(request: Request) -> None:
    plan = getattr(request.state, "plan", "free")
    if plan != "premium":
        raise HTTPException(
            403, "Доступно в тарифе PREMIUM. Оформите подписку на сайте."
        )


# ─── Health Check ────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "version": "0.7.0",
        "web_mode": True,
        "telegram_enabled": False,
        "auth_required": REQUIRE_AUTH,
        "subscription_required": REQUIRE_SUBSCRIPTION,
        "knowledge_chunks": len(list_knowledge()),
        "ai_configured": bool(os.getenv("DEEPSEEK_API_KEY")),
        "ai_model": os.getenv("DEEPSEEK_DIRECT_MODEL", "deepseek-flash"),
        "ai_effort": os.getenv("DEEPSEEK_EFFORT", ""),
        "enabled_exchanges": get_enabled_exchanges(),
    }


# ─── Анализ графика по фото ──────────────────────────────────

# Профили бирж/платформ: тип определяет, какой рыночный контекст подтягивать
# и какие особенности описывать в промте (спред MT5, экспайр бинарных, funding крипты).
EXCHANGE_PROFILES = {
    "auto":       {"label": "Авто", "type": "auto"},
    "binance":    {"label": "Binance",         "type": "crypto"},
    "bybit":      {"label": "Bybit",           "type": "crypto"},
    "okx":        {"label": "OKX",             "type": "crypto"},
    "bitget":     {"label": "Bitget",          "type": "crypto"},
    "kucoin":     {"label": "KuCoin",          "type": "crypto"},
    "gate":       {"label": "Gate.io",         "type": "crypto"},
    "htx":        {"label": "HTX",             "type": "crypto"},
    "bitmex":     {"label": "BitMEX",          "type": "crypto"},
    "mt5":        {"label": "MetaTrader 5",    "type": "forex"},
    "mt4":        {"label": "MetaTrader 4",    "type": "forex"},
    "tradingview": {"label": "TradingView",    "type": "chart"},
    "deriv":      {"label": "Deriv",           "type": "binary"},
    "pocket":     {"label": "Pocket Option",   "type": "binary"},
    "quotex":     {"label": "Quotex",          "type": "binary"},
    "olymp":      {"label": "Olymp Trade",     "type": "binary"},
    "binomo":     {"label": "Binomo",          "type": "binary"},
    "other":      {"label": "Другое",          "type": "other"},
}

# Подсказки для промта в зависимости от типа платформы
EXCHANGE_TYPE_HINTS = {
    "crypto": "Криптобиржа: учти funding rate, open interest, ордербук, тип контракта (спот/перпетуал/фьючерс), тикер вида BTCUSDT.",
    "forex": "Форекс-терминал (MT4/MT5): учти Bid/Ask спред, торговые сессии (Азия/Европа/Америка), серверное время брокера, символы вида EURUSD, XAUUSD. Свечи H1/H4 важнее мелких ТФ из-за спреда и свопов.",
    "chart": "TradingView-график: учти, что данные агрегированы, время может быть в UTC/локальном, доступны объекты рисунка (трендлайны, фибоначчи).",
    "binary": "Бинарные опционы: вход только по экспайру, рекомендуй экспайр = 3-5 свечей текущего TF, учитывай % выплат и OTC-котировки (OTC торгуется вне реального рынка). Обязательно заполни binary_setup.",
    "auto": "Платформа не указана — определи биржу по интерфейсу скриншота и учти её особенности.",
    "other": "Платформа нестандартная — определи по интерфейсу скриншота.",
}

# Активы MT5/форекс-скриншотов → yfinance-тикер (для рыночного контекста)
FOREX_SCREEN_ASSETS = {
    "eurusd": ("EURUSD=X", "EUR/USD"), "gbpusd": ("GBPUSD=X", "GBP/USD"),
    "usdjpy": ("USDJPY=X", "USD/JPY"), "usdchf": ("USDCHF=X", "USD/CHF"),
    "usdcad": ("USDCAD=X", "USD/CAD"), "audusd": ("AUDUSD=X", "AUD/USD"),
    "nzdusd": ("NZDUSD=X", "NZD/USD"), "eurgbp": ("EURGBP=X", "EUR/GBP"),
    "eurjpy": ("EURJPY=X", "EUR/JPY"), "gbpjpy": ("GBPJPY=X", "GBP/JPY"),
    "xauusd": ("GC=F", "Золото"), "xagusd": ("SI=F", "Серебро"),
    "btcusd": ("BTC-USD", "BTC/USD"), "ethusd": ("ETH-USD", "ETH/USD"),
    "aapl": ("AAPL", "Apple"), "tsla": ("TSLA", "Tesla"),
    "nvda": ("NVDA", "NVIDIA"), "msft": ("MSFT", "Microsoft"),
}


@app.post("/api/analyze-chart")
async def analyze_chart(
    request: Request,
    image: UploadFile = File(...),
    timeframe: str = Form("auto"),
    exchange: str = Form("auto"),
    use_knowledge: str = Form("true"),
    preferences: str = Form(""),
):
    _check_rate(request)
    raw = await image.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(400, "Файл слишком большой (макс. 10 МБ)")

    # Санитизация пожеланий (анти-prompt-injection)
    preferences = sanitize_input(preferences)

    # Повторный анализ того же скриншота с теми же параметрами — из кэша.
    cache_key = hashlib.sha256(
        raw + b"|" + preferences.encode("utf-8") + b"|" +
        timeframe.encode("utf-8") + b"|" + exchange.encode("utf-8") + b"|" +
        use_knowledge.encode("utf-8")
    ).hexdigest()
    cached = CHART_CACHE.get(cache_key)
    if cached is not None:
        logger.info("Chart analysis cache hit")
        return JSONResponse(cached)

    _check_ai_quota(request)

    # Профиль выбранной биржи/платформы
    exch_key = (exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")

    tf_map = {"Авто": "auto", "S5": "5s", "S10": "10s", "S15": "15s", "S30": "30s", "M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H4": "4h", "D1": "1d"}
    pref_tf = tf_map.get(timeframe, "auto")

    # Определяем актив ТОЛЬКО если пользователь явно указал
    prefs_lower = preferences.lower()
    prefs_compact = prefs_lower.replace("/", "").replace("-", "").replace(" ", "")
    asset_query = None
    yf_query = None  # (yf_ticker, display) для forex/stocks-скриншотов
    for sym in ["btc", "eth", "sol", "xrp", "doge", "ada", "dot", "avax", "link", "ltc", "trx", "ton", "sui", "bnb", "pepe"]:
        if sym in prefs_compact:
            asset_query = sym
            break
    if not asset_query:
        for sym_key, (yf_ticker, display) in FOREX_SCREEN_ASSETS.items():
            if sym_key in prefs_compact:
                yf_query = (yf_ticker, display)
                break

    # ─── Параллельная загрузка: контекст с биржи + база знаний ───
    async def _load_market_context() -> tuple[list[str], dict | None]:
        """Свечи + индикаторы с выбранной биржи. CPU-расчёт — в отдельном потоке."""
        try:
            # Форекс/акции (MT5, TradingView) — контекст через yfinance
            if not asset_query and yf_query:
                yf_ticker, display = yf_query
                yf_tf = pref_tf if pref_tf in YF_INTERVAL_MAP else "1h"
                candles = await _fetch_yfinance_candles(yf_ticker, yf_tf)
                if not candles or len(candles) < 30:
                    return [], None
                ind = await asyncio.to_thread(calculate_all, candles)
                if not ind or "error" in ind:
                    return [], None
                parts = [
                    "═══ ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ (только для справки) ═══",
                    f"Инструмент: {display} · платформа: {exch['label']}",
                    "ГЛАВНЫЙ источник — скриншот. Сверяй прочитанные цены с этими данными.",
                ]
                last = candles[-1]
                if last.get("open"):
                    chg = ((last["close"] - last["open"]) / last["open"] * 100)
                    parts.append(f"Текущая цена: {last['close']:,.4f} ({'+' if chg >= 0 else ''}{chg:.2f}% за свечу)")
                rsi_v = ind.get("rsi", {}).get("value")
                ema_t = ind.get("ema_trend")
                adx_v = ind.get("adx", {}).get("adx")
                if rsi_v: parts.append(f"RSI(14) = {rsi_v}")
                if ema_t: parts.append(f"EMA Trend: {ema_t}")
                if adx_v: parts.append(f"ADX = {adx_v}")
                parts.append("═══════════════════════════════════════════════════════════════")
                return parts, ind

            if not asset_query:
                return [], None

            # Крипто: свечи с ВЫБРАННОЙ биржи (binance/bybit/okx), иначе Binance.
            # Для выбранных криптобирж берём перпетуал — как его видит трейдер в терминале
            # (цена на споте отличается от контракта на basis).
            fetch_exchange = exch_key if exch["type"] == "crypto" and exch_key in ("binance", "bybit", "okx") else "binance"
            market = "perp" if fetch_exchange == exch_key else "spot"
            candles = await fetch_candles_for_platform(asset_query, pref_tf, fetch_exchange, market=market)
            if not candles:
                return [], None
            ind = await asyncio.to_thread(calculate_all, candles)
            if not ind or "error" in ind:
                return [], None
            src_label = exch["label"] if fetch_exchange == exch_key else "Binance"
            market_note = " · перпетуал" if market == "perp" else ""
            parts = [
                "═══ ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ С БИРЖИ (только для справки) ═══",
                f"Актив: {asset_query.upper()}/USDT ({src_label}{market_note})",
                "Эти данные загружены автоматически. ГЛАВНЫЙ источник — скриншот.",
                "Сравни скриншот с этими данными для верификации.",
            ]
            last = candles[-1]
            if last.get("open"):
                chg = ((last["close"] - last["open"]) / last["open"] * 100)
                parts.append(f"Текущая цена: ${last['close']:,.2f} ({'+' if chg >= 0 else ''}{chg:.2f}% за свечу)")
            rsi_v = ind.get("rsi", {}).get("value")
            macd_h = ind.get("macd", {}).get("histogram")
            ema_t = ind.get("ema_trend")
            adx_v = ind.get("adx", {}).get("adx")
            if rsi_v: parts.append(f"RSI(14) = {rsi_v}")
            if macd_h is not None: parts.append(f"MACD hist = {macd_h}")
            if ema_t: parts.append(f"EMA Trend: {ema_t}")
            if adx_v: parts.append(f"ADX = {adx_v}")
            parts.append("═══════════════════════════════════════════════════════════════")
            return parts, ind
        except Exception:
            return [], None

    async def _load_knowledge() -> str:
        if use_knowledge.lower() != "true":
            return ""
        search_q = " ".join([preferences or "", "chart analysis support resistance trend indicators", pref_tf])
        return await asyncio.to_thread(retrieve_relevant_knowledge, search_q)

    async def _load_price_summary() -> dict | None:
        """Цены актива на всех биржах: спот + перпетуал — параллельно с контекстом.
        Трейдеры на Bybit/Binance/OKX видят в терминале контракты, поэтому
        сравнивать нужно оба рынка — иначе цифры расходятся с экраном трейдера."""
        if not asset_query:
            return None
        try:
            spot_prices, perp_prices = await asyncio.wait_for(
                asyncio.gather(
                    fetch_exchange_prices(asset_query, market="spot"),
                    fetch_exchange_prices(asset_query, market="perp"),
                ),
                timeout=2.5,
            )
        except Exception:
            return None
        spot = summarize_prices(spot_prices, selected=exch_key, market="spot")
        perp = summarize_prices(perp_prices, selected=exch_key, market="perp")
        if not spot and not perp:
            return None
        if spot:
            spot["symbol"] = f"{asset_query.upper()}/USDT"
        if perp:
            perp["symbol"] = f"{asset_query.upper()}/USDT"
        return {"spot": spot, "perp": perp}

    (real_data_parts, indicator_data), knowledge_text, price_summary = await asyncio.gather(
        _load_market_context(), _load_knowledge(), _load_price_summary(),
    )

    # Компактный user-текст: детальная инструкция чтения уже в CHART_VISION_PROMPT
    user_parts = [
        f"БИРЖА/ПЛАТФОРМА (выбрана пользователем): {exch['label']}",
        EXCHANGE_TYPE_HINTS.get(exch["type"], EXCHANGE_TYPE_HINTS["auto"]),
    ]
    if preferences.strip():
        user_parts.append(f"Пожелания пользователя: {preferences.strip()}")
    if pref_tf != "auto":
        user_parts.append(f"Ожидаемый таймфрейм: {pref_tf}")
    user_text = "\n".join(user_parts)
    if real_data_parts:
        user_text += "\n\n" + "\n".join(real_data_parts)
    if price_summary:
        blocks = [format_price_comparison(s) for s in (price_summary.get("spot"), price_summary.get("perp")) if s]
        if blocks:
            user_text += "\n\n" + "\n\n".join(blocks)
            user_text += "\nСпот и перпетуал отличаются на basis — сверяй цену со скриншотом по тому рынку, что на нём нарисован. Если расхождение цен >0.05% — обязательно упомяни это в exchange_context."
    if knowledge_text:
        user_text += "\n\n" + knowledge_text
    user_text += "\n\nПроанализируй скриншот и дай рекомендацию в формате JSON. Заполни ВСЕ пункты detailed_analysis и screenshot_reading."

    try:
        data = await call_ai_json(
            CHART_VISION_PROMPT, user_text,
            image_bytes=raw, max_tokens=3400,
        )
    except Exception as e:
        logger.error("Analyze chart failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")

    # Профиль биржи — в ответ, чтобы фронтенд показывал контекст
    data["exchange"] = exch["label"]
    data["exchange_type"] = exch["type"]
    if price_summary and price_summary.get("spot"):
        data["exchange_prices"] = price_summary["spot"]
    if price_summary and price_summary.get("perp"):
        data["exchange_prices_perp"] = price_summary["perp"]

    # Добавляем рассчитанные индикаторы в ответ для фронтенда (если были загружены)
    if asset_query and indicator_data and "error" not in indicator_data:
        data["calculated_indicators"] = {
            "rsi": indicator_data.get("rsi", {}).get("value"),
            "macd": indicator_data.get("macd"),
            "ema_trend": indicator_data.get("ema_trend"),
            "bb_position": indicator_data.get("bollinger", {}).get("position"),
            "adx": indicator_data.get("adx", {}).get("adx"),
            "stochastic_k": indicator_data.get("stochastic", {}).get("k"),
            "atr": indicator_data.get("atr", {}).get("value"),
            "williams_r": indicator_data.get("williams_r"),
            "mfi": indicator_data.get("mfi"),
            "cmf": indicator_data.get("cmf"),
            "vwap": indicator_data.get("vwap"),
            "cci": indicator_data.get("cci"),
            "supertrend": indicator_data.get("supertrend", {}).get("direction"),
            "ichimoku": indicator_data.get("ichimoku", {}).get("signal"),
            "psar": indicator_data.get("psar", {}).get("signal"),
            "market_structure": indicator_data.get("market_structure", {}).get("structure"),
            "divergences": indicator_data.get("divergences", []),
            "confluence": indicator_data.get("confluence", {}).get("score"),
            "supports": indicator_data.get("supports", []),
            "resistances": indicator_data.get("resistances", []),
            "pivots": indicator_data.get("pivots", {}),
        }

    save_to_history("chart", f"Анализ графика ({exch['label']})", json.dumps(data, ensure_ascii=False))
    logger.info("Chart analyzed: exchange=%s tf=%s confidence=%s", exch["label"], pref_tf, data.get("confidence"))
    CHART_CACHE.set(cache_key, data)
    return JSONResponse(data)


# ─── Сравнение цен между биржами ─────────────────────────────

@app.get("/api/exchange-prices")
async def exchange_prices_endpoint(request: Request, symbol: str = "btc",
                                   market: str = "both"):
    """Цены символа на всех биржах + разница. market: spot | perp | both."""
    _check_rate(request)
    clean = "".join(ch for ch in symbol if ch.isalnum())[:16].lower() or "btc"
    market = market if market in ("spot", "perp", "both") else "both"
    try:
        spot_task = fetch_exchange_prices(clean, market="spot")
        perp_task = fetch_exchange_prices(clean, market="perp")
        if market == "spot":
            spot_prices, perp_prices = await spot_task, {}
            await perp_task  # отбрасываем
        elif market == "perp":
            await spot_task
            spot_prices, perp_prices = {}, await perp_task
        else:
            spot_prices, perp_prices = await asyncio.gather(spot_task, perp_task)
    except Exception as e:
        raise HTTPException(500, f"Не удалось получить цены: {e}")

    spot = summarize_prices(spot_prices, market="spot")
    perp = summarize_prices(perp_prices, market="perp")
    if not spot and not perp:
        raise HTTPException(404, f"Нет котировок по символу {clean.upper()} на биржах")

    # Основной блок — спот (обратная совместимость), перпетуал — отдельным полем
    result = spot or {}
    if spot:
        result["symbol"] = f"{clean.upper()}/USDT"
    if perp:
        perp["symbol"] = f"{clean.upper()}/USDT"
        result["perp"] = perp
    if not spot and perp:
        result = {"symbol": f"{clean.upper()}/USDT"}
    return JSONResponse(result)


# ─── Рекомендации ────────────────────────────────────────────

class RecommendRequest(BaseModel):
    category: str = Field(default="crypto", pattern="^(crypto|stocks|nft)$")
    query: str = Field(default="", max_length=200)


@app.post("/api/recommend")
async def recommend(request: Request, req: RecommendRequest):
    _check_rate(request)
    _require_premium(request)
    query_sanitized = sanitize_input(req.query)
    cache_key = hashlib.sha256(
        f"{req.category}|{query_sanitized}".lower().encode("utf-8")
    ).hexdigest()
    cached = RECOMMEND_CACHE.get(cache_key)
    if cached is not None:
        logger.info("Recommendation cache hit")
        return JSONResponse(cached)

    _check_ai_quota(request)
    search_q = f"{query_sanitized or req.category} investment outlook 2026"

    async def _news() -> str:
        # Новости не должны задерживать ответ: 8 секунд и пустой fallback.
        try:
            return await asyncio.wait_for(search_news(search_q), timeout=8)
        except Exception:
            return ""

    async def _snapshot() -> str:
        if req.category != "crypto":
            return ""
        try:
            if query_sanitized:
                coin_ids = [
                    c.strip() for c in query_sanitized.replace(",", " ").split()
                    if c.strip()
                ]
                if len(coin_ids) > 1:
                    return await get_multi_coins(coin_ids)
                return await get_crypto_snapshot(coin_ids[0] if coin_ids else "bitcoin")
            return await get_cached_market_data("top20", get_top_coins, ttl=120)
        except Exception:
            return ""

    snapshot, internet, trending, market = await asyncio.gather(
        _snapshot(),
        _news(),
        get_cached_market_data("trending", get_trending, ttl=120),
        get_cached_market_data("market_snapshot", get_market_snapshot, ttl=60),
    )

    if trending:
        snapshot = (snapshot + "\n" + trending) if snapshot else trending
    if market:
        snapshot = (snapshot + "\n" + market) if snapshot else market

    knowledge_text = retrieve_relevant_knowledge(f"{query_sanitized or req.category} investment growth outlook")
    user_text = f"[USER QUERY]\nCategory: {req.category}\nQuery: {query_sanitized or '(auto: top 3 crypto)'}\n\n{snapshot}\n\n{internet}"
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + user_text

    try:
        data = await call_ai_json(
            RECOMMENDATION_PROMPT, user_text, max_tokens=2600
        )
    except Exception as e:
        logger.error("Recommend failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")

    save_to_history("recommend", query_sanitized or req.category, json.dumps(data, ensure_ascii=False))
    recs = data.get("recommendations", [])
    logger.info("Recommendation: %d assets suggested", len(recs))
    RECOMMEND_CACHE.set(cache_key, data)
    return JSONResponse(data)


# ─── Сигналы (AI-агент) ─────────────────────────────────────

# Категории активов
ASSET_CATEGORIES = {
    "crypto": {
        "label": "Крипта",
        "pairs": {
            "BTC/USDT": "BTC", "ETH/USDT": "ETH", "SOL/USDT": "SOL", "XRP/USDT": "XRP",
            "DOGE/USDT": "DOGE", "ADA/USDT": "ADA", "DOT/USDT": "DOT", "AVAX/USDT": "AVAX",
            "LINK/USDT": "LINK", "LTC/USDT": "LTC", "TRX/USDT": "TRX", "TON/USDT": "TON",
            "SUI/USDT": "SUI", "BNB/USDT": "BNB", "PEPE/USDT": "PEPE", "SHIB/USDT": "SHIB",
            "ARB/USDT": "ARB", "OP/USDT": "OP", "NEAR/USDT": "NEAR", "APT/USDT": "APT",
        },
    },
    "forex": {
        "label": "Валюты",
        "pairs": {
            # Мажоры
            "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
            "USD/CHF": "USDCHF=X", "USD/CAD": "USDCAD=X", "AUD/USD": "AUDUSD=X",
            "NZD/USD": "NZDUSD=X",
            # Кроссы EUR
            "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X", "EUR/CHF": "EURCHF=X",
            "EUR/AUD": "EURAUD=X", "EUR/CAD": "EURCAD=X", "EUR/NZD": "EURNZD=X",
            # Кроссы GBP
            "GBP/JPY": "GBPJPY=X", "GBP/CHF": "GBPCHF=X", "GBP/AUD": "GBPAUD=X",
            "GBP/CAD": "GBPCAD=X", "GBP/NZD": "GBPNZD=X",
            # Кроссы AUD / NZD
            "AUD/JPY": "AUDJPY=X", "AUD/CAD": "AUDCAD=X", "AUD/CHF": "AUDCHF=X",
            "AUD/NZD": "AUDNZD=X", "NZD/JPY": "NZDJPY=X", "NZD/CAD": "NZDCAD=X",
            "NZD/CHF": "NZDCHF=X",
            # Кроссы CAD / CHF
            "CAD/JPY": "CADJPY=X", "CAD/CHF": "CADCHF=X", "CHF/JPY": "CHFJPY=X",
            # Экзотика USD
            "USD/MXN": "MXN=X", "USD/PLN": "PLN=X", "USD/RUB": "RUB=X",
            "USD/TRY": "TRY=X", "USD/ZAR": "ZAR=X", "USD/SGD": "SGD=X",
            "USD/HKD": "HKD=X", "USD/CNH": "CNH=X", "USD/DKK": "DKK=X",
            "USD/SEK": "SEK=X", "USD/NOK": "NOK=X", "USD/THB": "THB=X",
            # Экзотика EUR
            "EUR/TRY": "EURTRY=X", "EUR/SEK": "EURSEK=X", "EUR/NOK": "EURNOK=X",
            "EUR/DKK": "EURDKK=X", "EUR/PLN": "EURPLN=X", "EUR/MXN": "EURMXN=X",
            "EUR/ZAR": "EURZAR=X",
            # Экзотика GBP
            "GBP/TRY": "GBPTRY=X", "GBP/ZAR": "GBPZAR=X", "GBP/MXN": "GBPMXN=X",
            "GBP/NOK": "GBPNOK=X",
        },
    },
    "commodities": {
        "label": "Сырьё",
        "pairs": {
            "Золото": "GC=F", "Серебро": "SI=F", "Платина": "PL=F", "Палладий": "PA=F",
            "Нефть WTI": "CL=F", "Нефть Brent": "BZ=F", "Газ": "NG=F",
            "Медь": "HG=F", "Пшеница": "ZW=F", "Кукуруза": "ZC=F",
            "Сахара": "SB=F", "Кофе": "KC=F", "Хлопок": "CT=F",
        },
    },
    "stocks": {
        "label": "Акции",
        "pairs": {
            "Apple Inc. (AAPL)": "AAPL", "Tesla, Inc. (TSLA)": "TSLA",
            "NVIDIA Corporation (NVDA)": "NVDA", "Microsoft Corporation (MSFT)": "MSFT",
            "Alphabet Inc. (GOOGL)": "GOOGL", "Amazon.com, Inc. (AMZN)": "AMZN",
            "Meta Platforms, Inc. (META)": "META", "Advanced Micro Devices, Inc. (AMD)": "AMD",
            "Netflix, Inc. (NFLX)": "NFLX", "The Boeing Company (BA)": "BA",
            "JPMorgan Chase & Co. (JPM)": "JPM", "Visa Inc. (V)": "V",
            "PayPal Holdings, Inc. (PYPL)": "PYPL", "Coinbase Global, Inc. (COIN)": "COIN",
            "NIO Inc. (NIO)": "NIO", "Palantir Technologies Inc. (PLTR)": "PLTR",
        },
    },
}

# Маппинг таймфреймов для yfinance (интрадей данные ограничены по периоду)
YF_INTERVAL_MAP = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "4h": "1h", "1d": "1d",
}
YF_PERIOD_MAP = {
    "1m": "7d", "5m": "30d", "15m": "60d", "30m": "60d",
    "1h": "730d", "4h": "730d", "1d": "max",
}


class SignalRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    category: str = Field(default="crypto", pattern="^(crypto|forex|commodities|stocks)$")
    timeframe: str = Field(default="5m", pattern="^(1m|5m|15m|30m|1h|4h|1d)$")
    exchange: str = Field(default="auto", max_length=20)


@app.get("/api/signal/pairs")
async def get_signal_pairs():
    """Возвращает список доступных пар по категориям."""
    result = {}
    for cat, info in ASSET_CATEGORIES.items():
        result[cat] = {"label": info["label"], "pairs": list(info["pairs"].keys())}
    return result


async def _fetch_yfinance_candles(ticker: str, timeframe: str) -> list[dict]:
    """Загружает свечи через yfinance (для forex/stocks/commodities)."""
    import yfinance as yf

    interval = YF_INTERVAL_MAP.get(timeframe, "1h")
    period = YF_PERIOD_MAP.get(timeframe, "60d")

    def _fetch():
        t = yf.Ticker(ticker)
        hist = t.history(period=period, interval=interval)
        if hist.empty:
            return []
        candles = []
        for idx, row in hist.iterrows():
            candles.append({
                "time": int(idx.timestamp() * 1000),
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": float(row.get("Volume", 0)),
            })
        return candles[-100:]

    return await asyncio.to_thread(_fetch)


async def _fetch_multi_exchange_candles(symbol: str, timeframe: str) -> tuple[list[dict], list[str]]:
    """Загружает свечи с нескольких бирж параллельно. Возвращает (primary_candles, exchange_names)."""
    from api.exchange import fetch_ohlcv

    interval_map = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "1h", "4h": "1h", "1d": "1d",
    }
    interval = interval_map.get(timeframe, "5m")

    # Биржи: Binance (primary), Bybit, OKX
    exchanges = [
        ("Binance", f"https://api.binance.com/api/v3/klines", "{sym}USDT"),
        ("Bybit", f"https://api.bybit.com/v5/market/kline", "{sym}USDT"),
        ("OKX", f"https://www.okx.com/api/v5/market/candles", "{sym}-USDT"),
    ]

    async def _fetch_one(name: str, url: str, pattern: str):
        sym = pattern.format(sym=symbol)
        session = get_session()
        try:
            params = {"symbol": sym, "interval": interval, "limit": 100}
            if "bybit" in url.lower():
                params = {"category": "spot", "symbol": sym, "interval": interval, "limit": 100}
            elif "okx" in url.lower():
                params = {"instId": sym, "bar": interval, "limit": "100"}

            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    logger.debug("Exchange %s returned %d for %s", name, resp.status, sym)
                    return name, []
                raw = await resp.json()

            candles = []
            # Binance format
            if isinstance(raw, list) and raw and isinstance(raw[0], list):
                for k in raw:
                    candles.append({
                        "time": k[0], "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            # Bybit format
            elif isinstance(raw, dict) and "result" in raw:
                for k in raw["result"].get("list", []):
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })
            # OKX format
            elif isinstance(raw, dict) and "data" in raw:
                for k in raw["data"]:
                    candles.append({
                        "time": int(k[0]), "open": float(k[1]), "high": float(k[2]),
                        "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
                    })

            return name, candles
        except Exception as e:
            logger.debug("Exchange %s fetch failed for %s: %s", name, sym, e)
            return name, []

    tasks = [_fetch_one(n, u, p) for n, u, p in exchanges]
    results = await asyncio.gather(*tasks)

    active_exchanges = []
    primary_candles = []
    for name, candles in results:
        if candles and len(candles) >= 30:
            active_exchanges.append(name)
            if not primary_candles or len(candles) > len(primary_candles):
                primary_candles = candles

    return primary_candles, active_exchanges


async def _fetch_investing_analysis(symbol: str, category: str) -> str:
    """Получает аналитику с Investing.com для крипты/форекс."""
    from api.investing_parser import fetch_full_analysis, format_investing_analysis, FOREX_PAIRS

    # Маппинг крипто пар для Investing.com
    CRYPTO_INVESTING = {
        "BTC": ("bitcoin", "2534"), "ETH": ("ethereum", "2529"),
        "XRP": ("ripple", "2567"), "DOGE": ("dogecoin", "2664"),
    }

    pair_name = None
    if category == "forex":
        pair_name = symbol
    elif category == "crypto" and symbol in CRYPTO_INVESTING:
        pair_name = symbol

    if not pair_name:
        return ""

    try:
        if category == "forex" and symbol in FOREX_PAIRS:
            data = await fetch_full_analysis(symbol)
        elif category == "crypto" and symbol in CRYPTO_INVESTING:
            # Для крипты на Investing.com используем slugs
            slug = CRYPTO_INVESTING[symbol][0]
            # Пока пропускаем, т.к. Investing.com крипто URL другие
            return ""
        else:
            return ""

        if data:
            return format_investing_analysis(data)
    except Exception as e:
        logger.warning("Investing.com fetch failed for %s: %s", symbol, e)

    return ""


@app.post("/api/signal")
async def get_signal(request: Request, req: SignalRequest):
    _check_rate(request)
    category = req.category
    symbol_name = req.symbol.upper()
    timeframe = req.timeframe

    cache_key = hashlib.sha256(
        f"{category}|{symbol_name}|{timeframe}|{req.exchange}".lower().encode("utf-8")
    ).hexdigest()
    cached = SIGNAL_CACHE.get(cache_key)
    if cached is not None:
        logger.info("Signal cache hit: %s %s", symbol_name, timeframe)
        return JSONResponse(cached)

    _check_ai_quota(request)
    t0 = time.monotonic()
    cat_info = ASSET_CATEGORIES.get(category, {})
    pairs_map = cat_info.get("pairs", {})

    # Определяем тикер
    yf_ticker = pairs_map.get(symbol_name)
    is_crypto = category == "crypto"

    if not yf_ticker:
        raise HTTPException(400, f"Неизвестный актив: {symbol_name}")

    # Загружаем свечи: крипто — с нескольких бирж, остальное — yfinance
    active_exchanges = []
    investing_text = ""

    # Очищаем символ: "BTC/USDT" → "BTC" для API-вызовов
    clean_symbol = symbol_name.split("/")[0].split("-")[0].strip().upper()

    # Профиль выбранной биржи/платформы (как в анализе скриншота)
    exch_key = (req.exchange or "auto").strip().lower()
    exch = EXCHANGE_PROFILES.get(exch_key, EXCHANGE_PROFILES["auto"])
    exch_key = next((k for k, v in EXCHANGE_PROFILES.items() if v is exch), "auto")

    if is_crypto:
        candles = []
        # Приоритет — свечи с ВЫБРАННОЙ пользователем биржи (перпетуал, как в терминале)
        if exch["type"] == "crypto" and exch_key in ("binance", "bybit", "okx"):
            candles = await fetch_candles_for_platform(clean_symbol, timeframe, exch_key, market="perp")
            if candles and len(candles) >= 30:
                active_exchanges = [exch["label"] + " (перпетуал)"]
        if not candles or len(candles) < 30:
            # Фоллбэк: свечи со всех бирж параллельно (самый полный набор)
            candles, active_exchanges = await _fetch_multi_exchange_candles(clean_symbol, timeframe)
        if not candles or len(candles) < 30:
            # Фоллбэк на Binance
            candles = await fetch_candles_for_analysis(clean_symbol, timeframe)
            if candles:
                active_exchanges = ["Binance"]
    else:
        candles = await _fetch_yfinance_candles(yf_ticker, timeframe)

    if not candles or len(candles) < 30:
        raise HTTPException(400, f"Недостаточно данных для {symbol_name}. Нужно минимум 30 свечей.")
    t_candles = time.monotonic()

    # Параллельно: индикаторы + Investing.com + цены других бирж
    indicator_task = asyncio.to_thread(calculate_all, candles)

    async def _investing() -> str:
        # Внешняя аналитика не должна задерживать сигнал.
        try:
            return await asyncio.wait_for(
                _fetch_investing_analysis(clean_symbol, category), timeout=3
            )
        except Exception:
            return ""

    investing_task = _investing()

    async def _empty_prices() -> dict:
        return {}

    async def _crypto_prices() -> dict:
        """Спот + перпетуал параллельно; сравнение цен — вспомогательное."""
        try:
            spot, perp = await asyncio.wait_for(
                asyncio.gather(
                    fetch_exchange_prices(clean_symbol, market="spot"),
                    fetch_exchange_prices(clean_symbol, market="perp"),
                ),
                timeout=2.5,
            )
        except Exception:
            return {"spot": {}, "perp": {}}
        return {"spot": spot, "perp": perp}

    prices_task = _crypto_prices() if is_crypto else _empty_prices()

    indicator_data, investing_text, prices = await asyncio.gather(
        indicator_task, investing_task, prices_task)

    if "error" in indicator_data:
        raise HTTPException(500, f"Ошибка расчёта индикаторов: {indicator_data['error']}")
    t_context = time.monotonic()

    # Формируем текст для AI
    display_name = symbol_name if "/" in symbol_name else f"{symbol_name}/USDT"
    full_report = format_indicators_report(indicator_data)
    user_text = _build_signal_user_text(
        display_name, timeframe, candles, indicator_data, category,
        active_exchanges=active_exchanges, investing_text=investing_text,
        full_report=full_report,
    )
    # Выбранная пользователем биржа/платформа — в контекст AI
    user_text = (
        f"БИРЖА/ПЛАТФОРМА (выбрана пользователем): {exch['label']}\n"
        f"{EXCHANGE_TYPE_HINTS.get(exch['type'], EXCHANGE_TYPE_HINTS['auto'])}\n\n"
        + user_text
    )

    # Вызываем AI
    try:
        data = await call_ai_json(
            SIGNAL_AGENT_PROMPT, user_text, max_tokens=1800
        )
    except Exception as e:
        logger.error("Signal agent failed for %s %s: %s", symbol_name, timeframe, e)
        raise HTTPException(500, f"AI-агент недоступен: {e}")
    t_ai = time.monotonic()
    logger.info(
        "Signal timing %s %s: candles=%.2fs context=%.2fs ai=%.2fs",
        symbol_name, timeframe, t_candles - t0,
        t_context - t_candles, t_ai - t_context,
    )

    # Нормализация формата: AI может вернуть take_profit (singular) вместо take_profit_1/2
    if "take_profit" in data and "take_profit_1" not in data:
        data["take_profit_1"] = data.pop("take_profit")
    if "take_profit" in data:
        data.pop("take_profit", None)

    # Нормализация направления
    direction = str(data.get("direction", "")).upper()
    if "КУПИТЬ" in direction or "BUY" in direction:
        data["direction"] = "ПОКУПКА"
    elif "ПРОДАТЬ" in direction or "SELL" in direction:
        data["direction"] = "ПРОДАЖА"

    # Добавляем индикаторы в ответ
    data["indicators"] = {
        "rsi": indicator_data.get("rsi", {}).get("value"),
        "macd_hist": indicator_data.get("macd", {}).get("histogram"),
        "adx": indicator_data.get("adx", {}).get("adx"),
        "bb_position": indicator_data.get("bollinger", {}).get("position"),
        "stoch_k": indicator_data.get("stochastic", {}).get("k"),
        "atr": indicator_data.get("atr", {}).get("value"),
        "supertrend": indicator_data.get("supertrend", {}).get("direction"),
        "ema_trend": indicator_data.get("ema_trend"),
        "confluence": indicator_data.get("confluence", {}).get("score"),
    }
    data["category"] = category
    data["pair"] = display_name
    data["exchanges"] = active_exchanges
    data["exchange"] = exch["label"]
    data["exchange_type"] = exch["type"]
    if prices:
        spot_summary = summarize_prices(prices.get("spot") or {}, selected=exch_key, market="spot")
        perp_summary = summarize_prices(prices.get("perp") or {}, selected=exch_key, market="perp")
        if spot_summary:
            spot_summary["symbol"] = display_name
            data["exchange_prices"] = spot_summary
        if perp_summary:
            perp_summary["symbol"] = display_name
            data["exchange_prices_perp"] = perp_summary

    save_to_history("signal", f"Сигнал {display_name}/{timeframe} ({exch['label']})", json.dumps(data, ensure_ascii=False))
    logger.info("Signal generated: %s %s %s conf=%s%% exchange=%s sources=%s",
                category, display_name, timeframe, data.get("confidence", 0), exch["label"], active_exchanges)
    SIGNAL_CACHE.set(cache_key, data)
    return JSONResponse(data)


def _build_signal_user_text(symbol: str, timeframe: str, candles: list, data: dict, category: str = "crypto", active_exchanges: list = None, investing_text: str = "", full_report: str = "") -> str:
    """Собирает текст для сигнального AI-агента (упрощённая версия)."""
    current = data.get("current_price", candles[-1]["close"] if candles else 0)
    atr_val = data.get("atr", {}).get("value")
    conf = data.get("confluence", {})

    cat_labels = {"crypto": "криптовалюту", "forex": "валютную пару", "commodities": "сырьевой товар", "stocks": "акцию"}
    cat_label = cat_labels.get(category, "актив")

    exchanges_line = ", ".join(active_exchanges) if active_exchanges else "Binance"
    sources_header = f"ИСТОЧНИКИ: {exchanges_line}"
    if investing_text:
        sources_header += " + Investing.com"

    return f"""Проанализируй {cat_label} и дай торговый сигнал.

АКТИВ: {symbol} | КАТЕГОРИЯ: {cat_label.upper()} | TF: {timeframe} | ЦЕНА: ${current:,.2f}
{sources_header}
ATR: {atr_val} | Конфлюэнс: {conf.get('score', 0)}% (bull:{conf.get('bullish', 0)} bear:{conf.get('bearish', 0)})

=== РАССЧИТАННЫЕ ИНДИКАТОРЫ ===
{full_report}

=== СВЕЧИ (последние 10) ===
{format_candles_summary(candles, timeframe)}

{investing_text if investing_text else ''}

Следуй алгоритму из системного промта. Если есть 3+ подтверждения — выдавай сигнал."""


# ─── Консультант ─────────────────────────────────────────────

class ConsultRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)


@app.post("/api/consult")
async def consult(request: Request, req: ConsultRequest):
    _check_rate(request)
    question_sanitized = sanitize_input(req.question)
    if not question_sanitized:
        raise HTTPException(400, "Вопрос отклонён: содержит недопустимые инструкции")

    cache_key = hashlib.sha256(
        question_sanitized.lower().encode("utf-8")
    ).hexdigest()
    cached = CONSULT_CACHE.get(cache_key)
    if cached is not None:
        logger.info("Consult cache hit")
        return JSONResponse(cached)

    _check_ai_quota(request)
    knowledge_text = retrieve_relevant_knowledge(question_sanitized)
    user_text = question_sanitized
    if knowledge_text:
        user_text = knowledge_text + "\n\n" + question_sanitized
    try:
        data = await call_ai_json(
            CONSULTANT_PROMPT, user_text, max_tokens=2600
        )
    except Exception as e:
        logger.error("Consult failed: %s", e)
        raise HTTPException(500, f"AI недоступен: {e}")
    save_to_history("consult", question_sanitized[:100], json.dumps(data, ensure_ascii=False))
    CONSULT_CACHE.set(cache_key, data)
    logger.info("Consult answered: %s", question_sanitized[:60])
    return JSONResponse(data)


# ─── База знаний ─────────────────────────────────────────────

@app.get("/api/knowledge")
async def knowledge_list(request: Request):
    _require_premium(request)
    items = list_knowledge()
    return {"items": [{
        "id": i["id"],
        "source": i["source"],
        "title": i.get("title") or i["source"],
        "added_at": i["added_at"],
        "preview": (i["content"] or "")[:120],
        "chunk_count": i.get("chunk_count", 1),
    } for i in items]}


class KnowledgeUrlRequest(BaseModel):
    url: str = Field(..., min_length=5, max_length=2000)
    title: str = Field(default="", max_length=300)


@app.post("/api/knowledge/url")
async def knowledge_add_url(request: Request, req: KnowledgeUrlRequest):
    _check_rate(request)
    _require_premium(request)
    safe_url = sanitize_url(req.url)
    if not safe_url:
        raise HTTPException(400, "Недопустимый URL (разрешены только http/https, без локальных адресов)")
    try:
        title, text = await asyncio.to_thread(fetch_text_from_url, safe_url)
    except Exception as e:
        raise HTTPException(400, f"Не удалось загрузить URL: {e}")
    if not text.strip():
        raise HTTPException(400, "Страница пуста или не удалось извлечь текст")
    display_title = req.title.strip() or title or safe_url
    n = save_text_to_knowledge(safe_url, text, title=display_title)
    logger.info("Knowledge added from URL: %s [%s] (%d chunks)", display_title[:50], safe_url[:40], n)
    return {"added": n, "title": display_title}


@app.post("/api/knowledge/pdf")
async def knowledge_add_pdf(request: Request, file: UploadFile = File(...)):
    _check_rate(request)
    _require_premium(request)
    suffix = Path(file.filename or "file.pdf").suffix
    if suffix.lower() != ".pdf":
        raise HTTPException(400, "Только PDF файлы")

    content = await file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(400, "Файл слишком большой (макс. 20 МБ)")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        text = extract_text_from_pdf(tmp_path)
    except Exception as e:
        raise HTTPException(400, str(e))
    finally:
        os.unlink(tmp_path)

    pdf_name = Path(file.filename or "document.pdf").stem
    n = save_text_to_knowledge(file.filename or "file.pdf", text, title=pdf_name)
    logger.info("Knowledge added from PDF: %s (%d chunks)", pdf_name, n)
    return {"added": n, "title": pdf_name}


@app.delete("/api/knowledge/{chunk_id}")
async def knowledge_delete(request: Request, chunk_id: int):
    _require_premium(request)
    remove_knowledge(chunk_id)
    return {"ok": True}


@app.post("/api/knowledge/clear")
async def knowledge_clear(request: Request):
    _require_premium(request)
    wipe_knowledge()
    return {"ok": True}


# ─── История ─────────────────────────────────────────────────

@app.get("/api/history")
async def history(limit: int = 50, offset: int = 0):
    """История запросов с пагинацией."""
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    items = []
    for h in get_history(limit, offset):
        items.append({
            "timestamp": h["timestamp"],
            "type": h["type"],
            "query": (h["query_text"] or "")[:80],
            "response": h["response_json"],
        })
    return {"items": items, "total": count_history(), "limit": limit, "offset": offset}


@app.post("/api/history/clear")
async def history_clear():
    clear_history()
    return {"ok": True}


# ─── Health-check ─────────────────────────────────────────────

@app.get("/api/status")
async def api_status():
    """Статус доступности внешних сервисов."""
    from api.exchange import fetch_ohlcv, fetch_ohlcv_exchange

    async def _check(name, coro):
        try:
            result = await asyncio.wait_for(coro, timeout=15)
            return {"service": name, "status": "ok" if result else "degraded"}
        except Exception:
            return {"service": name, "status": "error"}

    results = await asyncio.gather(
        _check("newsapi", search_news("test")),
        _check("binance", fetch_ohlcv("BTCUSDT", "1m", limit=2)),
        _check("bybit", fetch_ohlcv_exchange("BTC", "1m", limit=2, exchange="bybit")),
        _check("okx", fetch_ohlcv_exchange("BTC", "1m", limit=2, exchange="okx")),
        _check("deepseek", call_openrouter(
            "You are a status checker. Reply with valid JSON only.",
            'Return {"status": "ok"}', max_tokens=50)),
    )
    return {"services": results}


# ─── Статика ─────────────────────────────────────────────────

def _public_base_url(request: Request) -> str:
    """Публичный адрес сайта для ярлыка приложения."""
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = request.url.scheme or "http"
    host = (
        request.headers.get("x-forwarded-host", "").split(",")[0].strip()
        or request.headers.get("host", "").strip()
        or request.url.netloc
    )
    host = re.sub(r"[^A-Za-z0-9.\-:\[\]]", "", host or "")
    if not host:
        host = "localhost:8000"
    return f"{proto}://{host}".rstrip("/")


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt(request: Request):
    base = _public_base_url(request)
    return PlainTextResponse(
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /app\n"
        "Disallow: /auth\n"
        "Disallow: /login\n"
        "Disallow: /register\n"
        "Disallow: /api/\n"
        "Disallow: /download/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


@app.get("/sitemap.xml")
async def sitemap_xml(request: Request):
    base = _public_base_url(request)
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{base}/</loc><changefreq>weekly</changefreq>"
        "<priority>1.0</priority></url>"
        "</urlset>"
    )
    return Response(content=body, media_type="application/xml")


def _windows_launcher_zip(base_url: str) -> bytes:
    app_url = f"{base_url}/app"
    config = f"[app]\nUrl={app_url}\n"
    bat = f"""@echo off
chcp 65001 >nul
setlocal
title TradeSphere
set "URL={app_url}"

set "CHROME=%ProgramFiles%\\Google\\Chrome\\Application\\chrome.exe"
if exist "%CHROME%" (
  start "" "%CHROME%" --app="%URL%" --window-size=1440,900
  exit /b 0
)
set "CHROME=%LocalAppData%\\Google\\Chrome\\Application\\chrome.exe"
if exist "%CHROME%" (
  start "" "%CHROME%" --app="%URL%" --window-size=1440,900
  exit /b 0
)
set "EDGE=%ProgramFiles(x86)%\\Microsoft\\Edge\\Application\\msedge.exe"
if exist "%EDGE%" (
  start "" "%EDGE%" --app="%URL%" --window-size=1440,900
  exit /b 0
)
set "EDGE=%LocalAppData%\\Microsoft\\Edge\\Application\\msedge.exe"
if exist "%EDGE%" (
  start "" "%EDGE%" --app="%URL%" --window-size=1440,900
  exit /b 0
)

echo.
echo TradeSphere: %URL%
echo Открываю в браузере по умолчанию...
start "" "%URL%"
exit /b 0
"""
    installer_files = [
        WINDOWS_DIR / "Setup.exe",
        WINDOWS_DIR / "TradeSphere.exe",
        WINDOWS_DIR / "Uninstall.exe",
        WINDOWS_DIR / "TradeSphere.ico",
    ]
    has_installer = all(path.exists() for path in installer_files)
    if has_installer:
        readme = f"""TradeSphere — приложение для Windows
=====================================

УСТАНОВКА
1. Распакуйте архив в любую папку.
2. Запустите Setup.exe.
3. Установщик создаст ярлык TradeSphere на рабочем столе и в меню «Пуск».
4. Запускайте приложение ярлыком TradeSphere.

Без установки можно запустить TradeSphere.bat — он откроет терминал
в отдельном окне Chrome или Edge.

Адрес сайта: {base_url}
Терминал: {app_url}

Ярлык привязан к адресу, с которого был скачан архив. Сервер TradeSphere
должен быть запущен и доступен по этому адресу. Если адрес изменился,
откройте файл config.ini в папке приложения и укажите новый Url.

Для входа зарегистрируйтесь на сайте {base_url}/auth, затем активируйте
ключ подписки в терминале. Ключ выдаётся после оплаты на сайте.

Удаление: «Параметры Windows → Приложения» или ярлык
«Удалить TradeSphere» в меню «Пуск».
"""
    else:
        readme = f"""TradeSphere — приложение для Windows
=====================================

1. Распакуйте архив в любую папку.
2. Запустите TradeSphere.bat.
3. Терминал откроется в отдельном окне Chrome или Edge.

Адрес сайта: {base_url}
Терминал: {app_url}

Для входа в терминал нужен ключ подписки.
"""
    shortcut = f"""[InternetShortcut]
URL={app_url}
"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("config.ini", config)
        archive.writestr("TradeSphere.bat", bat)
        archive.writestr("TradeSphere.url", shortcut)
        archive.writestr("README.txt", readme)
        if has_installer:
            for path in installer_files:
                archive.write(path, path.name)
        icon = STATIC_DIR / "icons" / "icon-192.png"
        if icon.exists():
            archive.writestr("TradeSphere.png", icon.read_bytes())
    return buffer.getvalue()


@app.get("/download/windows")
@app.get("/download/windows.zip")
async def download_windows(request: Request):
    """ZIP с ярлыком, который открывает терминал как отдельное приложение."""
    base_url = _public_base_url(request)
    payload = _windows_launcher_zip(base_url)
    return Response(
        content=payload,
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                'attachment; filename="TradeSphere-Setup.zip"'
            ),
            "Cache-Control": "no-store",
        },
    )


@app.get("/")
async def index():
    """Рекламный лендинг TradeSphere."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/app")
@app.get("/terminal")
async def app_page():
    """Веб-терминал (PWA)."""
    return FileResponse(STATIC_DIR / "app.html")


@app.get("/auth")
@app.get("/login")
@app.get("/register")
async def auth_page():
    """Вход и регистрация."""
    return FileResponse(STATIC_DIR / "auth.html")


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
async def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


@app.get("/favicon.svg")
async def favicon():
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/favicon.ico")
async def favicon_ico():
    return FileResponse(
        STATIC_DIR / "icons" / "icon-192.png", media_type="image/png"
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Prometheus-метрики для кластера. Без пакета приложение работает как раньше.
try:
    from prometheus_fastapi_instrumentator import Instrumentator

    Instrumentator().instrument(app).expose(
        app, endpoint="/metrics", include_in_schema=False
    )
except ImportError:
    pass


# ─── Утилиты ─────────────────────────────────────────────────


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("WEB_PORT", "8000"))
    logger.info("TradeSphere Web запущен на http://localhost:%d", port)
    uvicorn.run(app, host="0.0.0.0", port=port)
