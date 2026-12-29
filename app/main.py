# ═══════════════════════════════════════════════════════════════
# TradeSphere — настольное приложение (Windows / Linux / macOS)
# Оформление — оригинальный тёмно-зелёный терминальный стиль.
# Без сайта, браузера и веб-сервера. Запуск: python main.py
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import os
import queue
import re
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from dotenv import load_dotenv

if getattr(sys, "frozen", False):
    _ROOT = Path(sys.executable).resolve().parent
else:
    _ROOT = Path(__file__).resolve().parent.parent


def asset_path(name: str) -> Path:
    """Путь к ресурсу в assets/ (работает и в exe, и из исходников)."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", _ROOT))
    else:
        base = _ROOT
    return base / "assets" / name


def _load_env_file(path: Path) -> None:
    try:
        if path.is_file():
            load_dotenv(path)
    except Exception:
        pass


_load_env_file(_ROOT / ".env")
_data_env = os.getenv("APPDATA") or str(Path.home())
_load_env_file(Path(_data_env) / "TradeSphere" / ".env")
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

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
from app.market.exchange import EXCHANGE_LABELS
from app.help_content import get_help_text
from app.i18n import get_language, localize_text, set_language
from app.storage.database import init_db

BG = "#020604"
PANEL = "#071009"
PANEL_2 = "#0a160d"
INPUT_BG = "#030b06"
BORDER = "#123a20"
BORDER_SOFT = "#0d2617"
GREEN = "#00ff66"
GREEN_SOFT = "#3dff88"
GREEN_DIM = "#00a84c"
GREEN_DARK = "#06240f"
TEXT = "#cfe8d6"
DIM = "#4d6b56"
RED = "#ff4d5e"
YELLOW = "#ffd166"
FONT_MONO = "Cascadia Mono"
FONT_UI = "Cascadia Mono"
FONT_TITLE = "Bahnschrift SemiBold Condensed"
FONT_LABEL = "Bahnschrift SemiBold Condensed"


class AsyncBridge:
    """Единый asyncio-loop в фоновом потоке (стабильная работа aiohttp)."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self._queue: queue.Queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def submit(self, coro, on_done, on_error) -> None:
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def _callback(fut):
            # Из фонового потока нельзя трогать Tk напрямую —
            # результат кладём в потокобезопасную очередь.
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


class TradeSphereApp:
    NAV_ITEMS = [
        ("chart", "📈  АНАЛИЗ"),
        ("compare", "💱  СРАВНЕНИЕ"),
        ("signals", "⚡  СИГНАЛЫ"),
        ("recommend", "💡  ПРОГНОЗ"),
        ("consult", "🎓  КОНСУЛЬТАНТ"),
        ("knowledge", "📚  ЗНАНИЯ"),
        ("calculator", "🧮  КАЛЬКУЛЯТОР"),
        ("settings", "⚙  НАСТРОЙКИ"),
        ("help", "❓  ПОМОЩЬ"),
    ]

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("TradeSphere — AI-терминал трейдера")
        self.root.geometry("1380x900")
        self.root.minsize(1120, 760)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.bridge = AsyncBridge(root)
        self._settings_state: dict = {}
        self._news_state: dict = {}
        self._provider_by_label: dict[str, dict] = {}
        self._models_cache: dict[str, list[str]] = {}
        self._knowledge_cache: list[dict] = []
        self._image_path: str | None = None
        self._online_busy = False
        self._analysis_busy = False
        self._preview_photo = None
        self._logo_photo = None
        self._analysis_window: tk.Toplevel | None = None
        self._analysis_window_text: tk.Text | None = None
        self.pages: dict[str, tk.Frame] = {}
        self.nav_buttons: dict[str, tk.Label] = {}
        self.current_page = "chart"

        self.lang = get_language()
        init_db()
        settings_store.init_settings_db()
        core.init_core()
        self._build_ui()
        self._load_ai_state()
        self._load_vision_state()
        self._load_news_state()
        self._load_exchanges_state()
        self._refresh_knowledge()
        self._refresh_header()
        self._switch_page("chart")
        self.root.bind("<Control-v>", self._global_paste, add="+")
        self.root.bind("<Control-V>", self._global_paste, add="+")
        self.root.after(50, self._poll_bridge)
        self.root.after(500, self._check_connectivity)
        self.root.after(900, self._warmup_ai)
        self.root.after(30000, self._periodic_connectivity)

    # ─── Локализация и пересборка интерфейса ────────────────
    def _poll_bridge(self) -> None:
        self.bridge.poll()
        self.root.after(50, self._poll_bridge)

    def _loc(self, text: str) -> str:
        return localize_text(text)

    def _warn(self, title: str, message: str) -> None:
        self._warn(title, self._loc(message))

    def _error(self, title: str, message: str) -> None:
        self._error(title, self._loc(message))

    def _info(self, title: str, message: str) -> None:
        self._info(title, self._loc(message))

    def _ask(self, title: str, message: str) -> bool:
        return self._ask(title, self._loc(message))

    def _build_ui(self) -> None:
        self.root.title(
            "TradeSphere — AI Trading Terminal" if self.lang == "en"
            else "TradeSphere — AI-терминал трейдера"
        )
        self._setup_style()
        self._build_header()
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)
        self._build_sidebar(body)
        self.content_area = tk.Frame(body, bg=BG)
        self.content_area.pack(side="left", fill="both", expand=True)

        self._build_analysis_page()
        self._build_compare_page()
        self._build_signal_page()
        self._build_recommend_page()
        self._build_consult_page()
        self._build_knowledge_page()
        self._build_calculator_page()
        self._build_settings_page()
        self._build_help_page()
        self._translate_widget_tree(self.root)

    def _translate_widget_tree(self, widget) -> None:
        if self.lang != "en":
            return
        try:
            value = widget.cget("text")
            if isinstance(value, str) and value:
                translated = self._loc(value)
                if translated != value:
                    widget.configure(text=translated)
        except tk.TclError:
            pass
        try:
            for child in widget.winfo_children():
                self._translate_widget_tree(child)
        except tk.TclError:
            pass

    def _rebuild_ui(self) -> None:
        self._close_analysis_window()
        for child in self.root.winfo_children():
            child.destroy()
        self.pages = {}
        self.nav_buttons = {}
        self.current_page = "chart"
        self._logo_photo = None
        self._build_ui()
        self._load_ai_state()
        self._load_vision_state()
        self._load_news_state()
        self._load_exchanges_state()
        self._refresh_knowledge()
        self._refresh_header()
        self._switch_page("settings")
        self._check_connectivity()

    def _on_language_change(self, _event=None) -> None:
        lang = "en" if self.lang_var.get() == "English" else "ru"
        if lang == self.lang:
            return
        set_language(lang)
        self.lang = lang
        self._rebuild_ui()

    # ─── Стили и виджеты в стиле оригинала ──────────────────
    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=PANEL)
        style.configure("TLabel", background=PANEL, foreground=TEXT, font=(FONT_UI, 10))
        style.configure(
            "TCombobox", fieldbackground=INPUT_BG, background=INPUT_BG,
            foreground=GREEN, arrowcolor=GREEN, bordercolor=BORDER,
            lightcolor=BORDER, darkcolor=BORDER, selectbackground=GREEN_DARK,
            selectforeground=GREEN, padding=6,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", INPUT_BG)],
            foreground=[("readonly", GREEN)],
            bordercolor=[("focus", GREEN_DIM)],
        )
        style.configure(
            "TCheckbutton", background=PANEL, foreground=TEXT,
            font=(FONT_UI, 9), focuscolor=PANEL,
        )
        style.map(
            "TCheckbutton",
            background=[("active", PANEL)],
            foreground=[("active", GREEN_SOFT)],
            indicatorcolor=[("selected", GREEN), ("!selected", INPUT_BG)],
        )
        style.configure(
            "Vertical.TScrollbar", background=PANEL_2, troughcolor=BG,
            bordercolor=BORDER, arrowcolor=GREEN_DIM, darkcolor=PANEL_2,
            lightcolor=PANEL_2, gripcount=0,
        )
        self.root.option_add("*TCombobox*Listbox.background", PANEL_2)
        self.root.option_add("*TCombobox*Listbox.foreground", GREEN)
        self.root.option_add("*TCombobox*Listbox.selectBackground", GREEN_DARK)
        self.root.option_add("*TCombobox*Listbox.selectForeground", GREEN)
        self.root.option_add("*TCombobox*Listbox.font", (FONT_UI, 10))

    def _label(self, parent, text: str, *, dim: bool = False, small: bool = False,
               bg: str = PANEL, fg: str | None = None, bold: bool = False):
        if fg is None:
            fg = DIM if dim else TEXT
        font = (FONT_LABEL if small else FONT_UI, 8 if small else 10,
                "bold" if bold else "normal")
        return tk.Label(parent, text=text, bg=bg, fg=fg, font=font, anchor="w")

    def _field_label(self, parent, text: str):
        display = self._loc(text) if self.lang == "en" else text
        return tk.Label(
            parent, text=display.upper(), bg=PANEL, fg=DIM,
            font=(FONT_LABEL, 8), anchor="w",
        )

    def _entry(self, parent, textvariable=None, width: int = 30, show: str | None = None):
        entry = tk.Entry(
            parent, textvariable=textvariable, width=width, bg=INPUT_BG, fg=TEXT,
            insertbackground=GREEN, relief="flat", highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=GREEN_DIM,
            font=(FONT_UI, 10), selectbackground=GREEN_DARK, selectforeground=GREEN,
        )
        if show:
            entry.configure(show=show)
        self._enable_clipboard(entry, sanitize_key=bool(show))
        return entry

    @staticmethod
    def _clean_clipboard_text(text: str, sanitize_key: bool = False) -> str:
        text = (text or "").strip().strip('"\'')
        if sanitize_key:
            return "".join(text.split())
        return " ".join(text.split())

    def _get_clipboard_text(self) -> str:
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ""

    def _enable_clipboard(self, entry: tk.Entry, sanitize_key: bool = False) -> None:
        """Ctrl+V, правый клик и меню «Вставить» для поля ввода."""
        menu = tk.Menu(
            entry, tearoff=0, bg=PANEL_2, fg=TEXT,
            activebackground=GREEN_DARK, activeforeground=GREEN,
            bd=1, relief="solid",
        )

        def paste(_event=None):
            clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key)
            if clean:
                entry.delete(0, "end")
                entry.insert(0, clean)
                entry.icursor("end")
            entry.focus_set()
            return "break"

        def copy(_event=None):
            try:
                selected = entry.selection_get()
            except tk.TclError:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(selected)
            return "break"

        def cut(_event=None):
            copy()
            try:
                entry.delete("sel.first", "sel.last")
            except tk.TclError:
                pass
            return "break"

        menu.add_command(label="Вставить", command=paste)
        menu.add_separator()
        menu.add_command(label="Копировать", command=copy)
        menu.add_command(label="Вырезать", command=cut)
        menu.add_command(label="Очистить", command=lambda: entry.delete(0, "end"))

        def show_menu(event):
            entry.focus_set()
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        entry.bind("<Button-3>", show_menu)
        entry.bind("<<Paste>>", paste)
        entry.bind("<Control-v>", paste)
        entry.bind("<Control-V>", paste)
        entry.bind("<Command-v>", paste)

    def _combobox(self, parent, textvariable, values: list[str],
                  state: str = "readonly", width: int = 24):
        return ttk.Combobox(
            parent, textvariable=textvariable, values=values, state=state,
            width=width, font=(FONT_UI, 10),
        )

    def _button(self, parent, text: str, command, *, danger: bool = False,
                primary: bool = False, small: bool = False, padx: int = 14,
                pady: int = 8):
        fg = RED if danger else GREEN
        border = RED if danger else (GREEN if primary else GREEN_DIM)
        bg = GREEN_DARK if primary else PANEL_2
        btn = tk.Label(
            parent, text=text, bg=bg, fg=fg, font=(FONT_LABEL, 8 if small else 9),
            padx=padx, pady=pady, highlightthickness=1, highlightbackground=border,
            cursor="hand2", anchor="center",
        )
        hover = "#180a0c" if danger else ("#0b3a1b" if primary else GREEN_DARK)

        def _enter(_e):
            if str(btn.cget("state")) != "disabled":
                btn.configure(bg=hover)

        def _leave(_e):
            btn.configure(bg=bg)

        def _click(_e):
            if str(btn.cget("state")) != "disabled":
                command()

        btn.bind("<Enter>", _enter)
        btn.bind("<Leave>", _leave)
        btn.bind("<Button-1>", _click)
        return btn

    def _panel(self, parent, title: str, *, expand: bool = False):
        panel = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
        header = tk.Frame(panel, bg=PANEL_2)
        header.pack(fill="x")
        tk.Label(
            header, text=title, bg=PANEL_2, fg=GREEN_DIM,
            font=(FONT_TITLE, 10), padx=12, pady=7, anchor="w",
        ).pack(fill="x")
        tk.Frame(panel, bg=BORDER_SOFT, height=1).pack(fill="x")
        body = tk.Frame(panel, bg=PANEL)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        return body

    def _text_area(self, parent) -> tk.Text:
        frame = tk.Frame(parent, bg=PANEL)
        frame.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", style="Vertical.TScrollbar")
        text = tk.Text(
            frame, bg=INPUT_BG, fg="#c8ffda", insertbackground=GREEN,
            selectbackground=GREEN_DARK, selectforeground=GREEN, relief="flat",
            highlightthickness=1, highlightbackground=BORDER_SOFT, wrap="word",
            font=(FONT_MONO, 10), padx=12, pady=10, yscrollcommand=scroll.set,
            height=12,
        )
        text.tag_configure("neon", foreground=GREEN, font=(FONT_MONO, 10, "bold"))
        text.tag_configure("red", foreground=RED, font=(FONT_MONO, 10, "bold"))
        text.tag_configure("yellow", foreground=YELLOW, font=(FONT_MONO, 10, "bold"))
        scroll.configure(command=text.yview)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.configure(state="disabled")
        return text

    def _set_text(self, widget: tk.Text, value: str) -> None:
        value = self._loc(value)
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        lines = value.split("\n")
        for idx, line in enumerate(lines):
            tags = line_highlight_tags(line)
            if tags:
                widget.insert("end", line, tags)
            else:
                widget.insert("end", line)
            if idx < len(lines) - 1:
                widget.insert("end", "\n")
        widget.configure(state="disabled")

    def _run(self, coro, on_done, on_error, result_widget: tk.Text | None = None,
             busy: str = "Выполняется запрос...") -> None:
        if result_widget is not None:
            self._set_text(result_widget, busy)

        def _error(exc: Exception) -> None:
            if result_widget is not None:
                self._set_text(result_widget, f"⚠ {exc}")
            else:
                self._error("TradeSphere", str(exc))

        self.bridge.submit(coro, on_done, _error)

    # ─── Каркас: шапка, боковое меню, страницы ──────────────
    def _logo_widget(self, parent, size: int = 42):
        try:
            from PIL import Image, ImageTk
            path = asset_path("icon.png")
            if path.exists():
                image = Image.open(path).resize((size, size), Image.LANCZOS)
                self._logo_photo = ImageTk.PhotoImage(image)
                return tk.Label(parent, image=self._logo_photo, bg=PANEL_2)
        except Exception:
            pass
        return tk.Label(parent, text="◉", bg=PANEL_2, fg=GREEN, font=(FONT_TITLE, 22))

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=PANEL_2)
        header.pack(fill="x")
        tk.Frame(header, bg=BORDER, height=1).pack(fill="x", side="bottom")
        inner = tk.Frame(header, bg=PANEL_2)
        inner.pack(fill="x", padx=18, pady=10)

        tk.Label(
            inner, text="T R A D E S P H E R E", bg=PANEL_2, fg=GREEN,
            font=(FONT_TITLE, 17),
        ).pack(side="left")
        tk.Label(
            inner, text="  AI-ТЕРМИНАЛ", bg=PANEL_2, fg=DIM,
            font=(FONT_LABEL, 9),
        ).pack(side="left", padx=(4, 0), pady=(6, 0))

        status_box = tk.Frame(inner, bg=PANEL_2)
        status_box.pack(side="right")
        self.status_dot = tk.Label(
            status_box, text="●", bg=PANEL_2, fg=YELLOW, font=(FONT_UI, 12),
        )
        self.status_dot.pack(side="left", padx=(0, 5))
        self.header_status = tk.Label(
            status_box, text="ПОДКЛЮЧЕНИЕ...", bg=PANEL_2, fg=YELLOW,
            font=(FONT_LABEL, 9),
        )
        self.header_status.pack(side="left")

        self.header_ai_label = tk.Label(
            inner, text="AI: —", bg=PANEL_2, fg=DIM, font=(FONT_UI, 9),
        )
        self.header_ai_label.pack(side="right", padx=(0, 18))

    def _build_sidebar(self, parent) -> None:
        sidebar = tk.Frame(parent, bg=PANEL, width=222)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        border = tk.Frame(parent, bg=BORDER, width=1)
        border.pack(side="left", fill="y")

        tk.Label(
            sidebar, text="РАЗДЕЛЫ", bg=PANEL, fg=DIM,
            font=(FONT_LABEL, 8), anchor="w", padx=14, pady=10,
        ).pack(fill="x")

        for key, text in self.NAV_ITEMS:
            btn = tk.Label(
                sidebar, text=text, bg=PANEL, fg=TEXT, anchor="w",
                font=(FONT_LABEL, 10), padx=12, pady=9,
                highlightthickness=1, highlightbackground=PANEL, cursor="hand2",
            )
            btn.pack(fill="x", padx=10, pady=2)
            btn.bind("<Button-1>", lambda _e, k=key: self._switch_page(k))
            btn.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
            btn.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))
            self.nav_buttons[key] = btn

        tk.Frame(sidebar, bg=PANEL).pack(fill="both", expand=True)
        tk.Label(
            sidebar, text="v0.9 · DESKTOP", bg=PANEL, fg=DIM,
            font=(FONT_UI, 8), anchor="w", padx=14, pady=10,
        ).pack(fill="x", side="bottom")

    def _nav_hover(self, key: str, entered: bool) -> None:
        if key == self.current_page:
            return
        btn = self.nav_buttons[key]
        btn.configure(bg=PANEL_2 if entered else PANEL,
                      fg=GREEN_SOFT if entered else TEXT)

    def _switch_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.content_area.unbind_all("<MouseWheel>")
        self.current_page = key
        for name, page in self.pages.items():
            if name == key:
                page.pack(fill="both", expand=True, padx=14, pady=14)
            else:
                page.pack_forget()
        for name, btn in self.nav_buttons.items():
            if name == key:
                btn.configure(bg=GREEN_DARK, fg=GREEN, highlightbackground=GREEN_DIM)
            else:
                btn.configure(bg=PANEL, fg=TEXT, highlightbackground=PANEL)

    def _new_page(self, key: str):
        page = tk.Frame(self.content_area, bg=BG)
        self.pages[key] = page
        return page

    def _refresh_header(self) -> None:
        cfg = ai_providers.get_ai_config()
        if cfg["configured"]:
            self.header_ai_label.configure(
                text=self._loc(f"AI: {cfg['label']} · {cfg['model']}"), fg=GREEN_DIM,
            )
        else:
            self.header_ai_label.configure(
                text=self._loc("AI не настроен — откройте «Настройки»"), fg=YELLOW,
            )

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
        color = GREEN if ok else RED
        self.header_status.configure(text="ONLINE" if ok else "OFFLINE", fg=color)
        self.status_dot.configure(fg=color)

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

    def _periodic_connectivity(self) -> None:
        self._check_connectivity()
        self.root.after(30000, self._periodic_connectivity)

    def _warmup_ai(self) -> None:
        cfg = ai_providers.get_ai_config()
        if not cfg["configured"]:
            return

        def _ok(_models) -> None:
            self.header_ai_label.configure(
                text=self._loc(f"AI: {cfg['label']} · {cfg['model']} · подключено"), fg=GREEN,
            )

        def _fail(_exc: Exception) -> None:
            self.header_ai_label.configure(
                text=self._loc(f"AI: {cfg['label']} · ошибка подключения"), fg=RED,
            )

        self.bridge.submit(ai_providers.fetch_provider_models(cfg), _ok, _fail)

    # ─── Анализ графика ─────────────────────────────────────
    def _build_analysis_page(self) -> None:
        page = self._new_page("chart")
        body = self._panel(page, "> АНАЛИЗ ГРАФИКА")

        self.analysis_exchange_labels = self._analysis_exchange_choices()
        self.analysis_exchange_var = tk.StringVar(
            value=next(iter(self.analysis_exchange_labels), self._loc("Авто"))
        )
        self.analysis_tf_var = tk.StringVar(value="Авто")
        self.analysis_prefs_var = tk.StringVar()
        self.analysis_kb_var = tk.BooleanVar(value=True)

        self.upload_zone = tk.Frame(
            body, bg=PANEL_2, highlightbackground=GREEN_DIM, highlightthickness=1,
            cursor="hand2",
        )
        self.upload_zone.pack(fill="x", pady=(0, 12))
        self.upload_label = tk.Label(
            self.upload_zone,
            text=self._loc(
                "📷  НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ\n"
                "PNG · JPG · WEBP · BMP  или  Ctrl+V для вставки из буфера"
            ),
            bg=PANEL_2, fg=TEXT, font=(FONT_UI, 10), padx=14, pady=12,
            cursor="hand2", justify="center",
        )
        self.upload_label.pack(fill="x")
        self.upload_preview = tk.Label(
            self.upload_zone, bg=PANEL_2, cursor="hand2",
        )
        for widget in (self.upload_zone, self.upload_label, self.upload_preview):
            widget.bind("<Button-1>", lambda _e: self._pick_image())

        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "Биржа / платформа").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.analysis_exchange_cb = self._combobox(
            form, self.analysis_exchange_var, list(self.analysis_exchange_labels.keys()),
        )
        self.analysis_exchange_cb.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self._field_label(form, "Таймфрейм").grid(row=0, column=1, sticky="w", padx=(0, 10))
        self._combobox(form, self.analysis_tf_var, core.TF_OPTIONS, width=12).grid(
            row=1, column=1, sticky="ew", padx=(0, 12),
        )
        self._field_label(form, "Пожелания (BTC, EURUSD, стиль...)").grid(
            row=0, column=2, sticky="w", padx=(0, 10),
        )
        self._entry(form, self.analysis_prefs_var, width=40).grid(row=1, column=2, sticky="ew")
        form.columnconfigure(2, weight=1)

        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(12, 0))
        ttk.Checkbutton(
            controls, text="Использовать базу знаний", variable=self.analysis_kb_var,
        ).pack(side="left")
        self.analysis_run_btn = self._button(
            controls, "▶  ЗАПУСТИТЬ АНАЛИЗ", self._run_analysis, primary=True,
        )
        self.analysis_run_btn.pack(side="right")
        self._button(
            controls, "ВСТАВИТЬ СКРИНШОТ", self._paste_image,
        ).pack(side="right", padx=(0, 8))

        self.analysis_status = tk.Label(
            body, text=self._loc("Скриншот не выбран"), bg=PANEL, fg=DIM,
            font=(FONT_UI, 9), anchor="w",
        )
        self.analysis_status.pack(fill="x", pady=(8, 0))

        result_body = self._panel(page, "> РЕЗУЛЬТАТ", expand=True)
        result_controls = tk.Frame(result_body, bg=PANEL)
        result_controls.pack(fill="x", pady=(0, 8))
        self._button(
            result_controls, "ОТКРЫТЬ ОКНО ОТВЕТА", self._open_analysis_window,
            primary=True, small=True,
        ).pack(side="left")
        self._button(
            result_controls, "КОПИРОВАТЬ ОТВЕТ", self._copy_analysis_result,
            small=True,
        ).pack(side="left", padx=(8, 0))
        self.analysis_result = self._text_area(result_body)

    def _pick_image(self) -> None:
        path = filedialog.askopenfilename(
            title=self._loc("Выберите скриншот графика"),
            filetypes=[
                (self._loc("PNG"), "*.png"),
                (self._loc("JPEG"), "*.jpg *.jpeg"),
                ("WEBP", "*.webp"),
                ("BMP", "*.bmp"),
                ("GIF", "*.gif"),
                (self._loc("Все файлы"), "*.*"),
            ],
        )
        if not path:
            return
        self._set_image_path(path)

    def _set_image_path(self, path: str) -> bool:
        file_path = Path(path)
        if not file_path.is_file():
            self._warn("TradeSphere", "Файл не найден.")
            return False
        try:
            size_bytes = file_path.stat().st_size
            if size_bytes <= 0:
                raise ValueError("пустой файл")
            if size_bytes > 30 * 1024 * 1024:
                raise ValueError("файл больше 30 МБ")
            from PIL import Image
            with Image.open(file_path) as img:
                img.load()
                width, height = img.size
                preview_src = img.convert("RGB")
        except Exception as exc:
            self._warn(
                "TradeSphere",
                f"Не удалось принять изображение: {exc}\n"
                "Поддерживаются PNG, JPG, WEBP, BMP. Выберите скриншот или вставьте его из буфера (Ctrl+V).",
            )
            return False
        self._image_path = str(file_path)
        size_kb = max(1, size_bytes // 1024)
        self.upload_label.configure(
            text=self._loc(
                f"🖼  {file_path.name}  ·  {size_kb} КБ  ·  {width}×{height}"
            ),
            fg=GREEN,
        )
        try:
            from PIL import ImageTk
            preview_src.thumbnail((560, 300), Image.LANCZOS)
            self._preview_photo = ImageTk.PhotoImage(preview_src)
            self.upload_preview.configure(image=self._preview_photo)
            self.upload_preview.image = self._preview_photo
            if not self.upload_preview.winfo_manager():
                self.upload_preview.pack(fill="x", pady=(0, 10))
        except Exception:
            pass
        self.analysis_status.configure(
            text=self._loc(
                f"Скриншот принят: {file_path.name} ({width}×{height}) — готов к анализу"
            ),
            fg=GREEN,
        )
        return True

    def _paste_image(self, _event=None):
        data = None
        try:
            from PIL import ImageGrab
            data = ImageGrab.grabclipboard()
        except Exception:
            data = None
        from PIL import Image
        if isinstance(data, Image.Image):
            try:
                tmp_dir = Path(os.environ.get("TEMP") or str(Path.home())) / "TradeSphere"
                tmp_dir.mkdir(parents=True, exist_ok=True)
                target = tmp_dir / "clipboard_screenshot.png"
                if data.mode in ("RGBA", "P", "LA"):
                    data = data.convert("RGB")
                data.save(target, format="PNG")
                self._set_image_path(str(target))
            except Exception as exc:
                self._warn("TradeSphere", f"Не удалось вставить изображение: {exc}")
            return "break"
        if isinstance(data, list):
            for item in data:
                candidate = Path(str(item))
                if candidate.is_file() and candidate.suffix.lower() in (
                    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif",
                ):
                    self._set_image_path(str(candidate))
                    return "break"
        self._warn(
            "TradeSphere",
            "В буфере обмена нет изображения. Сделайте скриншот (Win+Shift+S или PrtSc) "
            "и нажмите «ВСТАВИТЬ СКРИНШОТ» или Ctrl+V.",
        )
        return "break"

    def _global_paste(self, event=None):
        if self.current_page != "chart":
            return None
        try:
            widget = self.root.focus_get()
        except Exception:
            widget = None
        if isinstance(widget, (tk.Entry, tk.Text)):
            return None
        return self._paste_image(event)

    def _run_analysis(self) -> None:
        if self._analysis_busy:
            self._warn("TradeSphere", "Анализ уже выполняется. Дождитесь результата.")
            return
        if not self._image_path:
            self._warn("TradeSphere", "Выберите скриншот графика")
            self.analysis_status.configure(
                text=self._loc("Скриншот не выбран"), fg=RED,
            )
            return
        vision_cfg = ai_providers.get_vision_config()
        if not vision_cfg.get("configured"):
            self._warn(
                "TradeSphere",
                "Vision для скриншотов не настроена. Откройте НАСТРОЙКИ → "
                "VISION · АНАЛИЗ СКРИНШОТОВ, выберите модель и вставьте API-ключ.",
            )
            self.analysis_status.configure(
                text=self._loc("Vision не настроена — откройте НАСТРОЙКИ"), fg=RED,
            )
            self._switch_page("settings")
            return
        try:
            raw = Path(self._image_path).read_bytes()
        except OSError as exc:
            self._warn("TradeSphere", f"Не удалось прочитать файл: {exc}")
            self.analysis_status.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)
            return
        self._analysis_busy = True
        busy_text = self._loc("▸ AI анализирует график... обычно 10–60 секунд.")
        self._set_text(self.analysis_result, busy_text)
        if self._analysis_window_alive():
            self._set_text(self._analysis_window_text, busy_text)
        self.analysis_status.configure(
            text=self._loc("Отправляю скриншот в AI..."), fg=YELLOW,
        )
        exchange = self.analysis_exchange_labels.get(
            self.analysis_exchange_var.get(), "auto"
        )
        coro = core.analyze_chart(
            raw,
            timeframe=self.analysis_tf_var.get(),
            exchange=exchange,
            use_knowledge=self.analysis_kb_var.get(),
            preferences=self.analysis_prefs_var.get().strip(),
        )

        def _done(data) -> None:
            self._analysis_busy = False
            answer = format_analysis(data)
            self._set_text(self.analysis_result, answer)
            self._show_analysis_window(answer, focus=True)
            self.analysis_status.configure(
                text=self._loc("Анализ завершён."), fg=GREEN,
            )

        def _error(exc: Exception) -> None:
            self._analysis_busy = False
            self._set_text(self.analysis_result, f"⚠ {exc}")
            if self._analysis_window_alive():
                self._set_text(self._analysis_window_text, f"⚠ {exc}")
            self.analysis_status.configure(
                text=self._loc(f"Ошибка анализа: {exc}"), fg=RED,
            )
            self._error("Ошибка анализа", str(exc))

        self.bridge.submit(coro, _done, _error)

    def _analysis_answer_text(self) -> str:
        try:
            return self.analysis_result.get("1.0", "end-1c").strip()
        except tk.TclError:
            return ""

    def _analysis_window_alive(self) -> bool:
        win = getattr(self, "_analysis_window", None)
        if win is None:
            return False
        try:
            return bool(win.winfo_exists())
        except tk.TclError:
            return False

    def _copy_analysis_result(self) -> None:
        text = self._analysis_answer_text()
        if not text:
            self._warn("TradeSphere", "Нет ответа для копирования.")
            return
        self._copy_text_to_clipboard(text)

    def _copy_analysis_window_text(self) -> None:
        try:
            text = self._analysis_window_text.get("1.0", "end-1c").strip()
        except (AttributeError, tk.TclError):
            text = ""
        if text:
            self._copy_text_to_clipboard(text)

    def _copy_text_to_clipboard(self, text: str) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
        except tk.TclError:
            pass
        self.analysis_status.configure(
            text=self._loc("Ответ скопирован в буфер обмена."), fg=GREEN,
        )

    def _open_analysis_window(self) -> None:
        self._show_analysis_window(self._analysis_answer_text(), focus=True)

    def _show_analysis_window(self, text: str, *, focus: bool = False) -> None:
        if not self._analysis_window_alive():
            win = tk.Toplevel(self.root)
            win.title(self._loc("TradeSphere — Ответ анализа"))
            win.configure(bg=BG)
            win.geometry("1040x720")
            win.minsize(700, 460)
            win.protocol("WM_DELETE_WINDOW", self._close_analysis_window)
            self._analysis_window = win
            header = tk.Frame(
                win, bg=PANEL_2, highlightbackground=BORDER, highlightthickness=1,
            )
            header.pack(fill="x", padx=12, pady=(12, 0))
            tk.Label(
                header, text=self._loc("ОТВЕТ АНАЛИЗА ГРАФИКА"), bg=PANEL_2,
                fg=GREEN, font=(FONT_TITLE, 12), padx=14, pady=10, anchor="w",
            ).pack(side="left")
            self._button(
                header, self._loc("ЗАКРЫТЬ"), self._close_analysis_window,
                small=True,
            ).pack(side="right", padx=(0, 8), pady=8)
            self._button(
                header, self._loc("КОПИРОВАТЬ"), self._copy_analysis_window_text,
                small=True,
            ).pack(side="right", padx=(0, 8), pady=8)
            body = tk.Frame(
                win, bg=PANEL, highlightbackground=BORDER, highlightthickness=1,
            )
            body.pack(fill="both", expand=True, padx=12, pady=12)
            inner = tk.Frame(body, bg=PANEL)
            inner.pack(fill="both", expand=True, padx=10, pady=10)
            self._analysis_window_text = self._text_area(inner)
        answer = (text or "").strip() or self._loc("Ответ пока пуст.")
        self._set_text(self._analysis_window_text, answer)
        try:
            self._analysis_window_text.yview_moveto(0)
        except tk.TclError:
            pass
        if focus:
            try:
                self._analysis_window.deiconify()
                self._analysis_window.lift()
                self._analysis_window.focus_force()
            except tk.TclError:
                pass

    def _close_analysis_window(self) -> None:
        win = getattr(self, "_analysis_window", None)
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
        self._analysis_window = None
        self._analysis_window_text = None

    # ─── Сравнение цен ──────────────────────────────────────
    def _build_compare_page(self) -> None:
        page = self._new_page("compare")
        body = self._panel(page, "> СРАВНЕНИЕ ЦЕН НА БИРЖАХ")
        tk.Label(
            body,
            text="Цена монеты сразу на всех биржах: СПОТ и ПЕРПЕТУАЛ. Норма расхождения — до 0.05%.",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=900, justify="left",
        ).pack(anchor="w", pady=(0, 10))
        self.compare_symbol_var = tk.StringVar(value="BTC")
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        self._field_label(row, "Монета").pack(anchor="w")
        self._combobox(
            row, self.compare_symbol_var, core.COMPARE_COINS, state="normal", width=16,
        ).pack(side="left", pady=(4, 0))
        self._button(row, "▶  СРАВНИТЬ ЦЕНЫ", self._run_compare, primary=True).pack(
            side="right", pady=(4, 0),
        )
        result_body = self._panel(page, "> РЕЗУЛЬТАТ", expand=True)
        self.compare_result = self._text_area(result_body)

    def _run_compare(self) -> None:
        symbol = self.compare_symbol_var.get().strip() or "BTC"
        self._run(
            core.get_exchange_prices(symbol),
            lambda data: self._set_text(self.compare_result, format_prices_result(data)),
            lambda exc: self._set_text(self.compare_result, f"⚠ {exc}"),
            self.compare_result,
            "▸ Загружаю цены со всех бирж (спот и перпетуал)...",
        )

    # ─── Сигналы ────────────────────────────────────────────
    def _build_signal_page(self) -> None:
        page = self._new_page("signals")
        body = self._panel(page, "> ТОРГОВЫЕ СИГНАЛЫ")
        tk.Label(
            body,
            text="AI-агент анализирует индикаторы в реальном времени и выдаёт сигнал: КУПИТЬ или ПРОДАТЬ.",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9),
        ).pack(anchor="w", pady=(0, 10))

        self.category_labels = {self._loc(v["label"]): k for k, v in core.ASSET_CATEGORIES.items()}
        self.signal_category_var = tk.StringVar(value=self._loc("Крипта"))
        self.signal_pair_var = tk.StringVar()
        self.signal_tf_var = tk.StringVar(value="5m")
        self.signal_exchange_labels = self._signal_exchange_choices()
        self.signal_exchange_var = tk.StringVar(
            value=next(iter(self.signal_exchange_labels), self._loc("Авто"))
        )

        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "Категория").grid(row=0, column=0, sticky="w", padx=(0, 10))
        cat_cb = self._combobox(
            form, self.signal_category_var, list(self.category_labels.keys()), width=14,
        )
        cat_cb.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        cat_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_signal_pairs())

        self._field_label(form, "Актив").grid(row=0, column=1, sticky="w", padx=(0, 10))
        self.pair_cb = self._combobox(form, self.signal_pair_var, [], width=22)
        self.pair_cb.grid(row=1, column=1, sticky="ew", padx=(0, 12))

        self._field_label(form, "Таймфрейм").grid(row=0, column=2, sticky="w", padx=(0, 10))
        self._combobox(
            form, self.signal_tf_var,
            ["1m", "5m", "15m", "30m", "1h", "4h", "1d"], width=8,
        ).grid(row=1, column=2, sticky="ew", padx=(0, 12))

        self._field_label(form, "Биржа / платформа").grid(row=0, column=3, sticky="w", padx=(0, 10))
        self.signal_exchange_cb = self._combobox(
            form, self.signal_exchange_var, list(self.signal_exchange_labels.keys()), width=18,
        )
        self.signal_exchange_cb.grid(row=1, column=3, sticky="ew")
        form.columnconfigure(1, weight=1)
        self._refresh_signal_pairs()

        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(12, 0))
        self._button(
            controls, "⚡  ПОЛУЧИТЬ СИГНАЛ", self._run_signal, primary=True,
        ).pack(side="right")

        result_body = self._panel(page, "> РЕЗУЛЬТАТ", expand=True)
        self.signal_result = self._text_area(result_body)

    def _refresh_signal_pairs(self) -> None:
        category = self.category_labels.get(self.signal_category_var.get(), "crypto")
        pairs = list(core.ASSET_CATEGORIES[category]["pairs"].keys())
        self.pair_cb.configure(values=pairs)
        if pairs:
            self.signal_pair_var.set(pairs[0])

    def _run_signal(self) -> None:
        if not self._require_ai():
            return
        category = self.category_labels.get(self.signal_category_var.get(), "crypto")
        symbol = self.signal_pair_var.get().strip()
        if not symbol:
            self._warn("TradeSphere", "Выберите актив")
            return
        exchange = self.signal_exchange_labels.get(
            self.signal_exchange_var.get(), "auto"
        )
        coro = core.get_signal(
            symbol, category=category,
            timeframe=self.signal_tf_var.get(), exchange=exchange,
        )
        self._run(
            coro,
            lambda data: self._set_text(self.signal_result, format_signal(data)),
            lambda exc: self._set_text(self.signal_result, f"⚠ {exc}"),
            self.signal_result,
            "▸ Загружаю свечи, считаю индикаторы и запрашиваю AI...",
        )

    # ─── Прогноз ────────────────────────────────────────────
    def _build_recommend_page(self) -> None:
        page = self._new_page("recommend")
        body = self._panel(page, "> ПРОГНОЗ АКТИВОВ")
        tk.Label(
            body,
            text="Выберите категорию и задайте вопрос или перечислите активы. Пример: «ETH, SOL, AVAX».",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9),
        ).pack(anchor="w", pady=(0, 10))
        self.rec_category_labels = {
            self._loc("Криптовалюты"): "crypto",
            self._loc("Акции"): "stocks",
            "NFT": "nft",
        }
        self.rec_category_var = tk.StringVar(value=next(iter(self.rec_category_labels)))
        self.rec_query_var = tk.StringVar()
        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "Категория").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._combobox(
            form, self.rec_category_var, list(self.rec_category_labels.keys()), width=14,
        ).grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self._field_label(form, "Запрос").grid(row=0, column=1, sticky="w", padx=(0, 10))
        self._entry(form, self.rec_query_var, width=60).grid(row=1, column=1, sticky="ew")
        form.columnconfigure(1, weight=1)
        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(12, 0))
        self._button(
            controls, "▶  ПОЛУЧИТЬ ПРОГНОЗ", self._run_recommend, primary=True,
        ).pack(side="right")
        result_body = self._panel(page, "> РЕЗУЛЬТАТ", expand=True)
        self.recommend_result = self._text_area(result_body)

    def _run_recommend(self) -> None:
        if not self._require_ai():
            return
        coro = core.get_recommend(
            category=self.rec_category_labels.get(self.rec_category_var.get(), "crypto"),
            query=self.rec_query_var.get().strip(),
        )
        self._run(
            coro,
            lambda data: self._set_text(self.recommend_result, format_recommend(data)),
            lambda exc: self._set_text(self.recommend_result, f"⚠ {exc}"),
            self.recommend_result,
            "▸ Собираю рыночные данные и запрашиваю прогноз у AI...",
        )

    # ─── Консультант ────────────────────────────────────────
    def _build_consult_page(self) -> None:
        page = self._new_page("consult")
        body = self._panel(page, "> ТОРГОВЫЙ КОНСУЛЬТАНТ")
        self._field_label(body, "Ваш вопрос").pack(anchor="w", pady=(0, 6))
        self.consult_input = tk.Text(
            body, height=4, bg=INPUT_BG, fg=TEXT, insertbackground=GREEN,
            relief="flat", highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=GREEN_DIM, font=(FONT_UI, 10), wrap="word", padx=10, pady=8,
            selectbackground=GREEN_DARK, selectforeground=GREEN,
        )
        self.consult_input.pack(fill="x")
        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(10, 0))
        self._button(controls, "▶  СПРОСИТЬ", self._run_consult, primary=True).pack(side="right")
        result_body = self._panel(page, "> ОТВЕТ", expand=True)
        self.consult_result = self._text_area(result_body)

    def _run_consult(self) -> None:
        if not self._require_ai():
            return
        question = self.consult_input.get("1.0", "end").strip()
        if not question:
            self._warn("TradeSphere", "Введите вопрос")
            return
        self._run(
            core.get_consult(question),
            lambda data: self._set_text(self.consult_result, format_consult(data)),
            lambda exc: self._set_text(self.consult_result, f"⚠ {exc}"),
            self.consult_result,
            "▸ AI готовит ответ...",
        )

    # ─── База знаний ────────────────────────────────────────
    def _build_knowledge_page(self) -> None:
        page = self._new_page("knowledge")
        body = self._panel(page, "> ДОБАВИТЬ В БАЗУ")
        self.kb_url_var = tk.StringVar()
        self.kb_title_var = tk.StringVar()
        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "URL статьи").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._entry(form, self.kb_url_var, width=55).grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self._field_label(form, "Название (необязательно)").grid(row=0, column=1, sticky="w")
        self._entry(form, self.kb_title_var, width=30).grid(row=1, column=1, sticky="ew")
        form.columnconfigure(0, weight=1)

        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(12, 0))
        self._button(controls, "📄 ДОБАВИТЬ URL", self._add_kb_url).pack(side="left", padx=(0, 8))
        self._button(controls, "📕 ЗАГРУЗИТЬ PDF", self._add_kb_pdf).pack(side="left", padx=(0, 8))
        self._button(controls, "УДАЛИТЬ ВЫБРАННОЕ", self._delete_kb_selected).pack(
            side="left", padx=(0, 8),
        )
        self._button(controls, "ОЧИСТИТЬ ВСЁ", self._clear_kb, danger=True).pack(side="left")
        self._button(controls, "ОБНОВИТЬ", self._refresh_knowledge).pack(side="right")

        self.kb_status = tk.Label(
            body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9), anchor="w",
        )
        self.kb_status.pack(fill="x", pady=(8, 0))

        list_body = self._panel(page, "> МОЯ БАЗА ЗНАНИЙ", expand=True)
        self.kb_listbox = tk.Listbox(
            list_body, bg=INPUT_BG, fg=TEXT, selectbackground=GREEN_DARK,
            selectforeground=GREEN, relief="flat", highlightthickness=1,
            highlightbackground=BORDER_SOFT, font=(FONT_UI, 10), activestyle="none",
            selectmode="browse",
        )
        self.kb_listbox.pack(fill="both", expand=True)

    def _refresh_knowledge(self) -> None:
        self._knowledge_cache = core.knowledge_items()
        self.kb_listbox.delete(0, "end")
        for item in self._knowledge_cache:
            title = item.get("title") or item.get("source") or "Без названия"
            date = str(item.get("added_at") or "")[:10]
            self.kb_listbox.insert(
                "end",
                self._loc(f"  {title} · {item.get('chunk_count', 1)} фр. · {date}"),
            )
        self.kb_status.configure(text=self._loc(f"Источников в базе: {len(self._knowledge_cache)}"))

    def _add_kb_url(self) -> None:
        url = self.kb_url_var.get().strip()
        if not url:
            self._warn("TradeSphere", "Введите URL")
            return
        title = self.kb_title_var.get().strip()

        async def _task():
            return await asyncio.to_thread(core.add_knowledge_url, url, title)

        self.kb_status.configure(text=self._loc("Загружаю статью..."))

        def _ok(result):
            display, chunks = result
            self.kb_url_var.set("")
            self.kb_title_var.set("")
            self._refresh_knowledge()
            self.kb_status.configure(text=self._loc(f"Добавлено: {display} ({chunks} фрагментов)"), fg=GREEN)

        def _err(exc):
            self.kb_status.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.bridge.submit(_task(), _ok, _err)

    def _add_kb_pdf(self) -> None:
        path = filedialog.askopenfilename(
            title=self._loc("Выберите PDF"), filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return

        async def _task():
            return await asyncio.to_thread(core.add_knowledge_pdf, path)

        def _ok(result):
            name, chunks = result
            self._refresh_knowledge()
            self.kb_status.configure(text=self._loc(f"Добавлено: {name} ({chunks} фрагментов)"), fg=GREEN)

        def _err(exc):
            self.kb_status.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.kb_status.configure(text=self._loc("Читаю PDF..."), fg=DIM)
        self.bridge.submit(_task(), _ok, _err)

    def _delete_kb_selected(self) -> None:
        selection = self.kb_listbox.curselection()
        if not selection:
            self._warn("TradeSphere", "Выберите источник в списке")
            return
        item = self._knowledge_cache[selection[0]]
        if not self._ask(
            "TradeSphere", f"Удалить «{item.get('title') or item.get('source')}»?",
        ):
            return
        core.delete_knowledge(item["id"])
        self._refresh_knowledge()

    def _clear_kb(self) -> None:
        if not self._ask("TradeSphere", "Очистить всю базу знаний?"):
            return
        core.clear_knowledge()
        self._refresh_knowledge()

    # ─── Калькулятор ────────────────────────────────────────
    def _build_calculator_page(self) -> None:
        page = self._new_page("calculator")
        body = self._panel(page, "> КАЛЬКУЛЯТОР ПОЗИЦИИ")
        tk.Label(
            body,
            text="Рассчитайте объём сделки от депозита и риска. 🛡 Стоп-лосс ограничивает убыток. 🎯 Тейк-профит фиксирует прибыль.",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=950, justify="left",
        ).pack(anchor="w", pady=(0, 12))
        fields = [
            ("Депозит, $", "1000"),
            ("Риск на сделку, %", "1"),
            ("Плечо", "1"),
            ("Цена входа", "65000"),
            ("Стоп-лосс", "64000"),
            ("Тейк-профит", "67000"),
        ]
        self.calc_vars: dict[str, tk.StringVar] = {}
        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        for idx, (label_text, default) in enumerate(fields):
            var = tk.StringVar(value=default)
            self.calc_vars[label_text] = var
            col = idx % 3
            row = (idx // 3) * 2
            self._field_label(form, label_text).grid(
                row=row, column=col, sticky="w", padx=(0, 12),
            )
            self._entry(form, var, width=18).grid(
                row=row + 1, column=col, sticky="ew", padx=(0, 12), pady=(4, 10),
            )
        self.calc_side_var = tk.StringVar(value=self._loc("LONG — покупка"))
        self._field_label(form, "Направление").grid(row=4, column=0, sticky="w")
        self._combobox(
            form, self.calc_side_var,
            [self._loc("LONG — покупка"), self._loc("SHORT — продажа")], width=18,
        ).grid(row=5, column=0, sticky="ew", padx=(0, 12), pady=(4, 0))
        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(4, 0))
        self._button(controls, "РАССЧИТАТЬ", self._calculate, primary=True).pack(side="right")

        self.calc_result = tk.Label(
            page, text=self._loc("Введите данные и нажмите «Рассчитать»."), justify="left", anchor="nw",
            bg=PANEL, fg=TEXT, font=(FONT_MONO, 10), padx=14, pady=14,
            highlightbackground=BORDER, highlightthickness=1,
        )
        self.calc_result.pack(fill="x", pady=(0, 0), side="bottom")

    def _calculate(self) -> None:
        try:
            deposit = float(self.calc_vars["Депозит, $"].get())
            risk_pct = float(self.calc_vars["Риск на сделку, %"].get())
            leverage = float(self.calc_vars["Плечо"].get())
            entry = float(self.calc_vars["Цена входа"].get())
            stop = float(self.calc_vars["Стоп-лосс"].get())
            take = float(self.calc_vars["Тейк-профит"].get())
        except ValueError:
            self.calc_result.configure(text=self._loc("Заполните все поля числами."), fg=RED)
            return
        if min(deposit, risk_pct, leverage, entry, stop, take) <= 0:
            self.calc_result.configure(text=self._loc("Все значения должны быть положительными."), fg=RED)
            return
        side = "long" if self.calc_side_var.get().startswith("LONG") else "short"
        if side == "long" and not (stop < entry < take):
            self.calc_result.configure(
                text=self._loc("Для LONG: стоп-лосс ниже входа, тейк-профит выше входа."), fg=RED,
            )
            return
        if side == "short" and not (stop > entry > take):
            self.calc_result.configure(
                text=self._loc("Для SHORT: стоп-лосс выше входа, тейк-профит ниже входа."), fg=RED,
            )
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
        self.calc_result.configure(
            fg=TEXT,
            text=self._loc(
                f"РИСК НА СДЕЛКУ:  ${risk_amount:,.2f} ({risk_pct}%)\n"
                f"РАЗМЕР ПОЗИЦИИ:  ${position:,.2f}\n"
                f"КОЛИЧЕСТВО:  {units:,.6f} ед.\n"
                f"МАРЖА ПРИ ПЛЕЧЕ {leverage:g}x:  ${margin:,.2f}\n"
                f"НУЖНОЕ ПЛЕЧО:  {required_leverage:.2f}x\n"
                f"ПОТЕНЦИАЛЬНАЯ ПРИБЫЛЬ:  ${profit:,.2f}\n"
                f"R/R:  1:{rr:.2f}"
            ),
        )

    # ─── Настройки ──────────────────────────────────────────
    def _build_settings_page(self) -> None:
        page = self._new_page("settings")
        canvas = tk.Canvas(page, bg=BG, highlightthickness=0)
        vscroll = ttk.Scrollbar(
            page, orient="vertical", command=canvas.yview, style="Vertical.TScrollbar",
        )
        canvas.configure(yscrollcommand=vscroll.set)
        vscroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=BG)
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

        def _on_wheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _enter(_e):
            canvas.bind_all("<MouseWheel>", _on_wheel)

        def _leave(_e):
            canvas.unbind_all("<MouseWheel>")

        canvas.bind("<Enter>", _enter)
        canvas.bind("<Leave>", _leave)

        lang_body = self._panel(inner, "🌐 ЯЗЫК / LANGUAGE")
        lang_row = tk.Frame(lang_body, bg=PANEL)
        lang_row.pack(fill="x")
        self._field_label(lang_row, "Язык интерфейса").pack(anchor="w")
        self.lang_var = tk.StringVar(value="English" if self.lang == "en" else "Русский")
        self.lang_cb = self._combobox(
            lang_row, self.lang_var, ["Русский", "English"], width=20,
        )
        self.lang_cb.pack(anchor="w", pady=(4, 0))
        self.lang_cb.bind("<<ComboboxSelected>>", self._on_language_change)

        ai_body = self._panel(inner, "⚙ НЕЙРОСЕТЬ (AI)")
        tk.Label(
            ai_body,
            text="Выберите нейросеть, введите API-ключ и модель — программа сама подключится к интернету и будет использовать выбранный AI.",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.set_provider_var = tk.StringVar()
        self.set_model_var = tk.StringVar()
        self.set_key_var = tk.StringVar()
        self.set_base_var = tk.StringVar()
        self.set_clear_key_var = tk.BooleanVar(value=False)

        grid = tk.Frame(ai_body, bg=PANEL)
        grid.pack(fill="x")
        self._field_label(grid, "Нейросеть / провайдер").grid(
            row=0, column=0, sticky="w", padx=(0, 10),
        )
        self.set_provider_cb = self._combobox(grid, self.set_provider_var, [], width=30)
        self.set_provider_cb.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(4, 10))
        self.set_provider_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_provider_change())

        self._field_label(grid, "Модель").grid(row=0, column=1, sticky="w", padx=(0, 10))
        self.set_model_cb = self._combobox(
            grid, self.set_model_var, [], state="normal", width=28,
        )
        self.set_model_cb.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(4, 10))

        self._field_label(grid, "API-ключ").grid(row=2, column=0, sticky="w", padx=(0, 10))
        key_row = tk.Frame(grid, bg=PANEL)
        key_row.grid(row=3, column=0, sticky="ew", padx=(0, 12), pady=(4, 10))
        self.set_key_entry = self._entry(key_row, self.set_key_var, width=28, show="*")
        self.set_key_entry.pack(side="left", fill="x", expand=True)
        self._button(
            key_row, "ВСТАВИТЬ", self._paste_key, small=True, padx=10, pady=5,
        ).pack(side="left", padx=(6, 0))

        self._field_label(grid, "Base URL (необязательно)").grid(
            row=2, column=1, sticky="w", padx=(0, 10),
        )
        self._entry(grid, self.set_base_var, width=40).grid(
            row=3, column=1, sticky="ew", padx=(0, 12), pady=(4, 10),
        )
        ttk.Checkbutton(
            grid, text="Удалить сохранённый ключ", variable=self.set_clear_key_var,
        ).grid(row=3, column=2, sticky="w", pady=(4, 10))

        self.set_key_hint = tk.Label(
            ai_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.set_key_hint.pack(fill="x", pady=(0, 10))

        controls = tk.Frame(ai_body, bg=PANEL)
        controls.pack(fill="x")
        self._button(
            controls, "СОХРАНИТЬ НАСТРОЙКИ", self._save_ai_settings, primary=True,
        ).pack(side="left", padx=(0, 8))
        self._button(controls, "ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ", self._test_ai).pack(
            side="left", padx=(0, 8),
        )
        self._button(controls, "ЗАГРУЗИТЬ МОДЕЛИ", self._fetch_models).pack(side="left")
        self.set_result_label = tk.Label(
            ai_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.set_result_label.pack(fill="x", pady=(10, 0))
        for col in range(3):
            grid.columnconfigure(col, weight=1)

        vision_body = self._panel(inner, "👁 VISION · АНАЛИЗ СКРИНШОТОВ")
        tk.Label(
            vision_body,
            text=(
                "Отдельный раздел и отдельный API-ключ только для анализа скриншотов. "
                "Здесь только модели с поддержкой изображений (Vision). "
                "Для OpenRouter доступны бесплатные модели с пометкой FREE."
            ),
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.set_vision_provider_var = tk.StringVar()
        self.set_vision_model_var = tk.StringVar()
        self.set_vision_key_var = tk.StringVar()
        self.set_vision_clear_key_var = tk.BooleanVar(value=False)
        self._vision_provider_by_label = {}
        self._vision_state = {}

        vision_grid = tk.Frame(vision_body, bg=PANEL)
        vision_grid.pack(fill="x")
        self._field_label(vision_grid, "Vision-провайдер").grid(
            row=0, column=0, sticky="w", padx=(0, 10),
        )
        self.set_vision_provider_cb = self._combobox(
            vision_grid, self.set_vision_provider_var, [], width=30,
        )
        self.set_vision_provider_cb.grid(
            row=1, column=0, sticky="ew", padx=(0, 12), pady=(4, 10),
        )
        self.set_vision_provider_cb.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_vision_provider_change(),
        )

        self._field_label(vision_grid, "Vision-модель (только для скриншотов)").grid(
            row=0, column=1, sticky="w", padx=(0, 10),
        )
        self.set_vision_model_cb = self._combobox(
            vision_grid, self.set_vision_model_var, [], state="normal", width=34,
        )
        self.set_vision_model_cb.grid(
            row=1, column=1, sticky="ew", padx=(0, 12), pady=(4, 10),
        )

        self._field_label(vision_grid, "API-ключ Vision").grid(
            row=2, column=0, sticky="w", padx=(0, 10),
        )
        vision_key_row = tk.Frame(vision_grid, bg=PANEL)
        vision_key_row.grid(row=3, column=0, sticky="ew", padx=(0, 12), pady=(4, 10))
        self.set_vision_key_entry = self._entry(
            vision_key_row, self.set_vision_key_var, width=28, show="*",
        )
        self.set_vision_key_entry.pack(side="left", fill="x", expand=True)
        self._button(
            vision_key_row, "ВСТАВИТЬ", self._paste_vision_key, small=True,
            padx=10, pady=5,
        ).pack(side="left", padx=(6, 0))
        ttk.Checkbutton(
            vision_grid, text="Удалить ключ Vision", variable=self.set_vision_clear_key_var,
        ).grid(row=3, column=1, sticky="w", pady=(4, 10))
        vision_grid.columnconfigure(0, weight=1)
        vision_grid.columnconfigure(1, weight=1)

        self.vision_desc_label = tk.Label(
            vision_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.vision_desc_label.pack(fill="x", pady=(0, 8))
        self.vision_hint_label = tk.Label(
            vision_body, text="", bg=PANEL, fg=GREEN_DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.vision_hint_label.pack(fill="x", pady=(0, 10))

        vision_controls = tk.Frame(vision_body, bg=PANEL)
        vision_controls.pack(fill="x")
        self._button(
            vision_controls, "СОХРАНИТЬ VISION", self._save_vision_settings, primary=True,
        ).pack(side="left", padx=(0, 8))
        self._button(
            vision_controls, "ПРОВЕРИТЬ VISION", self._test_vision,
        ).pack(side="left")
        self.vision_result_label = tk.Label(
            vision_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.vision_result_label.pack(fill="x", pady=(10, 0))

        news_body = self._panel(inner, "📰 НОВОСТНЫЕ СЕРВИСЫ")
        tk.Label(
            news_body,
            text=(
                "Выберите новостной сервис, вставьте API-ключ и нажмите «СОХРАНИТЬ НОВОСТИ». "
                "Ключи используются в разделе «ПРОГНОЗ». Пустое поле не меняет сохранённый ключ."
            ),
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.news_provider_by_label = {self._loc("Авто (любой с ключом)"): ""}
        for provider in news_service.NEWS_PROVIDERS:
            self.news_provider_by_label[self._loc(provider["label"])] = provider["id"]
        self.news_provider_var = tk.StringVar(value=self._loc("Авто (любой с ключом)"))
        self.news_key_var = tk.StringVar()

        news_grid = tk.Frame(news_body, bg=PANEL)
        news_grid.pack(fill="x")
        self._field_label(news_grid, "Новостной сервис").grid(
            row=0, column=0, sticky="w", padx=(0, 10),
        )
        self.news_provider_cb = self._combobox(
            news_grid, self.news_provider_var, list(self.news_provider_by_label.keys()),
            width=32,
        )
        self.news_provider_cb.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(4, 10))
        self.news_provider_cb.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_news_provider_change(),
        )

        self._field_label(news_grid, "API-ключ").grid(
            row=0, column=1, sticky="w", padx=(0, 10),
        )
        news_key_row = tk.Frame(news_grid, bg=PANEL)
        news_key_row.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(4, 10))
        self.news_key_entry = self._entry(news_key_row, self.news_key_var, width=34, show="*")
        self.news_key_entry.pack(side="left", fill="x", expand=True)
        self._button(
            news_key_row, "ВСТАВИТЬ", self._paste_news_key, small=True, padx=10, pady=5,
        ).pack(side="left", padx=(6, 0))
        self._button(
            news_key_row, "ОЧИСТИТЬ", self._clear_news_key, small=True, danger=True,
            padx=10, pady=5,
        ).pack(side="left", padx=(6, 0))

        self._field_label(news_grid, "Где взять").grid(row=0, column=2, sticky="w")
        self._button(
            news_grid, "ОТКРЫТЬ САЙТ", self._open_news_site, small=True, padx=10, pady=7,
        ).grid(row=1, column=2, sticky="w", pady=(4, 10))
        news_grid.columnconfigure(0, weight=1)
        news_grid.columnconfigure(1, weight=1)

        self.news_desc_label = tk.Label(
            news_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.news_desc_label.pack(fill="x", pady=(0, 8))
        self.news_hint_label = tk.Label(
            news_body, text="", bg=PANEL, fg=GREEN_DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.news_hint_label.pack(fill="x", pady=(0, 10))

        news_controls = tk.Frame(news_body, bg=PANEL)
        news_controls.pack(fill="x")
        self._button(
            news_controls, "СОХРАНИТЬ НОВОСТИ", self._save_news_settings, primary=True,
        ).pack(side="left", padx=(0, 8))
        self._button(news_controls, "ПРОВЕРИТЬ НОВОСТИ", self._test_news).pack(side="left")
        self.news_result_label = tk.Label(
            news_body, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 9),
            wraplength=980, justify="left", anchor="w",
        )
        self.news_result_label.pack(fill="x", pady=(10, 0))

        ex_body = self._panel(inner, "🏦 БИРЖА")
        tk.Label(
            ex_body,
            text=(
                "Выберите одну биржу — она будет использоваться исключительно везде "
                "(сигналы, сравнение цен, анализ графика), или «Все биржи»."
            ),
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 10))
        self.exchange_select_var = tk.StringVar()
        self.exchange_select_cb = self._combobox(
            ex_body, self.exchange_select_var,
            [self._loc("Все биржи")] + [
                EXCHANGE_LABELS.get(ex, ex) for ex in settings_store.AVAILABLE_EXCHANGES
            ],
            width=24,
        )
        self.exchange_select_cb.pack(anchor="w", pady=(0, 10))
        self._button(
            ex_body, "СОХРАНИТЬ БИРЖУ", self._save_exchanges, primary=True,
        ).pack(anchor="w")

    def _paste_key(self) -> None:
        clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key=True)
        if not clean:
            self.set_result_label.configure(
                text=self._loc("Буфер обмена пуст — скопируйте API-ключ и нажмите «ВСТАВИТЬ»."),
                fg=YELLOW,
            )
            return
        self.set_key_var.set(clean)
        self.set_key_entry.icursor("end")
        self.set_key_entry.focus_set()
        self.set_clear_key_var.set(False)
        self.set_result_label.configure(
            text=self._loc(f"Ключ вставлен из буфера ({len(clean)} символов). Нажмите «СОХРАНИТЬ НАСТРОЙКИ»."),
            fg=GREEN,
        )

    def _load_ai_state(self) -> None:
        state = ai_providers.ai_settings_state()
        self._settings_state = state
        providers = state.get("providers") or []
        self._provider_by_label = {self._loc(p["label"]): p for p in providers}
        labels = [self._loc(p["label"]) for p in providers]
        self.set_provider_cb.configure(values=labels)
        raw_label = state.get("provider_label") or (
            providers[0]["label"] if providers else ""
        )
        current_label = self._loc(raw_label)
        self.set_provider_var.set(current_label)
        provider = self._provider_by_label.get(current_label) or {}
        models = [m["id"] for m in provider.get("models") or []]
        self._apply_models_to_ui(models, state.get("model") or "")
        self.set_base_var.set(state.get("base_url") or provider.get("base_url") or "")
        self._update_key_hint(state)
        self.set_clear_key_var.set(False)

    def _update_key_hint(self, state: dict | None = None) -> None:
        state = state or self._settings_state
        provider = self._provider_by_label.get(self.set_provider_var.get()) or {}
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
        self.set_key_hint.configure(text=self._loc(text))

    def _apply_models_to_ui(self, models: list[str], selected: str) -> None:
        self.set_model_cb.configure(values=models)
        self.set_model_var.set(selected or (models[0] if models else ""))

    def _on_provider_change(self) -> None:
        provider = self._provider_by_label.get(self.set_provider_var.get())
        if not provider:
            return
        models = [m["id"] for m in provider.get("models") or []]
        self._models_cache = {}
        self._apply_models_to_ui(models, models[0] if models else "")
        self.set_base_var.set(provider.get("base_url") or "")
        self.set_key_var.set("")
        self._update_key_hint()

    def _collect_ai_payload(self) -> dict:
        provider = self._provider_by_label.get(self.set_provider_var.get()) or {}
        payload = {
            "provider": provider.get("id") or self.set_provider_var.get(),
            "model": self.set_model_var.get().strip(),
            "base_url": self.set_base_var.get().strip(),
        }
        key = self.set_key_var.get().strip()
        if key:
            payload["api_key"] = key
        if self.set_clear_key_var.get():
            payload["clear_api_key"] = True
        return payload

    def _save_ai_settings(self, silent: bool = False) -> bool:
        try:
            state = ai_providers.update_ai_settings(self._collect_ai_payload())
        except ValueError as exc:
            if not silent:
                self.set_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)
                self._error("TradeSphere", str(exc))
            return False
        self._settings_state = state
        self.set_key_var.set("")
        self._update_key_hint(state)
        self.set_result_label.configure(
            text=self._loc("Настройки сохранены." if state.get("configured")
            else "Сохранено, но подключение не настроено (нет ключа или модели)."),
            fg=GREEN if state.get("configured") else YELLOW,
        )
        self._refresh_header()
        return True

    def _test_ai(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.configure(text=self._loc("Проверяю подключение..."), fg=YELLOW)

        def _ok(result: dict) -> None:
            self.set_result_label.configure(
                text=self._loc(result.get("message", "Подключение установлено.")), fg=GREEN,
            )
            self.header_ai_label.configure(
                text=self._loc(f"AI: {result.get('provider_label')} · {result.get('model')} · подключено"),
                fg=GREEN,
            )

        def _err(exc: Exception) -> None:
            self.set_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.bridge.submit(ai_providers.test_connection(), _ok, _err)

    def _fetch_models(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.configure(text=self._loc("Загружаю список моделей..."), fg=YELLOW)

        def _ok(models: list[str]) -> None:
            selected = self.set_model_var.get().strip()
            self._apply_models_to_ui(models, selected)
            self.set_result_label.configure(
                text=self._loc(f"Загружено моделей: {len(models)}. Выберите нужную и сохраните настройки."),
                fg=GREEN,
            )

        def _err(exc: Exception) -> None:
            self.set_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.bridge.submit(ai_providers.fetch_provider_models(), _ok, _err)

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
        if hasattr(self, "analysis_exchange_cb"):
            self.analysis_exchange_cb.configure(
                values=list(self.analysis_exchange_labels.keys()),
            )
            if self.analysis_exchange_var.get() not in self.analysis_exchange_labels:
                self.analysis_exchange_var.set(
                    next(iter(self.analysis_exchange_labels), self._loc("Авто"))
                )
        self.signal_exchange_labels = self._signal_exchange_choices()
        if hasattr(self, "signal_exchange_cb"):
            self.signal_exchange_cb.configure(
                values=list(self.signal_exchange_labels.keys()),
            )
            if self.signal_exchange_var.get() not in self.signal_exchange_labels:
                self.signal_exchange_var.set(
                    next(iter(self.signal_exchange_labels), self._loc("Авто"))
                )

    def _load_exchanges_state(self) -> None:
        enabled = list(settings_store.get_enabled_exchanges())
        if len(enabled) == 1:
            self.exchange_select_var.set(EXCHANGE_LABELS.get(enabled[0], enabled[0]))
        else:
            self.exchange_select_var.set(self._loc("Все биржи"))
        self._refresh_exchange_choices()

    def _save_exchanges(self) -> None:
        selected_label = self.exchange_select_var.get()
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
            self._error("TradeSphere", str(exc))
            return
        self._refresh_exchange_choices()
        if len(selected) == 1:
            msg = f"Выбрана биржа: {EXCHANGE_LABELS.get(selected[0], selected[0])} — используется только она."
        else:
            msg = f"Выбраны все биржи: {len(selected)}."
        self.set_result_label.configure(text=self._loc(msg), fg=GREEN)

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
        self.set_vision_provider_cb.configure(values=labels)
        current_label = self._loc(state.get("provider_label") or (
            providers[0]["label"] if providers else ""
        ))
        self.set_vision_provider_var.set(current_label)
        provider = self._vision_provider_by_label.get(current_label) or {}
        display = self._vision_model_display(provider, state.get("model") or "")
        self.set_vision_model_cb.configure(
            values=[m.get("label") or m["id"] for m in provider.get("models") or []],
        )
        self.set_vision_model_var.set(display)
        self.set_vision_key_var.set("")
        self.set_vision_clear_key_var.set(False)
        self._update_vision_hint(state)

    def _update_vision_hint(self, state: dict | None = None) -> None:
        state = state or self._vision_state
        provider = self._vision_provider_by_label.get(self.set_vision_provider_var.get()) or {}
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
        self.vision_hint_label.configure(text=self._loc(text))
        desc = provider.get("description") or ""
        if provider.get("id") == "openrouter":
            desc = (
                "OpenRouter: бесплатные vision-модели (FREE): google/gemma-4-31b-it:free, "
                "google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, "
                "openrouter/free и другие. Ключ: openrouter.ai/keys"
            )
        self.vision_desc_label.configure(text=self._loc(desc))

    def _on_vision_provider_change(self) -> None:
        provider = self._vision_provider_by_label.get(self.set_vision_provider_var.get())
        if not provider:
            return
        models = provider.get("models") or []
        self.set_vision_model_cb.configure(
            values=[m.get("label") or m["id"] for m in models],
        )
        if models:
            self.set_vision_model_var.set(models[0].get("label") or models[0]["id"])
        else:
            self.set_vision_model_var.set("")
        self.set_vision_key_var.set("")
        self.set_vision_clear_key_var.set(False)
        self._update_vision_hint({})

    def _paste_vision_key(self) -> None:
        clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key=True)
        if not clean:
            self.vision_result_label.configure(
                text=self._loc("Буфер обмена пуст — скопируйте API-ключ и нажмите «ВСТАВИТЬ»."),
                fg=YELLOW,
            )
            return
        self.set_vision_key_var.set(clean)
        self.set_vision_key_entry.icursor("end")
        self.set_vision_key_entry.focus_set()
        self.set_vision_clear_key_var.set(False)
        self.vision_result_label.configure(
            text=self._loc(f"Ключ вставлен из буфера ({len(clean)} символов). Нажмите «СОХРАНИТЬ VISION»."),
            fg=GREEN,
        )

    def _save_vision_settings(self, silent: bool = False) -> bool:
        provider = self._vision_provider_by_label.get(self.set_vision_provider_var.get()) or {}
        payload = {
            "provider": provider.get("id") or self.set_vision_provider_var.get(),
            "model": self._vision_model_id(provider, self.set_vision_model_var.get()),
        }
        key = self.set_vision_key_var.get().strip()
        if key:
            payload["api_key"] = key
        if self.set_vision_clear_key_var.get():
            payload["clear_api_key"] = True
        try:
            ai_providers.update_vision_settings(payload)
        except ValueError as exc:
            if not silent:
                self.vision_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)
                self._error("TradeSphere", str(exc))
            return False
        self._load_vision_state()
        configured = bool(self._vision_state.get("configured"))
        self.vision_result_label.configure(
            text=self._loc(
                "Настройки Vision сохранены." if configured
                else "Сохранено, но ключ Vision не настроен."
            ),
            fg=GREEN if configured else YELLOW,
        )
        return True

    def _test_vision(self) -> None:
        if not self._save_vision_settings(silent=True):
            return
        self.vision_result_label.configure(
            text=self._loc("Проверяю подключение Vision..."), fg=YELLOW,
        )

        def _ok(result: dict) -> None:
            self.vision_result_label.configure(
                text=self._loc(result.get("message", "Vision-подключение установлено.")),
                fg=GREEN,
            )

        def _err(exc: Exception) -> None:
            self.vision_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.bridge.submit(ai_providers.test_vision_connection(), _ok, _err)

    # ─── Новостные сервисы ──────────────────────────────────
    def _load_news_state(self) -> None:
        state = news_service.news_settings_state()
        self._news_state = state
        labels = [self._loc("Авто (любой с ключом)")] + [
            self._loc(p["label"]) for p in state["providers"]
        ]
        self.news_provider_cb.configure(values=labels)
        active_id = state.get("provider") or ""
        active_label = self._loc("Авто (любой с ключом)")
        for provider in state["providers"]:
            if provider["id"] == active_id:
                active_label = self._loc(provider["label"])
                break
        self.news_provider_var.set(active_label)
        self.news_key_var.set("")
        self._on_news_provider_change()

    def _provider_meta(self, provider_id: str) -> dict:
        for provider in (self._news_state.get("providers") or []):
            if provider["id"] == provider_id:
                return provider
        return {"id": provider_id, "label": provider_id}

    def _current_news_provider(self) -> dict | None:
        pid = self.news_provider_by_label.get(self.news_provider_var.get(), "")
        if not pid:
            return None
        return self._provider_meta(pid)

    def _on_news_provider_change(self) -> None:
        provider = self._current_news_provider()
        self.news_key_var.set("")
        if provider is None:
            configured = [
                p for p in (self._news_state.get("providers") or []) if p.get("has_key")
            ]
            names = ", ".join(p["label"] for p in configured) or "нет"
            self.news_key_entry.configure(state="disabled")
            self.news_desc_label.configure(
                text=self._loc(
                    "Авто: используется выбранный сервис с ключом; при ошибке программа "
                    "автоматически пробует следующий доступный сервис."
                ),
            )
            self.news_hint_label.configure(
                text=self._loc(f"Активных сервисов: {len(configured)} · {names}"),
            )
            return
        self.news_key_entry.configure(state="normal")
        self.news_desc_label.configure(
            text=self._loc(f"{provider['description']}\nГде взять: {provider['docs_url']}"),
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
                f"Где получить: {provider['docs_url']}"
            )
        self.news_hint_label.configure(text=self._loc(hint))

    def _paste_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text=self._loc("Сначала выберите новостной сервис в списке."), fg=YELLOW,
            )
            return
        clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key=True)
        if not clean:
            self.news_result_label.configure(
                text=self._loc("Буфер обмена пуст — скопируйте API-ключ новостного сервиса."),
                fg=YELLOW,
            )
            return
        self.news_key_var.set(clean)
        self.news_key_entry.configure(state="normal")
        self.news_key_entry.icursor("end")
        self.news_key_entry.focus_set()
        self.news_result_label.configure(
            text=self._loc(
                f"Ключ для {provider.get('label')} вставлен "
                f"({len(clean)} символов). Нажмите «СОХРАНИТЬ НОВОСТИ»."
            ),
            fg=GREEN,
        )

    def _clear_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text=self._loc("Сначала выберите новостной сервис в списке."), fg=YELLOW,
            )
            return
        selected_label = self.news_provider_var.get()
        try:
            news_service.update_news_settings({"clear": [provider["id"]]})
        except ValueError as exc:
            self.news_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)
            return
        self._load_news_state()
        self.news_provider_var.set(selected_label)
        self._on_news_provider_change()
        self.news_result_label.configure(
            text=self._loc(f"Ключ {provider.get('label')} удалён."), fg=YELLOW,
        )

    def _open_news_site(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text=self._loc("Выберите сервис, чтобы открыть страницу получения ключа."),
                fg=YELLOW,
            )
            return
        webbrowser.open(provider.get("docs_url", ""))

    def _save_news_settings(self, silent: bool = False) -> bool:
        provider_id = self.news_provider_by_label.get(self.news_provider_var.get(), "")
        payload: dict = {"provider": provider_id}
        if provider_id:
            value = self.news_key_var.get().strip()
            if value:
                payload["keys"] = {provider_id: value}
        try:
            news_service.update_news_settings(payload)
        except ValueError as exc:
            if not silent:
                self.news_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)
            return False
        self._load_news_state()
        configured = news_service.get_news_config()["configured_count"]
        self.news_result_label.configure(
            text=self._loc(
                "Настройки новостей сохранены. "
                f"Активных сервисов: {configured}."
            ),
            fg=GREEN if configured else YELLOW,
        )
        return True

    def _test_news(self) -> None:
        if not self._save_news_settings(silent=True):
            return
        self.news_result_label.configure(text=self._loc("Проверяю новостной сервис..."), fg=YELLOW)

        def _ok(result: str) -> None:
            preview = self._loc(result).replace("\n", " | ")
            if len(preview) > 500:
                preview = preview[:497] + "..."
            ok = result.startswith("[INTERNET CONTEXT")
            self.news_result_label.configure(
                text=preview, fg=GREEN if ok else YELLOW,
            )

        def _err(exc: Exception) -> None:
            self.news_result_label.configure(text=self._loc(f"Ошибка: {exc}"), fg=RED)

        self.bridge.submit(
            news_service.search_news("bitcoin market", count=3), _ok, _err,
        )

    # ─── Помощь ─────────────────────────────────────────────
    def _build_help_page(self) -> None:
        page = self._new_page("help")
        body = self._panel(page, "> ПОМОЩЬ · ПОЛНОЕ РУКОВОДСТВО", expand=True)

        frame = tk.Frame(body, bg=PANEL)
        frame.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", style="Vertical.TScrollbar")
        box = tk.Text(
            frame, bg=INPUT_BG, fg="#c8ffda", relief="flat", highlightthickness=1,
            highlightbackground=BORDER_SOFT, wrap="word", font=(FONT_MONO, 10),
            padx=18, pady=16, insertbackground=GREEN, yscrollcommand=scroll.set,
            spacing1=2, spacing3=2, cursor="arrow",
        )
        scroll.configure(command=box.yview)
        scroll.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)

        box.tag_configure(
            "title", foreground=GREEN, font=(FONT_TITLE, 19),
            justify="center", spacing1=6, spacing3=4, underline=False,
        )
        box.tag_configure(
            "subtitle", foreground=DIM, font=(FONT_MONO, 9),
            justify="center", spacing3=14,
        )
        box.tag_configure(
            "h", foreground=GREEN, background="#08260f",
            font=(FONT_MONO, 11, "bold"), spacing1=14, spacing3=8,
            lmargin1=4, lmargin2=4,
        )
        box.tag_configure(
            "sub", foreground=GREEN_SOFT, font=(FONT_MONO, 10, "bold"),
            spacing1=8, spacing3=3,
        )
        box.tag_configure("body", foreground="#c8ffda")
        box.tag_configure("key", foreground=GREEN, font=(FONT_MONO, 10, "bold"))
        box.tag_configure("btn", foreground=YELLOW, font=(FONT_MONO, 10, "bold"))
        box.tag_configure("err", foreground=RED, font=(FONT_MONO, 10, "bold"))
        box.tag_configure("warn", foreground=YELLOW, font=(FONT_MONO, 10, "bold"))
        box.tag_configure("dim", foreground=DIM)
        box.tag_configure("bullet", foreground=GREEN, font=(FONT_MONO, 10, "bold"))
        box.tag_configure("link", foreground="#66ffcc", underline=True)
        box.tag_configure("toc_link", foreground=GREEN_SOFT, underline=True)
        box.tag_configure("tip", foreground=GREEN_SOFT, background="#04140a", lmargin1=12, lmargin2=12)
        box.tag_configure("warnblock", foreground=YELLOW, background="#1a1404", lmargin1=12, lmargin2=12)
        box.tag_configure("errblock", foreground=RED, background="#1a0608", lmargin1=12, lmargin2=12)

        link_bind_counter = {"n": 0}

        def _bind_link(tag: str, url: str) -> None:
            box.tag_bind(tag, "<Button-1>", lambda _e, u=url: webbrowser.open(u))

        def _insert_rich(line: str, base: str | None = None) -> None:
            pattern = re.compile(
                r"(\*\*.+?\*\*|__.+?__|!!.+?!!|~~.+?~~|\(\(.+?\|.+?\)\))"
            )
            pos = 0
            for match in pattern.finditer(line):
                if match.start() > pos:
                    chunk = line[pos:match.start()]
                    box.insert("end", chunk, ((base,) if base else ()))
                token = match.group(0)
                if token.startswith("**"):
                    tag, text = "key", token[2:-2]
                    tags = (tag, base) if base else (tag,)
                    box.insert("end", text, tags)
                elif token.startswith("__"):
                    tag, text = "btn", token[2:-2]
                    tags = (tag, base) if base else (tag,)
                    box.insert("end", text, tags)
                elif token.startswith("!!"):
                    tag, text = "err", token[2:-2]
                    tags = (tag, base) if base else (tag,)
                    box.insert("end", text, tags)
                elif token.startswith("~~"):
                    tag, text = "dim", token[2:-2]
                    tags = (tag, base) if base else (tag,)
                    box.insert("end", text, tags)
                else:
                    inner = token[2:-2]
                    label, url = inner.split("|", 1)
                    link_bind_counter["n"] += 1
                    tag = f"extlink_{link_bind_counter['n']}"
                    box.tag_configure(tag, foreground="#66ffcc", underline=True)
                    _bind_link(tag, url.strip())
                    tags = (tag, base) if base else (tag,)
                    box.insert("end", label, tags)
                pos = match.end()
            if pos < len(line):
                chunk = line[pos:]
                box.insert("end", chunk, ((base,) if base else ()))

        def _toc_click(mark: str):
            try:
                # Мгновенный переход: выбранная глава ставится в начало окна
                box.see(mark)
                box.yview(mark)
                box.mark_set("insert", mark)
            except Exception:
                pass

        text = get_help_text(self.lang)
        lines = text.split("\n")
        for idx, line in enumerate(lines):
            if line.startswith("# "):
                box.insert("end", line[2:] + "\n", ("title",))
                continue
            if line.startswith("## "):
                box.insert("end", line[3:] + "\n", ("subtitle",))
                continue
            if line.startswith("[TOC]"):
                rest = line[5:]
                label, mark = rest.split("|", 1)
                tag = f"toctag_{idx}"
                box.tag_configure(tag, foreground=GREEN_SOFT, underline=True)
                box.tag_bind(tag, "<Enter>", lambda _e: box.configure(cursor="hand2"))
                box.tag_bind(tag, "<Leave>", lambda _e: box.configure(cursor="arrow"))
                box.tag_bind(tag, "<Button-1>", lambda _e, m=mark.strip(): _toc_click(m))
                box.insert("end", "  ▸ ", ("bullet",))
                box.insert("end", label, (tag,))
                box.insert("end", "\n")
                continue
            if line.startswith("> ["):
                rest = line[3:]
                mark, heading = rest.split("] ", 1)
                mark = mark.strip()
                box.mark_set(f"sec_{mark}", "end-1c")
                box.mark_gravity(f"sec_{mark}", "left")
                box.insert("end", "━━━━━━━━━━  " + heading + "  ━━━━━━━━━━\n", ("h",))
                continue
            if not line.strip():
                box.insert("end", "\n")
                continue
            if line.startswith("- "):
                box.insert("end", "  ▸ ", ("bullet",))
                _insert_rich(line[2:], "body")
                box.insert("end", "\n")
                continue
            if line.startswith("* "):
                box.insert("end", "      • ", ("bullet",))
                _insert_rich(line[2:], "body")
                box.insert("end", "\n")
                continue
            if line.startswith("! "):
                _insert_rich(line[2:], "warnblock")
                box.insert("end", "\n")
                continue
            if line.startswith("x "):
                _insert_rich(line[2:], "errblock")
                box.insert("end", "\n")
                continue
            if line.startswith("~~") and line.endswith("~~"):
                box.insert("end", line[2:-2] + "\n", ("dim",))
                continue
            if line.startswith("~~") or line.startswith("=="):
                _insert_rich(line.strip("~="), "body")
                box.insert("end", "\n")
                continue
            _insert_rich(line, "body")
            box.insert("end", "\n")

        box.configure(state="disabled")
        box.yview_moveto(0)

    # ─── Служебное ──────────────────────────────────────────
    def _require_ai(self) -> bool:
        cfg = ai_providers.get_ai_config()
        if cfg["configured"]:
            return True
        if self._ask(
            "TradeSphere",
            "Нейросеть не настроена. Открыть раздел «НАСТРОЙКИ» сейчас?",
        ):
            self._switch_page("settings")
        return False

    def on_close(self) -> None:
        self.bridge.stop()
        self.root.destroy()


def _apply_window_icon(root: tk.Tk) -> None:
    ico = asset_path("icon.ico")
    if ico.exists():
        try:
            root.iconbitmap(default=str(ico))
            return
        except Exception:
            pass
    png = asset_path("icon.png")
    if png.exists():
        try:
            root._icon_photo = tk.PhotoImage(file=str(png))
            root.iconphoto(True, root._icon_photo)
        except Exception:
            pass


def main() -> None:
    root = tk.Tk()
    _apply_window_icon(root)
    TradeSphereApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
