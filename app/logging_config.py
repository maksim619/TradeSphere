# ═══════════════════════════════════════════════════════════════
# TradeSphere — структурированное логирование с ротацией
# ═══════════════════════════════════════════════════════════════

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _default_data_dir() -> Path:
    env_dir = os.getenv("DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if os.getenv("KIVY_BUILD", "").lower() == "ios" or sys.platform == "ios":
        return Path(os.path.expanduser("~/Documents")) / "TradeSphere"
    mobile_dir = (
        os.getenv("ANDROID_PRIVATE", "").strip()
        or os.getenv("ANDROID_APP_PATH", "").strip()
    )
    if mobile_dir:
        return Path(mobile_dir)
    if getattr(sys, "frozen", False):
        base = os.getenv("APPDATA") or str(Path.home())
        return Path(base) / "TradeSphere"
    # Корень проекта (app/logging_config.py → TradeSphere/)
    return Path(__file__).resolve().parent.parent


# Каталог данных: для установленного exe — %APPDATA%\TradeSphere.
_DATA_DIR = _default_data_dir()
LOG_DIR = _DATA_DIR / "logs"
LOG_FILE = LOG_DIR / "tradesphere.log"
MAX_BYTES = 5 * 1024 * 1024  # 5 МБ
BACKUP_COUNT = 3

# Настройка файлового логгера (ротация) при первом импорте
_file_handler_added = False


def setup_logging(level: int = logging.INFO) -> None:
    """Настраивает корневой логгер: консоль + файл с ротацией."""
    global _file_handler_added

    root = logging.getLogger()
    root.setLevel(level)

    # Консольный хендлер (если ещё нет)
    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        console = logging.StreamHandler()
        console.setLevel(level)
        console.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        root.addHandler(console)

    # Файловый хендлер с ротацией (если ещё нет)
    if not _file_handler_added:
        try:
            LOG_DIR.mkdir(exist_ok=True)
            file_handler = RotatingFileHandler(
                str(LOG_FILE), maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(logging.Formatter(
                "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            ))
            root.addHandler(file_handler)
            _file_handler_added = True
        except OSError:
            pass  # если нельзя писать в файл — работаем только на консоль


def get_logger(name: str) -> logging.Logger:
    """Возвращает логгер с настроенным выводом."""
    setup_logging()
    return logging.getLogger(name)
