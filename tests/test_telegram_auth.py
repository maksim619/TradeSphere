# ═══════════════════════════════════════════════════════════════
# TradeSphere — тесты Telegram Mini App авторизации
# ═══════════════════════════════════════════════════════════════

import hashlib
import hmac
import json
import sqlite3
import time
from urllib.parse import urlencode

import pytest

import telegram_auth

BOT_TOKEN = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


@pytest.fixture
def auth(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram_auth, "DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.delenv("TELEGRAM_BOT_USERNAME", raising=False)
    telegram_auth._schema_ready = False
    telegram_auth.init_auth_db()
    yield telegram_auth
    telegram_auth._schema_ready = False


def make_init_data(user: dict, auth_date: int | None = None, tamper: bool = False) -> str:
    params = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAH-test-query",
        "user": json.dumps(user, separators=(",", ":")),
    }
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if tamper:
        digest = "0" * len(digest)
    params["hash"] = digest
    return urlencode(params)


USER = {
    "id": 123456789,
    "first_name": "Test",
    "last_name": "User",
    "username": "test_user",
    "language_code": "ru",
    "is_premium": True,
}


class TestInitData:
    def test_valid(self, auth):
        result = auth.validate_init_data(make_init_data(USER))
        assert result is not None
        assert result["id"] == 123456789
        assert result["username"] == "test_user"
        assert result["is_premium"] == 1

    def test_bad_hash(self, auth):
        assert auth.validate_init_data(make_init_data(USER, tamper=True)) is None

    def test_expired(self, auth):
        expired = int(time.time()) - auth.MAX_AGE - 60
        assert auth.validate_init_data(make_init_data(USER, auth_date=expired)) is None

    def test_empty(self, auth):
        assert auth.validate_init_data("") is None

    def test_missing_hash(self, auth):
        raw = make_init_data(USER).split("&hash=")[0]
        assert auth.validate_init_data(raw) is None

    def test_missing_token(self, auth, monkeypatch):
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
        assert auth.validate_init_data(make_init_data(USER)) is None

    def test_malformed_user(self, auth):
        raw = make_init_data(USER).replace("test_user", "bad")
        # Подпись больше не совпадает — это тоже корректный отказ.
        assert auth.validate_init_data(raw) is None


class TestInternalInitData:
    def test_build_and_validate(self, auth):
        raw = auth.build_init_data(555000111, "internal_user", "Internal")
        result = auth.validate_init_data(raw)
        assert result is not None
        assert result["id"] == 555000111
        assert result["username"] == "internal_user"


class TestUsers:
    def test_upsert(self, auth):
        user = auth.validate_init_data(make_init_data(USER))
        auth.upsert_user(user)
        auth.upsert_user(user)

        conn = sqlite3.connect(auth.DB_PATH)
        try:
            rows = conn.execute(
                "SELECT user_id, username, is_premium FROM telegram_users"
            ).fetchall()
        finally:
            conn.close()
        assert rows == [(123456789, "test_user", 1)]

    def test_bot_username_from_env(self, auth, monkeypatch):
        import asyncio

        monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "@my_test_bot")
        assert asyncio.run(auth.get_bot_username()) == "my_test_bot"

    def test_is_configured(self, auth):
        assert auth.is_configured() is True

    def test_risk_acceptance(self, auth):
        assert auth.has_risk_acceptance(777001) is False
        auth.accept_risk(777001)
        assert auth.has_risk_acceptance(777001) is True
        row = auth.get_bot_user(777001)
        assert row is not None
        assert row["risk_accepted"] == 1
        assert row["risk_accepted_at"] is not None

    def test_referral_bonus(self, auth):
        auth.upsert_user({"id": 100, "first_name": "Referrer"})
        auth.upsert_user({"id": 200, "first_name": "Friend"})
        assert auth.register_referral(100, 200) is True
        stats = auth.get_referral_stats(100)
        assert stats == {"invited": 1, "paid": 0, "bonus": 0.0}

        bonus = auth.mark_referral_paid(200, 1000)
        assert bonus == 300.0
        stats = auth.get_referral_stats(100)
        assert stats["paid"] == 1
        assert stats["bonus"] == 300.0

    def test_self_referral_rejected(self, auth):
        auth.upsert_user({"id": 100, "first_name": "Referrer"})
        assert auth.register_referral(100, 100) is False

    def test_payment_activates_plan_and_referral_bonus(self, auth):
        auth.upsert_user({"id": 500, "first_name": "Buyer"})
        auth.upsert_user({"id": 501, "first_name": "Referrer"})
        auth.register_referral(501, 500)
        auth.record_payment(500, "yookassa", "pay-1", "pro", 990, "RUB")
        payment = auth.activate_payment(
            "yookassa", "pay-1", amount=990, bonus_base=990
        )
        assert payment["status"] == "paid"
        assert auth.get_user_plan(500) == "pro"
        stats = auth.get_referral_stats(501)
        assert stats["paid"] == 1
        assert stats["bonus"] == 297.0

    def test_payment_idempotent(self, auth):
        auth.upsert_user({"id": 600, "first_name": "Buyer"})
        auth.record_payment(600, "robokassa", "inv-1", "premium", 2490, "RUB")
        auth.activate_payment("robokassa", "inv-1", amount=2490)
        auth.activate_payment("robokassa", "inv-1", amount=2490)
        assert auth.get_user_plan(600) == "premium"

    def test_market_digest_toggle(self, auth):
        auth.upsert_user({"id": 400, "first_name": "Market"})
        assert auth.get_market_digest_enabled(400) is False
        auth.set_market_digest(400, True)
        assert auth.get_market_digest_enabled(400) is True
        # Free-пользователь не попадает в рассылку.
        assert auth.list_market_digest_users() == []
        auth.set_user_plan(400, "pro")
        users = auth.list_market_digest_users()
        assert any(item["user_id"] == 400 for item in users)

    def test_plan(self, auth, monkeypatch):
        auth.upsert_user({"id": 300, "first_name": "User"})
        assert auth.get_user_plan(300) == "free"
        auth.set_user_plan(300, "pro")
        assert auth.get_user_plan(300) == "pro"
        monkeypatch.setenv("PREMIUM_USER_IDS", "300")
        assert auth.get_user_plan(300) == "premium"
