# ═══════════════════════════════════════════════════════════════
# TradeSphere — тесты выбора бирж
# ═══════════════════════════════════════════════════════════════

import pytest

import settings_store


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_store, "DB_PATH", str(tmp_path / "settings.db"))
    for name in ("ENABLED_EXCHANGES",):
        monkeypatch.delenv(name, raising=False)
    settings_store._reset_for_tests()
    settings_store.init_settings_db()
    yield settings_store
    settings_store._reset_for_tests()


def test_default_all_exchanges(store):
    assert store.get_enabled_exchanges() == list(store.AVAILABLE_EXCHANGES)


def test_save_and_load_subset(store):
    enabled = store.set_enabled_exchanges(["binance", "okx", "bybit"])
    assert enabled == ["binance", "bybit", "okx"]
    assert store.get_enabled_exchanges() == ["binance", "bybit", "okx"]


def test_unknown_exchange_rejected(store):
    with pytest.raises(ValueError):
        store.set_enabled_exchanges(["binance", "unknown"])


def test_empty_selection_rejected(store):
    with pytest.raises(ValueError):
        store.set_enabled_exchanges([])


def test_duplicates_removed(store):
    assert store.set_enabled_exchanges(["gate", "gate", "htx"]) == ["gate", "htx"]


def test_env_fallback(store, monkeypatch):
    monkeypatch.setenv("ENABLED_EXCHANGES", "binance, kucoin")
    assert store.get_enabled_exchanges() == ["binance", "kucoin"]


def test_saved_value_beats_env(store, monkeypatch):
    monkeypatch.setenv("ENABLED_EXCHANGES", "binance")
    store.set_enabled_exchanges(["okx"])
    assert store.get_enabled_exchanges() == ["okx"]


def test_exchange_state_labels(store):
    store.set_enabled_exchanges(["binance", "gate"])
    state = store.exchange_state({"binance": "Binance", "gate": "Gate.io"})
    assert state["enabled"] == ["binance", "gate"]
    by_id = {row["id"]: row for row in state["exchanges"]}
    assert by_id["binance"]["enabled"] is True
    assert by_id["okx"]["enabled"] is False
    assert by_id["gate"]["label"] == "Gate.io"


def test_generic_setting_roundtrip(store):
    store.set_setting("custom_key", "value")
    assert store.get_setting("custom_key") == "value"
    store.set_setting("custom_key", "")
    assert store.get_setting("custom_key") is None
