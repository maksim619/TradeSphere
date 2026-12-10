"""Проверка настройки OAuth-провайдеров TradeSphere."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import web_oauth

BASE = os.getenv("OAUTH_BASE_URL", "http://localhost:8000").rstrip("/")
PUBLIC = os.getenv("APP_URL", "").rstrip("/")


def main() -> None:
    print("TradeSphere OAuth status")
    print("Local base:", BASE)
    if PUBLIC and PUBLIC != BASE:
        print("Public APP_URL:", PUBLIC)
    print()
    any_enabled = False
    for provider_id, config in web_oauth.PROVIDERS.items():
        provider = web_oauth.get_provider(provider_id)
        enabled = provider is not None
        any_enabled = any_enabled or enabled
        status = "OK" if enabled else "MISSING"
        print(f"{config['name']:<10} {status}")
        if not enabled:
            print(
                "  add {} and {} to .env".format(
                    config["client_id_env"], config["client_secret_env"]
                )
            )
        print(
            "  callback: {}/api/auth/oauth/{}/callback".format(
                BASE, provider_id
            )
        )
        print()
    if not any_enabled:
        print("Ни один OAuth-провайдер не настроен.")
        print("Обычная регистрация по email и паролю работает без них.")


if __name__ == "__main__":
    main()
