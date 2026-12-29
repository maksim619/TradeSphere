# ═══════════════════════════════════════════════════════════════
# TradeSphere — Android-версия (Kivy).
# Тот же функционал, неоновый стиль, 25 AI-провайдеров, 12 новостных
# сервисов, выбор языка RU/EN. Запускается на Android через main.py.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import os
import queue
import re
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from kivy.config import Config

Config.set("kivy", "exit_on_escape", "1")

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import platform as kivy_platform

from dotenv import load_dotenv

if getattr(sys, "frozen", False):
    _ROOT = Path(sys.executable).resolve().parent
else:
    _ROOT = Path(__file__).resolve().parent.parent


def asset_path(name: str) -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", _ROOT))
    else:
        base = _ROOT
    return base / "assets" / name


def _load_env_file(path: Path) -> None:
    # На Android .pyc-файлы ссылаются на несуществующие пути сборки,
    # поэтому load_dotenv() без пути (find_dotenv) падает при обходе кадров.
    try:
        if path.is_file():
            load_dotenv(path)
    except Exception:
        pass


_load_env_file(_ROOT / ".env")
if kivy_platform == "ios":
    _load_env_file(Path.home() / "Documents" / "TradeSphere" / ".env")
_data_env = os.getenv("ANDROID_PRIVATE") or os.getenv("APPDATA") or str(Path.home())
_load_env_file(Path(_data_env) / ".env")
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# На Android у OpenSSL может не быть системного хранилища CA —
# явно указываем certifi (или встроенный cacert.pem из assets).
try:
    _ca_bundle = ""
    try:
        import certifi as _certifi
        _ca_bundle = _certifi.where()
    except Exception:
        _ca_bundle = ""
    if not _ca_bundle or not os.path.isfile(_ca_bundle):
        _fallback_ca = _ROOT / "assets" / "cacert.pem"
        if _fallback_ca.is_file():
            _ca_bundle = str(_fallback_ca)
    if _ca_bundle and os.path.isfile(_ca_bundle):
        os.environ.setdefault("SSL_CERT_FILE", _ca_bundle)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", _ca_bundle)
        os.environ.setdefault("CURL_CA_BUNDLE", _ca_bundle)
except Exception:
    pass

if kivy_platform in ("android", "ios"):
    from app.mobile_http import install_requests_shim
    install_requests_shim()

import aiohttp

import app.ai.ai_providers as ai_providers
import app.core as core
import app.market.news as news_service
import app.settings_store as settings_store
from app.ai.http_client import close_session, get_session
from app.formatting import (
    format_analysis,
    format_consult,
    format_prices_result,
    format_recommend,
    format_signal,
    line_highlight_tags,
)
from app.help_content import get_help_text
from app.i18n import get_language, localize_text, set_language
from app.market.exchange import EXCHANGE_LABELS
from app.storage.database import init_db

BG = (0.008, 0.0235, 0.016, 1)
PANEL = (0.027, 0.063, 0.035, 1)
PANEL_2 = (0.039, 0.086, 0.051, 1)
INPUT_BG = (0.012, 0.043, 0.024, 1)
BORDER = (0.071, 0.227, 0.125, 1)
BORDER_SOFT = (0.051, 0.149, 0.090, 1)
GREEN = (0.0, 1.0, 0.4, 1)
GREEN_SOFT = (0.24, 1.0, 0.53, 1)
GREEN_DIM = (0.0, 0.66, 0.30, 1)
GREEN_DARK = (0.024, 0.141, 0.059, 1)
TEXT = (0.78, 0.91, 0.84, 1)
DIM = (0.30, 0.42, 0.34, 1)
RED = (1.0, 0.30, 0.37, 1)
YELLOW = (1.0, 0.82, 0.40, 1)
TAG_HEX = {"neon": "#00ff66", "red": "#ff4d5e", "yellow": "#ffd166"}


def _request_android_permissions() -> None:
    if kivy_platform != "android":
        return
    try:
        from android.permissions import Permission, request_permissions
        sdk = 0
        try:
            from jnius import autoclass
            sdk = int(autoclass("android.os.Build$VERSION").SDK_INT)
        except Exception:
            sdk = 0
        perms = []
        if sdk >= 33 or (sdk == 0 and hasattr(Permission, "READ_MEDIA_IMAGES")):
            media = getattr(Permission, "READ_MEDIA_IMAGES", None)
            if media is not None:
                perms.append(media)
        else:
            storage = getattr(Permission, "READ_EXTERNAL_STORAGE", None)
            if storage is not None:
                perms.append(storage)
        if perms:
            request_permissions(perms)
    except Exception:
        pass


class AsyncBridge:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self._queue: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def submit(self, coro, on_done, on_error) -> None:
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def _callback(fut):
            # Результат из фонового потока передаём через очередь,
            # которую опрашивает главный поток Kivy.
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                self._queue.put((on_error, exc))
            else:
                self._queue.put((on_done, result))

        future.add_done_callback(_callback)

    def poll(self) -> None:
        while True:
            try:
                callback, value = self._queue.get_nowait()
            except queue.Empty:
                return
            try:
                callback(value)
            except Exception:
                traceback.print_exc()

    def stop(self) -> None:
        try:
            asyncio.run_coroutine_threadsafe(close_session(), self.loop)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)


_KIVY_SYMBOLS = {
    "📈": ">", "💱": ">", "⚡": ">", "💡": ">", "🎓": ">", "📚": ">",
    "🧮": ">", "⚙": "", "❓": "?", "📰": "", "🏦": "", "🌐": "",
    "📷": "", "🖼": "", "📄": "", "📕": "", "▶": ">", "●": "",
    "⚠": "!", "■": ">", "▸": ">", "•": "*", "→": "->",
    "━": "=", "═": "=", "─": "-", "┃": "|", "│": "|",
    "›": ">", "«": "\"", "»": "\"",
}


def kivy_safe(text: str) -> str:
    """Убирает символы, которых нет в шрифте Kivy (эмодзи, псевдографика)."""
    text = str(text or "")
    for old, new in _KIVY_SYMBOLS.items():
        if old in text:
            text = text.replace(old, new)
    # Прочие эмодзи/пиктограммы вне базовой латиницы/кириллицы
    return re.sub(
        r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]",
        "",
        text,
    )


def escape_markup(text: str) -> str:
    text = kivy_safe(text)
    text = text.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")
    return text


def result_markup(text: str) -> str:
    text = localize_text(str(text))
    lines = []
    for line in text.split("\n"):
        tags = line_highlight_tags(line)
        escaped = escape_markup(line)
        if tags and tags[0] in TAG_HEX:
            lines.append(f"[color={TAG_HEX[tags[0]]}][b]{escaped}[/b][/color]")
        else:
            lines.append(escaped)
    return "\n".join(lines)


def _rich_kivy(text: str) -> str:
    pattern = re.compile(r"(\*\*.+?\*\*|__.+?__|!!.+?!!|~~.+?~~|\(\(.+?\|.+?\)\))")
    out = []
    pos = 0
    for m in pattern.finditer(text):
        out.append(escape_markup(text[pos:m.start()]))
        token = m.group(0)
        if token.startswith("**"):
            out.append(f"[color=#00ff66][b]{escape_markup(token[2:-2])}[/b][/color]")
        elif token.startswith("__"):
            out.append(f"[color=#ffd166][b]{escape_markup(token[2:-2])}[/b][/color]")
        elif token.startswith("!!"):
            out.append(f"[color=#ff4d5e][b]{escape_markup(token[2:-2])}[/b][/color]")
        elif token.startswith("~~"):
            out.append(f"[color=#4d6b56]{escape_markup(token[2:-2])}[/color]")
        else:
            label, url = token[2:-2].split("|", 1)
            out.append(f"[color=#66ffcc][u]{escape_markup(label)}[/u][/color]")
        pos = m.end()
    out.append(escape_markup(text[pos:]))
    return "".join(out)


def help_to_kivy_markup(text: str) -> str:
    lines_out = []
    for raw_line in text.split("\n"):
        line = kivy_safe(raw_line)
        if line.startswith("# "):
            lines_out.append(f"[size=22][color=#00ff66][b]{escape_markup(line[2:])}[/b][/color][/size]")
        elif line.startswith("## "):
            lines_out.append(f"[color=#4d6b56]{escape_markup(line[3:])}[/color]")
        elif line.startswith("[TOC]"):
            rest = line[5:]
            if "|" in rest:
                label, ref = rest.split("|", 1)
                lines_out.append(
                    f"  [color=#3dff88][u][ref={escape_markup(ref.strip())}]> "
                    f"{escape_markup(label)}[/ref][/u][/color]"
                )
            else:
                lines_out.append(f"  [color=#3dff88][u]> {escape_markup(rest)}[/u][/color]")
        elif line.startswith("> ["):
            rest = line[3:]
            heading = rest.split("] ", 1)[1] if "] " in rest else rest
            lines_out.append(f"\n[color=#00ff66][b]=== {escape_markup(heading)} ===[/b][/color]")
        elif line.startswith("- "):
            lines_out.append(f"  [color=#00ff66][b]>[/b][/color] {_rich_kivy(line[2:])}")
        elif line.startswith("* "):
            lines_out.append(f"      [color=#00ff66]*[/color] {_rich_kivy(line[2:])}")
        elif line.startswith("! "):
            lines_out.append(f"[color=#ffd166][b]{_rich_kivy(line[2:])}[/b][/color]")
        elif line.startswith("x "):
            lines_out.append(f"[color=#ff4d5e][b]{_rich_kivy(line[2:])}[/b][/color]")
        elif line.startswith("~~") and line.endswith("~~"):
            lines_out.append(f"[color=#4d6b56]{escape_markup(line[2:-2])}[/color]")
        elif not line.strip():
            lines_out.append("")
        else:
            lines_out.append(_rich_kivy(line))
    return "\n".join(lines_out)


class Separator(Widget):
    def __init__(self, **kwargs):
        super().__init__(size_hint_y=None, height=dp(1), **kwargs)
        with self.canvas:
            Color(*BORDER_SOFT)
            self._rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._redraw, size=self._redraw)

    def _redraw(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size


class Panel(BoxLayout):
    def __init__(self, title: str, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=0, **kwargs)
        self.bind(minimum_height=self.setter("height"))
        with self.canvas.before:
            Color(*BORDER)
            self._border = RoundedRectangle(radius=[dp(14)])
            Color(*PANEL)
            self._bg = RoundedRectangle(radius=[dp(13)])
        self.bind(pos=self._redraw, size=self._redraw)
        self.header = Label(
            text=title, color=GREEN_DIM, bold=True, font_size=sp(12),
            halign="left", valign="middle", size_hint_y=None, height=dp(38),
            padding=(dp(14), 0),
        )
        self.header.bind(size=lambda lbl, size: setattr(lbl, "text_size", (max(size[0] - 28, 50), None)))
        self.add_widget(self.header)
        self.add_widget(Separator())
        self.body = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(9),
            padding=[dp(14), dp(12)],
        )
        self.body.bind(minimum_height=self.body.setter("height"))
        self.add_widget(self.body)

    def _redraw(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._border.pos = (x, y)
        self._border.size = (w, h)
        self._bg.pos = (x + 1.2, y + 1.2)
        self._bg.size = (max(w - 2.4, 0), max(h - 2.4, 0))


class NeonButton(Button):
    def __init__(self, text="", *, danger=False, primary=False, **kwargs):
        self._fg = RED if danger else GREEN
        self._border_col = RED if danger else (GREEN if primary else GREEN_DIM)
        self._bg_col = (
            (0.094, 0.039, 0.047, 1) if danger
            else (GREEN_DARK if primary else PANEL_2)
        )
        self._bg_down = (0.14, 0.055, 0.065, 1) if danger else (0.04, 0.24, 0.10, 1)
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(44))
        super().__init__(
            text=text, color=self._fg, background_normal="", background_down="",
            background_color=(0, 0, 0, 0), bold=True, font_size=sp(12), **kwargs,
        )
        with self.canvas.before:
            self._border_color_instr = Color(*self._border_col)
            self._rr_border = RoundedRectangle(radius=[dp(10)])
            self._bg_color_instr = Color(*self._bg_col)
            self._rr_bg = RoundedRectangle(radius=[dp(9)])
        self.bind(pos=self._update_bg, size=self._update_bg, state=self._on_state_bg)
        self._update_bg()

    def _on_state_bg(self, *_args):
        col = self._bg_down if self.state == "down" else self._bg_col
        self._bg_color_instr.rgba = col
        self._update_bg()

    def _update_bg(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._rr_border.pos = (x, y)
        self._rr_border.size = (w, h)
        self._rr_bg.pos = (x + 1.4, y + 1.4)
        self._rr_bg.size = (max(w - 2.8, 0), max(h - 2.8, 0))


class NeonInput(TextInput):
    def __init__(self, **kwargs):
        # Многострочный режим: текст переносится на следующую строку,
        # а поле плавно увеличивается по высоте (до max_height).
        min_h = float(kwargs.pop("min_height", kwargs.pop("height", dp(46))))
        max_h = float(kwargs.pop("max_height", max(min_h * 3, dp(150))))
        kwargs["multiline"] = True
        kwargs["size_hint_y"] = None
        kwargs["height"] = min_h
        # Kivy по умолчанию ставит input_type='null' — на Android в этом
        # режиме системная экранная клавиатура не открывается.
        kwargs.setdefault("input_type", "text")
        is_password = bool(kwargs.get("password", False))
        kwargs.setdefault("keyboard_suggestions", not is_password)
        super().__init__(
            background_normal="", background_active="", background_color=(0, 0, 0, 0),
            foreground_color=TEXT, cursor_color=GREEN, hint_text_color=DIM,
            font_size=sp(14), padding=[dp(12), dp(10), dp(12), dp(10)], **kwargs,
        )
        self._min_h = min_h
        self._max_h = max_h
        self.bind(minimum_height=self._fit_height, width=self._fit_height, text=self._fit_height)
        Clock.schedule_once(lambda _dt: self._fit_height(), 0)
        with self.canvas.before:
            self._border_color_instr = Color(*BORDER)
            self._rr_border = RoundedRectangle(radius=[dp(10)])
            Color(*INPUT_BG)
            self._rr_bg = RoundedRectangle(radius=[dp(9)])
            # Возвращаем цвет текста после фоновых инструкций: состояние
            # цвета canvas наследуется основной канвой TextInput.
            Color(*self.foreground_color)
        self.bind(pos=self._update_bg, size=self._update_bg, focus=self._on_neon_focus)
        self._update_bg()

    def _fit_height(self, *_args):
        try:
            min_h = max(self._min_h, self.minimum_height + dp(18))
            self.height = min(self._max_h, min_h)
        except Exception:
            pass

    def _on_neon_focus(self, _inst, focused):
        # Важно: не переопределяем FocusBehavior._on_focus — иначе Kivy
        # не вызывает _bind_keyboard и нативная клавиатура не открывается.
        self._border_color_instr.rgba = GREEN_DIM if focused else BORDER
        self._update_bg()

    def on_touch_down(self, touch):
        if self.disabled or not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        result = super().on_touch_down(touch)
        if not self.focus:
            self.focus = True
        return result

    def _update_bg(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._rr_border.pos = (x, y)
        self._rr_border.size = (w, h)
        self._rr_bg.pos = (x + 1.4, y + 1.4)
        self._rr_bg.size = (max(w - 2.8, 0), max(h - 2.8, 0))


class DarkSpinnerOption(Button):
    def __init__(self, **kwargs):
        super().__init__(
            background_normal="", background_down="", background_color=PANEL_2,
            color=GREEN, font_size=sp(13), size_hint_y=None, height=dp(42), **kwargs,
        )


class DarkSpinner(Spinner):
    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(46))
        super().__init__(
            background_normal="", background_down="", background_color=(0, 0, 0, 0),
            color=GREEN, font_size=sp(13), option_cls=DarkSpinnerOption, **kwargs,
        )
        with self.canvas.before:
            Color(*BORDER)
            self._rr_border = RoundedRectangle(radius=[dp(10)])
            Color(*INPUT_BG)
            self._rr_bg = RoundedRectangle(radius=[dp(9)])
        self.bind(pos=self._update_bg, size=self._update_bg)
        self._update_bg()

    def _update_bg(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._rr_border.pos = (x, y)
        self._rr_border.size = (w, h)
        self._rr_bg.pos = (x + 1.4, y + 1.4)
        self._rr_bg.size = (max(w - 2.8, 0), max(h - 2.8, 0))


class DarkCheckBox(CheckBox):
    def __init__(self, **kwargs):
        super().__init__(color=GREEN, **kwargs)


class MenuIconButton(Button):
    """Кнопка-гамбургер (три полоски) в левом верхнем углу."""

    def __init__(self, **kwargs):
        super().__init__(
            background_normal="", background_down="", background_color=(0, 0, 0, 0),
            size_hint=(None, None), size=(dp(36), dp(36)), **kwargs,
        )
        with self.canvas.before:
            Color(*BORDER)
            self._bg_border = RoundedRectangle(radius=[dp(11)])
            Color(*PANEL_2)
            self._bg = RoundedRectangle(radius=[dp(10)])
        with self.canvas.after:
            Color(*GREEN)
            self._bars = [Rectangle() for _ in range(3)]
        self.bind(pos=self._update, size=self._update)
        self._update()

    def _update(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._bg_border.pos = (x, y)
        self._bg_border.size = (w, h)
        self._bg.pos = (x + 1.3, y + 1.3)
        self._bg.size = (max(w - 2.6, 0), max(h - 2.6, 0))
        line_w = dp(18)
        line_h = dp(2.4)
        gap = dp(5.0)
        start_x = x + (w - line_w) / 2
        total_h = line_h * 3 + gap * 2
        start_y = y + (h - total_h) / 2
        for i, bar in enumerate(self._bars):
            bar.pos = (start_x, start_y + (2 - i) * (line_h + gap))
            bar.size = (line_w, line_h)


class DrawerItemButton(Button):
    """Пункт вертикального меню с закруглённой подсветкой."""

    def __init__(self, text="", **kwargs):
        super().__init__(
            text=text, color=TEXT, background_normal="", background_down="",
            background_color=(0, 0, 0, 0), bold=False, font_size=sp(13),
            halign="left", valign="middle", size_hint_y=None, height=dp(48), **kwargs,
        )
        with self.canvas.before:
            self._border_instr = Color(0, 0, 0, 0)
            self._rr_border = RoundedRectangle(radius=[dp(11)])
            self._bg_instr = Color(0, 0, 0, 0)
            self._rr_bg = RoundedRectangle(radius=[dp(10)])
        self.bind(pos=self._update_bg, size=self._update_bg)
        self._update_bg()

    def set_active(self, active: bool) -> None:
        if active:
            self._bg_instr.rgba = GREEN_DARK
            self._border_instr.rgba = (GREEN_DIM[0], GREEN_DIM[1], GREEN_DIM[2], 0.85)
            self.color = GREEN
            self.bold = True
        else:
            self._bg_instr.rgba = (0, 0, 0, 0)
            self._border_instr.rgba = (0, 0, 0, 0)
            self.color = TEXT
            self.bold = False

    def _update_bg(self, *_args):
        x, y = self.pos
        w, h = self.size
        self._rr_border.pos = (x, y)
        self._rr_border.size = (w, h)
        self._rr_bg.pos = (x + 1.2, y + 1.2)
        self._rr_bg.size = (max(w - 2.4, 0), max(h - 2.4, 0))


GALLERY_REQUEST_CODE = 0x5453


def _get_android_activity():
    try:
        from android import mActivity
        return mActivity
    except Exception:
        pass
    try:
        from org.kivy.android import PythonActivity
        return PythonActivity.mActivity
    except Exception:
        return None


class TradeSphereAndroidApp(App):
    title = "TradeSphere — AI Trading Terminal"

    NAV = [
        ("chart", "АНАЛИЗ"),
        ("compare", "СРАВНЕНИЕ"),
        ("signals", "СИГНАЛЫ"),
        ("recommend", "ПРОГНОЗ"),
        ("consult", "КОНСУЛЬТАНТ"),
        ("knowledge", "ЗНАНИЯ"),
        ("calculator", "КАЛЬКУЛЯТОР"),
        ("settings", "НАСТРОЙКИ"),
        ("help", "ПОМОЩЬ"),
    ]

    def _write_startup_error(self, text: str) -> None:
        try:
            print("TRADESPHERE STARTUP ERROR:\n" + text)
        except Exception:
            pass
        candidates = []
        private = os.getenv("ANDROID_PRIVATE", "").strip()
        if private:
            candidates.append(Path(private) / "TradeSphere_error.txt")
        candidates.append(Path("/storage/emulated/0/Download/TradeSphere_error.txt"))
        try:
            candidates.append(Path.home() / "Documents" / "TradeSphere_error.txt")
        except Exception:
            pass
        for target in candidates:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            except Exception:
                pass

    def on_start(self):
        if kivy_platform == "android":
            try:
                from android import activity as android_activity
                android_activity.bind(on_activity_result=self._on_android_activity_result)
            except Exception:
                pass
        Clock.schedule_once(lambda _dt: _request_android_permissions(), 0.6)
        if getattr(self, "_startup_error", None):
            Clock.schedule_once(
                lambda _dt: self._popup_message(
                    "Ошибка базы данных", str(self._startup_error),
                ),
                0.8,
            )

    def build(self):
        Window.clearcolor = BG
        try:
            # Не сдвигаем весь экран при открытии клавиатуры.
            Window.softinput_mode = ""
        except Exception:
            pass
        try:
            icon = asset_path("icon.png")
            if icon.exists():
                Window.set_icon(str(icon))
        except Exception:
            pass
        self._startup_error = None
        try:
            init_db()
            settings_store.init_settings_db()
            core.init_core()
        except Exception as exc:  # noqa: BLE001
            import traceback as _tb
            self._startup_error = f"{type(exc).__name__}: {exc}"
            self._write_startup_error(_tb.format_exc())

        self.lang = get_language()
        self.bridge = AsyncBridge()
        self._last_analysis_answer = ""
        self._answer_popup = None
        self._online_busy = False
        self._settings_state: dict = {}
        self._news_state: dict = {}
        self._provider_by_label: dict[str, dict] = {}
        self._knowledge_cache: list[dict] = []
        self._image_path: str | None = None
        self._logo_texture = None

        self.container = FloatLayout()
        self.menu_open = False
        self._page_inners = []
        Window.bind(size=self._on_window_resize)
        if kivy_platform == "android":
            Window.bind(on_keyboard=self._on_keyboard)
        self._build_root()
        Clock.schedule_interval(lambda _dt: self.bridge.poll(), 0.05)
        Clock.schedule_once(lambda _dt: self._check_connectivity(), 0.5)
        Clock.schedule_once(lambda _dt: self._warmup_ai(), 1.2)
        Clock.schedule_interval(lambda _dt: self._check_connectivity(), 30)
        return self.container

    def on_stop(self):
        try:
            Window.unbind(on_keyboard=self._on_keyboard)
        except Exception:
            pass
        try:
            self.bridge.stop()
        except Exception:
            pass

    def _on_keyboard(self, _window, key, *_args) -> bool:
        # Аппаратная кнопка «Назад» на Android: сначала закрывает меню,
        # затем возвращает на главный экран, и только потом выходит из приложения.
        if key != 27:
            return False
        if getattr(self, "menu_open", False):
            self._close_menu()
            return True
        if getattr(self, "current_page", "chart") != "chart":
            self._switch_page("chart")
            return True
        return False

    def _loc(self, text: str) -> str:
        return localize_text(text)

    def _build_root(self) -> None:
        old_popup = getattr(self, "_answer_popup", None)
        if old_popup is not None:
            try:
                old_popup.dismiss()
            except Exception:
                pass
            self._answer_popup = None
        self.container.clear_widgets()
        self.pages: dict[str, ScrollView] = {}
        self.menu_items: dict[str, Button] = {}
        self._page_inners = []
        self.current_page = "chart"
        self.menu_open = False
        self.analysis_exchange_labels = self._analysis_exchange_choices()
        self.signal_exchange_labels = self._signal_exchange_choices()
        self.category_labels = {
            self._loc(v["label"]): k for k, v in core.ASSET_CATEGORIES.items()
        }
        self.root = BoxLayout(orientation="vertical", spacing=0, size_hint=(1, 1))
        self.root.add_widget(self._build_header())
        self.page_container = BoxLayout(orientation="vertical")
        self.root.add_widget(self.page_container)
        self.container.add_widget(self.root)

        self._build_chart_page()
        self._build_compare_page()
        self._build_signals_page()
        self._build_recommend_page()
        self._build_consult_page()
        self._build_knowledge_page()
        self._build_calculator_page()
        self._build_settings_page()
        self._build_help_page()
        self._build_drawer()
        self._translate_widget_tree(self.container)
        for page_scroll in self.pages.values():
            self._translate_widget_tree(page_scroll)
        self._update_page_layout()
        self._load_ai_state()
        self._load_vision_state()
        self._load_news_state()
        self._load_exchanges_state()
        self._refresh_knowledge()
        self._refresh_header()
        self._switch_page("settings" if getattr(self, "_rebuild_target", None) == "settings" else "chart")
        self._rebuild_target = None

    def _on_window_resize(self, *_args) -> None:
        Clock.schedule_once(lambda _dt: self._update_page_layout(), 0)

    def _update_page_layout(self) -> None:
        width = Window.width or dp(360)
        content_w = min(max(width - dp(20), dp(260)), dp(560))
        side = max(dp(10), (width - content_w) / 2)
        for inner in getattr(self, "_page_inners", []):
            try:
                inner.padding = [side, dp(10), side, dp(12)]
            except Exception:
                pass
        drawer = getattr(self, "drawer", None)
        if drawer is not None:
            new_w = min(dp(292), max(dp(240), width * 0.84))
            drawer.width = new_w
            if not getattr(self, "menu_open", False):
                drawer.x = -new_w
            else:
                drawer.x = 0
            self._drawer_redraw()
        if hasattr(self, "drawer_scrim"):
            if getattr(self, "menu_open", False):
                self.drawer_scrim.size_hint = (1, 1)
            elif getattr(self, "drawer_scrim", None) is not None:
                self.drawer_scrim.size = (0, 0)

    def _translate_widget_tree(self, widget) -> None:
        if isinstance(widget, (Label, Button)) and not isinstance(widget, Spinner):
            if isinstance(widget.text, str) and widget.text:
                text = self._loc(widget.text) if self.lang == "en" else widget.text
                widget.text = kivy_safe(text)
        for child in list(widget.children):
            self._translate_widget_tree(child)

    def _rebuild_for_language(self) -> None:
        self.lang = get_language()
        self._rebuild_target = "settings"
        self._build_root()

    # ─── Общие элементы ─────────────────────────────────────
    def _header_label(self, text, color=TEXT, size=12, bold=False, **kw):
        return Label(
            text=text, color=color, font_size=sp(size), bold=bold,
            size_hint_y=None, height=dp(24), **kw,
        )

    def _wrap_label(self, text="", color=TEXT, size=11, bold=False):
        lbl = Label(
            text=text, color=color, font_size=sp(size), bold=bold,
            halign="left", valign="top", size_hint_y=None,
        )
        lbl.bind(width=lambda l, w: setattr(l, "text_size", (max(w - 12, 50), None)))
        lbl.bind(texture_size=lambda l, ts: setattr(l, "height", max(ts[1] + 6, 22)))
        return lbl

    def _field(self, caption: str, widget):
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        box.bind(minimum_height=box.setter("height"))
        label_text = self._loc(caption) if self.lang == "en" else caption
        box.add_widget(self._header_label(label_text.upper(), DIM, 10, True))
        box.add_widget(widget)
        return box

    def _result_label(self, busy_text=""):
        lbl = Label(
            text=result_markup(busy_text), markup=True, color=TEXT,
            font_size=sp(13), halign="left", valign="top", size_hint_y=None,
        )
        lbl.bind(width=lambda l, w: setattr(l, "text_size", (max(w - 8, 50), None)))
        lbl.bind(texture_size=lambda l, ts: setattr(l, "height", max(ts[1] + 10, 40)))
        return lbl

    def _set_result(self, label: Label, text: str) -> None:
        label.text = result_markup(text)

    def _scroll_page(self, key: str) -> BoxLayout:
        scroll = ScrollView(
            size_hint=(1, 1), bar_width=dp(4), bar_color=GREEN_DIM,
            bar_inactive_color=BORDER, scroll_type=["bars", "content"],
        )
        inner = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(12),
            padding=[dp(10), dp(10), dp(10), dp(14)],
        )
        inner.bind(minimum_height=inner.setter("height"))
        scroll.add_widget(inner)
        self.pages[key] = scroll
        self._page_inners = getattr(self, "_page_inners", [])
        self._page_inners.append(inner)
        return inner

    def _run(self, coro, on_done, on_error, result_label: Label | None = None,
             busy: str = "Выполняется запрос..."):
        if result_label is not None:
            self._set_result(result_label, busy)

        def _err(exc: Exception) -> None:
            if result_label is not None:
                self._set_result(result_label, self._loc(f"ОШИБКА: {exc}"))
            else:
                self._popup_message("Ошибка", str(exc))

        self.bridge.submit(coro, on_done, _err)

    def _popup_message(self, title: str, message: str) -> None:
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        box.add_widget(self._wrap_label(self._loc(message), TEXT, 12))
        btn = NeonButton(text="OK", primary=True, size_hint_x=1)
        box.add_widget(btn)
        popup = Popup(title=self._loc(title), content=box, size_hint=(0.9, None), height=dp(230))
        btn.bind(on_press=lambda *_: popup.dismiss())
        popup.open()

    def _show_answer_popup(self, title: str, text: str) -> None:
        old = getattr(self, "_answer_popup", None)
        if old is not None:
            try:
                old.dismiss()
            except Exception:
                pass
        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        scroll = ScrollView(
            size_hint=(1, 1), bar_width=dp(4), bar_color=GREEN_DIM,
            bar_inactive_color=BORDER, scroll_type=["bars", "content"],
        )
        label = Label(
            text=result_markup(text), markup=True, color=TEXT,
            font_size=sp(12), halign="left", valign="top", size_hint_y=None,
        )
        label.bind(width=lambda l, w: setattr(l, "text_size", (max(w - 16, 50), None)))
        label.bind(texture_size=lambda l, ts: setattr(l, "height", max(ts[1] + 10, 40)))
        scroll.add_widget(label)
        box.add_widget(scroll)
        btn_row = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8),
        )
        copy_btn = NeonButton(text=self._loc("КОПИРОВАТЬ"))
        close_btn = NeonButton(text=self._loc("ЗАКРЫТЬ"), primary=True)

        def _copy(*_):
            try:
                Clipboard.copy(text)
                copy_btn.text = self._loc("СКОПИРОВАНО")
            except Exception:
                pass

        copy_btn.bind(on_press=_copy)
        close_btn.bind(on_press=lambda *_: popup.dismiss())
        btn_row.add_widget(copy_btn)
        btn_row.add_widget(close_btn)
        box.add_widget(btn_row)
        popup = Popup(
            title=self._loc(title), content=box, size_hint=(0.95, 0.9),
            title_size=sp(14), title_color=GREEN,
        )
        self._answer_popup = popup
        popup.open()

    # ─── Шапка и навигация ──────────────────────────────────
    def _build_header(self) -> BoxLayout:
        wrapper = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(78), spacing=0)
        with wrapper.canvas.before:
            Color(*PANEL_2)
            self._hdr_bg = Rectangle(pos=wrapper.pos, size=wrapper.size)
        wrapper.bind(
            pos=lambda w, p: setattr(self._hdr_bg, "pos", p),
            size=lambda w, s: setattr(self._hdr_bg, "size", s),
        )
        # Верхняя строка: три полоски меню + название программы (без логотипа)
        top = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=dp(46),
            padding=[dp(10), dp(6), dp(10), 0], spacing=dp(10),
        )
        self.menu_button = MenuIconButton()
        self.menu_button.bind(
            on_release=lambda *_: self._close_menu() if self.menu_open else self._open_menu()
        )
        top.add_widget(self.menu_button)
        title_lbl = Label(
            text="TRADESPHERE", color=GREEN, bold=True, font_size=sp(16),
            halign="left", valign="middle",
        )
        title_lbl.bind(size=lambda l, s: setattr(l, "text_size", (s[0], None)))
        top.add_widget(title_lbl)
        self.status_label = Label(
            text="...", color=YELLOW, bold=True, font_size=sp(11),
            size_hint_x=None, width=dp(82), halign="right", valign="middle",
        )
        self.status_label.bind(size=lambda l, s: setattr(l, "text_size", (s[0], None)))
        top.add_widget(self.status_label)
        wrapper.add_widget(top)
        bottom = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=dp(30),
            padding=[dp(14), 0, dp(10), dp(4)], spacing=dp(8),
        )
        self.ai_label = Label(
            text="AI: —", color=DIM, font_size=sp(10),
            halign="left", valign="middle",
        )
        self.ai_label.bind(size=lambda l, s: setattr(l, "text_size", (s[0], None)))
        bottom.add_widget(self.ai_label)
        wrapper.add_widget(bottom)
        wrapper.add_widget(Separator())
        return wrapper

    def _build_drawer(self) -> None:
        self.drawer_scrim = Button(
            background_normal="", background_down="", background_color=(0, 0, 0, 1),
            opacity=0, disabled=True, size_hint=(None, None), size=(0, 0), pos_hint={"x": 0, "y": 0},
        )
        self.drawer_scrim.bind(on_release=lambda *_: self._close_menu())
        self.container.add_widget(self.drawer_scrim)

        width = min(dp(292), max(dp(240), (Window.width or dp(360)) * 0.84))
        self.drawer = BoxLayout(
            orientation="vertical", size_hint=(None, 1), width=width,
            x=-width, y=0, spacing=0,
        )
        with self.drawer.canvas.before:
            Color(*PANEL)
            self._drawer_bg = Rectangle(pos=self.drawer.pos, size=self.drawer.size)
            Color(*BORDER)
            self._drawer_line = Line(points=[0, 0, 0, 0], width=1.2)
        self.drawer.bind(pos=self._drawer_redraw, size=self._drawer_redraw)

        head = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=dp(82),
            spacing=dp(10), padding=[dp(14), dp(12)],
        )
        icon_path = asset_path("icon.png")
        if icon_path.exists():
            head.add_widget(Image(
                source=str(icon_path), size_hint=(None, None), size=(dp(48), dp(48)),
            ))
        title_box = BoxLayout(orientation="vertical", spacing=0)
        title = Label(
            text="TRADESPHERE", color=GREEN, bold=True, font_size=sp(17),
            halign="left", valign="middle",
        )
        title.bind(size=lambda l, s: setattr(l, "text_size", (s[0], None)))
        title_box.add_widget(title)
        subtitle = Label(
            text=self._loc("AI-ТЕРМИНАЛ"), color=DIM, font_size=sp(10),
            halign="left", valign="middle",
        )
        subtitle.bind(size=lambda l, s: setattr(l, "text_size", (s[0], None)))
        title_box.add_widget(subtitle)
        head.add_widget(title_box)
        close_btn = Button(
            text="X", color=GREEN, background_normal="", background_down="",
            background_color=(0, 0, 0, 0), bold=True, font_size=sp(14),
            size_hint=(None, None), size=(dp(36), dp(36)),
        )
        close_btn.bind(on_release=lambda *_: self._close_menu())
        head.add_widget(close_btn)
        self.drawer.add_widget(head)
        self.drawer.add_widget(Separator())

        scroll = ScrollView(size_hint=(1, 1), bar_width=dp(3), bar_color=GREEN_DIM)
        items = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(4),
            padding=[dp(10), dp(10)],
        )
        items.bind(minimum_height=items.setter("height"))
        for key, label in self.NAV:
            display = self._loc(label) if self.lang == "en" else label
            btn = DrawerItemButton(text=display)
            btn.text_size = (width - dp(44), dp(48))
            btn.padding = (dp(18), 0)
            btn.bind(on_release=lambda _b, k=key: self._select_menu(k))
            self.menu_items[key] = btn
            items.add_widget(btn)
        scroll.add_widget(items)
        self.drawer.add_widget(scroll)
        self.drawer.add_widget(Separator())
        self.drawer.add_widget(Label(
            text="v0.9.7 · ANDROID", color=DIM, font_size=sp(9),
            size_hint_y=None, height=dp(34), halign="left", valign="middle",
            text_size=(width - dp(28), dp(34)), padding=(dp(14), 0),
        ))
        self.container.add_widget(self.drawer)

    def _drawer_redraw(self, *_args) -> None:
        d = self.drawer
        self._drawer_bg.pos = d.pos
        self._drawer_bg.size = d.size
        self._drawer_line.points = [d.x + d.width, d.y, d.x + d.width, d.y + d.height]

    def _open_menu(self) -> None:
        if getattr(self, "menu_open", False):
            return
        self.menu_open = True
        self.drawer.width = min(dp(292), max(dp(240), (Window.width or dp(360)) * 0.84))
        self.drawer_scrim.size_hint = (1, 1)
        self.drawer_scrim.disabled = False
        self.drawer_scrim.opacity = 0
        Animation(opacity=0.55, duration=0.16).start(self.drawer_scrim)
        Animation(x=0, duration=0.22, t="out_quad").start(self.drawer)

    def _close_menu(self) -> None:
        if not getattr(self, "menu_open", False):
            return
        self.menu_open = False
        Animation(opacity=0.0, duration=0.14).start(self.drawer_scrim)
        Animation(x=-self.drawer.width, duration=0.2, t="out_quad").start(self.drawer)
        Clock.schedule_once(self._finish_close_menu, 0.24)

    def _finish_close_menu(self, _dt) -> None:
        if not getattr(self, "menu_open", False) and hasattr(self, "drawer_scrim"):
            # Нулевой размер обязателен: даже disabled-виджет в Kivy
            # перехватывает касания, если попадает под точку нажатия.
            self.drawer_scrim.disabled = True
            self.drawer_scrim.size_hint = (None, None)
            self.drawer_scrim.size = (0, 0)
            self.drawer_scrim.opacity = 0

    def _select_menu(self, key: str) -> None:
        self._switch_page(key)
        self._close_menu()

    def _switch_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.current_page = key
        self.page_container.clear_widgets()
        self.page_container.add_widget(self.pages[key])
        for name, btn in self.menu_items.items():
            btn.set_active(name == key)

    def _refresh_header(self) -> None:
        cfg = ai_providers.get_ai_config()
        if cfg["configured"]:
            self.ai_label.text = self._loc(f"AI: {cfg['label']} · {cfg['model']}")
            self.ai_label.color = GREEN_DIM
        else:
            self.ai_label.text = self._loc("AI не настроен")
            self.ai_label.color = YELLOW

    async def _ping_internet(self) -> bool:
        session = get_session()
        urls = (
            "https://api.binance.com/api/v3/ping",
            "https://api.bybit.com/v5/market/time",
            "https://api.coingecko.com/api/v3/ping",
        )

        async def _one(url: str) -> bool:
            try:
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=7),
                ) as resp:
                    return resp.status == 200
            except Exception:
                return False

        tasks = [asyncio.create_task(_one(url)) for url in urls]
        try:
            done, pending = await asyncio.wait(
                tasks, timeout=7.5, return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                try:
                    if task.result():
                        return True
                except Exception:
                    pass
            # Ждём остальные до общего таймаута
            for task in pending:
                try:
                    result = await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
                    if result:
                        return True
                except Exception:
                    continue
            return False
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()

    def _apply_status(self, ok: bool) -> None:
        self.status_label.text = "ONLINE" if ok else "OFFLINE"
        self.status_label.color = GREEN if ok else RED

    def _check_connectivity(self) -> None:
        if self._online_busy:
            return
        self._online_busy = True

        def _done(ok: bool) -> None:
            self._online_busy = False
            self._apply_status(ok)

        def _error(_exc: Exception) -> None:
            self._online_busy = False
            self._apply_status(False)

        self.bridge.submit(self._ping_internet(), _done, _error)

    def _warmup_ai(self) -> None:
        cfg = ai_providers.get_ai_config()
        if not cfg["configured"]:
            return

        def _ok(_models) -> None:
            self.ai_label.text = self._loc(f"AI: {cfg['label']} · {cfg['model']} · подключено")
            self.ai_label.color = GREEN

        def _fail(_exc: Exception) -> None:
            self.ai_label.text = self._loc(f"AI: {cfg['label']} · ошибка подключения")
            self.ai_label.color = RED

        self.bridge.submit(ai_providers.fetch_provider_models(cfg), _ok, _fail)

    # ─── Выбор файлов ───────────────────────────────────────
    def _initial_dir(self) -> str:
        if kivy_platform == "ios":
            docs = Path.home() / "Documents"
            if docs.is_dir():
                return str(docs)
        for path in (
            "/storage/emulated/0/Pictures/Screenshots",
            "/storage/emulated/0/DCIM/Screenshots",
            "/storage/emulated/0/Pictures",
            "/storage/emulated/0/Download",
            "/storage/emulated/0",
            str(Path.home()),
        ):
            if os.path.isdir(path):
                return path
        return str(_ROOT)

    def _pick_file(self, title: str, filters: list[str], on_selected) -> None:
        content = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        try:
            chooser = FileChooserListView(path=self._initial_dir(), filters=filters)
        except Exception:
            chooser = FileChooserListView(path=str(Path.home()))
        content.add_widget(chooser)
        buttons = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        select_btn = NeonButton(text="ВЫБРАТЬ", primary=True)
        cancel_btn = NeonButton(text="ОТМЕНА")
        buttons.add_widget(select_btn)
        buttons.add_widget(cancel_btn)
        content.add_widget(buttons)
        popup = Popup(title=self._loc(title), content=content, size_hint=(0.96, 0.96))
        if self.lang == "en":
            select_btn.text = "SELECT"
            cancel_btn.text = "CANCEL"

        def _select(*_args):
            if chooser.selection:
                path = chooser.selection[0]
                popup.dismiss()
                on_selected(path)

        select_btn.bind(on_press=_select)
        cancel_btn.bind(on_press=lambda *_: popup.dismiss())
        popup.open()

    # ─── Анализ графика ─────────────────────────────────────
    def _build_chart_page(self) -> None:
        page = self._scroll_page("chart")
        panel = Panel("> АНАЛИЗ ГРАФИКА")
        page.add_widget(panel)
        self.upload_label = self._wrap_label(
            "НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ\n(PNG, JPG, WEBP, BMP — до 30 МБ)", GREEN, 12, True,
        )
        btn_text = (
            "ВЫБРАТЬ ИЗ ГАЛЕРЕИ" if kivy_platform == "android" else "ВЫБРАТЬ СКРИНШОТ"
        )
        upload_btn = NeonButton(text=btn_text, primary=True)
        upload_btn.bind(on_press=lambda *_: self._pick_image())
        panel.body.add_widget(upload_btn)
        panel.body.add_widget(self.upload_label)
        self.upload_preview = Image(
            source="", size_hint_y=None, height=0, opacity=0, fit_mode="contain",
        )
        panel.body.add_widget(self.upload_preview)
        self.analysis_exchange_sp = DarkSpinner(
            text=next(iter(self.analysis_exchange_labels), self._loc("Авто")),
            values=list(self.analysis_exchange_labels.keys()),
        )
        self._tf_labels = {self._loc(v): v for v in core.TF_OPTIONS}
        self.analysis_tf_sp = DarkSpinner(
            text=self._loc("Авто"), values=list(self._tf_labels.keys()),
        )
        self.analysis_prefs_input = NeonInput(hint_text=self._loc("BTC скальпинг, EURUSD H1..."))
        panel.body.add_widget(self._field("Биржа / платформа", self.analysis_exchange_sp))
        panel.body.add_widget(self._field("Таймфрейм", self.analysis_tf_sp))
        panel.body.add_widget(self._field("Пожелания (тикер и стиль)", self.analysis_prefs_input))
        kb_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        self.analysis_kb_cb = DarkCheckBox(active=True, size_hint=(None, None), size=(dp(30), dp(30)))
        kb_row.add_widget(self.analysis_kb_cb)
        kb_row.add_widget(self._header_label(self._loc("Использовать базу знаний"), TEXT, 11))
        panel.body.add_widget(kb_row)
        action_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        paste_btn = NeonButton(text="ВСТАВИТЬ СКРИНШОТ")
        paste_btn.bind(on_press=lambda *_: self._paste_image())
        run_btn = NeonButton(text="ЗАПУСТИТЬ АНАЛИЗ", primary=True)
        run_btn.bind(on_press=lambda *_: self._run_analysis())
        action_row.add_widget(paste_btn)
        action_row.add_widget(run_btn)
        panel.body.add_widget(action_row)
        result_panel = Panel("> РЕЗУЛЬТАТ")
        self.analysis_result = self._result_label()
        result_panel.body.add_widget(self.analysis_result)
        open_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        open_btn = NeonButton(text="ОТКРЫТЬ ОКНО ОТВЕТА")
        open_btn.bind(on_press=lambda *_: self._open_last_analysis_answer())
        open_row.add_widget(open_btn)
        result_panel.body.add_widget(open_row)
        page.add_widget(result_panel)

    def _cache_dir(self) -> Path:
        if kivy_platform == "android":
            try:
                activity = _get_android_activity()
                if activity is not None:
                    return Path(activity.getCacheDir().getAbsolutePath())
            except Exception:
                pass
            private = os.getenv("ANDROID_PRIVATE", "").strip()
            if private:
                return Path(private) / "cache"
        if kivy_platform == "ios":
            return Path.home() / "Documents" / "TradeSphere" / "cache"
        return Path(tempfile.gettempdir()) / "TradeSphere"

    def _open_android_gallery(self) -> bool:
        try:
            from jnius import autoclass
            activity = _get_android_activity()
            if activity is None:
                return False
            Intent = autoclass("android.content.Intent")
            Images = autoclass("android.provider.MediaStore$Images$Media")
            intent = Intent("android.intent.action.PICK")
            intent.setData(Images.EXTERNAL_CONTENT_URI)
            intent.setType("image/*")
            intent.addFlags(1)  # FLAG_GRANT_READ_URI_PERMISSION
            activity.startActivityForResult(intent, GALLERY_REQUEST_CODE)
            return True
        except Exception as exc:
            try:
                print("Gallery picker error:", exc)
            except Exception:
                pass
            return False

    def _on_android_activity_result(self, request_code, result_code, intent) -> None:
        if request_code != GALLERY_REQUEST_CODE:
            return
        if result_code != -1 or intent is None:
            return
        try:
            uri = intent.getData()
        except Exception:
            uri = None
        if uri is None:
            return
        path = self._resolve_gallery_uri(uri)
        if path:
            Clock.schedule_once(lambda _dt, p=path: self._set_image_path(p), 0)

    def _copy_content_uri_to_cache(self, uri, prefix: str = "gallery") -> str | None:
        activity = _get_android_activity()
        if activity is None:
            return None
        try:
            from jnius import autoclass
            resolver = activity.getContentResolver()
            cache_dir = self._cache_dir()
            cache_dir.mkdir(parents=True, exist_ok=True)
            dest = cache_dir / f"{prefix}_{int(time.time() * 1000)}.img"
            copied = False
            try:
                stream = resolver.openInputStream(uri)
                if stream is not None:
                    try:
                        FileUtils = autoclass("android.os.FileUtils")
                        FileOutputStream = autoclass("java.io.FileOutputStream")
                        out_stream = FileOutputStream(str(dest))
                        try:
                            FileUtils.copy(stream, out_stream)
                            copied = True
                        finally:
                            try:
                                out_stream.close()
                            except Exception:
                                pass
                    finally:
                        try:
                            stream.close()
                        except Exception:
                            pass
            except Exception:
                copied = False
            if not copied or not dest.is_file() or dest.stat().st_size == 0:
                try:
                    stream2 = resolver.openInputStream(uri)
                    if stream2 is not None:
                        try:
                            Files = autoclass("java.nio.file.Files")
                            Paths = autoclass("java.nio.file.Paths")
                            Files.copy(stream2, Paths.get(str(dest)))
                            copied = True
                        finally:
                            try:
                                stream2.close()
                            except Exception:
                                pass
                except Exception:
                    copied = False
            if copied and dest.is_file() and dest.stat().st_size > 0:
                return str(dest)
        except Exception as exc:
            try:
                print("Content URI copy error:", exc)
            except Exception:
                pass
        return None

    def _resolve_gallery_uri(self, uri) -> str | None:
        activity = _get_android_activity()
        if activity is None:
            return None
        resolver = activity.getContentResolver()
        # 1) Прямой путь файла из MediaStore (работает для галереи)
        try:
            cursor = resolver.query(uri, None, None, None, None)
            if cursor is not None:
                try:
                    if cursor.moveToFirst():
                        idx = cursor.getColumnIndex("_data")
                        if idx >= 0:
                            direct = cursor.getString(idx)
                            if direct and os.path.isfile(direct):
                                return direct
                finally:
                    cursor.close()
        except Exception:
            pass
        # 2) Копирование content:// в кэш приложения
        return self._copy_content_uri_to_cache(uri, "gallery")

    def _android_clipboard_image(self) -> str | None:
        try:
            from jnius import autoclass
            activity = _get_android_activity()
            if activity is None:
                return None
            Context = autoclass("android.content.Context")
            clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE)
            if clipboard is None:
                return None
            primary = clipboard.getPrimaryClip()
            if primary is None:
                return None
            for index in range(primary.getItemCount()):
                item = primary.getItemAt(index)
                if item is None:
                    continue
                uri = item.getUri()
                if uri is None:
                    intent = item.getIntent()
                    if intent is not None:
                        uri = intent.getData()
                if uri is not None:
                    path = self._copy_content_uri_to_cache(uri, "clipboard")
                    if path:
                        return path
                text = item.getText()
                if text is not None:
                    candidate = str(text).strip().strip("\"'")
                    if candidate.lower().startswith("file://"):
                        candidate = candidate[7:]
                    if candidate and os.path.isfile(candidate):
                        return candidate
        except Exception as exc:
            try:
                print("Android clipboard image error:", exc)
            except Exception:
                pass
        return None

    def _desktop_clipboard_image(self) -> str | None:
        try:
            from PIL import Image as PILImage, ImageGrab
            data = ImageGrab.grabclipboard()
        except Exception:
            return None
        if isinstance(data, PILImage.Image):
            try:
                cache_dir = self._cache_dir()
                cache_dir.mkdir(parents=True, exist_ok=True)
                target = cache_dir / f"clipboard_{int(time.time() * 1000)}.png"
                if data.mode in ("RGBA", "P", "LA"):
                    data = data.convert("RGB")
                data.save(target, format="PNG")
                return str(target)
            except Exception as exc:
                print("Clipboard image save error:", exc)
                return None
        if isinstance(data, list):
            for item in data:
                candidate = Path(str(item))
                if candidate.is_file() and candidate.suffix.lower() in (
                    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif",
                ):
                    return str(candidate)
        return None

    def _pick_image(self) -> None:
        if kivy_platform == "android" and self._open_android_gallery():
            return

        def _selected(path: str) -> None:
            if not self._set_image_path(path):
                return

        self._pick_file(
            "Выберите скриншот графика",
            ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp"],
            _selected,
        )

    def _set_image_path(self, path: str) -> bool:
        file_path = Path(path)
        if not file_path.is_file():
            self._popup_message("TradeSphere", "Файл не найден.")
            return False
        try:
            size_bytes = file_path.stat().st_size
            if size_bytes <= 0:
                raise ValueError("пустой файл")
            if size_bytes > 30 * 1024 * 1024:
                raise ValueError("файл больше 30 МБ")
            from PIL import Image as PILImage
            with PILImage.open(file_path) as img:
                img.load()
                width, height = img.size
                if file_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                    cache_dir = self._cache_dir()
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    normalized = cache_dir / f"shot_{int(time.time() * 1000)}.png"
                    img.convert("RGB").save(normalized, format="PNG")
                    file_path = normalized
                    size_bytes = file_path.stat().st_size
        except Exception as exc:
            self._popup_message(
                "TradeSphere",
                f"Не удалось принять изображение: {exc}\n"
                "Поддерживаются PNG, JPG, WEBP, BMP.",
            )
            return False
        self._image_path = str(file_path)
        size_kb = max(1, size_bytes // 1024)
        self.upload_label.text = self._loc(
            f"ВЫБРАН: {file_path.name} · {size_kb} КБ · {width}×{height}"
        )
        try:
            self.upload_preview.source = str(file_path)
            self.upload_preview.reload()
            self.upload_preview.height = dp(190)
            self.upload_preview.opacity = 1
        except Exception:
            pass
        return True

    def _paste_image(self) -> None:
        if kivy_platform == "android":
            path = self._android_clipboard_image()
        elif kivy_platform == "ios":
            path = None
        else:
            path = self._desktop_clipboard_image()
        if path:
            self._set_image_path(path)
            return
        self._popup_message(
            "TradeSphere",
            "В буфере обмена нет изображения. Скопируйте скриншот "
            "или выберите его из галереи.",
        )

    def _run_analysis(self) -> None:
        if not self._image_path:
            self._popup_message("TradeSphere", "Выберите скриншот графика")
            return
        vision_cfg = ai_providers.get_vision_config()
        if not vision_cfg.get("configured"):
            self._popup_message(
                "TradeSphere",
                "Vision для скриншотов не настроена. Откройте НАСТРОЙКИ → "
                "VISION · АНАЛИЗ СКРИНШОТОВ, выберите модель и вставьте API-ключ.",
            )
            self._switch_page("settings")
            return
        try:
            raw = Path(self._image_path).read_bytes()
        except OSError as exc:
            self._popup_message("TradeSphere", f"Не удалось прочитать файл: {exc}")
            return
        exchange = self.analysis_exchange_labels.get(self.analysis_exchange_sp.text, "auto")
        timeframe = self._tf_labels.get(self.analysis_tf_sp.text, self.analysis_tf_sp.text)
        coro = core.analyze_chart(
            raw, timeframe=timeframe, exchange=exchange,
            use_knowledge=bool(self.analysis_kb_cb.active),
            preferences=self.analysis_prefs_input.text.strip(),
        )
        def _done(data):
            answer = format_analysis(data)
            self._last_analysis_answer = answer
            self._set_result(self.analysis_result, answer)
            self._show_answer_popup("ОТВЕТ АНАЛИЗА ГРАФИКА", answer)

        def _error(exc):
            self._set_result(self.analysis_result, self._loc(f"ОШИБКА: {exc}"))

        self._run(
            coro, _done, _error, self.analysis_result,
            "▸ AI анализирует график... обычно 10–60 секунд.",
        )

    def _open_last_analysis_answer(self) -> None:
        text = self._last_analysis_answer or self._loc("Ответ пока пуст.")
        self._show_answer_popup("ОТВЕТ АНАЛИЗА ГРАФИКА", text)

    # ─── Сравнение цен ──────────────────────────────────────
    def _build_compare_page(self) -> None:
        page = self._scroll_page("compare")
        panel = Panel("> СРАВНЕНИЕ ЦЕН НА БИРЖАХ")
        panel.body.add_widget(self._wrap_label(self._loc(
            "Цена монеты сразу на всех биржах: СПОТ и ПЕРПЕТУАЛ. Норма расхождения — до 0.05%."
        ), DIM, 11))
        self.compare_symbol_sp = DarkSpinner(text="BTC", values=core.COMPARE_COINS)
        panel.body.add_widget(self._field("Монета", self.compare_symbol_sp))
        btn = NeonButton(text="▶  СРАВНИТЬ ЦЕНЫ", primary=True)
        btn.bind(on_press=lambda *_: self._run_compare())
        panel.body.add_widget(btn)
        result_panel = Panel("> РЕЗУЛЬТАТ")
        self.compare_result = self._result_label()
        result_panel.body.add_widget(self.compare_result)
        page.add_widget(panel)
        page.add_widget(result_panel)

    def _run_compare(self) -> None:
        symbol = (self.compare_symbol_sp.text or "BTC").strip()
        self._run(
            core.get_exchange_prices(symbol),
            lambda data: self._set_result(self.compare_result, format_prices_result(data)),
            lambda exc: self._set_result(self.compare_result, self._loc(f"ОШИБКА: {exc}")),
            self.compare_result,
            "▸ Загружаю цены со всех бирж (спот и перпетуал)...",
        )

    # ─── Сигналы ────────────────────────────────────────────
    def _build_signals_page(self) -> None:
        page = self._scroll_page("signals")
        panel = Panel("> ТОРГОВЫЕ СИГНАЛЫ")
        panel.body.add_widget(self._wrap_label(self._loc(
            "AI-агент анализирует индикаторы в реальном времени и выдаёт сигнал: КУПИТЬ или ПРОДАТЬ."
        ), DIM, 11))
        self.signal_category_sp = DarkSpinner(text=self._loc("Крипта"), values=list(self.category_labels.keys()))
        self.signal_pair_sp = DarkSpinner(text="", values=[])
        self.signal_tf_sp = DarkSpinner(text="5m", values=["1m", "5m", "15m", "30m", "1h", "4h", "1d"])
        self.signal_exchange_sp = DarkSpinner(
            text=next(iter(self.signal_exchange_labels), self._loc("Авто")),
            values=list(self.signal_exchange_labels.keys()),
        )
        panel.body.add_widget(self._field("Категория", self.signal_category_sp))
        panel.body.add_widget(self._field("Актив", self.signal_pair_sp))
        panel.body.add_widget(self._field("Таймфрейм", self.signal_tf_sp))
        panel.body.add_widget(self._field("Биржа / платформа", self.signal_exchange_sp))
        self._refresh_signal_pairs()
        self.signal_category_sp.bind(text=lambda *_: self._refresh_signal_pairs())
        btn = NeonButton(text="⚡  ПОЛУЧИТЬ СИГНАЛ", primary=True)
        btn.bind(on_press=lambda *_: self._run_signal())
        panel.body.add_widget(btn)
        result_panel = Panel("> РЕЗУЛЬТАТ")
        self.signal_result = self._result_label()
        result_panel.body.add_widget(self.signal_result)
        page.add_widget(panel)
        page.add_widget(result_panel)

    def _refresh_signal_pairs(self) -> None:
        category = self.category_labels.get(self.signal_category_sp.text, "crypto")
        pairs = list(core.ASSET_CATEGORIES[category]["pairs"].keys())
        self.signal_pair_sp.values = pairs
        if pairs and self.signal_pair_sp.text not in pairs:
            self.signal_pair_sp.text = pairs[0]

    def _run_signal(self) -> None:
        if not self._require_ai():
            return
        category = self.category_labels.get(self.signal_category_sp.text, "crypto")
        symbol = (self.signal_pair_sp.text or "").strip()
        if not symbol:
            self._popup_message("TradeSphere", "Выберите актив")
            return
        exchange = self.signal_exchange_labels.get(self.signal_exchange_sp.text, "auto")
        coro = core.get_signal(
            symbol, category=category, timeframe=self.signal_tf_sp.text, exchange=exchange,
        )
        self._run(
            coro,
            lambda data: self._set_result(self.signal_result, format_signal(data)),
            lambda exc: self._set_result(self.signal_result, self._loc(f"ОШИБКА: {exc}")),
            self.signal_result,
            "▸ Загружаю свечи, считаю индикаторы и запрашиваю AI...",
        )

    # ─── Прогноз ────────────────────────────────────────────
    def _build_recommend_page(self) -> None:
        page = self._scroll_page("recommend")
        panel = Panel("> ПРОГНОЗ АКТИВОВ")
        self.rec_category_labels = {
            self._loc("Криптовалюты"): "crypto",
            self._loc("Акции"): "stocks",
            "NFT": "nft",
        }
        self.rec_category_sp = DarkSpinner(
            text=next(iter(self.rec_category_labels)),
            values=list(self.rec_category_labels.keys()),
        )
        self.rec_query_input = NeonInput(hint_text=self._loc("ETH, SOL, AVAX или вопрос..."))
        panel.body.add_widget(self._field("Категория", self.rec_category_sp))
        panel.body.add_widget(self._field("Запрос", self.rec_query_input))
        btn = NeonButton(text="▶  ПОЛУЧИТЬ ПРОГНОЗ", primary=True)
        btn.bind(on_press=lambda *_: self._run_recommend())
        panel.body.add_widget(btn)
        result_panel = Panel("> РЕЗУЛЬТАТ")
        self.recommend_result = self._result_label()
        result_panel.body.add_widget(self.recommend_result)
        page.add_widget(panel)
        page.add_widget(result_panel)

    def _run_recommend(self) -> None:
        if not self._require_ai():
            return
        coro = core.get_recommend(
            category=self.rec_category_labels.get(self.rec_category_sp.text, "crypto"),
            query=self.rec_query_input.text.strip(),
        )
        self._run(
            coro,
            lambda data: self._set_result(self.recommend_result, format_recommend(data)),
            lambda exc: self._set_result(self.recommend_result, self._loc(f"ОШИБКА: {exc}")),
            self.recommend_result,
            "▸ Собираю рыночные данные и запрашиваю прогноз у AI...",
        )

    # ─── Консультант ────────────────────────────────────────
    def _build_consult_page(self) -> None:
        page = self._scroll_page("consult")
        panel = Panel("> ТОРГОВЫЙ КОНСУЛЬТАНТ")
        self.consult_input = NeonInput(
            multiline=True, height=dp(110),
            hint_text=self._loc("Вопрос по теханализу, стратегии или риск-менеджменту..."),
        )
        panel.body.add_widget(self._field("Ваш вопрос", self.consult_input))
        btn = NeonButton(text="▶  СПРОСИТЬ", primary=True)
        btn.bind(on_press=lambda *_: self._run_consult())
        panel.body.add_widget(btn)
        result_panel = Panel("> ОТВЕТ")
        self.consult_result = self._result_label()
        result_panel.body.add_widget(self.consult_result)
        page.add_widget(panel)
        page.add_widget(result_panel)

    def _run_consult(self) -> None:
        if not self._require_ai():
            return
        question = self.consult_input.text.strip()
        if not question:
            self._popup_message("TradeSphere", "Введите вопрос")
            return
        self._run(
            core.get_consult(question),
            lambda data: self._set_result(self.consult_result, format_consult(data)),
            lambda exc: self._set_result(self.consult_result, self._loc(f"ОШИБКА: {exc}")),
            self.consult_result,
            "▸ AI готовит ответ...",
        )

    # ─── База знаний ────────────────────────────────────────
    def _build_knowledge_page(self) -> None:
        page = self._scroll_page("knowledge")
        panel = Panel("> ДОБАВИТЬ В БАЗУ")
        self.kb_url_input = NeonInput(hint_text="https://...")
        self.kb_title_input = NeonInput(hint_text=self._loc("Название (необязательно)"))
        panel.body.add_widget(self._field("URL статьи", self.kb_url_input))
        panel.body.add_widget(self._field("Название (необязательно)", self.kb_title_input))
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        add_url_btn = NeonButton(text="📄 ДОБАВИТЬ URL", primary=True)
        add_pdf_btn = NeonButton(text="📕 ЗАГРУЗИТЬ PDF")
        add_url_btn.bind(on_press=lambda *_: self._add_kb_url())
        add_pdf_btn.bind(on_press=lambda *_: self._add_kb_pdf())
        row.add_widget(add_url_btn)
        row.add_widget(add_pdf_btn)
        panel.body.add_widget(row)
        self.kb_status = self._wrap_label("", DIM, 10)
        panel.body.add_widget(self.kb_status)
        page.add_widget(panel)

        list_panel = Panel("> МОЯ БАЗА ЗНАНИЙ")
        self.kb_list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.kb_list_box.bind(minimum_height=self.kb_list_box.setter("height"))
        list_panel.body.add_widget(self.kb_list_box)
        clear_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        refresh_btn = NeonButton(text="ОБНОВИТЬ")
        clear_btn = NeonButton(text="ОЧИСТИТЬ ВСЁ", danger=True)
        refresh_btn.bind(on_press=lambda *_: self._refresh_knowledge())
        clear_btn.bind(on_press=lambda *_: self._clear_kb())
        clear_row.add_widget(refresh_btn)
        clear_row.add_widget(clear_btn)
        list_panel.body.add_widget(clear_row)
        page.add_widget(list_panel)

    def _refresh_knowledge(self) -> None:
        self._knowledge_cache = core.knowledge_items()
        self.kb_list_box.clear_widgets()
        if not self._knowledge_cache:
            self.kb_list_box.add_widget(self._wrap_label(self._loc("База знаний пуста."), DIM, 11))
        for item in self._knowledge_cache:
            row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
            title = item.get("title") or item.get("source") or self._loc("Без названия")
            date = str(item.get("added_at") or "")[:10]
            label = self._wrap_label(self._loc(
                f"{title} · {item.get('chunk_count', 1)} фр. · {date}"
            ), TEXT, 11)
            label.size_hint_x = 1
            del_btn = NeonButton(
                text="УДАЛИТЬ" if self.lang == "ru" else "DELETE",
                danger=True, size_hint_x=None, width=dp(96),
            )
            del_btn.bind(on_press=lambda _b, i=item["id"]: self._delete_kb(i))
            row.add_widget(label)
            row.add_widget(del_btn)
            self.kb_list_box.add_widget(row)
        self.kb_status.text = self._loc(f"Источников в базе: {len(self._knowledge_cache)}")

    def _add_kb_url(self) -> None:
        url = self.kb_url_input.text.strip()
        if not url:
            self._popup_message("TradeSphere", "Введите URL")
            return
        title = self.kb_title_input.text.strip()

        async def _task():
            return await asyncio.to_thread(core.add_knowledge_url, url, title)

        self.kb_status.text = self._loc("Загружаю статью...")

        def _ok(result):
            display, chunks = result
            self.kb_url_input.text = ""
            self.kb_title_input.text = ""
            self._refresh_knowledge()
            self.kb_status.text = self._loc(f"Добавлено: {display} ({chunks} фрагментов)")

        def _err(exc):
            self.kb_status.text = self._loc(f"Ошибка: {exc}")

        self.bridge.submit(_task(), _ok, _err)

    def _add_kb_pdf(self) -> None:
        def _selected(path: str) -> None:
            async def _task():
                return await asyncio.to_thread(core.add_knowledge_pdf, path)

            self.kb_status.text = self._loc("Читаю PDF...")

            def _ok(result):
                name, chunks = result
                self._refresh_knowledge()
                self.kb_status.text = self._loc(f"Добавлено: {name} ({chunks} фрагментов)")

            def _err(exc):
                self.kb_status.text = self._loc(f"Ошибка: {exc}")

            self.bridge.submit(_task(), _ok, _err)

        self._pick_file("Выберите PDF", ["*.pdf"], _selected)

    def _delete_kb(self, item_id: int) -> None:
        core.delete_knowledge(item_id)
        self._refresh_knowledge()

    def _clear_kb(self) -> None:
        core.clear_knowledge()
        self._refresh_knowledge()

    # ─── Калькулятор ────────────────────────────────────────
    def _build_calculator_page(self) -> None:
        page = self._scroll_page("calculator")
        panel = Panel("> КАЛЬКУЛЯТОР ПОЗИЦИИ")
        self.calc_inputs: dict[str, NeonInput] = {}
        for caption, default in (
            ("Депозит, $", "1000"),
            ("Риск на сделку, %", "1"),
            ("Плечо", "1"),
            ("Цена входа", "65000"),
            ("Стоп-лосс", "64000"),
            ("Тейк-профит", "67000"),
        ):
            inp = NeonInput(text=default)
            self.calc_inputs[caption] = inp
            panel.body.add_widget(self._field(caption, inp))
        self.calc_side_sp = DarkSpinner(
            text="LONG",
            values=["LONG", "SHORT"],
        )
        panel.body.add_widget(self._field("Направление", self.calc_side_sp))
        btn = NeonButton(text="РАССЧИТАТЬ", primary=True)
        btn.bind(on_press=lambda *_: self._calculate())
        panel.body.add_widget(btn)
        result_panel = Panel("> РЕЗУЛЬТАТ")
        self.calc_result = self._result_label("Введите данные и нажмите «Рассчитать».")
        result_panel.body.add_widget(self.calc_result)
        page.add_widget(panel)
        page.add_widget(result_panel)

    def _calculate(self) -> None:
        try:
            deposit = float(self.calc_inputs["Депозит, $"].text)
            risk_pct = float(self.calc_inputs["Риск на сделку, %"].text)
            leverage = float(self.calc_inputs["Плечо"].text)
            entry = float(self.calc_inputs["Цена входа"].text)
            stop = float(self.calc_inputs["Стоп-лосс"].text)
            take = float(self.calc_inputs["Тейк-профит"].text)
        except ValueError:
            self._set_result(self.calc_result, "ОШИБКА: заполните все поля числами.")
            return
        if min(deposit, risk_pct, leverage, entry, stop, take) <= 0:
            self._set_result(self.calc_result, "ОШИБКА: все значения должны быть положительными.")
            return
        side = self.calc_side_sp.text.strip().lower()
        if side == "long" and not (stop < entry < take):
            self._set_result(self.calc_result, "ОШИБКА: для LONG стоп ниже входа, тейк выше входа.")
            return
        if side == "short" and not (stop > entry > take):
            self._set_result(self.calc_result, "ОШИБКА: для SHORT стоп выше входа, тейк ниже входа.")
            return
        risk_amount = deposit * risk_pct / 100
        risk_per_unit = abs(entry - stop)
        reward_per_unit = abs(take - entry)
        units = risk_amount / risk_per_unit
        position = units * entry
        margin = position / leverage
        required_leverage = position / deposit
        profit = units * reward_per_unit
        rr = reward_per_unit / risk_per_unit
        self._set_result(
            self.calc_result,
            f"РИСК НА СДЕЛКУ: ${risk_amount:,.2f} ({risk_pct}%)\n"
            f"РАЗМЕР ПОЗИЦИИ: ${position:,.2f}\n"
            f"КОЛИЧЕСТВО: {units:,.6f} ед.\n"
            f"МАРЖА ПРИ ПЛЕЧЕ {leverage:g}x: ${margin:,.2f}\n"
            f"НУЖНОЕ ПЛЕЧО: {required_leverage:.2f}x\n"
            f"ПОТЕНЦИАЛЬНАЯ ПРИБЫЛЬ: ${profit:,.2f}\n"
            f"R/R: 1:{rr:.2f}",
        )

    # ─── Настройки ──────────────────────────────────────────
    def _build_settings_page(self) -> None:
        page = self._scroll_page("settings")

        lang_panel = Panel("🌐 ЯЗЫК / LANGUAGE")
        self.lang_sp = DarkSpinner(
            text="English" if self.lang == "en" else "Русский",
            values=["Русский", "English"],
        )
        self.lang_sp.bind(text=self._on_language_change)
        lang_panel.body.add_widget(self._field("Язык интерфейса", self.lang_sp))
        page.add_widget(lang_panel)

        panel = Panel("⚙ НЕЙРОСЕТЬ (AI)")
        panel.body.add_widget(self._wrap_label(self._loc(
            "Выберите нейросеть, введите API-ключ и модель — программа сама подключится "
            "к интернету и будет использовать выбранный AI."
        ), DIM, 11))
        self.set_provider_sp = DarkSpinner(text="", values=[])
        self.set_model_sp = DarkSpinner(text="", values=[])
        self.set_model_input = NeonInput(hint_text=self._loc("модель"))
        self.set_key_input = NeonInput(password=True, hint_text=self._loc("API-ключ"))
        self.set_base_input = NeonInput(hint_text="https://api.example.com/v1")
        self.set_clear_cb = DarkCheckBox(active=False)

        panel.body.add_widget(self._field("Нейросеть / провайдер", self.set_provider_sp))
        panel.body.add_widget(self._field("Модель", self.set_model_sp))
        panel.body.add_widget(self._field("Модель (можно ввести вручную)", self.set_model_input))

        key_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        key_box.bind(minimum_height=key_box.setter("height"))
        key_box.add_widget(self._header_label(self._loc("API-ключ").upper(), DIM, 10, True))
        key_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        key_row.add_widget(self.set_key_input)
        paste_btn = NeonButton(text="ВСТАВИТЬ", size_hint_x=None, width=dp(110))
        paste_btn.bind(on_press=lambda *_: self._paste_key())
        key_row.add_widget(paste_btn)
        key_box.add_widget(key_row)
        panel.body.add_widget(key_box)

        panel.body.add_widget(self._field("Base URL (необязательно)", self.set_base_input))
        clear_row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(8))
        clear_row.add_widget(self.set_clear_cb)
        clear_row.add_widget(self._header_label(self._loc("Удалить сохранённый ключ"), TEXT, 11))
        panel.body.add_widget(clear_row)
        self.set_key_hint = self._wrap_label("", DIM, 10)
        panel.body.add_widget(self.set_key_hint)

        save_btn = NeonButton(text="СОХРАНИТЬ НАСТРОЙКИ", primary=True)
        save_btn.bind(on_press=lambda *_: self._save_ai_settings())
        panel.body.add_widget(save_btn)
        test_btn = NeonButton(text="ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ")
        models_btn = NeonButton(text="ЗАГРУЗИТЬ МОДЕЛИ")
        test_btn.bind(on_press=lambda *_: self._test_ai())
        models_btn.bind(on_press=lambda *_: self._fetch_models())
        panel.body.add_widget(test_btn)
        panel.body.add_widget(models_btn)
        self.set_result_label = self._wrap_label("", DIM, 11)
        panel.body.add_widget(self.set_result_label)
        page.add_widget(panel)

        self.set_provider_sp.bind(text=self._on_provider_change)
        self.set_model_sp.bind(text=self._on_model_spin)

        # ─── VISION · АНАЛИЗ СКРИНШОТОВ (отдельный ключ и vision-модели) ───
        vision_panel = Panel("👁 VISION · АНАЛИЗ СКРИНШОТОВ")
        vision_panel.body.add_widget(self._wrap_label(self._loc(
            "Отдельный раздел и API-ключ только для анализа скриншотов. "
            "Только модели с поддержкой изображений (Vision). "
            "У OpenRouter есть бесплатные модели с пометкой FREE."
        ), DIM, 11))
        self.set_vision_provider_sp = DarkSpinner(text="", values=[])
        self.set_vision_model_sp = DarkSpinner(text="", values=[])
        self.set_vision_key_input = NeonInput(password=True, hint_text=self._loc("API-ключ Vision"))
        self.set_vision_clear_cb = DarkCheckBox(active=False)
        self._vision_provider_by_label = {}
        self._vision_state = {}
        self.set_vision_provider_sp.bind(
            text=lambda sp, t: self._on_vision_provider_change(sp, t)
        )
        vision_panel.body.add_widget(self._field("Vision-провайдер", self.set_vision_provider_sp))
        vision_panel.body.add_widget(self._field("Vision-модель (только для скриншотов)", self.set_vision_model_sp))
        vision_key_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        vision_key_box.bind(minimum_height=vision_key_box.setter("height"))
        vision_key_box.add_widget(self._header_label(self._loc("API-ключ Vision").upper(), DIM, 10, True))
        vision_key_box.add_widget(self.set_vision_key_input)
        vision_key_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        vision_paste = NeonButton(text="ВСТАВИТЬ")
        vision_clear = NeonButton(text="ОЧИСТИТЬ", danger=True)
        vision_paste.bind(on_press=lambda *_: self._paste_vision_key())
        vision_clear.bind(on_press=lambda *_: self._clear_vision_key())
        vision_key_row.add_widget(vision_paste)
        vision_key_row.add_widget(vision_clear)
        vision_key_box.add_widget(vision_key_row)
        vision_panel.body.add_widget(vision_key_box)
        vision_clear_row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(8))
        vision_clear_row.add_widget(self.set_vision_clear_cb)
        vision_clear_row.add_widget(self._header_label(self._loc("Удалить ключ Vision"), TEXT, 11))
        vision_panel.body.add_widget(vision_clear_row)
        self.vision_desc_label = self._wrap_label("", DIM, 10)
        vision_panel.body.add_widget(self.vision_desc_label)
        self.vision_hint_label = self._wrap_label("", GREEN_DIM, 10)
        vision_panel.body.add_widget(self.vision_hint_label)
        save_vision_btn = NeonButton(text="СОХРАНИТЬ VISION", primary=True)
        save_vision_btn.bind(on_press=lambda *_: self._save_vision_settings())
        vision_panel.body.add_widget(save_vision_btn)
        test_vision_btn = NeonButton(text="ПРОВЕРИТЬ VISION")
        test_vision_btn.bind(on_press=lambda *_: self._test_vision())
        vision_panel.body.add_widget(test_vision_btn)
        self.vision_result_label = self._wrap_label("", DIM, 11)
        vision_panel.body.add_widget(self.vision_result_label)
        page.add_widget(vision_panel)

        # Новостные сервисы — компактно, как выбор нейросети
        news_panel = Panel("📰 НОВОСТНЫЕ СЕРВИСЫ")
        news_panel.body.add_widget(self._wrap_label(self._loc(
            "Выберите новостной сервис, вставьте API-ключ и нажмите «СОХРАНИТЬ НОВОСТИ». "
            "Ключи используются в разделе «ПРОГНОЗ»."
        ), DIM, 11))
        self.news_provider_by_label = {self._loc("Авто (любой с ключом)"): ""}
        for provider in news_service.NEWS_PROVIDERS:
            self.news_provider_by_label[self._loc(provider["label"])] = provider["id"]
        self.news_provider_sp = DarkSpinner(
            text=self._loc("Авто (любой с ключом)"),
            values=list(self.news_provider_by_label.keys()),
        )
        self.news_key_input = NeonInput(password=True, hint_text=self._loc("API-ключ"))
        self.news_provider_sp.bind(text=self._on_news_provider_change)
        news_panel.body.add_widget(self._field("Новостной сервис", self.news_provider_sp))
        news_key_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        news_key_box.bind(minimum_height=news_key_box.setter("height"))
        news_key_box.add_widget(self._header_label(self._loc("API-ключ").upper(), DIM, 10, True))
        news_key_box.add_widget(self.news_key_input)
        news_key_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        news_paste = NeonButton(text="ВСТАВИТЬ")
        news_clear = NeonButton(text="ОЧИСТИТЬ", danger=True)
        news_paste.bind(on_press=lambda *_: self._paste_news_key())
        news_clear.bind(on_press=lambda *_: self._clear_news_key())
        news_key_row.add_widget(news_paste)
        news_key_row.add_widget(news_clear)
        news_key_box.add_widget(news_key_row)
        news_panel.body.add_widget(news_key_box)
        self.news_desc_label = self._wrap_label("", DIM, 10)
        news_panel.body.add_widget(self.news_desc_label)
        self.news_hint_label = self._wrap_label("", GREEN_DIM, 10)
        news_panel.body.add_widget(self.news_hint_label)
        news_row1 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        open_btn = NeonButton(text="ОТКРЫТЬ САЙТ")
        test_news = NeonButton(text="ПРОВЕРИТЬ НОВОСТИ")
        open_btn.bind(on_press=lambda *_: self._open_news_site())
        test_news.bind(on_press=lambda *_: self._test_news())
        news_row1.add_widget(open_btn)
        news_row1.add_widget(test_news)
        news_panel.body.add_widget(news_row1)
        save_news = NeonButton(text="СОХРАНИТЬ НОВОСТИ", primary=True)
        save_news.bind(on_press=lambda *_: self._save_news_settings())
        news_panel.body.add_widget(save_news)
        self.news_result_label = self._wrap_label("", DIM, 11)
        news_panel.body.add_widget(self.news_result_label)
        page.add_widget(news_panel)

        ex_panel = Panel("БИРЖА")
        ex_panel.body.add_widget(self._wrap_label(self._loc(
            "Выберите одну биржу — она используется исключительно везде "
            "(сигналы, сравнение цен, анализ графика), или «Все биржи»."
        ), DIM, 11))
        self.exchange_select_sp = DarkSpinner(
            text=self._loc("Все биржи"),
            values=[self._loc("Все биржи")] + [
                EXCHANGE_LABELS.get(ex, ex) for ex in settings_store.AVAILABLE_EXCHANGES
            ],
        )
        ex_panel.body.add_widget(self._field("Биржа", self.exchange_select_sp))
        save_ex = NeonButton(text="СОХРАНИТЬ БИРЖУ", primary=True)
        save_ex.bind(on_press=lambda *_: self._save_exchanges())
        ex_panel.body.add_widget(save_ex)
        page.add_widget(ex_panel)

    def _on_language_change(self, spinner, text):
        target = "en" if text == "English" else "ru"
        if target == self.lang:
            return
        set_language(target)
        Clock.schedule_once(lambda _dt: self._rebuild_for_language(), 0)

    # ─── Настройки AI ───────────────────────────────────────
    def _on_model_spin(self, spinner, text):
        provider = self._provider_by_label.get(self.set_provider_sp.text) or {}
        models = [m["id"] for m in provider.get("models") or []]
        if text and (text in models or text == self.set_model_input.text):
            self.set_model_input.text = text

    def _on_provider_change(self, spinner=None, text=None):
        label = text or self.set_provider_sp.text
        provider = self._provider_by_label.get(label)
        if not provider:
            return
        models = [m["id"] for m in provider.get("models") or []]
        self.set_model_sp.values = models
        self.set_model_sp.text = models[0] if models else ""
        self.set_model_input.text = models[0] if models else ""
        self.set_base_input.text = provider.get("base_url") or ""
        self.set_key_input.text = ""
        self._update_key_hint()

    def _load_ai_state(self) -> None:
        state = ai_providers.ai_settings_state()
        self._settings_state = state
        providers = state.get("providers") or []
        self._provider_by_label = {self._loc(p["label"]): p for p in providers}
        labels = [self._loc(p["label"]) for p in providers]
        self.set_provider_sp.values = labels
        raw_label = state.get("provider_label") or (providers[0]["label"] if providers else "")
        current_label = self._loc(raw_label)
        self.set_provider_sp.text = current_label
        provider = self._provider_by_label.get(current_label) or {}
        models = [m["id"] for m in provider.get("models") or []]
        self.set_model_sp.values = models
        model = state.get("model") or (models[0] if models else "")
        self.set_model_sp.text = model
        self.set_model_input.text = model
        self.set_base_input.text = state.get("base_url") or provider.get("base_url") or ""
        self.set_clear_cb.active = False
        self._update_key_hint(state)

    def _update_key_hint(self, state: dict | None = None) -> None:
        state = state or self._settings_state
        provider = self._provider_by_label.get(self.set_provider_sp.text) or {}
        required = provider.get("key_required", True)
        if state.get("has_key") and state.get("provider") == provider.get("id"):
            text = (
                f"Сохранённый ключ: {state.get('api_key_masked', '')} — "
                "оставьте поле пустым, чтобы не менять"
            )
        elif required:
            text = (
                f"Введите API-ключ ({provider.get('key_hint', 'API-ключ')}). "
                f"Где получить: {provider.get('docs_url', '')}"
            )
        else:
            text = "Ключ не требуется (локальный сервер)"
        if state.get("key_source") == "env":
            text += " · сейчас используется ключ из .env"
        self.set_key_hint.text = self._loc(text)

    def _read_clipboard_text(self) -> str:
        """Чтение текста из буфера обмена.

        На Android Kivy-провайдер буфера иногда возвращает Java-объект
        CharSequence, на котором падает .encode() — поэтому читаем
        напрямую через ClipboardManager (jnius), с fallback на Kivy.
        """
        if kivy_platform == "ios":
            try:
                from pyobjus import autoclass
                pasteboard = autoclass("UIPasteboard").generalPasteboard()
                value = pasteboard.string
                if value is not None:
                    return str(value)
            except Exception:
                pass
        if kivy_platform == "android":
            try:
                from jnius import autoclass
                activity = _get_android_activity()
                if activity is not None:
                    Context = autoclass("android.content.Context")
                    clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE)
                    if clipboard is not None:
                        primary = clipboard.getPrimaryClip()
                        if primary is not None and primary.getItemCount() > 0:
                            item = primary.getItemAt(0)
                            if item is not None:
                                text = item.getText()
                                if text is not None:
                                    return str(text)
                                coerced = item.coerceToText(activity)
                                if coerced is not None:
                                    return str(coerced)
            except Exception as exc:
                try:
                    print("Android clipboard read error:", exc)
                except Exception:
                    pass
        try:
            raw = Clipboard.paste()
            if raw is None:
                return ""
            if isinstance(raw, bytes):
                return raw.decode("utf-8", errors="replace")
            return str(raw)
        except Exception:
            return ""

    def _paste_key(self) -> None:
        raw = self._read_clipboard_text()
        clean = "".join(raw.strip().strip("\"'").split())
        if not clean:
            self.set_result_label.text = self._loc(
                "Буфер обмена пуст — скопируйте API-ключ и нажмите «ВСТАВИТЬ»."
            )
            self.set_result_label.color = YELLOW
            return
        self.set_key_input.text = clean
        self.set_clear_cb.active = False
        self.set_result_label.text = self._loc(
            f"Ключ вставлен из буфера ({len(clean)} символов). Нажмите «СОХРАНИТЬ НАСТРОЙКИ»."
        )
        self.set_result_label.color = GREEN

    def _collect_ai_payload(self) -> dict:
        provider = self._provider_by_label.get(self.set_provider_sp.text) or {}
        payload = {
            "provider": provider.get("id") or self.set_provider_sp.text,
            "model": (self.set_model_input.text or self.set_model_sp.text).strip(),
            "base_url": self.set_base_input.text.strip(),
        }
        key = self.set_key_input.text.strip()
        if key:
            payload["api_key"] = key
        if self.set_clear_cb.active:
            payload["clear_api_key"] = True
        return payload

    def _save_ai_settings(self, silent: bool = False) -> bool:
        try:
            state = ai_providers.update_ai_settings(self._collect_ai_payload())
        except ValueError as exc:
            if not silent:
                self.set_result_label.text = self._loc(f"Ошибка: {exc}")
                self.set_result_label.color = RED
            return False
        self._settings_state = state
        self.set_key_input.text = ""
        self._update_key_hint(state)
        configured = bool(state.get("configured"))
        self.set_result_label.text = self._loc(
            "Настройки сохранены." if configured
            else "Сохранено, но подключение не настроено (нет ключа или модели)."
        )
        self.set_result_label.color = GREEN if configured else YELLOW
        self._refresh_header()
        return True

    def _test_ai(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.text = self._loc("Проверяю подключение...")
        self.set_result_label.color = YELLOW

        def _ok(result: dict) -> None:
            self.set_result_label.text = self._loc(
                result.get("message", "Подключение установлено.")
            )
            self.set_result_label.color = GREEN
            self.ai_label.text = self._loc(
                f"AI: {result.get('provider_label')} · {result.get('model')} · подключено"
            )
            self.ai_label.color = GREEN

        def _err(exc: Exception) -> None:
            self.set_result_label.text = self._loc(f"Ошибка: {exc}")
            self.set_result_label.color = RED

        self.bridge.submit(ai_providers.test_connection(), _ok, _err)

    def _fetch_models(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.text = self._loc("Загружаю список моделей...")
        self.set_result_label.color = YELLOW

        def _ok(models: list[str]) -> None:
            selected = self.set_model_input.text.strip()
            self.set_model_sp.values = models
            if selected and selected in models:
                self.set_model_sp.text = selected
            elif models:
                self.set_model_sp.text = models[0]
                self.set_model_input.text = models[0]
            self.set_result_label.text = self._loc(
                f"Загружено моделей: {len(models)}. Выберите нужную и сохраните настройки."
            )
            self.set_result_label.color = GREEN

        def _err(exc: Exception) -> None:
            self.set_result_label.text = self._loc(f"Ошибка: {exc}")
            self.set_result_label.color = RED

        self.bridge.submit(ai_providers.fetch_provider_models(), _ok, _err)

    # ─── VISION · АНАЛИЗ СКРИНШОТОВ ────────────────────────
    def _vision_model_display(self, provider: dict, model_id: str) -> str:
        for model in provider.get("models") or []:
            if model["id"] == model_id:
                return model.get("label") or model["id"]
        models = provider.get("models") or []
        if models:
            return models[0].get("label") or models[0]["id"]
        return model_id

    def _vision_model_id(self, provider: dict, display_or_id: str) -> str:
        raw = (display_or_id or "").strip()
        for model in provider.get("models") or []:
            if raw in (model["id"], model.get("label")):
                return model["id"]
        return raw

    def _load_vision_state(self) -> None:
        state = ai_providers.vision_settings_state()
        self._vision_state = state
        providers = state.get("providers") or []
        self._vision_provider_by_label = {
            self._loc(p["label"]): p for p in providers
        }
        labels = list(self._vision_provider_by_label.keys())
        self.set_vision_provider_sp.values = labels
        current_label = self._loc(state.get("provider_label") or (
            providers[0]["label"] if providers else ""
        ))
        self.set_vision_provider_sp.text = current_label
        provider = self._vision_provider_by_label.get(current_label) or {}
        model_labels = [m.get("label") or m["id"] for m in provider.get("models") or []]
        self.set_vision_model_sp.values = model_labels
        self.set_vision_model_sp.text = self._vision_model_display(
            provider, state.get("model") or ""
        )
        self.set_vision_key_input.text = ""
        self.set_vision_clear_cb.active = False
        self._update_vision_hint(state)

    def _update_vision_hint(self, state: dict | None = None) -> None:
        state = state or self._vision_state
        provider = self._vision_provider_by_label.get(self.set_vision_provider_sp.text) or {}
        required = provider.get("key_required", True)
        if state.get("has_key") and state.get("provider") == provider.get("id"):
            source = ""
            if state.get("key_source") == "main":
                source = " · используется основной API-ключ"
            elif state.get("key_source") == "env":
                source = " · ключ из .env"
            text = (
                f"Сохранённый ключ Vision: {state.get('api_key_masked', '')}{source} — "
                "оставьте поле пустым, чтобы не менять"
            )
        elif required:
            text = (
                f"Введите API-ключ Vision ({provider.get('key_hint', 'API-ключ')}). "
                f"Где получить: {provider.get('docs_url', '')}"
            )
        else:
            text = "Ключ не требуется (локальный сервер)"
        self.vision_hint_label.text = self._loc(text)
        desc = ""
        if provider.get("id") == "openrouter":
            desc = (
                "OpenRouter: бесплатные vision-модели (FREE): google/gemma-4-31b-it:free, "
                "google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, "
                "openrouter/free и другие. Ключ: openrouter.ai/keys"
            )
        self.vision_desc_label.text = self._loc(desc)

    def _on_vision_provider_change(self, spinner=None, text=None):
        label = text or self.set_vision_provider_sp.text
        provider = self._vision_provider_by_label.get(label)
        if not provider:
            return
        models = provider.get("models") or []
        model_labels = [m.get("label") or m["id"] for m in models]
        self.set_vision_model_sp.values = model_labels
        self.set_vision_model_sp.text = model_labels[0] if model_labels else ""
        self.set_vision_key_input.text = ""
        self.set_vision_clear_cb.active = False
        self._update_vision_hint({})

    def _paste_vision_key(self) -> None:
        raw = self._read_clipboard_text()
        clean = "".join(raw.strip().strip("\"'").split())
        if not clean:
            self.vision_result_label.text = self._loc(
                "Буфер обмена пуст — скопируйте API-ключ Vision и нажмите «ВСТАВИТЬ»."
            )
            self.vision_result_label.color = YELLOW
            return
        self.set_vision_key_input.text = clean
        self.set_vision_clear_cb.active = False
        self.vision_result_label.text = self._loc(
            f"Ключ Vision вставлен из буфера ({len(clean)} символов). Нажмите «СОХРАНИТЬ VISION»."
        )
        self.vision_result_label.color = GREEN

    def _clear_vision_key(self) -> None:
        try:
            ai_providers.update_vision_settings({"clear_api_key": True})
        except ValueError as exc:
            self.vision_result_label.text = self._loc(f"Ошибка: {exc}")
            self.vision_result_label.color = RED
            return
        self._load_vision_state()
        self.vision_result_label.text = self._loc("Ключ Vision удалён.")
        self.vision_result_label.color = YELLOW

    def _save_vision_settings(self, silent: bool = False) -> bool:
        provider = self._vision_provider_by_label.get(self.set_vision_provider_sp.text) or {}
        payload = {
            "provider": provider.get("id") or self.set_vision_provider_sp.text,
            "model": self._vision_model_id(provider, self.set_vision_model_sp.text),
        }
        key = self.set_vision_key_input.text.strip()
        if key:
            payload["api_key"] = key
        if self.set_vision_clear_cb.active:
            payload["clear_api_key"] = True
        try:
            ai_providers.update_vision_settings(payload)
        except ValueError as exc:
            if not silent:
                self.vision_result_label.text = self._loc(f"Ошибка: {exc}")
                self.vision_result_label.color = RED
            return False
        self._load_vision_state()
        configured = bool(self._vision_state.get("configured"))
        self.vision_result_label.text = self._loc(
            "Настройки Vision сохранены." if configured
            else "Сохранено, но ключ Vision не настроен."
        )
        self.vision_result_label.color = GREEN if configured else YELLOW
        return True

    def _test_vision(self) -> None:
        if not self._save_vision_settings(silent=True):
            return
        self.vision_result_label.text = self._loc("Проверяю подключение Vision...")
        self.vision_result_label.color = YELLOW

        def _ok(result: dict) -> None:
            self.vision_result_label.text = self._loc(
                result.get("message", "Vision-подключение установлено.")
            )
            self.vision_result_label.color = GREEN

        def _err(exc: Exception) -> None:
            self.vision_result_label.text = self._loc(f"Ошибка: {exc}")
            self.vision_result_label.color = RED

        self.bridge.submit(ai_providers.test_vision_connection(), _ok, _err)

    # ─── Настройки новостей ─────────────────────────────────
    def _load_news_state(self) -> None:
        state = news_service.news_settings_state()
        self._news_state = state
        labels = [self._loc("Авто (любой с ключом)")] + [
            self._loc(p["label"]) for p in state["providers"]
        ]
        self.news_provider_sp.values = labels
        active_id = state.get("provider") or ""
        active_label = self._loc("Авто (любой с ключом)")
        for provider in state["providers"]:
            if provider["id"] == active_id:
                active_label = self._loc(provider["label"])
                break
        self.news_provider_sp.text = active_label
        self.news_key_input.text = ""
        self._on_news_provider_change(self.news_provider_sp, active_label)

    def _news_provider_meta(self, provider_id: str) -> dict:
        for provider in (self._news_state.get("providers") or []):
            if provider["id"] == provider_id:
                return provider
        return {"id": provider_id, "label": provider_id}

    def _current_news_provider(self) -> dict | None:
        pid = self.news_provider_by_label.get(self.news_provider_sp.text, "")
        if not pid:
            return None
        return self._news_provider_meta(pid)

    def _on_news_provider_change(self, spinner=None, text=None):
        label = text or self.news_provider_sp.text
        pid = self.news_provider_by_label.get(label, "")
        self.news_key_input.text = ""
        if not pid:
            configured = [
                p for p in (self._news_state.get("providers") or []) if p.get("has_key")
            ]
            names = ", ".join(self._loc(p["label"]) for p in configured) or self._loc("нет")
            self.news_desc_label.text = self._loc(
                "Авто: используется выбранный сервис с ключом; при ошибке программа "
                "автоматически пробует следующий доступный сервис."
            )
            self.news_hint_label.text = self._loc(
                f"Активных сервисов: {len(configured)} · {names}"
            )
            return
        provider = self._news_provider_meta(pid)
        self.news_desc_label.text = self._loc(
            f"{provider.get('description', '')}\nГде взять: {provider.get('docs_url', '')}"
        )
        if provider.get("has_key"):
            source = " (из .env)" if provider.get("key_source") == "env" else ""
            hint = (
                f"Сохранённый ключ: {provider.get('key_masked', '')}{source} — "
                "оставьте поле пустым, чтобы не менять"
            )
        else:
            hint = (
                f"Введите API-ключ ({provider.get('key_hint', 'API-ключ')}). "
                f"Где получить: {provider.get('docs_url', '')}"
            )
        self.news_hint_label.text = self._loc(hint)

    def _paste_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.text = self._loc(
                "Сначала выберите новостной сервис в списке."
            )
            self.news_result_label.color = YELLOW
            return
        raw = self._read_clipboard_text()
        clean = "".join(raw.strip().strip("\"'").split())
        if not clean:
            self.news_result_label.text = self._loc(
                "Буфер обмена пуст — скопируйте API-ключ новостного сервиса."
            )
            self.news_result_label.color = YELLOW
            return
        self.news_key_input.text = clean
        self.news_result_label.text = self._loc(
            f"Ключ для {provider.get('label')} вставлен ({len(clean)} символов). "
            "Нажмите «СОХРАНИТЬ НОВОСТИ»."
        )
        self.news_result_label.color = GREEN

    def _clear_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.text = self._loc(
                "Сначала выберите новостной сервис в списке."
            )
            self.news_result_label.color = YELLOW
            return
        selected_label = self.news_provider_sp.text
        try:
            news_service.update_news_settings({"clear": [provider["id"]]})
        except ValueError as exc:
            self.news_result_label.text = self._loc(f"Ошибка: {exc}")
            self.news_result_label.color = RED
            return
        self._load_news_state()
        self.news_provider_sp.text = selected_label
        self._on_news_provider_change(self.news_provider_sp, selected_label)
        self.news_result_label.text = self._loc(f"Ключ {provider.get('label')} удалён.")
        self.news_result_label.color = YELLOW

    def _open_url(self, url: str) -> bool:
        url = (url or "").strip()
        if not url:
            return False
        if kivy_platform == "android":
            try:
                from jnius import autoclass
                activity = _get_android_activity()
                if activity is None:
                    return False
                Intent = autoclass("android.content.Intent")
                Uri = autoclass("android.net.Uri")
                intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                intent.addFlags(0x10000000)  # FLAG_ACTIVITY_NEW_TASK
                activity.startActivity(intent)
                return True
            except Exception as exc:
                try:
                    print("Android open url error:", exc)
                except Exception:
                    pass
                return False
        if kivy_platform == "ios":
            try:
                from pyobjus import autoclass
                NSURL = autoclass("NSURL")
                UIApplication = autoclass("UIApplication")
                UIApplication.sharedApplication().openURL_(
                    NSURL.URLWithString_(url)
                )
                return True
            except Exception:
                pass
        try:
            return bool(webbrowser.open(url))
        except Exception:
            return False

    def _open_news_site(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.text = self._loc(
                "Выберите сервис, чтобы открыть страницу получения ключа."
            )
            self.news_result_label.color = YELLOW
            return
        if not self._open_url(provider.get("docs_url", "")):
            self.news_result_label.text = self._loc(
                "Не удалось открыть ссылку."
            )
            self.news_result_label.color = RED

    def _save_news_settings(self, silent: bool = False) -> bool:
        provider_id = self.news_provider_by_label.get(self.news_provider_sp.text, "")
        payload: dict = {"provider": provider_id}
        if provider_id:
            value = self.news_key_input.text.strip()
            if value:
                payload["keys"] = {provider_id: value}
        try:
            news_service.update_news_settings(payload)
        except ValueError as exc:
            if not silent:
                self.news_result_label.text = self._loc(f"Ошибка: {exc}")
                self.news_result_label.color = RED
            return False
        self._load_news_state()
        configured = news_service.get_news_config()["configured_count"]
        self.news_result_label.text = self._loc(
            f"Настройки новостей сохранены. Активных сервисов: {configured}."
        )
        self.news_result_label.color = GREEN if configured else YELLOW
        return True

    def _test_news(self) -> None:
        if not self._save_news_settings(silent=True):
            return
        self.news_result_label.text = self._loc("Проверяю новостной сервис...")
        self.news_result_label.color = YELLOW

        def _ok(result: str) -> None:
            preview = self._loc(result).replace("\n", " | ")
            if len(preview) > 500:
                preview = preview[:497] + "..."
            ok = result.startswith("[INTERNET CONTEXT")
            self.news_result_label.text = preview
            self.news_result_label.color = GREEN if ok else YELLOW

        def _err(exc: Exception) -> None:
            self.news_result_label.text = self._loc(f"Ошибка: {exc}")
            self.news_result_label.color = RED

        self.bridge.submit(news_service.search_news("bitcoin market", count=3), _ok, _err)

    def _analysis_exchange_choices(self) -> dict:
        enabled = set(settings_store.get_enabled_exchanges())
        choices: dict[str, str] = {}
        if len(enabled) > 1:
            choices[self._loc("Авто")] = "auto"
        for key, prof in core.EXCHANGE_PROFILES.items():
            if key == "auto":
                continue
            if prof["type"] == "crypto":
                if key in enabled:
                    choices[self._loc(prof["label"])] = key
            else:
                choices[self._loc(prof["label"])] = key
        return choices

    def _signal_exchange_choices(self) -> dict:
        enabled = set(settings_store.get_enabled_exchanges())
        choices: dict[str, str] = {}
        if len(enabled) > 1:
            choices[self._loc("Авто")] = "auto"
        for ex in settings_store.AVAILABLE_EXCHANGES:
            if ex in enabled:
                choices[EXCHANGE_LABELS.get(ex, ex)] = ex
        if not choices:
            choices[self._loc("Авто")] = "auto"
        return choices

    def _refresh_exchange_choices(self) -> None:
        self.analysis_exchange_labels = self._analysis_exchange_choices()
        if hasattr(self, "analysis_exchange_sp"):
            self.analysis_exchange_sp.values = list(self.analysis_exchange_labels.keys())
            if self.analysis_exchange_sp.text not in self.analysis_exchange_labels:
                self.analysis_exchange_sp.text = next(iter(self.analysis_exchange_labels))
        self.signal_exchange_labels = self._signal_exchange_choices()
        if hasattr(self, "signal_exchange_sp"):
            self.signal_exchange_sp.values = list(self.signal_exchange_labels.keys())
            if self.signal_exchange_sp.text not in self.signal_exchange_labels:
                self.signal_exchange_sp.text = next(iter(self.signal_exchange_labels))

    def _load_exchanges_state(self) -> None:
        enabled = list(settings_store.get_enabled_exchanges())
        if len(enabled) == 1:
            label = EXCHANGE_LABELS.get(enabled[0], enabled[0])
        else:
            label = self._loc("Все биржи")
        if hasattr(self, "exchange_select_sp"):
            self.exchange_select_sp.text = label
        self._refresh_exchange_choices()

    def _save_exchanges(self) -> None:
        selected_label = self.exchange_select_sp.text
        if selected_label == self._loc("Все биржи"):
            selected = list(settings_store.AVAILABLE_EXCHANGES)
        else:
            selected = [
                ex for ex in settings_store.AVAILABLE_EXCHANGES
                if EXCHANGE_LABELS.get(ex, ex) == selected_label
            ]
        try:
            settings_store.set_enabled_exchanges(selected)
        except ValueError as exc:
            self._popup_message("TradeSphere", str(exc))
            return
        self._refresh_exchange_choices()
        if len(selected) == 1:
            msg = f"Выбрана биржа: {EXCHANGE_LABELS.get(selected[0], selected[0])} — только она."
        else:
            msg = f"Выбраны все биржи: {len(selected)}."
        self.set_result_label.text = self._loc(msg)
        self.set_result_label.color = GREEN

    # ─── Помощь ─────────────────────────────────────────────
    def _build_help_page(self) -> None:
        page = self._scroll_page("help")
        panel = Panel("> ПОМОЩЬ · ПОЛНОЕ РУКОВОДСТВО")
        help_text = get_help_text(self.lang)
        help_text = help_text.replace("Windows", "Android")
        help_text = help_text.replace(
            "Оглавление (нажмите на пункт для перехода):", "Оглавление:"
        ).replace("Table of contents (click an item to jump):", "Contents:")
        raw_lines = help_text.split("\n")

        # Группируем по главам: каждая глава — отдельный Label с якорем,
        # чтобы по клику в оглавлении прокрутить именно к ней.
        sections: list[tuple[str | None, list[str]]] = []
        current_id: str | None = None
        current_lines: list[str] = []
        for line in raw_lines:
            if line.startswith("> ["):
                rest = line[3:]
                mark = rest.split("]", 1)[0].strip()
                # Если в текущей секции ещё нет заголовка (оглавление), сохраняем отдельно
                if current_lines:
                    sections.append((current_id, current_lines))
                current_id = mark
                current_lines = [line]
            else:
                current_lines.append(line)
        if current_lines:
            sections.append((current_id, current_lines))

        self._help_anchors: dict[str, Label] = {}
        for sec_id, lines in sections:
            anchor_label = None
            # Делим длинные главы на блоки по 12 строк
            for i in range(0, len(lines), 12):
                chunk = lines[i:i + 12]
                markup = help_to_kivy_markup("\n".join(chunk))
                if not markup.strip():
                    continue
                lbl = Label(
                    text=markup, markup=True, color=TEXT, font_size=sp(12),
                    halign="left", valign="top", size_hint_y=None,
                )
                lbl.bind(width=lambda l, w: setattr(l, "text_size", (max(w - 8, 50), None)))
                lbl.bind(texture_size=lambda l, ts: setattr(l, "height", max(ts[1] + 10, 26)))
                lbl.bind(on_ref_press=self._on_help_ref_press)
                panel.body.add_widget(lbl)
                if anchor_label is None:
                    anchor_label = lbl
            if sec_id and anchor_label is not None:
                self._help_anchors[sec_id] = anchor_label
                self._help_anchors[f"sec_{sec_id}"] = anchor_label
        page.add_widget(panel)

    def _on_help_ref_press(self, _instance, ref):
        self._scroll_help_to(ref)

    def _scroll_help_to(self, ref: str) -> None:
        key = str(ref).strip()
        anchors = getattr(self, "_help_anchors", {})
        anchor = anchors.get(key)
        if anchor is None:
            alt = key[4:] if key.startswith("sec_") else f"sec_{key}"
            anchor = anchors.get(alt)
        scroll = self.pages.get("help")
        if anchor is None or scroll is None:
            return

        def _do(_dt):
            try:
                # Мгновенный переход к выбранной главе
                scroll.scroll_to(anchor, padding=dp(10), animate=False)
                scroll.update_from_scroll()
            except Exception:
                pass

        Clock.schedule_once(_do, 0.02)

    def _require_ai(self) -> bool:
        cfg = ai_providers.get_ai_config()
        if cfg["configured"]:
            return True
        self._popup_message(
            "TradeSphere",
            "Нейросеть не настроена. Откройте раздел «НАСТРОЙКИ», выберите провайдера, "
            "вставьте API-ключ и сохраните.",
        )
        self._switch_page("settings")
        return False


def main() -> None:
    TradeSphereAndroidApp().run()


if __name__ == "__main__":
    main()
