"""Тесты веб-аккаунтов и привязки подписки."""

from __future__ import annotations

import pytest

import subscriptions as subs
import web_accounts as accounts


@pytest.fixture()
def app_db(tmp_path, monkeypatch):
    path = str(tmp_path / "accounts.db")
    monkeypatch.setattr(accounts, "DB_PATH", path)
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "DB_PATH", path)
    monkeypatch.setattr(subs, "_schema_ready", False)
    accounts.init_accounts_db()
    subs.init_subscriptions_db()
    yield accounts
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "_schema_ready", False)


def test_register_login_and_session(app_db):
    user = accounts.create_user("User@Example.com", "strongpass1", "Иван")
    assert user["email"] == "user@example.com"
    assert user["name"] == "Иван"
    assert accounts.count_users() == 1

    with pytest.raises(ValueError):
        accounts.create_user("user@example.com", "strongpass2")

    with pytest.raises(ValueError):
        accounts.create_user("bad-email", "strongpass1")

    with pytest.raises(ValueError):
        accounts.create_user("short@example.com", "123")

    assert accounts.authenticate("user@example.com", "wrong") is None
    logged = accounts.authenticate("USER@example.com", "strongpass1")
    assert logged and logged["id"] == user["id"]

    token = accounts.create_session(user["id"])
    assert accounts.get_user_by_session(token)["id"] == user["id"]
    assert accounts.get_user_by_session("broken-token") is None
    accounts.delete_session(token)
    assert accounts.get_user_by_session(token) is None


def test_session_expiry(app_db):
    user = accounts.create_user("u@example.com", "strongpass1")
    token = accounts.create_session(user["id"], days=1)
    conn = accounts._connect()
    try:
        conn.execute(
            "UPDATE web_sessions SET expires_at = ? WHERE token_hash = ?",
            (accounts._now() - 1, accounts._hash_token(token)),
        )
        conn.commit()
    finally:
        conn.close()
    assert accounts.get_user_by_session(token) is None


def test_password_hash_is_not_plaintext(app_db):
    accounts.create_user("hash@example.com", "strongpass1")
    conn = accounts._connect()
    try:
        row = conn.execute(
            "SELECT password_hash FROM web_users WHERE email = ?",
            ("hash@example.com",),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    stored = row["password_hash"]
    assert stored.startswith("pbkdf2_sha256$")
    assert "strongpass1" not in stored


def test_link_subscription_to_account(app_db):
    user = accounts.create_user("sub@example.com", "strongpass1")
    other = accounts.create_user("other@example.com", "strongpass1")
    key, created = subs.create_subscription(
        "sub@example.com", "premium", days=10
    )
    linked = subs.link_subscription(user["id"], created["id"])
    assert linked["id"] == created["id"]
    assert subs.get_subscription_for_user(user["id"])["id"] == created["id"]

    with pytest.raises(ValueError):
        subs.link_subscription(other["id"], created["id"])

    new_key, new_sub = subs.create_subscription(
        "sub@example.com", "pro", days=5
    )
    subs.link_subscription(user["id"], new_sub["id"])
    assert subs.get_subscription_for_user(user["id"])["plan"] == "pro"
    assert subs.get_subscription_by_key(key)["id"] == created["id"]
    assert subs.get_subscription_by_key(new_key)["id"] == new_sub["id"]
