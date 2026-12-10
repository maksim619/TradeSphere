# ═══════════════════════════════════════════════════════════════
# TradeSphere — тесты Telegram-лаунчера (запуск и открытие в телефоне)
# ═══════════════════════════════════════════════════════════════

import pytest

import telegram_bot
from telegram_bot import (
    PLANS, RISK_TEXT, _app_tab_url, _format_chart, _format_signal,
    _main_menu_kb, _risk_kb, _tab_button, card_buttons, card_text,
    extract_ssh_url, format_market_digest, is_public_url, pick_url,
    resolve_app_url, web_command,
)


class TestExtractSshUrl:
    def test_real_linerun_output(self):
        line = ("ea9e618a33a7f0.lhr.life tunneled with tls termination, "
                "https://ea9e618a33a7f0.lhr.life")
        assert extract_ssh_url(line) == "https://ea9e618a33a7f0.lhr.life"

    def test_serveo_output(self):
        line = ("\x1b[32mForwarding HTTP traffic from "
                "https://48c949f9bac6e7ce-178-121-152-234.serveousercontent.com")
        assert extract_ssh_url(line) == \
            "https://48c949f9bac6e7ce-178-121-152-234.serveousercontent.com"

    def test_bytes_input(self):
        assert extract_ssh_url(b"see https://abc.def.localhost.run for docs") \
            == "https://abc.def.localhost.run"

    def test_no_url(self):
        assert extract_ssh_url("Welcome to localhost.run!") is None
        assert extract_ssh_url("") is None


class TestPickUrl:
    def test_env_wins(self):
        assert pick_url("https://my.site", "https://tun.trycloudflare.com") \
            == ("https://my.site", "env")

    def test_tunnel_over_local(self):
        assert pick_url("", "https://tun.trycloudflare.com") \
            == ("https://tun.trycloudflare.com", "tunnel")

    def test_local_fallback(self):
        assert pick_url("", None, "8000") == ("http://127.0.0.1:8000", "local")

    def test_env_whitespace(self):
        url, mode = pick_url("  https://x.test ", None)
        assert (url, mode) == ("https://x.test", "env")


class TestIsPublicUrl:
    def test_public_urls(self):
        for url in ("https://abc.trycloudflare.com", "http://my.server.com",
                    "https://1.2.3.4:9000"):
            assert is_public_url(url), url

    def test_local_urls_not_public(self):
        for url in ("http://localhost:8000", "http://127.0.0.1:8000",
                    "http://[::1]:8000", "http://0.0.0.0:8000"):
            assert not is_public_url(url), url


class TestResolveAppUrl:
    def test_default_local(self):
        assert resolve_app_url("", "8000") == "http://127.0.0.1:8000"

    def test_configured_wins(self):
        assert resolve_app_url("https://abc.trycloudflare.com", "8000") \
            == "https://abc.trycloudflare.com"


class TestCardText:
    def test_running_tunnel_says_phone(self):
        text = card_text(True, "https://tun.lhr.life", "tunnel")
        assert "🟢" in text
        assert "телефоне" in text
        assert "https://tun.lhr.life" in text
        assert "предупреждение" not in text  # lhr.life — без warning-страницы

    def test_serveo_card_warns_about_interstitial(self):
        text = card_text(True,
                         "https://x-1-2-3-4.serveousercontent.com", "tunnel")
        assert "предупреждение" in text
        assert "Перейти на сайт" in text

    def test_running_local_warns(self):
        text = card_text(True, "http://127.0.0.1:8000", "local")
        assert "🟢" in text
        assert "туннель" in text.lower() and "VPN" in text
        assert "APP_URL" in text

    def test_stopped(self):
        text = card_text(False, "http://127.0.0.1:8000", "local")
        assert "🔴" in text and "ЗАПУСТИТЬ" in text


class TestOnboarding:
    def test_risk_warning_mentions_key_risks(self):
        text = RISK_TEXT.lower()
        assert "риск" in text
        assert "потери" in text
        assert "не инвестиционная рекомендация" in text
        assert "18+" in text
        assert "1–2%" in text

    def test_risk_buttons(self):
        labels = [b.text for row in _risk_kb().inline_keyboard for b in row]
        assert any("принимаю" in t.lower() for t in labels)
        assert any("дисклеймер" in t.lower() for t in labels)

    def test_main_menu_has_four_sections(self):
        labels = [b.text.lower() for row in _main_menu_kb().inline_keyboard for b in row]
        assert any("подписка" in t for t in labels)
        assert any("кабинет" in t for t in labels)
        assert any("приложение" in t for t in labels)
        assert any("помощь" in t for t in labels)


class TestSubscriptionPlans:
    def test_plans_present(self):
        assert set(PLANS) == {"free", "pro", "premium"}
        assert PLANS["pro"]["price"] == "990 ₽/мес"
        assert PLANS["premium"]["price"] == "2 490 ₽/мес"
        assert PLANS["free"]["features"]

    def test_paid_plans_have_features(self):
        assert len(PLANS["pro"]["features"]) >= 5
        assert len(PLANS["premium"]["features"]) >= 5

    def test_plans_do_not_mention_provider(self):
        all_features = " ".join(
            feature
            for plan in PLANS.values()
            for feature in plan["features"]
        ).lower()
        assert "deepseek" not in all_features
        assert "openrouter" not in all_features

    def test_program_button_opens_webapp_directly(self):
        kb = _main_menu_kb("https://x.test")
        buttons = [b for row in kb.inline_keyboard for b in row]
        program = next(b for b in buttons if "Приложение" in b.text)
        assert program.web_app is not None
        assert program.web_app.url == "https://x.test?tab=chart"


class TestMarketDigest:
    def test_format_contains_all_markets(self):
        text = format_market_digest({
            "crypto": [{"ticker": "BTC", "price": 65000,
                        "change_24h": 2.1, "change_7d": -1.2, "potential": 4.5}],
            "stocks": [{"ticker": "AAPL", "price": 200,
                        "change_24h": 0.5, "change_7d": 1.1, "potential": 2.0}],
            "commodities": [{"ticker": "GC=F", "price": 2400,
                             "change_24h": -0.3, "change_7d": 2.0, "potential": 1.5}],
            "forex": [{"ticker": "EURUSD=X", "price": 1.08,
                       "change_24h": 0.1, "change_7d": -0.2, "potential": 0.6}],
            "news": ["рынок растёт"],
        })
        assert "КРИПТА" in text
        assert "АКЦИИ" in text
        assert "СЫРЬЁ" in text
        assert "ВАЛЮТЫ" in text
        assert "BTC" in text and "AAPL" in text
        assert "потенциал" in text.lower()
        assert "рынок растёт" in text

    def test_market_is_pro_feature(self):
        pro = " ".join(PLANS["pro"]["features"]).lower()
        premium = " ".join(PLANS["premium"]["features"]).lower()
        free = " ".join(PLANS["free"]["features"]).lower()
        assert "рыночные новости" in pro
        assert "рыночные новости" in premium
        assert "рыночные новости" not in free


class TestBotPerks:
    def test_tab_url(self):
        assert _app_tab_url("https://x.test", "signals") == "https://x.test?tab=signals"
        assert _app_tab_url("https://x.test/?a=1", "signals") == "https://x.test/?a=1&tab=signals"

    def test_tab_button_webapp_for_https(self):
        button = _tab_button("Сигналы", "https://x.test", "signals")
        assert button.web_app.url == "https://x.test?tab=signals"

    def test_tab_button_callback_for_local(self):
        button = _tab_button("Сигналы", "http://127.0.0.1:8000", "signals")
        assert button.callback_data == "open"

    def test_quick_tabs_present(self):
        kb = card_buttons(True, "https://x.test", "tunnel")
        urls = [
            b.web_app.url
            for row in kb.inline_keyboard for b in row if b.web_app
        ]
        assert any("tab=signals" in url for url in urls)
        assert any("tab=settings" in url for url in urls)

    def test_format_signal(self):
        text = _format_signal({
            "signal": True, "direction": "BUY", "pair": "BTC/USDT",
            "timeframe": "1h", "confidence": 72, "entry_price": 100,
            "stop_loss": 98, "take_profit_1": 104, "risk_reward": "1:2",
            "reasoning": "Тренд вверх",
        })
        assert "BTC/USDT" in text
        assert "BUY" in text
        assert "1:2" in text

    def test_format_chart(self):
        text = _format_chart({
            "decision": "WAIT", "asset": "ETH/USDT", "timeframe": "15m",
            "confidence": 40, "reasoning": "Нет сетапа",
        })
        assert "ETH/USDT" in text
        assert "WAIT" in text


class TestCardButtons:
    def test_public_url_button_opens_in_phone(self):
        kb = card_buttons(True, "https://tun.trycloudflare.com", "tunnel")
        first = kb.inline_keyboard[0][0]
        assert first.url is None
        assert first.web_app.url == "https://tun.trycloudflare.com"
        assert "ОТКРЫТЬ" in first.text

    def test_http_public_uses_url_button(self):
        kb = card_buttons(True, "http://my.server.com", "tunnel")
        first = kb.inline_keyboard[0][0]
        assert first.web_app is None
        assert first.url == "http://my.server.com"

    def test_local_uses_open_callback(self):
        kb = card_buttons(True, "http://127.0.0.1:8000", "local")
        first = kb.inline_keyboard[0][0]
        assert first.callback_data == "open"
        assert first.url is None

    def test_stopped_has_launch_callback(self):
        kb = card_buttons(False, "http://127.0.0.1:8000", "local")
        first = kb.inline_keyboard[0][0]
        assert first.callback_data == "go"

    def test_refresh_always_present(self):
        for running in (True, False):
            rows = card_buttons(running, "https://tun.trycloudflare.com", "tunnel") \
                .inline_keyboard
            datas = [b.callback_data for row in rows for b in row if b.callback_data]
            assert "refresh" in datas


class TestWebCommand:
    def test_points_to_web_app(self):
        cmd = web_command()
        assert len(cmd) == 2
        assert cmd[1].endswith("web_app.py")

    def test_python_interpreter(self):
        assert "python" in web_command()[0].lower()


class TestLaunchFlow:
    def test_check_program_ok(self, monkeypatch):
        class FakeResp:
            status_code = 200

            def json(self):
                return {"status": "ok"}

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url):
                return FakeResp()

        monkeypatch.setattr(telegram_bot.httpx, "AsyncClient", FakeClient)
        import asyncio
        assert asyncio.run(telegram_bot.check_program()) is True

    def test_check_program_down(self, monkeypatch):
        import httpx as real_httpx

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url):
                raise real_httpx.ConnectError("refused")

        monkeypatch.setattr(telegram_bot.httpx, "AsyncClient", FakeClient)
        import asyncio
        assert asyncio.run(telegram_bot.check_program()) is False

    def test_handlers_registered(self):
        from telegram.ext import Application
        app = Application.builder().token("123456:TEST-TOKEN-NOT-REAL").build()
        telegram_bot._register_handlers(app)
        # /start, /help, go, open, refresh, text
        assert len(app.handlers[0]) >= 6

    def test_token_not_hardcoded(self):
        import inspect
        src = inspect.getsource(telegram_bot)
        assert "AAFJ" not in src and "916040" not in src

    def test_is_enabled_bool(self):
        assert isinstance(telegram_bot.is_enabled(), bool)

    def test_tunnel_cache_shape(self):
        assert "url" in telegram_bot._tunnel
        assert "busy" in telegram_bot._tunnel


class TestChatIdPersistence:
    def test_roundtrip(self, monkeypatch, tmp_path):
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        assert telegram_bot.load_chat_id() is None
        telegram_bot.save_chat_id(123456789)
        assert telegram_bot.load_chat_id() == 123456789
        telegram_bot.save_chat_id(987654321)  # перезапись
        assert telegram_bot.load_chat_id() == 987654321

    def test_corrupt_file(self, monkeypatch, tmp_path):
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        (tmp_path / "tg_chat.id").write_text("не число", encoding="utf-8")
        assert telegram_bot.load_chat_id() is None

    def test_file_ignored_by_git(self):
        from pathlib import Path
        ignore = Path(".gitignore").read_text(encoding="utf-8")
        assert "tg_chat.id" in ignore
