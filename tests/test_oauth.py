"""Тесты OAuth-конфигурации, состояний и привязки аккаунтов."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

import subscriptions as subs
import web_accounts as accounts
import web_oauth as oauth


@pytest.fixture()
def oauth_db(tmp_path, monkeypatch):
    path = str(tmp_path / "oauth.db")
    monkeypatch.setattr(accounts, "DB_PATH", path)
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "DB_PATH", path)
    monkeypatch.setattr(subs, "_schema_ready", False)
    monkeypatch.setattr(oauth, "DB_PATH", path)
    monkeypatch.setattr(oauth, "_schema_ready", False)
    accounts.init_accounts_db()
    subs.init_subscriptions_db()
    oauth.init_oauth_db()
    yield oauth
    monkeypatch.setattr(accounts, "_schema_ready", False)
    monkeypatch.setattr(subs, "_schema_ready", False)
    monkeypatch.setattr(oauth, "_schema_ready", False)


def test_providers_require_credentials(monkeypatch):
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    assert oauth.get_provider("google") is None
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsecret")
    provider = oauth.get_provider("google")
    assert provider and provider["client_id"] == "gid"
    providers = oauth.enabled_providers()
    assert any(item["id"] == "google" for item in providers)


def test_authorize_url(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsecret")
    provider = oauth.get_provider("google")
    url = oauth.authorize_url(
        provider,
        "http://localhost:8000/api/auth/oauth/google/callback",
        "state123",
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["gid"]
    assert query["state"] == ["state123"]
    assert query["redirect_uri"] == [
        "http://localhost:8000/api/auth/oauth/google/callback"
    ]
    assert query["response_type"] == ["code"]


def test_facebook_provider(monkeypatch):
    monkeypatch.setenv("FACEBOOK_CLIENT_ID", "fb-id")
    monkeypatch.setenv("FACEBOOK_CLIENT_SECRET", "fb-secret")
    provider = oauth.get_provider("facebook")
    assert provider and provider["name"] == "Facebook"
    url = oauth.authorize_url(
        provider,
        "http://localhost:8000/api/auth/oauth/facebook/callback",
        "fb-state",
    )
    parsed = urlparse(url)
    assert "facebook.com" in parsed.netloc
    assert "client_id=fb-id" in url


def test_state_is_one_time(oauth_db):
    state = oauth.create_state("google", "/app", "TS-TEST")
    data = oauth.consume_state(state)
    assert data["provider"] == "google"
    assert data["next_url"] == "/app"
    assert data["subscription_key"] == "TS-TEST"
    assert oauth.consume_state(state) is None


def test_oauth_user_links_verified_email(oauth_db):
    existing = accounts.create_user("user@example.com", "strongpass1", "User")
    user = accounts.find_or_create_oauth_user(
        "google", "google-sub-1", "user@example.com", "Google User", True
    )
    assert user["id"] == existing["id"]
    assert accounts.get_user_by_oauth("google", "google-sub-1")["id"] == existing["id"]


def test_oauth_user_without_email(oauth_db):
    user = accounts.find_or_create_oauth_user(
        "vk", "12345", "", "VK User", False
    )
    assert user["email"].endswith("@oauth.local")
    assert accounts.get_user_by_oauth("vk", "12345")["id"] == user["id"]


def test_oauth_unverified_email_does_not_take_over_account(oauth_db):
    existing = accounts.create_user("victim@example.com", "strongpass1")
    user = accounts.find_or_create_oauth_user(
        "vk", "bad-sub", "victim@example.com", "Attacker", False
    )
    assert user["id"] != existing["id"]
    assert user["email"].endswith("@oauth.local")


def test_oauth_identity_is_stable(oauth_db):
    first = accounts.find_or_create_oauth_user(
        "yandex", "ya-1", "ya@example.com", "Ya", True
    )
    second = accounts.find_or_create_oauth_user(
        "yandex", "ya-1", "ya@example.com", "Ya Again", True
    )
    assert first["id"] == second["id"]
