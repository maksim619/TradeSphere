# ═══════════════════════════════════════════════════════════════
# TradeSphere — настольное приложение (Windows / Linux / macOS)
# Оформление — оригинальный тёмно-зелёный терминальный стиль.
# Без сайта, браузера и веб-сервера. Запуск: python main.py
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import os
import re
import sys
import threading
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


load_dotenv(_ROOT / ".env")
_data_env = os.getenv("APPDATA") or str(Path.home())
load_dotenv(Path(_data_env) / "TradeSphere" / ".env")
load_dotenv()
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
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def submit(self, coro, on_done, on_error) -> None:
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def _callback(fut):
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                self.root.after(0, lambda e=exc: on_error(e))
            else:
                self.root.after(0, lambda r=result: on_done(r))

        future.add_done_callback(_callback)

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
        self._logo_photo = None
        self.pages: dict[str, tk.Frame] = {}
        self.nav_buttons: dict[str, tk.Label] = {}
        self.current_page = "chart"

        self._setup_style()
        self._build_header()
        body = tk.Frame(root, bg=BG)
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

        init_db()
        settings_store.init_settings_db()
        core.init_core()
        self._load_ai_state()
        self._load_news_state()
        self._load_exchanges_state()
        self._refresh_knowledge()
        self._refresh_header()
        self._switch_page("chart")
        self.root.after(500, self._check_connectivity)
        self.root.after(900, self._warmup_ai)
        self.root.after(30000, self._periodic_connectivity)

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
        return tk.Label(
            parent, text=text.upper(), bg=PANEL, fg=DIM,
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
                messagebox.showerror("TradeSphere", str(exc))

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

        self._logo_widget(inner, 44).pack(side="left", padx=(0, 12))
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
                text=f"AI: {cfg['label']} · {cfg['model']}", fg=GREEN_DIM,
            )
        else:
            self.header_ai_label.configure(
                text="AI не настроен — откройте «Настройки»", fg=YELLOW,
            )

    async def _ping_internet(self) -> bool:
        session = get_session()
        try:
            async with session.get(
                "https://api.binance.com/api/v3/ping",
                timeout=aiohttp.ClientTimeout(total=6),
            ) as resp:
                return resp.status == 200
        except Exception:
            return False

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
                text=f"AI: {cfg['label']} · {cfg['model']} · подключено", fg=GREEN,
            )

        def _fail(_exc: Exception) -> None:
            self.header_ai_label.configure(
                text=f"AI: {cfg['label']} · ошибка подключения", fg=RED,
            )

        self.bridge.submit(ai_providers.fetch_provider_models(cfg), _ok, _fail)

    # ─── Анализ графика ─────────────────────────────────────
    def _build_analysis_page(self) -> None:
        page = self._new_page("chart")
        body = self._panel(page, "> АНАЛИЗ ГРАФИКА")

        self.exchange_labels = {v["label"]: k for k, v in core.EXCHANGE_PROFILES.items()}
        self.analysis_exchange_var = tk.StringVar(value="Авто")
        self.analysis_tf_var = tk.StringVar(value="Авто")
        self.analysis_prefs_var = tk.StringVar()
        self.analysis_kb_var = tk.BooleanVar(value=True)

        self.upload_zone = tk.Frame(
            body, bg=PANEL_2, highlightbackground=GREEN_DIM, highlightthickness=1,
            cursor="hand2",
        )
        self.upload_zone.pack(fill="x", pady=(0, 12))
        self.upload_label = tk.Label(
            self.upload_zone, text="📷  НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ",
            bg=PANEL_2, fg=TEXT, font=(FONT_UI, 10), padx=14, pady=20,
            cursor="hand2",
        )
        self.upload_label.pack(fill="x")
        for widget in (self.upload_zone, self.upload_label):
            widget.bind("<Button-1>", lambda _e: self._pick_image())

        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "Биржа / платформа").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._combobox(form, self.analysis_exchange_var, list(self.exchange_labels.keys())).grid(
            row=1, column=0, sticky="ew", padx=(0, 12),
        )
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
        self._button(
            controls, "▶  ЗАПУСТИТЬ АНАЛИЗ", self._run_analysis, primary=True,
        ).pack(side="right")

        result_body = self._panel(page, "> РЕЗУЛЬТАТ", expand=True)
        self.analysis_result = self._text_area(result_body)

    def _pick_image(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите скриншот графика",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        self._image_path = path
        size_kb = Path(path).stat().st_size // 1024
        self.upload_label.configure(
            text=f"🖼  {Path(path).name}  ·  {size_kb} КБ  ·  нажмите, чтобы заменить",
            fg=GREEN,
        )

    def _run_analysis(self) -> None:
        if not self._image_path:
            messagebox.showwarning("TradeSphere", "Выберите скриншот графика")
            return
        if not self._require_ai():
            return
        raw = Path(self._image_path).read_bytes()
        exchange = self.exchange_labels.get(self.analysis_exchange_var.get(), "auto")
        coro = core.analyze_chart(
            raw,
            timeframe=self.analysis_tf_var.get(),
            exchange=exchange,
            use_knowledge=self.analysis_kb_var.get(),
            preferences=self.analysis_prefs_var.get().strip(),
        )
        self._run(
            coro,
            lambda data: self._set_text(self.analysis_result, format_analysis(data)),
            lambda exc: self._set_text(self.analysis_result, f"⚠ {exc}"),
            self.analysis_result,
            "▸ AI анализирует график... обычно 10–60 секунд.",
        )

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

        self.category_labels = {v["label"]: k for k, v in core.ASSET_CATEGORIES.items()}
        self.signal_category_var = tk.StringVar(value="Крипта")
        self.signal_pair_var = tk.StringVar()
        self.signal_tf_var = tk.StringVar(value="5m")
        self.signal_exchange_var = tk.StringVar(value="Авто")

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
        self._combobox(
            form, self.signal_exchange_var, list(self.exchange_labels.keys()), width=18,
        ).grid(row=1, column=3, sticky="ew")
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
            messagebox.showwarning("TradeSphere", "Выберите актив")
            return
        exchange = self.exchange_labels.get(self.signal_exchange_var.get(), "auto")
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
        self.rec_category_var = tk.StringVar(value="crypto")
        self.rec_query_var = tk.StringVar()
        form = tk.Frame(body, bg=PANEL)
        form.pack(fill="x")
        self._field_label(form, "Категория").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._combobox(
            form, self.rec_category_var, ["crypto", "stocks", "nft"], width=12,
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
            category=self.rec_category_var.get(),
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
            messagebox.showwarning("TradeSphere", "Введите вопрос")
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
                "end", f"  {title} · {item.get('chunk_count', 1)} фр. · {date}",
            )
        self.kb_status.configure(text=f"Источников в базе: {len(self._knowledge_cache)}")

    def _add_kb_url(self) -> None:
        url = self.kb_url_var.get().strip()
        if not url:
            messagebox.showwarning("TradeSphere", "Введите URL")
            return
        title = self.kb_title_var.get().strip()

        async def _task():
            return await asyncio.to_thread(core.add_knowledge_url, url, title)

        self.kb_status.configure(text="Загружаю статью...")

        def _ok(result):
            display, chunks = result
            self.kb_url_var.set("")
            self.kb_title_var.set("")
            self._refresh_knowledge()
            self.kb_status.configure(text=f"Добавлено: {display} ({chunks} фрагментов)", fg=GREEN)

        def _err(exc):
            self.kb_status.configure(text=f"Ошибка: {exc}", fg=RED)

        self.bridge.submit(_task(), _ok, _err)

    def _add_kb_pdf(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите PDF", filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return

        async def _task():
            return await asyncio.to_thread(core.add_knowledge_pdf, path)

        def _ok(result):
            name, chunks = result
            self._refresh_knowledge()
            self.kb_status.configure(text=f"Добавлено: {name} ({chunks} фрагментов)", fg=GREEN)

        def _err(exc):
            self.kb_status.configure(text=f"Ошибка: {exc}", fg=RED)

        self.kb_status.configure(text="Читаю PDF...", fg=DIM)
        self.bridge.submit(_task(), _ok, _err)

    def _delete_kb_selected(self) -> None:
        selection = self.kb_listbox.curselection()
        if not selection:
            messagebox.showwarning("TradeSphere", "Выберите источник в списке")
            return
        item = self._knowledge_cache[selection[0]]
        if not messagebox.askyesno(
            "TradeSphere", f"Удалить «{item.get('title') or item.get('source')}»?",
        ):
            return
        core.delete_knowledge(item["id"])
        self._refresh_knowledge()

    def _clear_kb(self) -> None:
        if not messagebox.askyesno("TradeSphere", "Очистить всю базу знаний?"):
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
        self.calc_side_var = tk.StringVar(value="LONG — покупка")
        self._field_label(form, "Направление").grid(row=4, column=0, sticky="w")
        self._combobox(
            form, self.calc_side_var, ["LONG — покупка", "SHORT — продажа"], width=18,
        ).grid(row=5, column=0, sticky="ew", padx=(0, 12), pady=(4, 0))
        controls = tk.Frame(body, bg=PANEL)
        controls.pack(fill="x", pady=(4, 0))
        self._button(controls, "РАССЧИТАТЬ", self._calculate, primary=True).pack(side="right")

        self.calc_result = tk.Label(
            page, text="Введите данные и нажмите «Рассчитать».", justify="left", anchor="nw",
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
            self.calc_result.configure(text="Заполните все поля числами.", fg=RED)
            return
        if min(deposit, risk_pct, leverage, entry, stop, take) <= 0:
            self.calc_result.configure(text="Все значения должны быть положительными.", fg=RED)
            return
        side = "long" if self.calc_side_var.get().startswith("LONG") else "short"
        if side == "long" and not (stop < entry < take):
            self.calc_result.configure(
                text="Для LONG: стоп-лосс ниже входа, тейк-профит выше входа.", fg=RED,
            )
            return
        if side == "short" and not (stop > entry > take):
            self.calc_result.configure(
                text="Для SHORT: стоп-лосс выше входа, тейк-профит ниже входа.", fg=RED,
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
            text=(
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

        ai_body = self._panel(inner, "⚙ НЕЙРОСЕТЬ (AI)")
        tk.Label(
            ai_body,
            text="Выберите нейросеть, введите API-ключ и модель — программа сама подключится к интернету и будет использовать выбранный AI.",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.set_provider_var = tk.StringVar()
        self.set_model_var = tk.StringVar()
        self.set_vision_var = tk.StringVar()
        self.set_key_var = tk.StringVar()
        self.set_base_var = tk.StringVar()
        self.set_clear_key_var = tk.BooleanVar(value=False)
        self.set_exchanges_vars: dict[str, tk.BooleanVar] = {}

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

        self._field_label(grid, "Vision-модель (скриншоты)").grid(row=0, column=2, sticky="w")
        self.set_vision_cb = self._combobox(
            grid, self.set_vision_var, [""], state="normal", width=28,
        )
        self.set_vision_cb.grid(row=1, column=2, sticky="ew", pady=(4, 10))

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

        news_body = self._panel(inner, "📰 НОВОСТНЫЕ СЕРВИСЫ")
        tk.Label(
            news_body,
            text=(
                "Выберите новостной сервис, вставьте API-ключ и нажмите «СОХРАНИТЬ НОВОСТИ». "
                "Ключи используются в разделе «ПРОГНОЗ». Пустое поле не меняет сохранённый ключ."
            ),
            bg=PANEL, fg=DIM, font=(FONT_UI, 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.news_provider_by_label = {"Авто (любой с ключом)": ""}
        for provider in news_service.NEWS_PROVIDERS:
            self.news_provider_by_label[provider["label"]] = provider["id"]
        self.news_provider_var = tk.StringVar(value="Авто (любой с ключом)")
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

        ex_body = self._panel(inner, "🏦 БИРЖИ")
        tk.Label(
            ex_body,
            text="Биржи для сравнения цен и сигналов (публичные API, ключи не нужны).",
            bg=PANEL, fg=DIM, font=(FONT_UI, 9),
        ).pack(anchor="w", pady=(0, 10))
        checks = tk.Frame(ex_body, bg=PANEL)
        checks.pack(fill="x")
        for idx, ex in enumerate(settings_store.AVAILABLE_EXCHANGES):
            var = tk.BooleanVar(value=True)
            self.set_exchanges_vars[ex] = var
            ttk.Checkbutton(
                checks, text=EXCHANGE_LABELS.get(ex, ex), variable=var,
            ).grid(row=idx // 4, column=idx % 4, sticky="w", padx=(0, 22), pady=4)
        controls2 = tk.Frame(ex_body, bg=PANEL)
        controls2.pack(fill="x", pady=(10, 0))
        self._button(controls2, "СОХРАНИТЬ БИРЖИ", self._save_exchanges, primary=True).pack(
            side="left",
        )

    def _paste_key(self) -> None:
        clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key=True)
        if not clean:
            self.set_result_label.configure(
                text="Буфер обмена пуст — скопируйте API-ключ и нажмите «ВСТАВИТЬ».",
                fg=YELLOW,
            )
            return
        self.set_key_var.set(clean)
        self.set_key_entry.icursor("end")
        self.set_key_entry.focus_set()
        self.set_clear_key_var.set(False)
        self.set_result_label.configure(
            text=f"Ключ вставлен из буфера ({len(clean)} символов). Нажмите «СОХРАНИТЬ НАСТРОЙКИ».",
            fg=GREEN,
        )

    def _load_ai_state(self) -> None:
        state = ai_providers.ai_settings_state()
        self._settings_state = state
        providers = state.get("providers") or []
        self._provider_by_label = {p["label"]: p for p in providers}
        labels = [p["label"] for p in providers]
        self.set_provider_cb.configure(values=labels)
        current_label = state.get("provider_label") or (
            providers[0]["label"] if providers else ""
        )
        self.set_provider_var.set(current_label)
        provider = self._provider_by_label.get(current_label) or {}
        models = [m["id"] for m in provider.get("models") or []]
        self._apply_models_to_ui(models, state.get("model") or "", state.get("vision_model") or "")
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
        self.set_key_hint.configure(text=text)

    def _apply_models_to_ui(self, models: list[str], selected: str, vision: str) -> None:
        self.set_model_cb.configure(values=models)
        self.set_model_var.set(selected or (models[0] if models else ""))
        self.set_vision_cb.configure(values=[""] + models)
        self.set_vision_var.set(vision or "")

    def _on_provider_change(self) -> None:
        provider = self._provider_by_label.get(self.set_provider_var.get())
        if not provider:
            return
        models = [m["id"] for m in provider.get("models") or []]
        self._models_cache = {}
        self._apply_models_to_ui(models, models[0] if models else "", "")
        self.set_base_var.set(provider.get("base_url") or "")
        self.set_key_var.set("")
        self._update_key_hint()

    def _collect_ai_payload(self) -> dict:
        provider = self._provider_by_label.get(self.set_provider_var.get()) or {}
        payload = {
            "provider": provider.get("id") or self.set_provider_var.get(),
            "model": self.set_model_var.get().strip(),
            "vision_model": self.set_vision_var.get().strip(),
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
                self.set_result_label.configure(text=f"Ошибка: {exc}", fg=RED)
                messagebox.showerror("TradeSphere", str(exc))
            return False
        self._settings_state = state
        self.set_key_var.set("")
        self._update_key_hint(state)
        self.set_result_label.configure(
            text="Настройки сохранены." if state.get("configured")
            else "Сохранено, но подключение не настроено (нет ключа или модели).",
            fg=GREEN if state.get("configured") else YELLOW,
        )
        self._refresh_header()
        return True

    def _test_ai(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.configure(text="Проверяю подключение...", fg=YELLOW)

        def _ok(result: dict) -> None:
            self.set_result_label.configure(
                text=result.get("message", "Подключение установлено."), fg=GREEN,
            )
            self.header_ai_label.configure(
                text=f"AI: {result.get('provider_label')} · {result.get('model')} · подключено",
                fg=GREEN,
            )

        def _err(exc: Exception) -> None:
            self.set_result_label.configure(text=f"Ошибка: {exc}", fg=RED)

        self.bridge.submit(ai_providers.test_connection(), _ok, _err)

    def _fetch_models(self) -> None:
        if not self._save_ai_settings(silent=True):
            return
        self.set_result_label.configure(text="Загружаю список моделей...", fg=YELLOW)

        def _ok(models: list[str]) -> None:
            selected = self.set_model_var.get().strip()
            vision = self.set_vision_var.get().strip()
            self._apply_models_to_ui(models, selected, vision)
            self.set_result_label.configure(
                text=f"Загружено моделей: {len(models)}. Выберите нужную и сохраните настройки.",
                fg=GREEN,
            )

        def _err(exc: Exception) -> None:
            self.set_result_label.configure(text=f"Ошибка: {exc}", fg=RED)

        self.bridge.submit(ai_providers.fetch_provider_models(), _ok, _err)

    def _load_exchanges_state(self) -> None:
        enabled = set(settings_store.get_enabled_exchanges())
        for ex, var in self.set_exchanges_vars.items():
            var.set(ex in enabled)

    def _save_exchanges(self) -> None:
        selected = [ex for ex, var in self.set_exchanges_vars.items() if var.get()]
        try:
            settings_store.set_enabled_exchanges(selected)
        except ValueError as exc:
            messagebox.showerror("TradeSphere", str(exc))
            return
        self.set_result_label.configure(
            text=f"Биржи сохранены. Активных: {len(selected)}.", fg=GREEN,
        )

    # ─── Новостные сервисы ──────────────────────────────────
    def _load_news_state(self) -> None:
        state = news_service.news_settings_state()
        self._news_state = state
        labels = ["Авто (любой с ключом)"] + [
            p["label"] for p in state["providers"]
        ]
        self.news_provider_cb.configure(values=labels)
        active_id = state.get("provider") or ""
        active_label = "Авто (любой с ключом)"
        for provider in state["providers"]:
            if provider["id"] == active_id:
                active_label = provider["label"]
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
                text=(
                    "Авто: используется выбранный сервис с ключом; при ошибке программа "
                    "автоматически пробует следующий доступный сервис."
                ),
            )
            self.news_hint_label.configure(
                text=f"Активных сервисов: {len(configured)} · {names}",
            )
            return
        self.news_key_entry.configure(state="normal")
        self.news_desc_label.configure(
            text=f"{provider['description']}\nГде взять: {provider['docs_url']}",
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
        self.news_hint_label.configure(text=hint)

    def _paste_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text="Сначала выберите новостной сервис в списке.", fg=YELLOW,
            )
            return
        clean = self._clean_clipboard_text(self._get_clipboard_text(), sanitize_key=True)
        if not clean:
            self.news_result_label.configure(
                text="Буфер обмена пуст — скопируйте API-ключ новостного сервиса.",
                fg=YELLOW,
            )
            return
        self.news_key_var.set(clean)
        self.news_key_entry.configure(state="normal")
        self.news_key_entry.icursor("end")
        self.news_key_entry.focus_set()
        self.news_result_label.configure(
            text=(
                f"Ключ для {provider.get('label')} вставлен "
                f"({len(clean)} символов). Нажмите «СОХРАНИТЬ НОВОСТИ»."
            ),
            fg=GREEN,
        )

    def _clear_news_key(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text="Сначала выберите новостной сервис в списке.", fg=YELLOW,
            )
            return
        selected_label = self.news_provider_var.get()
        try:
            news_service.update_news_settings({"clear": [provider["id"]]})
        except ValueError as exc:
            self.news_result_label.configure(text=f"Ошибка: {exc}", fg=RED)
            return
        self._load_news_state()
        self.news_provider_var.set(selected_label)
        self._on_news_provider_change()
        self.news_result_label.configure(
            text=f"Ключ {provider.get('label')} удалён.", fg=YELLOW,
        )

    def _open_news_site(self) -> None:
        provider = self._current_news_provider()
        if provider is None:
            self.news_result_label.configure(
                text="Выберите сервис, чтобы открыть страницу получения ключа.", fg=YELLOW,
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
                self.news_result_label.configure(text=f"Ошибка: {exc}", fg=RED)
            return False
        self._load_news_state()
        configured = news_service.get_news_config()["configured_count"]
        self.news_result_label.configure(
            text=(
                "Настройки новостей сохранены. "
                f"Активных сервисов: {configured}."
            ),
            fg=GREEN if configured else YELLOW,
        )
        return True

    def _test_news(self) -> None:
        if not self._save_news_settings(silent=True):
            return
        self.news_result_label.configure(text="Проверяю новостной сервис...", fg=YELLOW)

        def _ok(result: str) -> None:
            preview = result.replace("\n", " | ")
            if len(preview) > 500:
                preview = preview[:497] + "..."
            ok = result.startswith("[INTERNET CONTEXT")
            self.news_result_label.configure(
                text=preview, fg=GREEN if ok else YELLOW,
            )

        def _err(exc: Exception) -> None:
            self.news_result_label.configure(text=f"Ошибка: {exc}", fg=RED)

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
                box.see(mark)
            except Exception:
                pass

        text = r"""# T R A D E S P H E R E
## Полное руководство пользователя · AI-терминал трейдера · Windows

~~Оглавление (нажмите на пункт для перехода):~~

[TOC]Быстрый старт за 5 шагов|sec_quick
[TOC]1. Настройка нейросети (AI)|sec_ai
[TOC]2. Новостные сервисы (12 API)|sec_news
[TOC]3. Биржи и рыночные данные|sec_ex
[TOC]4. Статус ONLINE/OFFLINE|sec_status
[TOC]5. Анализ графика по скриншоту|sec_chart
[TOC]6. Торговые сигналы|sec_signals
[TOC]7. Сравнение цен на биржах|sec_compare
[TOC]8. Прогноз активов|sec_forecast
[TOC]9. Консультант|sec_consult
[TOC]10. База знаний|sec_kb
[TOC]11. Калькулятор позиции|sec_calc
[TOC]12. Данные, безопасность, .env|sec_data
[TOC]13. Частые проблемы и решения|sec_help
[TOC]14. Советы и дисклеймер|sec_tips

> [quick] БЫСТРЫЙ СТАРТ ЗА 5 ШАГОВ
- **Шаг 1.** Откройте раздел __НАСТРОЙКИ__ в левом меню.
- **Шаг 2.** В блоке __НЕЙРОСЕТЬ (AI)__ выберите провайдера (например, DeepSeek или OpenAI), нажмите __ВСТАВИТЬ__ рядом с полем API-ключа или вставьте ключ через __Ctrl+V__.
- **Шаг 3.** Выберите модель (кнопка __ЗАГРУЗИТЬ МОДЕЛИ__ подтянет актуальный список) и нажмите __СОХРАНИТЬ НАСТРОЙКИ__, затем __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__.
- **Шаг 4.** При необходимости добавьте ключ новостного сервиса в блоке __НОВОСТНЫЕ СЕРВИСЫ__ и нажмите __СОХРАНИТЬ НОВОСТИ__.
- **Шаг 5.** В шапке должен гореть статус **ONLINE**, а рядом — строка **AI: Провайдер · Модель**. Теперь работают АНАЛИЗ, СИГНАЛЫ, ПРОГНОЗ и остальные разделы.
~~Подсказка: разделы СРАВНЕНИЕ ЦЕН и КАЛЬКУЛЯТОР работают даже без AI-ключа.~~

> [ai] 1. НЕЙРОСЕТЬ (AI) — ПОДКЛЮЧЕНИЕ И ВЫБОР
- **Выбор провайдера.** В выпадающем списке __Нейросеть / провайдер__ доступны 25 нейросетей:
  ~~Крипто/универсальные:~~ **DeepSeek**, **OpenAI (ChatGPT)**, **Anthropic (Claude)**, **Google Gemini**, **xAI (Grok)**.
  ~~Агрегаторы и быстрые API:~~ **OpenRouter** (сотни моделей в одном ключе), **Groq**, **Mistral AI**, **Together AI**, **Perplexity**.
  ~~Специализированные:~~ **Fireworks**, **DeepInfra**, **Cerebras**, **SambaNova**, **Nebius**, **Novita**, **Moonshot (Kimi)**, **Zhipu (GLM)**, **Alibaba Qwen (DashScope)**, **MiniMax**, **SiliconFlow**, **Hyperbolic**.
  ~~Локально без оплаты:~~ **Ollama** (http://localhost:11434/v1), **LM Studio** (http://localhost:1234/v1).
  ~~Свой сервер:~~ **Свой сервер (OpenAI-совместимый)** — укажите Base URL вида https://api.example.com/v1.
- **Вставка API-ключа.** Три способа: кнопка __ВСТАВИТЬ__ (берёт текст из буфера), сочетание __Ctrl+V__ (на macOS __Cmd+V__) или правый клик по полю → __Вставить__. При вставке автоматически удаляются пробелы, переносы строк и кавычки — ключ сохраняется корректно.
- **Безопасность ключа.** Ключ хранится локально в базе SQLite, в интерфейсе показывается только маска вида **sk-a****1234**. Повторно вводить его при запуске не нужно. Чтобы удалить ключ — отметьте __Удалить сохранённый ключ__ и нажмите __СОХРАНИТЬ НАСТРОЙКИ__.
- **Модель.** Выберите из списка провайдера или впишите название вручную. Кнопка __ЗАГРУЗИТЬ МОДЕЛИ__ делает запрос к API провайдера и обновляет список. Для DeepSeek по умолчанию используется **deepseek-flash**.
- **Vision-модель (скриншоты).** Отдельная модель для распознавания изображений в разделе АНАЛИЗ ГРАФИКА. Если поле пустое — используется основная модель. !!DeepSeek не читает картинки!! — для скриншотов выбирайте OpenAI, Claude, Gemini, OpenRouter, Groq, xAI или локальные Ollama (llava/gemma3) и указывайте их в Vision-модели.
- **Base URL.** Обычно подставляется автоматически при выборе провайдера. Меняйте только для своего сервера или прокси.
- **Кнопки.** __СОХРАНИТЬ НАСТРОЙКИ__ — записать провайдера, ключ, модель и Base URL. __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__ — сохранить и проверить доступ к API (запрос списка моделей). __ЗАГРУЗИТЬ МОДЕЛИ__ — сохранить и получить живой список моделей.
~~Если ключ взят из .env (резервный вариант), под подсказкой появится пометка «сейчас используется ключ из .env». Сохранённый в настройках ключ всегда имеет приоритет.~~

> [news] 2. НОВОСТНЫЕ СЕРВИСЫ — 12 API
- **Как устроено.** Блок __НОВОСТНЫЕ СЕРВИСЫ__ работает так же, как выбор нейросети: в списке __Новостной сервис__ выберите сервис или режим **Авто (любой с ключом)**. Под списком появятся описание, бесплатный лимит и ссылка «Где взять», кнопка __ОТКРЫТЬ САЙТ__ откроет страницу регистрации.
- **Ключ.** Вставьте ключ кнопкой __ВСТАВИТЬ__ или __Ctrl+V__, затем __СОХРАНИТЬ НОВОСТИ__. У каждого сервиса хранится свой ключ — переключение между сервисами не затирает остальные. __ОЧИСТИТЬ__ удаляет ключ только выбранного сервиса.
- **Проверка.** __ПРОВЕРИТЬ НОВОСТИ__ сохраняет настройки и запрашивает свежие новости по теме «bitcoin market»; результат показывается под кнопками.
- **Авто-режим.** Использует выбранный сервис (если задан) или первый доступный ключ; при ошибке автоматически пробует следующий сервис с ключом.
- **Доступные сервисы и где взять ключ:**
* **NewsAPI.org** — 100 запросов/день (локальный запуск) — ((newsapi.org/register|https://newsapi.org/register))
* **GNews** — 100 запросов/день — ((gnews.io|https://gnews.io/))
* **NewsData.io** — 200 кредитов/день — ((newsdata.io/register|https://newsdata.io/register))
* **Marketaux** — 100 запросов/день, тональность — ((marketaux.com|https://www.marketaux.com/))
* **Finnhub** — 60 запросов/минуту — ((finnhub.io/register|https://finnhub.io/register))
* **Alpha Vantage** — 25 запросов/день, NEWS_SENTIMENT — ((alphavantage.co|https://www.alphavantage.co/support/#api-key))
* **Polygon.io** — 5 запросов/минуту — ((polygon.io|https://polygon.io/dashboard/signup))
* **Currents API** — 600 запросов/день — ((currentsapi.services|https://currentsapi.services/en/register))
* **Mediastack** — 500 запросов/месяц — ((mediastack.com|https://mediastack.com/signup))
* **CryptoPanic** — крипто-новости, бесплатный тариф — ((cryptopanic.com|https://cryptopanic.com/developers/api/))
* **Financial Modeling Prep** — 250 запросов/день — ((financialmodelingprep.com|https://site.financialmodelingprep.com/developer/docs))
* **Tiingo** — 1000 запросов/день — ((tiingo.com|https://www.tiingo.com/account/api/token))
- **Где используются.** Новости добавляются в контекст раздела **ПРОГНОЗ** (и новостной контекст AI). Если ключ не задан — прогноз строится без новостей, остальные разделы работают.

> [ex] 3. БИРЖИ И РЫНОЧНЫЕ ДАННЫЕ
- В блоке __БИРЖИ__ отметьте активные биржи: **Binance**, **Bybit**, **OKX**, **Bitget**, **KuCoin**, **Gate.io**, **HTX** — и нажмите __СОХРАНИТЬ БИРЖИ__. Хотя бы одна биржа обязательна.
- Приватные ключи бирж не нужны: используются публичные API (свечи, цены спот/перпетуал). Выбранные биржи влияют на сравнение цен и сигналы.
- Для валют, сырья и акций данные берутся через yfinance; для форекса дополнительно пробует Investing.com.

> [status] 4. СТАТУС ONLINE / OFFLINE И АВТОПОДКЛЮЧЕНИЕ
- **Проверка интернета** выполняется при запуске и каждые 30 секунд (ping Binance). В шапке отображается **● ONLINE** (зелёный) или **● OFFLINE** (красный).
- **AI: Провайдер · Модель** — активная нейросеть. При старте программа сама делает прогрев подключения к API провайдера; при успехе появляется пометка **подключено**.
- !!Если в шапке «AI не настроен»!! — откройте НАСТРОЙКИ, вставьте ключ и сохраните. Без этого AI-разделы (Анализ, Сигналы, Прогноз, Консультант) не запустятся.

> [chart] 5. АНАЛИЗ ГРАФИКА ПО СКРИНШОТУ
- **Шаг 1. Скриншот.** Нажмите на область __НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ__, выберите файл **PNG / JPG / JPEG / WEBP / BMP** до 10 МБ. Имя файла и размер появятся в области выбора.
- **Шаг 2. Биржа/платформа.** Выберите место, откуда скриншот:
* ~~Криптобиржи~~ (Binance, Bybit, OKX, Bitget, KuCoin, Gate.io, HTX, BitMEX) — учитываются funding, open interest, спот/перпетуал.
* ~~MT4 / MT5~~ — учитываются спред Bid/Ask, торговые сессии, серверное время брокера, свопы; свечи H1/H4 важнее мелких ТФ.
* ~~TradingView~~ — агрегированные данные, время UTC/локальное, объекты рисования.
* ~~Бинарные опционы~~ (Deriv, Pocket Option, Quotex, Olymp Trade, Binomo) — экспайр 3–5 свечей, OTC-котировки, заполняется блок **binary_setup**.
* ~~Авто / Другое~~ — платформа определяется по интерфейсу.
- **Шаг 3. Таймфрейм.** S5, S10, S15, S30, M1, M5, M15, M30, H1, H4, D1 или **Авто** — подсказка для AI.
- **Шаг 4. Пожелания.** Необязательно, но полезно: укажите тикер и стиль, например **BTC скальпинг**, **EURUSD H1**, **XAUUSD свинг**. Если в тексте найден актив (BTC, ETH, SOL, EURUSD, XAUUSD, AAPL и др.), программа автоматически подгружает реальные свечи, индикаторы и цены спот/перпетуал и сверяет их со скриншотом.
- **Шаг 5. База знаний.** Галочка __Использовать базу знаний__ добавляет релевантные статьи и PDF из раздела ЗНАНИЯ.
- **Шаг 6.** Нажмите __ЗАПУСТИТЬ АНАЛИЗ__. Изображение повышается по контрасту/резкости/яркости и отправляется в vision-модель.
- **Что показывает результат:**
* **Решение:** ПОКУПКА / ПРОДАЖА / ОЖИДАНИЕ, уверенность %, актив, таймфрейм.
* **Торговый план:** цена входа, стоп-лосс, тейк-профиты, R/R, стратегия, условие отмены.
* **Бинарные опционы:** экспайр, выплата %, OTC-флаг, примечание (для бинарных платформ).
* **Цены на биржах:** спот и перпетуал, максимум/минимум/средняя, расхождение.
* **Чтение скриншота:** платформа, тикер, цена, свечи, объём, поддержки/сопротивления, индикаторы, осцилляторы, паттерны.
* **Детальный анализ:** структура рынка, тренд, моментум, объём, уровни, мульти-ТФ, контекст биржи, логика входа, риски.
* **Сценарии:** бычий и медвежий; **рассчитанные индикаторы** (RSI, MACD, EMA, BB, ADX, ATR, Stochastic, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, уровни, дивергенции, конфлюэнс).
* **Предупреждения** — ограничения анализа и риски.
- **Цвета ответа:** **зелёный неон** — покупка, тейк-профит, прибыль, заголовки; !!красный!! — продажа, стоп-лосс, риски, ошибки; __жёлтый__ — предупреждения, R/R, уверенность, разница.
- **Кэш:** повторный анализ того же скриншота с теми же параметрами в течение 10 минут возвращается мгновенно.
~~Совет: используйте несжатый PNG, увеличивайте масштаб графика, указывайте тикер в пожеланиях — точность распознавания заметно выше.~~

> [signals] 6. ТОРГОВЫЕ СИГНАЛЫ
- **Параметры:** категория (**Крипта**, **Валюты**, **Сырьё**, **Акции**), актив (20 криптопар, 50+ валютных пар, металлы/энергия/сырьё, акции), таймфрейм (**1m…1d**), биржа/платформа.
- **Данные:** для крипты — свечи с выбранной биржи (перпетуал), при недоступности параллельно с Binance, Bybit и OKX; для валют/сырья/акций — yfinance; для форекса дополнительно Investing.com.
- **Индикаторы:** RSI, MACD, EMA, Bollinger, ADX, Stochastic, ATR, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, поддержки/сопротивления, паттерны, дивергенции, конфлюэнс.
- **Результат:** сигнал ЕСТЬ / НЕТ, направление **ПОКУПКА/ПРОДАЖА**, уверенность, вход, стоп-лосс, тейк-профит 1 и 2, R/R, время сделки, конфлюэнс, ключевые уровни, цены на биржах, значения индикаторов, обоснование и условие отмены.
- !!Если подтверждений меньше 3 — AI выдаёт «НЕ ТОРГОВАТЬ»!! — это защита от слабых входов.

> [compare] 7. СРАВНЕНИЕ ЦЕН НА БИРЖАХ
- Введите монету (BTC, ETH, SOL… или свой тикер) и нажмите __СРАВНИТЬ ЦЕНЫ__. Раздел работает без AI-ключа.
- Опрашиваются 7 бирж по **СПОТ** и **ПЕРПЕТУАЛ** (USDT-контракты) параллельно.
- Показывается: цена каждой биржи, максимальная и минимальная, средняя, разница в долларах и %, пометка выбранной биржи.
- **Норма расхождения** крупных бирж — до 0.05%. Больше — узкая ликвидность, разные сети/токены или локальный арбитраж.

> [forecast] 8. ПРОГНОЗ АКТИВОВ
- Категория **crypto / stocks / nft** и запрос. Пустой запрос — подборка топ-активов; можно перечислить тикеры (**ETH, SOL, AVAX**) или задать вопрос (**3 монеты на год**).
- **Источники:** CoinGecko (топ-20, тренды, обзор рынка, снапшоты монет), выбранный новостной сервис (если задан ключ), база знаний.
- **Ответ:** список рекомендаций с ценой, целями на неделю/месяц/год (проценты и цены), уровнем риска, вероятностью, обоснованием; источники.

> [consult] 9. КОНСУЛЬТАНТ
- Введите вопрос по теханализу, стратегиям, риск-менеджменту, психологии или терминам и нажмите __СПРОСИТЬ__.
- AI отвечает текстом с учётом базы знаний: разбор ситуаций, объяснение индикаторов, расчёт рисков, план действий.

> [kb] 10. БАЗА ЗНАНИЙ
- **URL статьи:** вставьте ссылку http/https, при желании название, нажмите __ДОБАВИТЬ URL__ — страница скачивается, текст извлекается и разбивается на фрагменты.
- **PDF:** нажмите __ЗАГРУЗИТЬ PDF__, выберите файл до 20 МБ — текст извлекается и индексируется.
- Список источников показывает число фрагментов и дату. __УДАЛИТЬ ВЫБРАННОЕ__ удаляет один источник, __ОЧИСТИТЬ ВСЁ__ — всю базу. Лимит — 200 фрагментов.
- База используется в АНАЛИЗЕ ГРАФИКА (при включённой галочке), ПРОГНОЗЕ и КОНСУЛЬТАНТЕ.

> [calc] 11. КАЛЬКУЛЯТОР ПОЗИЦИИ
- Поля: **Депозит $**, **Риск на сделку %**, **Плечо**, **Цена входа**, **Стоп-лосс**, **Тейк-профит**, направление **LONG — покупка** / **SHORT — продажа**.
- Проверка корректности: для LONG стоп ниже входа, тейк выше; для SHORT — наоборот.
- Расчёт:
* Риск в деньгах = **Депозит × Риск% ÷ 100**.
* Размер позиции = **(Риск ÷ |Вход − Стоп|) × Вход**.
* Количество единиц = **Риск ÷ |Вход − Стоп|**.
* Маржа = **Размер позиции ÷ Плечо**; нужное плечо = **Позиция ÷ Депозит**.
* Потенциальная прибыль = **Количество × |Тейк − Вход|**; R/R = **|Тейк − Вход| ÷ |Вход − Стоп|**.
~~Пример: депозит $1000, риск 1% = $10; вход 65000, стоп 64000 → риск на единицу 1000 → 0.01 BTC, позиция $650, при плече 1x маржа $650.~~

> [data] 12. ГДЕ ХРАНЯТСЯ ДАННЫЕ И БЕЗОПАСНОСТЬ
- **База SQLite:** для установленного exe — **%APPDATA%\\TradeSphere\\tradesphere.db**; при запуске из исходников — `tradesphere.db` в корне проекта. Там настройки AI, ключи новостей, выбранные биржи, история запросов и база знаний.
- **Логи:** `%APPDATA%\\TradeSphere\\logs\\tradesphere.log` (ротация до 3 файлов по 5 МБ).
- **Файл .env** рядом с программой или в `%APPDATA%\\TradeSphere\\.env` может задавать резервные ключи: `DEEPSEEK_API_KEY`, `NEWSAPI_KEY`, `FINNHUB_API_KEY`, `GNEWS_API_KEY` и др. Сохранённые в приложении значения имеют приоритет.
- **Приватность:** приватные ключи бирж не используются и не запрашиваются. API-ключ нейросети отправляется только выбранному вами AI-провайдеру, ключ новостей — только выбранному новостному сервису.
- **Перенос/сброс:** скопируйте или удалите `tradesphere.db` (предварительно закройте программу), чтобы перенести или сбросить настройки и базу знаний.

> [help] 13. ЧАСТЫЕ ПРОБЛЕМЫ И РЕШЕНИЯ
x **«Нейросеть не настроена»** — откройте НАСТРОЙКИ, выберите провайдера, вставьте ключ, нажмите СОХРАНИТЬ НАСТРОЙКИ.
x **401 / 403** — неверный или просроченный API-ключ, закончились средства/лимит, либо провайдер недоступен в вашем регионе. Проверьте ключ в личном кабинете провайдера.
x **404** — неверная модель или Base URL. Нажмите ЗАГРУЗИТЬ МОДЕЛИ и выберите модель из списка; для своего сервера проверьте /v1 в адресе.
x **429 / rate limit** — исчерпан лимит запросов. Подождите или выберите другого провайдера/модель.
x **Таймаут / «недоступен после 3 попыток»** — нет интернета, провайдер временно недоступен или не запущен локальный сервер. Для Ollama проверьте http://localhost:11434/v1, для LM Studio — http://localhost:1234/v1.
x **Новости не загружаются** — проверьте ключ новостного сервиса кнопкой ПРОВЕРИТЬ НОВОСТИ; у бесплатных тарифов есть дневные лимиты; в режиме «Авто» программа пробует следующий сервис.
x **«Недостаточно данных для актива»** — биржа не отдала 30+ свечей: проверьте тикер (например BTC/USDT) и таймфрейм.
x **«Нет котировок по символу»** — проверьте правильность тикера (BTC, ETH, SOL…).
x **Скриншот читается плохо** — используйте несжатый PNG, увеличьте масштаб графика, выберите правильную биржу/платформу, укажите тикер в пожеланиях и выберите vision-модель.
x **OFFLINE в шапке** — проверьте подключение к интернету; без сети рыночные данные и AI недоступны.
x **Медленный ответ** — выберите более быструю модель (Groq, DeepSeek, Gemini Flash) или уменьшите размер скриншота.
x **Ключ вставился с пробелами/кавычками** — нажмите ВСТАВИТЬ ещё раз: программа сама очищает пробелы, переносы и кавычки.

> [tips] 14. ПОЛЕЗНЫЕ СОВЕТЫ И ДИСКЛЕЙМЕР
- **Быстрая вставка:** ключи AI и новостей вставляются кнопкой __ВСТАВИТЬ__, через __Ctrl+V__ или правый клик → __Вставить__.
- **Проверка после изменений:** после смены провайдера, модели или ключа всегда нажимайте __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__.
- **Один ключ — один сервис:** можно сохранить ключи нескольких AI-провайдеров и новостных сервисов и переключаться между ними без повторного ввода.
- **Качество сигнала:** указывайте биржу, таймфрейм и тикер — AI точнее сверяет скриншот с реальными свечами и ценами.
- **Риск-менеджмент:** перед сделкой считайте объём в КАЛЬКУЛЯТОРЕ; используйте стоп-лосс и риск 1–2% на сделку.
! **ВАЖНО:** TradeSphere — аналитический инструмент, а не инвестиционная рекомендация. Нейросеть может ошибаться, рыночные данные могут запаздывать. Торгуйте только на сумму, потерю которой готовы принять, и всегда используйте стоп-лосс.
"""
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
        if messagebox.askyesno(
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
