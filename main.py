# TradeSphere — точка входа.
# Windows / Linux / macOS: настольный интерфейс Tkinter (app/main.py).
# Android: мобильный интерфейс Kivy (app/mobile_kivy.py).
# Запуск на ПК: python main.py

import importlib
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def is_android() -> bool:
    return (
        sys.platform == "android"
        or "ANDROID_ARGUMENT" in os.environ
        or "ANDROID_PRIVATE" in os.environ
    )


if is_android():
    main = importlib.import_module("app.mobile_kivy").main
else:
    from app.main import main

if __name__ == "__main__":
    main()
