# TradeSphere — точка входа.
# Windows / Linux / macOS: настольный интерфейс Tkinter (app/main.py).
# Android / iOS: мобильный интерфейс Kivy (app/mobile_kivy.py).
# Запуск на ПК: python main.py

import importlib
import os
import sys
import traceback
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def is_mobile() -> bool:
    return (
        sys.platform in ("android", "ios")
        or os.environ.get("KIVY_BUILD", "").lower() in ("android", "ios")
        or "ANDROID_ARGUMENT" in os.environ
        or "ANDROID_PRIVATE" in os.environ
        or "P4A_BOOTSTRAP" in os.environ
        or "P4A_MINSDK" in os.environ
    )


def _write_crash_log(tb: str) -> None:
    print("TRADESPHERE CRASH:\n" + tb)
    candidates = []
    private = os.environ.get("ANDROID_PRIVATE", "").strip()
    if private:
        candidates.append(Path(private) / "TradeSphere_error.txt")
    candidates.append(Path("/storage/emulated/0/Download/TradeSphere_error.txt"))
    candidates.append(Path("/sdcard/TradeSphere_error.txt"))
    try:
        candidates.append(Path.home() / "Documents" / "TradeSphere_error.txt")
        candidates.append(Path.home() / "Documents" / "TradeSphere" / "TradeSphere_error.txt")
    except Exception:
        pass
    for target in candidates:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(tb, encoding="utf-8")
        except Exception:
            pass


def _show_android_crash(tb: str) -> None:
    try:
        from kivy.app import App
        from kivy.uix.label import Label

        class CrashApp(App):
            def build(self):
                return Label(
                    text="TradeSphere: ошибка запуска\n\n" + tb[-1800:],
                    color=(1, 0.3, 0.37, 1),
                    font_size="12sp",
                )

        CrashApp().run()
    except Exception:
        pass


if is_mobile():
    try:
        main = importlib.import_module("app.mobile_kivy").main
        main()
    except Exception:
        tb = traceback.format_exc()
        _write_crash_log(tb)
        _show_android_crash(tb)
else:
    from app.main import main

    if __name__ == "__main__":
        main()
