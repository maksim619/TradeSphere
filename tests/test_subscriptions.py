"""Тесты веб-подписок TradeSphere."""

from __future__ import annotations

import pytest

import subscriptions as subs


@pytest.fixture()
def sub_db(tmp_path, monkeypatch):
    monkeypatch.setattr(subs, "DB_PATH", str(tmp_path / "subscriptions.db"))
    monkeypatch.setattr(subs, "_schema_ready", False)
    subs.init_subscriptions_db()
    yield subs
    monkeypatch.setattr(subs, "_schema_ready", False)


def test_create_and_lookup(sub_db):
    key, created = sub_db.create_subscription(
        "user@example.com", "pro", days=7, note="test"
    )
    assert key.startswith("TS-")
    assert created["plan"] == "pro"
    assert created["active"] is True
    assert created["days_left"] == 7

    found = sub_db.get_subscription_by_key(key.lower().replace("-", " - "))
    assert found is not None
    assert found["id"] == created["id"]
    assert found["email"] == "user@example.com"


def test_invalid_key(sub_db):
    assert sub_db.get_subscription_by_key("TS-XXXX-XXXX-XXXX-XXXX") is None
    assert sub_db.get_subscription_by_key("") is None


def test_expired_key_is_not_active(sub_db):
    key, created = sub_db.create_subscription("u@example.com", "pro", days=1)
    conn = sub_db._connect()
    try:
        conn.execute(
            "UPDATE web_subscriptions SET expires_at = ? WHERE id = ?",
            (sub_db._now() - 60, created["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    found = sub_db.get_subscription_by_key(key)
    assert found is not None
    assert found["active"] is False
    assert sub_db.activate_subscription(key) is None


def test_revoke(sub_db):
    key, created = sub_db.create_subscription("u@example.com", "premium", days=30)
    assert sub_db.revoke_subscription(created["id"]) is True
    found = sub_db.get_subscription_by_key(key)
    assert found is not None
    assert found["active"] is False


def test_usage_limit(sub_db, monkeypatch):
    monkeypatch.setitem(subs.PLANS["pro"], "daily_ai", 2)
    _key, created = sub_db.create_subscription("u@example.com", "pro", days=30)

    assert sub_db.consume_ai_usage(created["id"], "pro") == (True, 1, 2)
    assert sub_db.consume_ai_usage(created["id"], "pro") == (True, 2, 2)
    allowed, used, limit = sub_db.consume_ai_usage(created["id"], "pro")
    assert allowed is False
    assert (used, limit) == (2, 2)
    assert sub_db.usage_status(created["id"], "pro")["remaining"] == 0


def test_subscription_request_and_issue(sub_db):
    request_id = sub_db.create_request(
        "buyer@example.com", "pro", "нужен доступ"
    )
    items = sub_db.list_requests()
    assert items[0]["id"] == request_id
    assert items[0]["status"] == "new"

    key, sub = sub_db.issue_request(request_id, days=14)
    assert key.startswith("TS-")
    assert sub["plan"] == "pro"
    assert sub["days_left"] == 14
    assert sub_db.list_requests()[0]["status"] == "issued"

    with pytest.raises(ValueError):
        sub_db.issue_request(request_id)


def test_request_validation(sub_db):
    with pytest.raises(ValueError):
        sub_db.create_request("not-an-email", "pro")
    with pytest.raises(ValueError):
        sub_db.create_subscription("user@example.com", "unknown")


def test_extend_extends_from_current_expiry(sub_db):
    _key, created = sub_db.create_subscription("u@example.com", "pro", days=5)
    extended = sub_db.extend_subscription(created["id"], 10)
    assert extended is not None
    assert extended["days_left"] == 15


def test_plans_payload(sub_db):
    plans = sub_db.plans_payload()
    assert {p["id"] for p in plans} == {"pro", "premium"}
    assert all(p["daily_ai"] > 0 for p in plans)
