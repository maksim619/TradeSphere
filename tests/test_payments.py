"""Тесты платёжных провайдеров и выдачи подписки после оплаты."""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

import payments
import subscriptions as subs
import web_accounts as accounts
import web_payments as webpay


@pytest.fixture()
def payment_db(tmp_path, monkeypatch):
    path = str(tmp_path / "payments.db")
    monkeypatch.setattr(accounts, "DB_PATH", path)
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "DB_PATH", path)
    monkeypatch.setattr(subs, "_schema_ready", False)
    monkeypatch.setattr(webpay, "DB_PATH", path)
    monkeypatch.setattr(webpay, "_schema_ready", False)
    accounts.init_accounts_db()
    subs.init_subscriptions_db()
    webpay.init_payments_db()
    yield webpay
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "_schema_ready", False)
    monkeypatch.setattr(webpay, "_schema_ready", False)


def test_fulfill_payment_links_subscription(payment_db):
    user = accounts.create_user("buyer@example.com", "strongpass1")
    payment_id = webpay.create_payment_record(
        "yookassa", "pay-1", user["id"], "pro", 990.0
    )
    result = webpay.fulfill_payment("yookassa", "pay-1", 990.0)
    assert result["ok"] is True
    assert result["already_paid"] is False
    assert webpay.get_payment("yookassa", "pay-1")["status"] == "paid"
    sub = subs.get_subscription_for_user(user["id"])
    assert sub and sub["active"] and sub["plan"] == "pro"
    assert payment_id > 0

    issued = webpay.claim_issued_key(user["id"])
    assert issued and issued["key"].startswith("TS-")
    assert webpay.claim_issued_key(user["id"]) is None

    again = webpay.fulfill_payment("yookassa", "pay-1", 990.0)
    assert again["already_paid"] is True


def test_payment_amount_mismatch(payment_db):
    user = accounts.create_user("buyer2@example.com", "strongpass1")
    webpay.create_payment_record(
        "robokassa", "inv-1", user["id"], "pro", 990.0
    )
    with pytest.raises(payments.PaymentError):
        webpay.fulfill_payment("robokassa", "inv-1", 1.0)
    assert webpay.get_payment("robokassa", "inv-1")["status"] == "pending"
    assert subs.get_subscription_for_user(user["id"]) is None


def test_payment_extends_existing_subscription(payment_db):
    user = accounts.create_user("buyer3@example.com", "strongpass1")
    webpay.create_payment_record(
        "yookassa", "pay-a", user["id"], "pro", 990.0
    )
    webpay.fulfill_payment("yookassa", "pay-a", 990.0)
    first = subs.get_subscription_for_user(user["id"])
    webpay.create_payment_record(
        "cloudpayments", "pay-b", user["id"], "premium", 2490.0
    )
    webpay.fulfill_payment("cloudpayments", "pay-b", 2490.0)
    second = subs.get_subscription_for_user(user["id"])
    assert second["plan"] == "premium"
    assert second["expires_at"] > first["expires_at"]


def test_robokassa_signature(monkeypatch):
    monkeypatch.setattr(payments, "ROBOKASSA_LOGIN", "shop")
    monkeypatch.setattr(payments, "ROBOKASSA_PASSWORD1", "pass1")
    monkeypatch.setattr(payments, "ROBOKASSA_PASSWORD2", "pass2")
    result = payments.create_robokassa_payment(
        1, "pro", "http://localhost:8000"
    )
    query = parse_qs(urlparse(result["url"]).query)
    inv_id = query["InvId"][0]
    out_sum = query["OutSum"][0]
    sign = query["SignatureValue"][0]
    expected = hashlib.md5(
        f"shop:{out_sum}:{inv_id}:pass1".encode()
    ).hexdigest()
    assert sign == expected
    notification_sign = hashlib.md5(
        f"{out_sum}:{inv_id}:pass2".encode()
    ).hexdigest()
    assert payments.verify_robokassa(out_sum, inv_id, notification_sign)
    assert not payments.verify_robokassa(out_sum, inv_id, "bad")


def test_freekassa_signature(monkeypatch):
    monkeypatch.setattr(payments, "FREEKASSA_MERCHANT_ID", "123")
    monkeypatch.setattr(payments, "FREEKASSA_SECRET1", "s1")
    monkeypatch.setattr(payments, "FREEKASSA_SECRET2", "s2")
    result = payments.create_freekassa_payment(
        1, "pro", "http://localhost:8000"
    )
    query = parse_qs(urlparse(result["url"]).query)
    order = query["o"][0]
    amount = query["oa"][0]
    expected = hashlib.md5(
        f"123:{amount}:s1:RUB:{order}".encode()
    ).hexdigest()
    assert query["s"][0] == expected
    notification = {
        "MERCHANT_ID": "123",
        "AMOUNT": amount,
        "MERCHANT_ORDER_ID": order,
        "SIGN": hashlib.md5(
            f"123:{amount}:s2:{order}".encode()
        ).hexdigest(),
    }
    assert payments.verify_freekassa(notification)
    notification["AMOUNT"] = "1.00"
    assert not payments.verify_freekassa(notification)


def test_payeer_signature(monkeypatch):
    monkeypatch.setattr(payments, "PAYEER_SHOP_ID", "shop")
    monkeypatch.setattr(payments, "PAYEER_SECRET", "secret")
    result = payments.create_payeer_payment(
        1, "premium", "http://localhost:8000"
    )
    query = parse_qs(urlparse(result["url"]).query)
    order = query["m_orderid"][0]
    amount = query["m_amount"][0]
    desc = query["m_desc"][0]
    params = {
        "m_operation_id": "op1",
        "m_operation_ps": "card",
        "m_operation_date": "2026-01-01 00:00:00",
        "m_operation_pay_date": "2026-01-01 00:00:01",
        "m_shop": "shop",
        "m_orderid": order,
        "m_amount": amount,
        "m_curr": "RUB",
        "m_desc": desc,
        "m_status": "success",
    }
    raw = ":".join(
        [
            params["m_operation_id"], params["m_operation_ps"],
            params["m_operation_date"], params["m_operation_pay_date"],
            params["m_shop"], params["m_orderid"], params["m_amount"],
            params["m_curr"], params["m_desc"], params["m_status"],
            "secret",
        ]
    )
    params["m_sign"] = hashlib.sha256(raw.encode()).hexdigest().upper()
    assert payments.verify_payeer(params)
    params["m_amount"] = "1.00"
    assert not payments.verify_payeer(params)


def test_cloudpayments_url(monkeypatch):
    monkeypatch.setattr(payments, "CLOUDPAYMENTS_PUBLIC_ID", "pk_test")
    result = payments.create_cloudpayments_payment(
        7, "pro", "http://localhost:8000"
    )
    assert result["provider"] == "cloudpayments"
    assert result["amount"] == 990.0
    assert "widget.cloudpayments.ru" in result["url"]
    assert "invoiceId=" in result["url"]


def test_available_providers(monkeypatch):
    monkeypatch.setattr(payments, "PAYEER_SHOP_ID", "shop")
    monkeypatch.setattr(payments, "PAYEER_SECRET", "secret")
    providers = {p["id"] for p in payments.available_providers()}
    assert "payeer" in providers


def test_sbp_available_with_yookassa(monkeypatch):
    monkeypatch.setattr(payments, "YOOKASSA_SHOP_ID", "shop")
    monkeypatch.setattr(payments, "YOOKASSA_SECRET_KEY", "secret")
    ids = {item["id"] for item in payments.available_providers()}
    assert "yookassa" in ids
    assert "sbp" in ids
    asserted = {item["id"]: item["enabled"] for item in payments.supported_providers()}
    assert asserted["sbp"] is True
