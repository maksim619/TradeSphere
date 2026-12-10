# ═══════════════════════════════════════════════════════════════
# TradeSphere — Telegram-бот-лаунчер (автономный процесс)
# Роль: статус программы, запуск кнопкой, ОТКРЫТИЕ В ТЕЛЕФОНЕ.
# URL для кнопки: APP_URL (.env) → авто-туннель Cloudflare → локальный.
# Запуск: python telegram_bot.py (или start_bot.bat)
# ═══════════════════════════════════════════════════════════════

import asyncio
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from html import escape
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

load_dotenv()

from telegram import (
    BotCommand, CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, Update, WebAppInfo,
)
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application, ApplicationBuilder, ApplicationHandlerStop,
    CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler,
    PreCheckoutQueryHandler, TypeHandler, filters,
)

from telegram_auth import (
    accept_risk, activate_payment, build_init_data, get_bot_user,
    get_bot_username, get_market_digest_enabled, get_referral_stats,
    get_user_plan, has_risk_acceptance, list_market_digest_users,
    record_payment, register_referral, set_market_digest,
    upsert_user as upsert_tg_user,
)
from payments import PLAN_NAMES, PRICES, stars_price

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_PORT = os.getenv("WEB_PORT", "8000")
INTERNAL_API_URL = os.getenv("INTERNAL_API_URL", "").rstrip("/")
EXTERNAL_APP = os.getenv("EXTERNAL_APP", "false").lower() in (
    "1", "true", "yes", "on",
)
TELEGRAM_ENABLED = os.getenv("TELEGRAM_ENABLED", "false").lower() in (
    "1", "true", "yes", "on",
)
START_TS = time.time()


def _api_base() -> str:
    return INTERNAL_API_URL or f"http://127.0.0.1:{WEB_PORT}"
TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}


def get_bot_token() -> str:
    """Токен из .env."""
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def get_chat_id() -> int | str | None:
    """Chat ID, который бот запомнил после /start."""
    return load_chat_id()

logger = logging.getLogger("tradesphere.telegram")

LAUNCH_TIMEOUT = 90       # секунд на старт веб-сервера
TUNNEL_TIMEOUT = 30       # секунд на поднятие туннеля Cloudflare
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)

# Кэш туннеля: {"url": str|None, "proc": Popen|None, "busy": bool}
_tunnel: dict = {"url": None, "proc": None, "busy": False}

SSH_URL_RE = re.compile(r"https://[a-zA-Z0-9.\-]+\.[a-z]{2,}")


def extract_ssh_url(line: bytes | str) -> str | None:
    """Первый https-адрес из вывода localhost.run (строка вида
    'xxxx tunneled with tls termination, https://xxxx.lhr.life')."""
    text = line.decode("utf-8", "replace") if isinstance(line, bytes) else line
    m = SSH_URL_RE.search(text)
    return m.group(0) if m else None


def resolve_app_url(configured: str, port: str = "8000") -> str:
    """APP_URL из .env, иначе локальный адрес (127.0.0.1 — без IPv6-отказов)."""
    url = (configured or "").strip()
    return url or f"http://127.0.0.1:{port}"


def pick_url(env_url: str, tunnel_url: str | None, port: str = "8000") -> tuple[str, str]:
    """Приоритет адреса программы: APP_URL → авто-туннель → локальный.
    Возвращает (url, mode), mode ∈ {'env', 'tunnel', 'local'}."""
    if (env_url or "").strip():
        return env_url.strip(), "env"
    if tunnel_url:
        return tunnel_url, "tunnel"
    return f"http://127.0.0.1:{port}", "local"


def is_public_url(url: str) -> bool:
    """Публичный адрес → URL-кнопка (открывается в телефоне).
    Локальный → callback-кнопка (Telegram запрещает localhost в url)."""
    low = (url or "").lower().strip()
    return not low.startswith((
        "http://localhost", "http://127.0.0.1", "http://[::1]", "http://0.0.0.0",
    ))


def _esc(value) -> str:
    return escape(str(value or ""), quote=False)


def _fmt_price(value) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"${num:,.6f}" if abs(num) < 1 else f"${num:,.2f}"


def _app_tab_url(app_url: str, tab: str) -> str:
    sep = "&" if "?" in app_url else "?"
    return f"{app_url}{sep}tab={tab}"


def _tab_button(label: str, app_url: str, tab: str) -> InlineKeyboardButton:
    if app_url.startswith("https://") and is_public_url(app_url):
        return InlineKeyboardButton(
            label, web_app=WebAppInfo(url=_app_tab_url(app_url, tab))
        )
    if is_public_url(app_url):
        return InlineKeyboardButton(label, url=_app_tab_url(app_url, tab))
    return InlineKeyboardButton(label, callback_data="open")


def _quick_rows(app_url: str) -> list[list[InlineKeyboardButton]]:
    if not (app_url.startswith("https://") and is_public_url(app_url)):
        return []
    return [
        [
            _tab_button("📈 Анализ", app_url, "chart"),
            _tab_button("⚡ Сигналы", app_url, "signals"),
        ],
        [
            _tab_button("💱 Сравнение", app_url, "compare"),
            _tab_button("🎓 Консультант", app_url, "consult"),
        ],
        [
            _tab_button("🏦 Биржи", app_url, "settings"),
            InlineKeyboardButton("🔄 Обновить", callback_data="refresh"),
        ],
    ]


async def _active_app_url() -> str:
    """Актуальный адрес: APP_URL → живой туннель → localhost."""
    url, _ = await resolve_url()
    return url


def _user_payload(update: Update) -> tuple[int, str, str] | None:
    user = update.effective_user
    if not user:
        return None
    return user.id, user.username or "", user.first_name or ""


async def _local_api_for_user(
    method: str,
    path: str,
    user_id: int,
    username: str = "",
    first_name: str = "",
    *,
    params: dict | None = None,
    json: dict | None = None,
    data: dict | None = None,
    files: dict | None = None,
    timeout: float = 20.0,
) -> dict:
    init_data = build_init_data(user_id, username, first_name)
    if not init_data:
        return {"_error": "TELEGRAM_BOT_TOKEN не задан"}
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.request(
                method,
                f"{_api_base()}{path}",
                headers={"X-Telegram-Init-Data": init_data},
                params=params,
                json=json,
                data=data,
                files=files,
            )
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            return {"_error": body.get("detail") or f"HTTP {resp.status_code}"}
        return body
    except httpx.TimeoutException:
        return {"_error": "Превышено время ожидания"}
    except httpx.HTTPError as exc:
        return {"_error": f"Сеть: {exc.__class__.__name__}"}


async def _local_api(
    method: str,
    path: str,
    update: Update,
    *,
    params: dict | None = None,
    json: dict | None = None,
    data: dict | None = None,
    files: dict | None = None,
    timeout: float = 20.0,
) -> dict:
    payload = _user_payload(update)
    if not payload:
        return {"_error": "Не удалось определить пользователя Telegram"}
    user_id, username, first_name = payload
    return await _local_api_for_user(
        method, path, user_id, username, first_name,
        params=params, json=json, data=data, files=files, timeout=timeout,
    )


async def _ensure_running(update: Update) -> bool:
    if await check_program():
        return True
    await update.effective_message.reply_text(
        "⚠ <b>Приложение не запущено.</b>\nНажмите ▶ ЗАПУСТИТЬ и повторите команду.",
        parse_mode=ParseMode.HTML,
        reply_markup=card_buttons(False, await _active_app_url(), "local"),
    )
    return False


async def _typing(update: Update) -> None:
    try:
        await update.effective_message.chat.send_action(ChatAction.TYPING)
    except Exception:
        pass


def _result_buttons(app_url: str, tab: str, second_tab: str | None = None) -> InlineKeyboardMarkup:
    row = [_tab_button("🚀 Открыть в приложении", app_url, tab)]
    if second_tab:
        row.append(_tab_button("Ещё", app_url, second_tab))
    return InlineKeyboardMarkup([row])


def _format_signal(data: dict) -> str:
    pair = data.get("pair") or "—"
    tf = data.get("timeframe") or "—"
    conf = data.get("confidence") or 0
    direction = data.get("direction")
    signal = data.get("signal")
    lines = [
        f"⚡ <b>{_esc(pair)}</b> · {_esc(tf)} · уверенность <b>{conf}%</b>",
    ]
    if signal and direction:
        lines.append(f"Направление: <b>{_esc(direction)}</b>")
        lines.append(f"Вход: <code>{_fmt_price(data.get('entry_price'))}</code>")
        lines.append(f"Стоп: <code>{_fmt_price(data.get('stop_loss'))}</code>")
        tp1 = data.get("take_profit_1")
        tp2 = data.get("take_profit_2")
        if tp1:
            lines.append(f"TP1: <code>{_fmt_price(tp1)}</code>")
        if tp2:
            lines.append(f"TP2: <code>{_fmt_price(tp2)}</code>")
        rr = data.get("risk_reward")
        if rr:
            lines.append(f"R/R: <b>{_esc(rr)}</b>")
    else:
        lines.append("Сигнала нет — рынок вне сетапа.")
    reasoning = (data.get("reasoning") or "").strip()
    if reasoning:
        lines.append("\n" + _esc(reasoning[:700]))
    return "\n".join(lines)


def _format_chart(data: dict) -> str:
    decision = (data.get("decision") or "WAIT").upper()
    asset = data.get("asset") or data.get("symbol") or "—"
    tf = data.get("timeframe") or "—"
    conf = data.get("confidence") or 0
    lines = [
        f"📊 <b>{_esc(asset)}</b> · {_esc(tf)} · <b>{_esc(decision)}</b> · {conf}%",
    ]
    if decision in ("BUY", "SELL"):
        lines.append(f"Вход: <code>{_fmt_price(data.get('entry_price'))}</code>")
        lines.append(f"Стоп: <code>{_fmt_price(data.get('stop_loss'))}</code>")
        tps = data.get("take_profits") or []
        if tps:
            lines.append("TP: " + ", ".join(f"<code>{_fmt_price(tp)}</code>" for tp in tps[:3]))
        if data.get("risk_reward"):
            lines.append(f"R/R: <b>{_esc(data.get('risk_reward'))}</b>")
    reasoning = (data.get("reasoning") or "").strip()
    if reasoning:
        lines.append("\n" + _esc(reasoning[:900]))
    return "\n".join(lines)


def web_command() -> list[str]:
    """Команда запуска веб-сервера (используется в тестах)."""
    return [sys.executable, os.path.join(BASE_DIR, "web_app.py")]


def open_program(url: str) -> None:
    """Открывает адрес в браузере ЭТОГО компьютера (локальный фоллбэк)."""
    logger.info("open_program: url=%s", url)
    if os.name == "nt":
        try:
            os.startfile(url)  # noqa: S606 — адрес из .env
        except OSError:
            subprocess.run(f'start "" "{url}"', shell=True, check=False)
    else:
        import webbrowser
        webbrowser.open(url)


def _proc_alive(proc) -> bool:
    """Жив ли процесс: subprocess.Popen (poll) или asyncio.Process (returncode)."""
    if proc is None:
        return False
    rc = getattr(proc, "returncode", None)
    if rc is not None:
        return False
    poll = getattr(proc, "poll", None)
    if poll is not None:      # subprocess.Popen
        return poll() is None
    return True               # asyncio.Process: ещё не завершён


def _kill_proc(proc) -> None:
    if proc is None or not _proc_alive(proc):
        return
    try:
        proc.kill()
    except OSError:
        pass


def _tunnel_alive() -> bool:
    return _tunnel.get("url") is not None and _proc_alive(_tunnel.get("proc"))


async def _doh_resolve(host: str) -> list[str]:
    """DNS через Cloudflare DoH — обходит сломанный локальный DNS."""
    try:
        async with httpx.AsyncClient(
            timeout=6, verify=False, trust_env=False
        ) as client:
            resp = await client.get(
                "https://1.1.1.1/dns-query",
                params={"name": host, "type": "A"},
                headers={
                    "Host": "cloudflare-dns.com",
                    "Accept": "application/dns-json",
                },
            )
        data = resp.json()
        return [
            item.get("data", "")
            for item in data.get("Answer", [])
            if item.get("type") == 1 and item.get("data")
        ]
    except Exception:
        return []


async def _host_resolves(url: str) -> bool:
    """Проверяет DNS туннеля. AdGuard часто блокирует trycloudflare."""
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    if not host:
        return False
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return True
    except OSError:
        return bool(await _doh_resolve(host))


async def _wait_public_status(
    url: str, attempts: int = 6, delay: float = 2.0
) -> int | None:
    """Даёт cloudflared время зарегистрировать соединение после выдачи URL."""
    status = None
    for _ in range(max(1, attempts)):
        status = await _public_url_status(url)
        if status == 200:
            return status
        if status not in (None, 502, 503, 530):
            return status
        await asyncio.sleep(delay)
    return status


async def _public_url_status(url: str, timeout: float = 5.0) -> int | None:
    """HTTP-статус публичного туннеля. None — проверить не удалось."""
    if not url:
        return None
    health = f"{url.rstrip('/')}/api/health"
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.get(health)
        return resp.status_code
    except httpx.HTTPError:
        pass

    # Локальный DNS сломан: резолвим через DoH и проверяем curl'ом
    # с --resolve, сохраняя правильный SNI сертификата.
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    curl = shutil.which("curl")
    if not host or not curl:
        return None
    ips = await _doh_resolve(host)
    for ip in ips[:2]:
        try:
            proc = await asyncio.create_subprocess_exec(
                curl, "-sS", "-o", os.devnull, "-w", "%{http_code}",
                "--max-time", "8", "--resolve", f"{host}:443:{ip}", health,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=12)
            code = int((out or b"0").decode(errors="ignore").strip() or "0")
            if code:
                return code
        except (OSError, asyncio.TimeoutError, ValueError):
            continue
    return None


async def ensure_tunnel() -> str | None:
    """Публичный URL туннеля (для открытия в телефоне).
    Цепочка: Cloudflare → localhost.run → Serveo → None (локальный).
    Мёртвый туннель (HTTP 530) пересоздаётся автоматически."""
    if _tunnel_alive():
        url = _tunnel["url"]
        status = await _wait_public_status(url, attempts=3, delay=1.0)
        dns_ok = await _host_resolves(url)
        if status not in (502, 503, 530) and (status is not None or dns_ok):
            # 200 или DNS работает — считаем туннель живым.
            return url
        logger.warning(
            "tunnel %s не отвечает (HTTP %s, DNS %s) — пересоздаю",
            url, status, dns_ok,
        )
        _kill_proc(_tunnel.get("proc"))
        _tunnel["url"] = _tunnel["proc"] = None

    if _tunnel.get("busy"):
        return None
    _tunnel["busy"] = True
    try:
        for starter in (
            _start_cloudflared,
            lambda: _start_ssh_tunnel("nokey@localhost.run"),
            lambda: _start_ssh_tunnel("serveo.net"),
        ):
            url = await starter()
            if not url:
                continue
            status = await _wait_public_status(url, attempts=6, delay=2.0)
            dns_ok = await _host_resolves(url)
            if status in (502, 503, 530) or (status is None and not dns_ok):
                logger.warning(
                    "tunnel %s не прошёл health-check (HTTP %s, DNS %s)",
                    url, status, dns_ok,
                )
                _kill_proc(_tunnel.get("proc"))
                _tunnel["url"] = _tunnel["proc"] = None
                continue
            return url
        return None
    finally:
        _tunnel["busy"] = False


def _cloudflared_binary() -> str | None:
    binary = shutil.which("cloudflared")
    if binary:
        return binary
    try:
        import pycloudflared

        pkg = Path(pycloudflared.__file__).parent
        candidates = sorted(pkg.glob("cloudflared-*"))
        if candidates:
            return str(candidates[0])
    except Exception:
        pass
    return None


async def _start_cloudflared() -> str | None:
    """Cloudflare quick tunnel через IPv4 + HTTP/2.

    pycloudflared по умолчанию пытается QUIC/IPv6 и на некоторых
    VPN/DNS-конфигурациях создаёт туннель, который отдаёт 530.
    Явные --edge-ip-version 4 --protocol http2 это исправляют.
    """
    binary = _cloudflared_binary()
    if not binary:
        logger.warning("cloudflared binary not found")
        return None

    args = [
        binary, "tunnel",
        "--url", f"http://127.0.0.1:{WEB_PORT}",
        "--edge-ip-version", "4",
        "--protocol", "http2",
        "--retries", "5",
        "--no-autoupdate",
        "--loglevel", "info",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except OSError as e:
        logger.warning("cloudflared spawn failed: %s", e)
        return None

    url = None
    deadline = time.monotonic() + TUNNEL_TIMEOUT
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        try:
            line = await asyncio.wait_for(
                proc.stdout.readline(), timeout=max(remaining, 0.1)
            )
        except asyncio.TimeoutError:
            break
        if not line:
            break
        text = line.decode("utf-8", "replace")
        match = re.search(
            r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", text
        )
        if match:
            url = match.group(0)
            break

    if url and _proc_alive(proc):
        _tunnel["url"], _tunnel["proc"] = url, proc
        logger.info("cloudflared tunnel (http2/ipv4): %s", url)

        async def _drain_stdout():
            try:
                while await proc.stdout.readline():
                    pass
            except Exception:
                pass

        asyncio.create_task(_drain_stdout())
        return url

    _kill_proc(proc)
    return None


async def _start_ssh_tunnel(host: str) -> str | None:
    """SSH-туннель (serveo.net / localhost.run): работает там, где
    Cloudflare заблокирован. Serveo заметно быстрее (~5×)."""
    ssh = shutil.which("ssh")
    if not ssh:
        logger.warning("ssh not found — ssh tunnel skipped")
        return None
    args = [
        ssh,
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=NUL",
        "-o", "ServerAliveInterval=15",
        "-o", "ExitOnForwardFailure=yes",
        "-o", "ConnectTimeout=10",
        "-R", f"80:127.0.0.1:{WEB_PORT}",
        host,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as e:
        logger.warning("ssh tunnel spawn failed (%s): %s", host, e)
        return None

    async def _drain_stderr():
        try:
            while await proc.stderr.readline():
                pass
        except Exception:
            pass

    drain = asyncio.create_task(_drain_stderr())
    url = None
    deadline = time.monotonic() + TUNNEL_TIMEOUT
    try:
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            try:
                line = await asyncio.wait_for(proc.stdout.readline(),
                                              timeout=max(remaining, 0.1))
            except asyncio.TimeoutError:
                break
            if not line:      # процесс завершился
                break
            url = extract_ssh_url(line)
            if url:
                break
    finally:
        if url and _proc_alive(proc):
            _tunnel["url"], _tunnel["proc"] = url, proc
            logger.info("ssh tunnel (%s): %s", host, url)
        else:
            _kill_proc(proc)
            drain.cancel()
    return _tunnel.get("url")


async def resolve_url() -> tuple[str, str]:
    """(url, mode) для карточки: настройки/env → авто-туннель → локальный."""
    configured = os.getenv("APP_URL", "").strip()
    if configured:
        return pick_url(configured, None, WEB_PORT)
    return pick_url("", await ensure_tunnel(), WEB_PORT)


def card_text(running: bool, app_url: str, mode: str) -> str:
    """Карточка лаунчера: статус программы + адрес + куда откроется."""
    status = "🟢 <b>Приложение запущено</b>" if running else \
        "🔴 <b>Приложение не запущено</b>"
    if not running:
        action = "Нажмите <b>▶ ЗАПУСТИТЬ</b> — бот запустит программу"
    elif mode == "local":
        action = ("⚠ Не удалось поднять туннель (Cloudflare блокирует AdGuard VPN, "
                  "SSH — недоступен), поэтому кнопка откроет программу "
                  "<b>на компьютере</b>. Для телефона укажите свой адрес: "
                  "<code>APP_URL=https://...</code> в .env")
    else:
        action = ("Нажмите кнопку ниже — интерфейс откроется <b>в этом телефоне</b> "
                  "(через защищённый адрес туннеля)")
        if "serveousercontent.com" in app_url:
            action += ("\n\n⚠ Serveo покажет страницу-предупреждение — "
                       "нажмите <b>«Перейти на сайт»</b>, дальше откроется приложение.")
    return (
        f"{status}\n\n"
        "🚀 <b>TradeSphere</b> — AI-трейдер\n"
        f"Адрес: <code>{app_url}</code>\n\n"
        f"{action}.\n\n"
        "Быстрый доступ: анализ, сигналы, сравнение, консультант и биржи — кнопками ниже."
    )


def card_buttons(running: bool, app_url: str, mode: str) -> InlineKeyboardMarkup:
    """Кнопки карточки: публичный адрес → url-кнопка (телефон),
    локальный → callback «открыть на компьютере»."""
    rows: list[list[InlineKeyboardButton]] = []
    if running:
        if is_public_url(app_url):
            if app_url.startswith("https://"):
                rows.append([
                    InlineKeyboardButton(
                        "🚀 ОТКРЫТЬ TRADESPHERE",
                        web_app=WebAppInfo(url=app_url),
                    )
                ])
                rows.extend(_quick_rows(app_url))
            else:
                # Telegram Mini App требует HTTPS; для HTTP остаётся браузер.
                rows.append([
                    InlineKeyboardButton("🚀 ОТКРЫТЬ TRADESPHERE", url=app_url)
                ])
        else:
            rows.append([InlineKeyboardButton("🚀 ОТКРЫТЬ НА КОМПЬЮТЕРЕ",
                                              callback_data="open")])
    else:
        rows.append([InlineKeyboardButton("▶ ЗАПУСТИТЬ ПРОГРАММУ", callback_data="go")])
    has_refresh = any(
        button.callback_data == "refresh"
        for row in rows for button in row
    )
    if not has_refresh:
        rows.append([InlineKeyboardButton("🔄 Обновить статус", callback_data="refresh")])
    return InlineKeyboardMarkup(rows)


def chat_id_file() -> str:
    """Файл с последним активным chat_id (для отправки свежей карточки
    при каждом старте бота — адрес туннеля меняется)."""
    return os.path.join(os.getenv("DATA_DIR", BASE_DIR), "tg_chat.id")


def save_chat_id(chat_id: int) -> None:
    try:
        with open(chat_id_file(), "w", encoding="ascii") as f:
            f.write(str(chat_id))
    except OSError as e:
        logger.debug("save_chat_id failed: %s", e)


def load_chat_id() -> int | None:
    try:
        with open(chat_id_file(), "r", encoding="ascii") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


# ─── HTTP к локальной программе ──────────────────────────────

async def check_program(timeout: float = 3.0) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{_api_base()}/api/health")
            return resp.status_code == 200 and resp.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def launch_program() -> bool:
    """Запускает web_app.py отдельным процессом (переживает выход бота)."""
    if EXTERNAL_APP:
        return True
    if os.name == "nt":
        proc = subprocess.Popen(web_command(), cwd=BASE_DIR,
                                creationflags=DETACHED | NEW_GROUP,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc = subprocess.Popen(web_command(), cwd=BASE_DIR,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    logger.info("web_app spawned, pid=%s", proc.pid)
    return proc.pid > 0


async def wait_until_running(timeout: int = LAUNCH_TIMEOUT) -> bool:
    for _ in range(timeout):
        if await check_program(timeout=2.0):
            return True
        await asyncio.sleep(1)
    return False


# ─── Хендлеры ────────────────────────────────────────────────

async def _send_card(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    url, mode = await resolve_url()
    running = await check_program()
    if update.effective_chat:
        save_chat_id(update.effective_chat.id)
    try:
        await update.effective_message.reply_text(
            card_text(running, url, mode), parse_mode=ParseMode.HTML,
            reply_markup=card_buttons(running, url, mode),
        )
    except Exception as e:
        logger.error("send_card failed: %s", e)


async def _tunnel_watchdog(app: Application) -> None:
    """Держит туннель живым: проверяет и при смене URL присылает новую карточку."""
    last_url = _tunnel.get("url")
    while True:
        await asyncio.sleep(30)
        if not await check_program():
            logger.warning("web app не отвечает — перезапускаю")
            try:
                launch_program()
                await wait_until_running(timeout=60)
            except Exception as exc:
                logger.warning("web app restart failed: %s", exc)
        if os.getenv("APP_URL", "").strip():
            continue
        try:
            url = await ensure_tunnel()
        except Exception as exc:
            logger.warning("tunnel watchdog error: %s", exc)
            continue
        if url and url != last_url:
            logger.info("tunnel URL changed: %s -> %s", last_url, url)
            last_url = url
            await _push_fresh_card(app)


async def _market_digest_loop(app: Application) -> None:
    """Раз в 3 часа присылает рыночный дайджест Pro/Premium-подписчикам."""
    interval = max(600, int(os.getenv("MARKET_DIGEST_INTERVAL", "10800")))
    await asyncio.sleep(300)
    while True:
        try:
            users = list_market_digest_users()
        except Exception as exc:
            logger.warning("market digest users error: %s", exc)
            users = []
        for item in users:
            data = await _local_api_for_user(
                "GET", "/api/market-digest",
                item["user_id"], item.get("username") or "",
                item.get("first_name") or "", timeout=60,
            )
            if data.get("_error"):
                continue
            try:
                await app.bot.send_message(
                    chat_id=item["user_id"],
                    text=format_market_digest(data),
                    parse_mode=ParseMode.HTML,
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            "🔕 Выключить уведомления",
                            callback_data="market:off",
                        )
                    ]]),
                )
            except Exception as exc:
                logger.debug("market digest send failed for %s: %s",
                             item.get("user_id"), exc)
            await asyncio.sleep(1)
        await asyncio.sleep(interval)


async def _push_fresh_card(app: Application) -> None:
    """При старте бота присылает свежую карточку: адрес туннеля меняется,
    старые кнопки в чате ведут на мёртвую ссылку."""
    chat_id = get_chat_id()
    if not chat_id:
        return
    try:
        if not has_risk_acceptance(int(chat_id)):
            await app.bot.send_message(
                chat_id=chat_id,
                text=RISK_TEXT,
                parse_mode=ParseMode.HTML,
                reply_markup=_risk_kb(),
            )
        else:
            await _ensure_program_running()
            try:
                url, _ = await resolve_url()
            except Exception:
                url = ""
            await app.bot.send_message(
                chat_id=chat_id,
                text=MAIN_MENU_TEXT,
                parse_mode=ParseMode.HTML,
                reply_markup=_main_menu_kb(url),
            )
        logger.info("onboarding message pushed to chat %s", chat_id)
    except Exception as e:
        logger.debug("push fresh card failed: %s", e)


# ─── Онбординг: риски и главное меню ────────────────────────

RISK_TEXT = (
    "⚠️ <b>ВАЖНО: РИСКИ ФИНАНСОВЫХ РЫНКОВ</b>\n\n"
    "Перед использованием TradeSphere прочитайте:\n\n"
    "• Торговля криптовалютами, форексом, акциями и деривативами "
    "связана с высоким риском потери всего депозита.\n"
    "• AI может ошибаться, неверно читать график, галлюцинировать "
    "и выдавать неточные данные. Сигналы и прогнозы не гарантируют прибыль.\n"
    "• Прошлые результаты не гарантируют будущую доходность.\n"
    "• Кредитное плечо и волатильность могут привести к быстрой потере средств.\n"
    "• TradeSphere — аналитический инструмент, а не инвестиционная "
    "рекомендация и не управление капиталом.\n"
    "• Решения принимаете вы и несёте полную ответственность за результат.\n"
    "• Не торгуйте деньгами, которые не готовы потерять. "
    "Рекомендуемый риск на сделку — 1–2% депозита.\n"
    "• Сервис может быть недоступен, данные API могут запаздывать "
    "или содержать ошибки.\n"
    "• Сервис предназначен для пользователей 18+.\n\n"
    "Нажимая кнопку, вы подтверждаете, что ознакомились с рисками "
    "и принимаете их."
)

RISK_DETAILS = (
    "📄 <b>ПОЛНЫЙ ДИСКЛЕЙМЕР</b>\n\n"
    "1. <b>Не инвестиционная рекомендация.</b> Материалы TradeSphere "
    "предоставляются в информационных и образовательных целях. Они не "
    "являются индивидуальной инвестиционной рекомендацией.\n\n"
    "2. <b>Риск потери капитала.</b> Финансовые рынки могут двигаться "
    "против вашей позиции. Возможна потеря всех вложенных средств.\n\n"
    "3. <b>Ошибки AI.</b> Нейросеть может ошибаться в распознавании "
    "графика, уровней, индикаторов и новостей. Проверяйте данные "
    "самостоятельно.\n\n"
    "4. <b>Ответственность.</b> Пользователь самостоятельно принимает "
    "торговые решения и управляет риском.\n\n"
    "5. <b>Данные и доступность.</b> Биржевые API, новости и AI-провайдеры "
    "могут быть недоступны, ограничены или содержать ошибки.\n\n"
    "6. <b>18+.</b> Сервис не предназначен для несовершеннолетних.\n\n"
    "Если вы не согласны с этими условиями, не используйте сервис."
)

MAIN_MENU_TEXT = (
    "🏠 <b>Главное меню TradeSphere</b>\n\n"
    "Выберите раздел:"
)


def _tg_user_dict(update: Update) -> dict | None:
    user = update.effective_user
    if not user:
        return None
    return {
        "id": user.id,
        "username": user.username or "",
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "language_code": user.language_code or "",
        "is_premium": 1 if getattr(user, "is_premium", False) else 0,
    }


def _risk_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Я принимаю риски", callback_data="risk_accept")],
        [InlineKeyboardButton("📄 Полный дисклеймер", callback_data="risk_more")],
    ])


def _risk_details_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Я принимаю риски", callback_data="risk_accept")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="risk_back")],
    ])


def _main_menu_kb(app_url: str | None = None) -> InlineKeyboardMarkup:
    if app_url and app_url.startswith("https://") and is_public_url(app_url):
        program_button = InlineKeyboardButton(
            "📱 Приложение",
            web_app=WebAppInfo(url=_app_tab_url(app_url, "chart")),
        )
    else:
        program_button = InlineKeyboardButton(
            "📱 Приложение", callback_data="menu:program"
        )
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💳 Подписка", callback_data="menu:sub"),
            InlineKeyboardButton("👤 Личный кабинет", callback_data="menu:cabinet"),
        ],
        [
            program_button,
            InlineKeyboardButton("📊 Рынок", callback_data="menu:market"),
        ],
        [
            InlineKeyboardButton("❓ Помощь", callback_data="menu:help"),
        ],
    ])


async def _ensure_program_running() -> bool:
    if await check_program():
        return True
    try:
        launch_program()
        return await wait_until_running(timeout=60)
    except Exception as exc:
        logger.warning("launch_program failed: %s", exc)
        return False


def _back_kb(extra: list[list[InlineKeyboardButton]] | None = None) -> InlineKeyboardMarkup:
    rows = list(extra or [])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")])
    return InlineKeyboardMarkup(rows)


async def _delete_query_message(query) -> None:
    if query and query.message:
        try:
            await query.message.delete()
        except Exception:
            pass


async def _send_or_edit(update: Update, text: str,
                        keyboard: InlineKeyboardMarkup | None = None) -> None:
    """При переходе по кнопкам удаляет старое сообщение и присылает новое."""
    query = update.callback_query
    if query and query.message:
        chat = query.message.chat
        await _delete_query_message(query)
        await chat.send_message(
            text, parse_mode=ParseMode.HTML, reply_markup=keyboard
        )
        return
    if update.effective_message:
        await update.effective_message.reply_text(
            text, parse_mode=ParseMode.HTML, reply_markup=keyboard
        )


async def send_risk_warning(update: Update) -> None:
    await _send_or_edit(update, RISK_TEXT, _risk_kb())


async def send_main_menu(update: Update) -> None:
    await _ensure_program_running()
    try:
        url, _ = await resolve_url()
    except Exception:
        url = ""
    await _send_or_edit(update, MAIN_MENU_TEXT, _main_menu_kb(url))


PLANS = {
    "free": {
        "name": "Free",
        "price": "0 ₽",
        "features": [
            "3 анализа в день",
            "1 биржа",
            "1 сигнал в день",
            "история 7 дней",
        ],
    },
    "pro": {
        "name": "Pro",
        "price": "990 ₽/мес",
        "features": [
            "30 анализов в день",
            "все биржи",
            "10 сигналов в день",
            "алерты",
            "риск-калькулятор",
            "калькулятор позиции",
            "база знаний",
            "рыночные новости и потенциал",
            "история 90 дней",
        ],
    },
    "premium": {
        "name": "Premium",
        "price": "2 490 ₽/мес",
        "features": [
            "100 анализов в день",
            "все биржи",
            "30 сигналов в день",
            "приоритетная обработка запросов",
            "портфель",
            "PDF-отчёты",
            "персональные алерты",
            "калькулятор позиции",
            "база знаний",
            "рыночные новости и потенциал",
            "разбор раз в месяц",
            "история 365 дней",
        ],
    },
}


async def send_subscription(update: Update, plan: str | None = None) -> None:
    user = update.effective_user
    current = get_user_plan(user.id) if user else "free"
    current_name = PLANS.get(current, PLANS["free"])["name"]
    key = (plan or "").lower()
    if key in PLANS:
        info = PLANS[key]
        features = "\n".join(f"• {item}" for item in info["features"])
        text = (
            f"💳 <b>ТАРИФ {info['name'].upper()}</b>\n\n"
            f"Цена: <b>{info['price']}</b>\n"
            f"Текущий тариф: <b>{current_name}</b>\n\n"
            f"<b>Что входит:</b>\n{features}"
        )
        rows = []
        if key != "free":
            rows.append([
                InlineKeyboardButton(
                    "💳 ЮKassa", callback_data=f"pay:yookassa:{key}"
                ),
                InlineKeyboardButton(
                    "💳 Robokassa", callback_data=f"pay:robokassa:{key}"
                ),
            ])
            rows.append([
                InlineKeyboardButton(
                    "💳 CloudPayments", callback_data=f"pay:cloudpayments:{key}"
                ),
                InlineKeyboardButton(
                    "⭐ Telegram Stars", callback_data=f"pay:stars:{key}"
                ),
            ])
        rows.append([
            InlineKeyboardButton("⬅️ К тарифам", callback_data="menu:sub")
        ])
        rows.append([
            InlineKeyboardButton("🏠 В меню", callback_data="menu:back")
        ])
        await _send_or_edit(update, text, InlineKeyboardMarkup(rows))
        return

    text = (
        "💳 <b>ПОДПИСКА</b>\n\n"
        f"Текущий тариф: <b>{current_name}</b>\n\n"
        "<b>Выберите тариф:</b>\n"
        "• <b>Free</b> — 0 ₽: 3 анализа/день, 1 биржа\n"
        "• <b>Pro</b> — 990 ₽/мес: 30 анализов/день, все биржи, алерты, знания, калькулятор\n"
        "• <b>Premium</b> — 2 490 ₽/мес: 100 анализов/день, портфель, PDF, знания, калькулятор\n\n"
        "Выберите тариф и удобный способ оплаты."
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Free", callback_data="sub:free"),
            InlineKeyboardButton("Pro", callback_data="sub:pro"),
            InlineKeyboardButton("Premium", callback_data="sub:premium"),
        ],
        [
            InlineKeyboardButton("❓ Помощь", callback_data="menu:help"),
            InlineKeyboardButton("⬅️ Назад", callback_data="menu:back"),
        ],
    ])
    await _send_or_edit(update, text, keyboard)


async def send_cabinet(update: Update) -> None:
    user = update.effective_user
    row = get_bot_user(user.id) if user else None
    username = f"@{_esc(user.username)}" if user and user.username else "—"
    name = _esc(user.first_name) if user and user.first_name else "—"
    risk_at = "—"
    created = "—"
    last_seen = "—"
    if row:
        if row.get("risk_accepted_at"):
            risk_at = time.strftime(
                "%d.%m.%Y %H:%M", time.localtime(int(row["risk_accepted_at"]))
            )
        if row.get("created_at"):
            created = time.strftime(
                "%d.%m.%Y", time.localtime(int(row["created_at"]))
            )
        if row.get("last_seen_at"):
            last_seen = time.strftime(
                "%d.%m.%Y %H:%M", time.localtime(int(row["last_seen_at"]))
            )
    bot_username = await get_bot_username()
    referral_link = (
        f"https://t.me/{bot_username}?start=ref_{user.id}"
        if user and bot_username else ""
    )
    ref_stats = get_referral_stats(user.id) if user else {"invited": 0, "paid": 0, "bonus": 0.0}
    link_line = f"<code>{_esc(referral_link)}</code>" if referral_link else "—"
    current_plan = get_user_plan(user.id) if user else "free"
    plan_name = PLANS.get(current_plan, PLANS["free"])["name"]
    plan_until = "—"
    if row and row.get("plan_expires_at") and current_plan != "free":
        plan_until = time.strftime(
            "%d.%m.%Y", time.localtime(int(row["plan_expires_at"]))
        )

    text = (
        "👤 <b>ЛИЧНЫЙ КАБИНЕТ</b>\n\n"
        f"Имя: <b>{name}</b>\n"
        f"Username: {username}\n"
        f"Telegram ID: <code>{user.id if user else '—'}</code>\n"
        f"Статус: <b>Активен</b>\n"
        f"Тариф: <b>{plan_name}</b>\n"
        f"Действует до: {plan_until}\n"
        f"Риски приняты: {risk_at}\n"
        f"Регистрация: {created}\n"
        f"Последняя активность: {last_seen}\n\n"
        "🔗 <b>РЕФЕРАЛЬНАЯ ССЫЛКА</b>\n"
        f"{link_line}\n"
        f"👥 Приглашено: <b>{ref_stats['invited']}</b>\n"
        f"✅ Оплатили: <b>{ref_stats['paid']}</b>\n"
        f"💰 Бонус: <b>{ref_stats['bonus']:.0f} ₽</b>\n"
        "Бонус — 30% от первого платежа каждого реферала."
    )
    rows = [
        [
            InlineKeyboardButton("💳 Подписка", callback_data="menu:sub"),
            InlineKeyboardButton("❓ Помощь", callback_data="menu:help"),
        ],
    ]
    if referral_link:
        share_text = quote(
            "TradeSphere — AI-терминал трейдера. Открой по моей ссылке:"
        )
        share_url = (
            "https://t.me/share/url?url="
            + quote(referral_link, safe="")
            + "&text=" + share_text
        )
        rows.append([
            InlineKeyboardButton("🔗 Поделиться", url=share_url),
            InlineKeyboardButton(
                "📋 Скопировать",
                copy_text=CopyTextButton(text=referral_link),
            ),
        ])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")])
    await _send_or_edit(update, text, InlineKeyboardMarkup(rows))


async def send_help_page(update: Update) -> None:
    text = (
        "❓ <b>ПОМОЩЬ</b>\n\n"
        "🏠 <b>Главное меню:</b>\n"
        "• 💳 Подписка — тарифы и статус\n"
        "• 👤 Личный кабинет — профиль и дата принятия рисков\n"
        "• 📱 Приложение — запуск и открытие терминала\n\n"
        "⌨️ <b>Команды:</b>\n"
        "/start — главное меню\n"
        "/price BTC — цены на биржах\n"
        "/signal BTC 1h — AI-сигнал\n"
        "/exchanges — активные биржи\n"
        "/market — новости и потенциал рынка (Pro+)\n"
        "/stats — версия, модель, аптайм\n"
        "/id — ваш Telegram ID\n\n"
        "📸 Отправьте скриншот графика — бот разберёт его в чате.\n\n"
        "⚠️ TradeSphere не является инвестиционной рекомендацией. "
        "Торговля связана с риском потери капитала."
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📱 Приложение", callback_data="menu:program"),
            InlineKeyboardButton("👤 Кабинет", callback_data="menu:cabinet"),
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")],
    ])
    await _send_or_edit(update, text, keyboard)


def format_market_digest(data: dict) -> str:
    lines = ["📊 <b>РЫНОК СЕЙЧАС</b>", ""]
    blocks = (
        ("КРИПТА", "crypto"),
        ("АКЦИИ", "stocks"),
        ("СЫРЬЁ", "commodities"),
        ("ВАЛЮТЫ", "forex"),
    )
    for title, key in blocks:
        items = data.get(key) or []
        if not items:
            continue
        lines.append(f"<b>{title}</b>")
        for item in items[:6]:
            ticker = _esc(item.get("ticker") or item.get("name") or "—")
            price = _fmt_price(item.get("price"))
            ch24 = float(item.get("change_24h") or 0)
            ch7 = float(item.get("change_7d") or 0)
            pot = abs(float(item.get("potential") or 0))
            lines.append(
                f"{ticker}: <code>{price}</code> · 24h {ch24:+.1f}% · "
                f"7d {ch7:+.1f}% · потенциал ±{pot:.1f}%"
            )
        lines.append("")
    news = data.get("news") or []
    if news:
        lines.append("<b>📰 НОВОСТИ</b>")
        lines.extend(f"• {_esc(item)}" for item in news[:4])
    else:
        lines.append("<b>📰 НОВОСТИ</b>\nНовости временно недоступны.")
    if len(lines) <= 2:
        lines.append("Данные рынка временно недоступны.")
    lines.append("\nПотенциал — средний дневной диапазон (ATR/волатильность), не прогноз доходности.")
    return "\n".join(lines)


async def send_market(update: Update) -> None:
    user = update.effective_user
    if not user:
        return
    plan = get_user_plan(user.id)
    if plan not in ("pro", "premium"):
        await _send_or_edit(
            update,
            "📊 <b>РЫНОК</b>\n\nНовости цен и потенциал по крипте, акциям, "
            "сырью и валютам доступны в тарифах <b>Pro</b> и <b>Premium</b>.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Подписка", callback_data="menu:sub")],
                [InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")],
            ]),
        )
        return

    data = await _local_api("GET", "/api/market-digest", update, timeout=60)
    if data.get("_error"):
        await _send_or_edit(update, f"⚠ {_esc(data['_error'])}", _back_kb())
        return

    enabled = get_market_digest_enabled(user.id)
    toggle_label = "🔕 Выключить уведомления" if enabled else "🔔 Включить уведомления"
    await _send_or_edit(
        update,
        format_market_digest(data),
        InlineKeyboardMarkup([
            [InlineKeyboardButton(toggle_label, callback_data="market:off" if enabled else "market:on")],
            [InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")],
        ]),
    )


async def cb_market(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    await query.answer()
    action = (query.data or "").split(":", 1)[-1]
    if not user:
        return
    if action in ("on", "off"):
        set_market_digest(user.id, action == "on")
    await send_market(update)


async def cmd_market(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send_market(update)


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    payload = _tg_user_dict(update)
    if not payload:
        return
    upsert_tg_user(payload)

    if ctx.args and ctx.args[0].startswith("ref_"):
        try:
            referrer_id = int(ctx.args[0][4:])
            register_referral(referrer_id, payload["id"])
        except ValueError:
            pass

    if not has_risk_acceptance(payload["id"]):
        await send_risk_warning(update)
        return
    await send_main_menu(update)


async def on_any_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    payload = _tg_user_dict(update)
    if not payload:
        return
    upsert_tg_user(payload)
    if not has_risk_acceptance(payload["id"]):
        await send_risk_warning(update)
        return
    await send_main_menu(update)


async def _edit_card(query, running: bool) -> None:
    url, mode = await resolve_url()
    chat = query.message.chat
    await _delete_query_message(query)
    await chat.send_message(
        card_text(running, url, mode), parse_mode=ParseMode.HTML,
        reply_markup=card_buttons(running, url, mode),
    )


async def send_program(update: Update) -> None:
    await _ensure_program_running()
    url, mode = await resolve_url()
    running = await check_program()
    logger.info("Program page: url=%s mode=%s running=%s", url, mode, running)
    keyboard = card_buttons(running, url, mode)
    rows = list(keyboard.inline_keyboard)
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu:back")])
    await _send_or_edit(
        update, card_text(running, url, mode), InlineKeyboardMarkup(rows)
    )


async def risk_gate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Пускает дальше только после принятия рисков."""
    payload = _tg_user_dict(update)
    if not payload:
        return
    upsert_tg_user(payload)

    query = update.callback_query
    data = query.data if query else ""
    if data in ("risk_accept", "risk_more", "risk_back"):
        return
    if update.effective_message and (update.effective_message.text or "").startswith("/start"):
        return

    if has_risk_acceptance(payload["id"]):
        return

    if query:
        await query.answer("Сначала подтвердите риски.", show_alert=True)
    await send_risk_warning(update)
    raise ApplicationHandlerStop


async def cb_risk_accept(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    payload = _tg_user_dict(update)
    if not payload:
        await query.answer()
        return
    upsert_tg_user(payload)
    accept_risk(payload["id"])
    logger.info("Risk accepted by user %s", payload["id"])
    await query.answer("Риски приняты")
    await _ensure_program_running()
    try:
        url, _ = await resolve_url()
    except Exception:
        url = ""
    await _send_or_edit(
        update,
        "✅ <b>Риски приняты.</b>\n\n"
        "Добро пожаловать в TradeSphere.\n\n" + MAIN_MENU_TEXT,
        _main_menu_kb(url),
    )


async def cb_risk_more(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _send_or_edit(update, RISK_DETAILS, _risk_details_kb())


async def cb_risk_back(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _send_or_edit(update, RISK_TEXT, _risk_kb())


async def cb_ref(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    bot_username = await get_bot_username()
    if user and bot_username:
        link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        await query.answer(f"Ваша ссылка:\n{link}", show_alert=True)
    else:
        await query.answer("Ссылка пока недоступна.", show_alert=True)


async def cb_pay(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    await query.answer()
    if not user:
        return
    parts = (query.data or "").split(":")
    if len(parts) < 3:
        return
    provider, plan = parts[1], parts[2]
    if plan not in PRICES:
        return

    if provider == "stars":
        price = stars_price(plan)
        await ctx.bot.send_invoice(
            chat_id=query.message.chat_id,
            title=f"TradeSphere {PLAN_NAMES.get(plan, plan)}",
            description=f"Подписка {PLAN_NAMES.get(plan, plan)} на 30 дней",
            payload=f"stars:{plan}:{user.id}",
            currency="XTR",
            prices=[LabeledPrice(
                label=f"{PLAN_NAMES.get(plan, plan)} на 30 дней",
                amount=price,
            )],
        )
        return

    data = await _local_api(
        "POST", "/api/payments/create", update,
        json={"provider": provider, "plan": plan}, timeout=20,
    )
    if data.get("_error"):
        await _send_or_edit(
            update,
            f"⚠ {_esc(data['_error'])}\n\n"
            "Платёжная система ещё не настроена. Добавьте ключи в .env.",
            InlineKeyboardMarkup([[
                InlineKeyboardButton("⬅️ К тарифам", callback_data="menu:sub")
            ]]),
        )
        return
    await _send_or_edit(
        update,
        f"💳 <b>Оплата {PLAN_NAMES.get(plan, plan)}</b>\n\n"
        f"Сумма: <b>{data.get('amount', 0):.2f} ₽</b>\n"
        f"Провайдер: <b>{_esc(provider)}</b>\n\n"
        "Нажмите кнопку ниже, чтобы перейти к оплате.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton("💳 Перейти к оплате", url=data["url"])],
            [InlineKeyboardButton("⬅️ К тарифам", callback_data="menu:sub")],
        ]),
    )


async def pre_checkout(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)


async def successful_payment(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    payload = payment.invoice_payload or ""
    parts = payload.split(":")
    if len(parts) < 3 or parts[0] != "stars":
        return
    plan = parts[1]
    user_id = int(parts[2])
    charge_id = payment.telegram_payment_charge_id
    record_payment(
        user_id, "stars", charge_id, plan,
        float(payment.total_amount), "XTR", payload,
    )
    activate_payment(
        "stars", charge_id, amount=float(payment.total_amount),
        bonus_base=PRICES.get(plan, 0),
    )
    await update.message.reply_text(
        f"✅ <b>Оплачено.</b>\n\nТариф {PLAN_NAMES.get(plan, plan)} активен 30 дней.",
        parse_mode=ParseMode.HTML,
    )


async def cb_sub(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    if data.startswith("sub:pay"):
        await query.answer(
            "Выберите способ оплаты в карточке тарифа.",
            show_alert=True,
        )
        return
    await query.answer()
    await send_subscription(update, data.split(":", 1)[-1])


async def cb_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action = (query.data or "").split(":", 1)[-1]
    logger.info("Menu callback: %s user=%s", action, update.effective_user.id if update.effective_user else "?")
    if action == "sub":
        await send_subscription(update)
    elif action == "cabinet":
        await send_cabinet(update)
    elif action == "program":
        await send_program(update)
    elif action == "help":
        await send_help_page(update)
    elif action == "market":
        await send_market(update)
    else:
        await send_main_menu(update)


async def cb_refresh(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("Обновляю статус…")
    await _edit_card(query, await check_program())


async def cb_open(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """🚀 ОТКРЫТЬ НА КОМПЬЮТЕРЕ: браузер на ПК, где запущен бот."""
    query = update.callback_query
    url = resolve_app_url(os.getenv("APP_URL", ""), WEB_PORT)
    try:
        open_program(url)
        await query.answer("Открываю браузер на компьютере…")
    except Exception as e:
        logger.error("open_program failed: %s", e)
        await query.answer(f"Не удалось: {e.__class__.__name__}", show_alert=True)


async def cb_go(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """▶ ЗАПУСТИТЬ: поднимает веб-сервер, затем карточка с кнопкой."""
    query = update.callback_query
    await query.answer()
    chat = query.message.chat
    await _delete_query_message(query)
    if await check_program():
        await _edit_card(query, True)
        return

    status = await chat.send_message(
        "⏳ <b>Запускаю приложение…</b>\nСтарт занимает до 60 секунд.",
        parse_mode=ParseMode.HTML,
    )
    try:
        launch_program()
    except Exception as e:
        logger.error("Launch failed: %s", e)
        await status.edit_text(
            f"⚠ Ошибка запуска: <code>{e.__class__.__name__}</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    await status.delete()
    if await wait_until_running():
        await _edit_card(query, True)
    else:
        await chat.send_message(
            "⚠ Приложение не ответило за отведённое время. Запустите вручную: <code>start.bat</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=card_buttons(
                False, resolve_app_url(os.getenv("APP_URL", ""), WEB_PORT), "local"
            ),
        )


# ─── Быстрые команды ────────────────────────────────────────

async def cmd_price(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message:
        return
    if not await _ensure_running(update):
        return
    raw = (ctx.args[0] if ctx.args else "BTC").upper().replace("/", "").replace("-", "")
    if raw.endswith("USDT") and len(raw) > 4:
        raw = raw[:-4]
    await _typing(update)
    data = await _local_api(
        "GET", "/api/exchange-prices", update,
        params={"symbol": raw, "market": "both"}, timeout=15,
    )
    if data.get("_error"):
        await update.effective_message.reply_text(f"⚠ {_esc(data['_error'])}")
        return

    blocks = []
    for label, block in (("СПОТ", data), ("ПЕРПЕТУАЛ", data.get("perp") or {})):
        prices = block.get("prices") or {}
        if not prices:
            continue
        lines = [f"<b>{label}</b>"]
        for name, price in sorted(prices.items(), key=lambda item: item[1], reverse=True)[:8]:
            lines.append(f"{_esc(name)}: <code>{_fmt_price(price)}</code>")
        if block.get("diff_pct") is not None:
            lines.append(
                f"Δ {block['diff_pct']}% · {_esc(block.get('lowest'))} → "
                f"{_esc(block.get('highest'))}"
            )
        blocks.append("\n".join(lines))

    if not blocks:
        await update.effective_message.reply_text("Нет котировок по этому символу.")
        return
    symbol = data.get("symbol") or f"{raw}/USDT"
    text = f"💱 <b>{_esc(symbol)}</b>\n\n" + "\n\n".join(blocks)
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML,
        reply_markup=_result_buttons(await _active_app_url(), "compare"),
    )


async def cmd_signal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message:
        return
    if not await _ensure_running(update):
        return
    raw = (ctx.args[0] if ctx.args else "BTC").upper().replace("-", "")
    if "/" not in raw:
        if raw.endswith("USDT") and len(raw) > 4:
            raw = f"{raw[:-4]}/USDT"
        else:
            raw = f"{raw}/USDT"
    tf = (ctx.args[1].lower() if len(ctx.args) > 1 else "1h")
    if tf not in TIMEFRAMES:
        tf = "1h"

    status = await update.effective_message.reply_text(
        f"⚡ Считаю сигнал <b>{_esc(raw)}</b> · {tf}…",
        parse_mode=ParseMode.HTML,
    )
    data = await _local_api(
        "POST", "/api/signal", update,
        json={"symbol": raw, "timeframe": tf, "category": "crypto", "exchange": "auto"},
        timeout=240,
    )
    if data.get("_error"):
        await status.edit_text(f"⚠ {_esc(data['_error'])}")
        return
    await status.edit_text(
        _format_signal(data), parse_mode=ParseMode.HTML,
        reply_markup=_result_buttons(await _active_app_url(), "signals", "chart"),
    )


async def cmd_exchanges(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message:
        return
    if not await _ensure_running(update):
        return
    data = await _local_api("GET", "/api/settings", update, timeout=10)
    if data.get("_error"):
        await update.effective_message.reply_text(f"⚠ {_esc(data['_error'])}")
        return
    lines = ["🏦 <b>Биржи</b>"]
    for item in data.get("exchanges") or []:
        mark = "✅" if item.get("enabled") else "⚪️"
        lines.append(f"{mark} {_esc(item.get('label'))}")
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode=ParseMode.HTML,
        reply_markup=_result_buttons(await _active_app_url(), "settings"),
    )


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message:
        return
    data = await _local_api("GET", "/api/health", update, timeout=10)
    if data.get("_error"):
        await update.effective_message.reply_text(f"⚠ {_esc(data['_error'])}")
        return
    uptime = int(time.time() - START_TS)
    hours, rem = divmod(uptime, 3600)
    minutes, _ = divmod(rem, 60)
    exchanges = ", ".join(data.get("enabled_exchanges") or []) or "—"
    text = (
        "📊 <b>TradeSphere</b>\n"
        f"Версия: <b>{_esc(data.get('version'))}</b>\n"
        f"AI: <b>{_esc(data.get('ai_model'))}</b> · effort {_esc(data.get('ai_effort') or '—')}\n"
        f"Telegram-бот: {'✅' if data.get('telegram_configured') else '⚪️'}\n"
        f"Биржи: {_esc(exchanges)}\n"
        f"Бот работает: {hours} ч {minutes} мин"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_id(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message:
        return
    user = update.effective_user
    chat = update.effective_chat
    text = (
        f"🆔 Chat ID: <code>{chat.id if chat else '—'}</code>\n"
        f"User ID: <code>{user.id if user else '—'}</code>\n"
        f"Username: @{_esc(user.username) if user and user.username else '—'}"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send_help_page(update)


async def handle_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_message or not update.message:
        return
    if not await _ensure_running(update):
        return
    status = await update.effective_message.reply_text(
        "🔍 Анализирую скриншот… Обычно 10–30 секунд."
    )
    try:
        photo = update.message.photo[-1]
        tg_file = await photo.get_file()
        raw = bytes(await tg_file.download_as_bytearray())
        if len(raw) > 10 * 1024 * 1024:
            await status.edit_text("⚠ Файл больше 10 МБ.")
            return
        data = await _local_api(
            "POST", "/api/analyze-chart", update,
            data={
                "timeframe": "auto",
                "exchange": "auto",
                "use_knowledge": "true",
                "preferences": update.message.caption or "",
            },
            files={"image": ("chart.jpg", raw, "image/jpeg")},
            timeout=300,
        )
    except Exception as exc:
        logger.error("Photo analysis failed: %s", exc)
        await status.edit_text("⚠ Не удалось обработать скриншот.")
        return
    if data.get("_error"):
        await status.edit_text(f"⚠ {_esc(data['_error'])}")
        return
    await status.edit_text(
        _format_chart(data), parse_mode=ParseMode.HTML,
        reply_markup=_result_buttons(await _active_app_url(), "chart", "signals"),
    )


def _register_handlers(app: Application) -> None:
    # Группа -1: проверка принятия рисков до любых действий.
    app.add_handler(TypeHandler(Update, risk_gate), group=-1)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("price", cmd_price))
    app.add_handler(CommandHandler("signal", cmd_signal))
    app.add_handler(CommandHandler("exchanges", cmd_exchanges))
    app.add_handler(CommandHandler("market", cmd_market))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CallbackQueryHandler(cb_risk_accept, pattern=r"^risk_accept$"))
    app.add_handler(CallbackQueryHandler(cb_risk_more, pattern=r"^risk_more$"))
    app.add_handler(CallbackQueryHandler(cb_risk_back, pattern=r"^risk_back$"))
    app.add_handler(CallbackQueryHandler(cb_ref, pattern=r"^ref:copy$"))
    app.add_handler(CallbackQueryHandler(cb_sub, pattern=r"^sub:"))
    app.add_handler(CallbackQueryHandler(cb_pay, pattern=r"^pay:"))
    app.add_handler(PreCheckoutQueryHandler(pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(cb_market, pattern=r"^market:"))
    app.add_handler(CallbackQueryHandler(cb_menu, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(cb_go, pattern=r"^go$"))
    app.add_handler(CallbackQueryHandler(cb_open, pattern=r"^open$"))
    app.add_handler(CallbackQueryHandler(cb_refresh, pattern=r"^refresh$"))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_any_message))


def is_enabled() -> bool:
    """Telegram-бот выключен по умолчанию: сайт работает без него."""
    return TELEGRAM_ENABLED and bool(get_bot_token())


async def start_bot() -> Application | None:
    token = get_bot_token()
    if not token:
        logger.info("Токен Telegram-бота не задан — бот отключён")
        return None
    app = ApplicationBuilder().token(token).concurrent_updates(True).build()
    _register_handlers(app)
    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    except Exception:
        try:
            await app.shutdown()
        except Exception:
            pass
        raise
    try:
        await app.bot.set_my_commands([
            BotCommand("start", "Статус и запуск программы"),
            BotCommand("price", "Цены на биржах: /price BTC"),
            BotCommand("signal", "AI-сигнал: /signal BTC 1h"),
            BotCommand("exchanges", "Активные биржи"),
            BotCommand("market", "Рынок: новости и потенциал (Pro+)"),
            BotCommand("stats", "Версия, модель и аптайм"),
            BotCommand("id", "Ваш Telegram ID"),
            BotCommand("help", "Команды и справка"),
        ])
    except Exception as e:
        logger.debug("set_my_commands skipped: %s", e)
    return app


async def stop_bot(app: Application | None) -> None:
    if app is None:
        return
    try:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
    except Exception as e:
        logger.warning("Telegram bot stop error: %s", e)
    # закрываем туннели (ssh-процесс + cloudflared)
    _kill_proc(_tunnel.get("proc"))
    _tunnel["url"] = _tunnel["proc"] = None
    try:
        from pycloudflared import try_cloudflare
        if int(WEB_PORT) in try_cloudflare.running:
            try_cloudflare.terminate(int(WEB_PORT))
    except Exception:
        pass


_dns_patched = False


async def _patch_dns_for_telegram() -> None:
    """Обходит сломанный системный DNS для api.telegram.org через DoH."""
    global _dns_patched
    if _dns_patched:
        return
    ips = await _doh_resolve("api.telegram.org")
    if not ips:
        return
    original = socket.getaddrinfo

    def patched(host, port, *args, **kwargs):
        if host == "api.telegram.org":
            rows = []
            for ip in ips[:3]:
                rows.extend(original(ip, port, *args, **kwargs))
            return rows
        return original(host, port, *args, **kwargs)

    socket.getaddrinfo = patched
    _dns_patched = True
    logger.info("Telegram DNS patched via DoH: api.telegram.org -> %s", ", ".join(ips[:3]))


async def _main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # httpx пишет полный URL Telegram API, включая bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if not is_enabled():
        print(
            "Telegram-бот отключён. Сайт и терминал работают без Telegram: "
            "запустите web_app.py и откройте http://localhost:8000",
            flush=True,
        )
        return

    app = None
    while app is None:
        await _patch_dns_for_telegram()
        try:
            app = await start_bot()
            break
        except Exception as exc:
            logger.error(
                "Telegram API недоступен: %s. Повтор через 30 секунд.", exc
            )
            await asyncio.sleep(30)

    if app is None:
        print(
            "Токен Telegram-бота не задан. Добавьте TELEGRAM_BOT_TOKEN в .env.",
            flush=True,
        )
        return
    url, mode = await resolve_url()
    running = await check_program()
    logger.info("Telegram launcher started, url=%s mode=%s running=%s",
                url, mode, running)
    print(f"BOT READY url={url} mode={mode} running={running}", flush=True)
    await _push_fresh_card(app)
    watch_task = None
    if not os.getenv("APP_URL", "").strip():
        watch_task = asyncio.create_task(_tunnel_watchdog(app))
    market_task = asyncio.create_task(_market_digest_loop(app))
    try:
        await asyncio.Event().wait()
    finally:
        for task in (watch_task, market_task):
            if not task:
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await stop_bot(app)


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        print("Остановлено.")
