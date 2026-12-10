"""Проверка настройки платёжных систем TradeSphere."""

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

import payments

LOCAL = os.getenv("PAYMENT_BASE_URL", "http://localhost:8000").rstrip("/")
PUBLIC = os.getenv("APP_URL", "").rstrip("/")

REQUIRED = {
    "yookassa": ["YOOKASSA_SHOP_ID", "YOOKASSA_SECRET_KEY"],
    "sbp": ["YOOKASSA_SHOP_ID", "YOOKASSA_SECRET_KEY"],
    "robokassa": [
        "ROBOKASSA_LOGIN", "ROBOKASSA_PASSWORD1", "ROBOKASSA_PASSWORD2",
    ],
    "cloudpayments": ["CLOUDPAYMENTS_PUBLIC_ID", "CLOUDPAYMENTS_API_SECRET"],
    "payeer": ["PAYEER_SHOP_ID", "PAYEER_SECRET"],
    "freekassa": [
        "FREEKASSA_MERCHANT_ID", "FREEKASSA_SECRET1", "FREEKASSA_SECRET2",
    ],
}


def main() -> None:
    print("TradeSphere payment status")
    print("Local base:", LOCAL)
    if PUBLIC and PUBLIC != LOCAL:
        print("Public APP_URL:", PUBLIC)
    print()
    supported = {item["id"]: item for item in payments.supported_providers()}
    any_enabled = False
    for provider in payments.PROVIDER_INFO:
        info = supported.get(provider, {})
        enabled = bool(info.get("enabled"))
        any_enabled = any_enabled or enabled
        print(f"{info.get('name', provider):<14} {'OK' if enabled else 'MISSING'}")
        if not enabled:
            missing = [
                name for name in REQUIRED.get(provider, [])
                if not os.getenv(name, "").strip()
            ]
            if missing:
                print("  add:", ", ".join(missing))
        webhook_provider = "yookassa" if provider == "sbp" else provider
        print(f"  webhook: {LOCAL}/api/payments/{webhook_provider}")
        if provider == "sbp":
            print("  СБП использует ключи ЮKassa; включите СБП в кабинете ЮKassa.")
        print()
    if not any_enabled:
        print("Ни одна платёжная система не настроена.")
        print("Оплата в терминале будет показывать «не подключено».")


if __name__ == "__main__":
    main()
