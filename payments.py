# ═══════════════════════════════════════════════════════════════
# Платёжные системы: ЮKassa, Robokassa, CloudPayments, Payeer,
# FreeKassa. Работают через аккаунт TradeSphere.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from urllib.parse import urlencode

import aiohttp

from subscriptions import PLANS

PRICES = {key: float(plan["price"]) for key, plan in PLANS.items()}
STARS_PRICES = {"pro": 100, "premium": 250}
PLAN_NAMES = {"pro": "PRO", "premium": "PREMIUM"}

YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY", "").strip()
YOOKASSA_API = "https://api.yookassa.ru/v3"

ROBOKASSA_LOGIN = os.getenv("ROBOKASSA_LOGIN", "").strip()
ROBOKASSA_PASSWORD1 = os.getenv("ROBOKASSA_PASSWORD1", "").strip()
ROBOKASSA_PASSWORD2 = os.getenv("ROBOKASSA_PASSWORD2", "").strip()
ROBOKASSA_TEST = os.getenv("ROBOKASSA_TEST", "false").lower() in (
    "1", "true", "yes", "on",
)
ROBOKASSA_URL = "https://auth.robokassa.ru/Merchant/Index.aspx"

CLOUDPAYMENTS_PUBLIC_ID = os.getenv("CLOUDPAYMENTS_PUBLIC_ID", "").strip()
CLOUDPAYMENTS_API_SECRET = os.getenv("CLOUDPAYMENTS_API_SECRET", "").strip()

PAYEER_SHOP_ID = os.getenv("PAYEER_SHOP_ID", "").strip()
PAYEER_SECRET = os.getenv("PAYEER_SECRET", "").strip()
PAYEER_URL = "https://payeer.com/merchant/"

FREEKASSA_MERCHANT_ID = os.getenv("FREEKASSA_MERCHANT_ID", "").strip()
FREEKASSA_SECRET1 = os.getenv("FREEKASSA_SECRET1", "").strip()
FREEKASSA_SECRET2 = os.getenv("FREEKASSA_SECRET2", "").strip()
FREEKASSA_URL = "https://pay.freekassa.ru/"

PROVIDER_INFO = {
    "yookassa": {
        "name": "ЮKassa",
        "methods": "Карты · СБП · ЮMoney",
    },
    "sbp": {
        "name": "СБП",
        "methods": "Система быстрых платежей",
    },
    "robokassa": {
        "name": "Robokassa",
        "methods": "Карты · СБП · кошельки",
    },
    "cloudpayments": {
        "name": "CloudPayments",
        "methods": "Карты · СБП",
    },
    "payeer": {
        "name": "Payeer",
        "methods": "Кошельки · криптовалюта",
    },
    "freekassa": {
        "name": "FreeKassa",
        "methods": "Карты · СБП · криптовалюта",
    },
}


class PaymentError(ValueError):
    pass


def _enabled(provider: str) -> bool:
    if provider == "yookassa":
        return bool(YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY)
    if provider == "sbp":
        return bool(YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY)
    if provider == "robokassa":
        return bool(
            ROBOKASSA_LOGIN and ROBOKASSA_PASSWORD1 and ROBOKASSA_PASSWORD2
        )
    if provider == "cloudpayments":
        return bool(CLOUDPAYMENTS_PUBLIC_ID and CLOUDPAYMENTS_API_SECRET)
    if provider == "payeer":
        return bool(PAYEER_SHOP_ID and PAYEER_SECRET)
    if provider == "freekassa":
        return bool(
            FREEKASSA_MERCHANT_ID
            and FREEKASSA_SECRET1
            and FREEKASSA_SECRET2
        )
    return False


def available_providers() -> list[dict]:
    result = []
    for key, info in PROVIDER_INFO.items():
        if _enabled(key):
            result.append(
                {
                    "id": key,
                    "name": info["name"],
                    "methods": info["methods"],
                    "enabled": True,
                }
            )
    return result


def supported_providers() -> list[dict]:
    result = []
    for key, info in PROVIDER_INFO.items():
        result.append(
            {
                "id": key,
                "name": info["name"],
                "methods": info["methods"],
                "enabled": _enabled(key),
            }
        )
    return result


def plan_price(plan: str) -> float:
    if plan not in PLANS:
        raise PaymentError("Неизвестный тариф")
    return float(PLANS[plan]["price"])


def plan_days(plan: str) -> int:
    return int(PLANS[plan]["days"])


async def create_yookassa_payment(
    user_id: int, plan: str, base_url: str, method: str = "card"
) -> dict:
    if not (YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY):
        raise PaymentError(
            "ЮKassa не настроена: нужны YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY"
        )
    amount = plan_price(plan)
    auth = base64.b64encode(
        f"{YOOKASSA_SHOP_ID}:{YOOKASSA_SECRET_KEY}".encode()
    ).decode()
    if method == "sbp":
        return_url = f"{base_url}/app?payment=success&provider=sbp"
        description = f"TradeSphere {PLAN_NAMES[plan]} · СБП"
    else:
        return_url = f"{base_url}/app?payment=success&provider=yookassa"
        description = f"TradeSphere {PLAN_NAMES[plan]} на {plan_days(plan)} дней"
    payload = {
        "amount": {"value": f"{amount:.2f}", "currency": "RUB"},
        "capture": True,
        "confirmation": {"type": "redirect", "return_url": return_url},
        "description": description,
        "metadata": {"user_id": int(user_id), "plan": plan},
    }
    if method == "sbp":
        payload["payment_method_data"] = {"type": "sbp"}
    headers = {
        "Authorization": f"Basic {auth}",
        "Idempotence-Key": str(uuid.uuid4()),
        "Content-Type": "application/json",
    }
    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        ) as session:
            async with session.post(
                f"{YOOKASSA_API}/payments", json=payload, headers=headers
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400:
                    raise PaymentError(
                        data.get("description")
                        or f"ЮKassa вернула {resp.status}"
                    )
    except PaymentError:
        raise
    except Exception as exc:
        raise PaymentError(f"ЮKassa недоступна: {exc}")
    payment_id = data.get("id")
    url = (data.get("confirmation") or {}).get("confirmation_url")
    if not payment_id or not url:
        raise PaymentError("ЮKassa не вернула ссылку на оплату")
    return {
        "provider": "yookassa",
        "external_id": payment_id,
        "url": url,
        "amount": amount,
        "currency": "RUB",
        "raw": json.dumps(data, ensure_ascii=False),
    }


async def fetch_yookassa_payment(payment_id: str) -> dict:
    if not (YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY):
        raise PaymentError("ЮKassa не настроена")
    auth = base64.b64encode(
        f"{YOOKASSA_SHOP_ID}:{YOOKASSA_SECRET_KEY}".encode()
    ).decode()
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=20)
    ) as session:
        async with session.get(
            f"{YOOKASSA_API}/payments/{payment_id}",
            headers={"Authorization": f"Basic {auth}"},
        ) as resp:
            data = await resp.json(content_type=None)
            status = resp.status
    if status >= 400:
        raise PaymentError(data.get("description") or "Ошибка ЮKassa")
    return data


def create_robokassa_payment(
    user_id: int, plan: str, base_url: str
) -> dict:
    if not (ROBOKASSA_LOGIN and ROBOKASSA_PASSWORD1):
        raise PaymentError(
            "Robokassa не настроена: нужны ROBOKASSA_LOGIN и ROBOKASSA_PASSWORD1"
        )
    amount = plan_price(plan)
    inv_id = int(time.time()) + secrets.randbelow(100000)
    out_sum = f"{amount:.2f}"
    signature = hashlib.md5(
        f"{ROBOKASSA_LOGIN}:{out_sum}:{inv_id}:{ROBOKASSA_PASSWORD1}".encode()
    ).hexdigest()
    params = {
        "MerchantLogin": ROBOKASSA_LOGIN,
        "OutSum": out_sum,
        "InvId": inv_id,
        "Description": f"TradeSphere {PLAN_NAMES[plan]} на {plan_days(plan)} дней",
        "SignatureValue": signature,
        "Culture": "ru",
        "Encoding": "utf-8",
        "SuccessURL2": f"{base_url}/app?payment=success&provider=robokassa",
        "FailURL2": f"{base_url}/app?payment=cancel&provider=robokassa",
    }
    if ROBOKASSA_TEST:
        params["IsTest"] = 1
    return {
        "provider": "robokassa",
        "external_id": str(inv_id),
        "url": f"{ROBOKASSA_URL}?{urlencode(params)}",
        "amount": amount,
        "currency": "RUB",
        "raw": "",
    }


def verify_robokassa(out_sum: str, inv_id: str, signature: str) -> bool:
    if not ROBOKASSA_PASSWORD2:
        return False
    expected = hashlib.md5(
        f"{out_sum}:{inv_id}:{ROBOKASSA_PASSWORD2}".encode()
    ).hexdigest()
    return hmac.compare_digest(expected.lower(), (signature or "").lower())


def create_cloudpayments_payment(
    user_id: int, plan: str, base_url: str
) -> dict:
    if not CLOUDPAYMENTS_PUBLIC_ID:
        raise PaymentError(
            "CloudPayments не настроена: нужен CLOUDPAYMENTS_PUBLIC_ID"
        )
    amount = plan_price(plan)
    invoice_id = "cp-{}-{}".format(user_id, uuid.uuid4().hex[:16])
    params = {
        "publicId": CLOUDPAYMENTS_PUBLIC_ID,
        "description": f"TradeSphere {PLAN_NAMES[plan]}",
        "amount": f"{amount:.2f}",
        "currency": "RUB",
        "invoiceId": invoice_id,
        "accountId": str(user_id),
        "culture": "ru-RU",
        "successRedirectUrl": f"{base_url}/app?payment=success&provider=cloudpayments",
        "failRedirectUrl": f"{base_url}/app?payment=cancel&provider=cloudpayments",
    }
    return {
        "provider": "cloudpayments",
        "external_id": invoice_id,
        "url": f"https://widget.cloudpayments.ru/buy?{urlencode(params)}",
        "amount": amount,
        "currency": "RUB",
        "raw": "",
    }


def verify_cloudpayments(body: bytes, signature: str) -> bool:
    if not CLOUDPAYMENTS_API_SECRET:
        return False
    digest = hmac.new(
        CLOUDPAYMENTS_API_SECRET.encode(), body, hashlib.sha256
    ).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature or "")


def create_payeer_payment(user_id: int, plan: str, base_url: str) -> dict:
    if not (PAYEER_SHOP_ID and PAYEER_SECRET):
        raise PaymentError(
            "Payeer не настроен: нужны PAYEER_SHOP_ID и PAYEER_SECRET"
        )
    amount = plan_price(plan)
    order = "TS" + uuid.uuid4().hex[:18].upper()
    amount_s = f"{amount:.2f}"
    description = base64.b64encode(
        f"TradeSphere {PLAN_NAMES[plan]}".encode("utf-8")
    ).decode()
    raw_sign = "{}:{}:{}:{}:{}:{}".format(
        PAYEER_SHOP_ID, order, amount_s, "RUB", description, PAYEER_SECRET
    )
    signature = hashlib.sha256(raw_sign.encode()).hexdigest()
    params = {
        "m_shop": PAYEER_SHOP_ID,
        "m_orderid": order,
        "m_amount": amount_s,
        "m_curr": "RUB",
        "m_desc": description,
        "m_sign": signature.upper(),
        "m_success_url": f"{base_url}/app?payment=success&provider=payeer",
        "m_fail_url": f"{base_url}/app?payment=cancel&provider=payeer",
    }
    return {
        "provider": "payeer",
        "external_id": order,
        "url": f"{PAYEER_URL}?{urlencode(params)}",
        "amount": amount,
        "currency": "RUB",
        "raw": "",
    }


def verify_payeer(params: dict) -> bool:
    if not (PAYEER_SHOP_ID and PAYEER_SECRET):
        return False
    required = [
        "m_operation_id", "m_operation_ps", "m_operation_date",
        "m_operation_pay_date", "m_shop", "m_orderid", "m_amount",
        "m_curr", "m_desc", "m_status",
    ]
    if any(not params.get(name) for name in required):
        return False
    raw = "{}:{}:{}:{}:{}:{}:{}:{}:{}:{}:{}".format(
        params["m_operation_id"],
        params["m_operation_ps"],
        params["m_operation_date"],
        params["m_operation_pay_date"],
        params["m_shop"],
        params["m_orderid"],
        params["m_amount"],
        params["m_curr"],
        params["m_desc"],
        params["m_status"],
        PAYEER_SECRET,
    )
    expected = hashlib.sha256(raw.encode()).hexdigest().upper()
    return hmac.compare_digest(expected, str(params.get("m_sign", "")).upper())


def create_freekassa_payment(user_id: int, plan: str, base_url: str) -> dict:
    if not (FREEKASSA_MERCHANT_ID and FREEKASSA_SECRET1):
        raise PaymentError(
            "FreeKassa не настроена: нужны FREEKASSA_MERCHANT_ID и FREEKASSA_SECRET1"
        )
    amount = plan_price(plan)
    order = "FK" + uuid.uuid4().hex[:16].upper()
    amount_s = f"{amount:.2f}"
    signature = hashlib.md5(
        f"{FREEKASSA_MERCHANT_ID}:{amount_s}:{FREEKASSA_SECRET1}:RUB:{order}".encode()
    ).hexdigest()
    params = {
        "m": FREEKASSA_MERCHANT_ID,
        "oa": amount_s,
        "o": order,
        "s": signature,
        "currency": "RUB",
        "lang": "ru",
        "success_url": f"{base_url}/app?payment=success&provider=freekassa",
        "fail_url": f"{base_url}/app?payment=cancel&provider=freekassa",
    }
    return {
        "provider": "freekassa",
        "external_id": order,
        "url": f"{FREEKASSA_URL}?{urlencode(params)}",
        "amount": amount,
        "currency": "RUB",
        "raw": "",
    }


def verify_freekassa(params: dict) -> bool:
    if not (FREEKASSA_MERCHANT_ID and FREEKASSA_SECRET2):
        return False
    order = str(params.get("MERCHANT_ORDER_ID") or "")
    amount = str(params.get("AMOUNT") or "")
    if not order or not amount:
        return False
    expected = hashlib.md5(
        f"{FREEKASSA_MERCHANT_ID}:{amount}:{FREEKASSA_SECRET2}:{order}".encode()
    ).hexdigest()
    return hmac.compare_digest(expected.lower(), str(params.get("SIGN", "")).lower())


async def create_payment(
    provider: str, user_id: int, plan: str, base_url: str
) -> dict:
    provider = (provider or "").lower()
    if plan not in PLANS:
        raise PaymentError("Неизвестный тариф")
    if not _enabled(provider):
        raise PaymentError("Платёжная система не настроена")
    if provider == "yookassa":
        return await create_yookassa_payment(user_id, plan, base_url)
    if provider == "sbp":
        return await create_yookassa_payment(
            user_id, plan, base_url, method="sbp"
        )
    if provider == "robokassa":
        return create_robokassa_payment(user_id, plan, base_url)
    if provider == "cloudpayments":
        return create_cloudpayments_payment(user_id, plan, base_url)
    if provider == "payeer":
        return create_payeer_payment(user_id, plan, base_url)
    if provider == "freekassa":
        return create_freekassa_payment(user_id, plan, base_url)
    raise PaymentError("Неизвестная платёжная система")


def stars_price(plan: str) -> int:
    if plan not in STARS_PRICES:
        raise ValueError("Неизвестный тариф")
    return STARS_PRICES[plan]
