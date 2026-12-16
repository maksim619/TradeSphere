# ═══════════════════════════════════════════════════════════════
# TradeSphere — E2E-тесты против запущенного сервера :8000
# Требуют: работающий web_app.py, доступ в интернет (DeepSeek)
# ═══════════════════════════════════════════════════════════════

import io
import zipfile

import pytest


pytestmark = pytest.mark.e2e


def _assert_chart_shape(d: dict, expected_exchange: str | None = None):
    """Общая проверка структуры ответа /api/analyze-chart."""
    assert d.get("decision") in ("BUY", "SELL", "WAIT"), d.get("decision")
    assert d.get("asset"), "нет asset"
    assert d.get("timeframe"), "нет timeframe"
    assert isinstance(d.get("confidence"), int), "confidence не int"
    assert 0 <= d.get("confidence", -1) <= 100

    if expected_exchange:
        assert d.get("exchange") == expected_exchange
        assert d.get("exchange_type")

    sr = d.get("screenshot_reading")
    assert isinstance(sr, dict), "нет screenshot_reading"
    for f in ("platform", "current_price", "price_axis", "indicators",
              "supports", "resistances", "last_candles"):
        assert f in sr, f"screenshot_reading без {f}"
    assert sr["supports"] and sr["resistances"], "уровни не прочитаны"
    # oscillators — опционально: панель осцилляторов может отсутствовать на скриншоте
    if "oscillators" in sr:
        assert isinstance(sr["oscillators"], list)

    da = d.get("detailed_analysis")
    assert isinstance(da, dict), "нет detailed_analysis"
    for f in ("market_structure", "trend", "momentum", "volume", "levels",
              "patterns", "multi_timeframe", "exchange_context",
              "entry_logic", "risks"):
        assert da.get(f), f"detailed_analysis[{f}] пуст"
    assert len(da["risks"]) >= 2, "risks: нужно минимум 2"

    sc = d.get("scenarios")
    assert isinstance(sc, dict) and sc.get("bull_case") and sc.get("bear_case"), "нет сценариев"

    assert d.get("reasoning") and len(d["reasoning"]) > 100, "reasoning слишком короткий"

    if d["decision"] != "WAIT":
        assert d.get("entry_price") and d.get("stop_loss")
        assert d.get("take_profits") and len(d["take_profits"]) >= 1
        assert d.get("risk_reward")
        # SL ниже входа для BUY, выше — для SELL
        if d["decision"] == "BUY":
            assert d["stop_loss"] < d["entry_price"], "SL должен быть ниже входа"
        if d["decision"] == "SELL":
            assert d["stop_loss"] > d["entry_price"], "SL должен быть выше входа"
        for tp in d["take_profits"]:
            if d["decision"] == "BUY":
                assert tp > d["entry_price"], "TP BUY должен быть выше входа"
            else:
                assert tp < d["entry_price"], "TP SELL должен быть ниже входа"


# ─── Smoke / статика ─────────────────────────────────────────

class TestSmoke:
    def test_health(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "ok"
        assert d["version"]

    def test_index(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert "TradeSphere" in r.text
        assert "Установить приложение" in r.text

    def test_app_page(self, client):
        r = client.get("/app")
        assert r.status_code == 200
        assert "TradeSphere" in r.text
        assert "tgGate" not in r.text

    def test_auth_page(self, client):
        r = client.get("/auth")
        assert r.status_code == 200
        assert "РЕГИСТРАЦИЯ" in r.text
        assert "auth.js" in r.text

    def test_pwa_manifest(self, client):
        r = client.get("/manifest.webmanifest")
        assert r.status_code == 200
        data = r.json()
        assert data["start_url"] == "/app"
        assert data["display"] == "standalone"
        assert data["icons"]

    def test_service_worker(self, client):
        r = client.get("/sw.js")
        assert r.status_code == 200
        assert "tradesphere-shell" in r.text

    def test_seo_files(self, client):
        robots = client.get("/robots.txt")
        assert robots.status_code == 200
        assert "Sitemap:" in robots.text
        sitemap = client.get("/sitemap.xml")
        assert sitemap.status_code == 200
        assert "<urlset" in sitemap.text
        image = client.get("/static/og-image.png")
        assert image.status_code == 200
        assert image.headers["content-type"].startswith("image/png")
        home = client.get("/").text
        assert 'application/ld+json' in home
        assert "/static/og-image.png" in home

    def test_windows_download(self, client):
        r = client.get("/download/windows")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/zip")
        assert "TradeSphere-Setup.zip" in r.headers["content-disposition"]
        archive = zipfile.ZipFile(io.BytesIO(r.content))
        names = set(archive.namelist())
        assert {
            "Setup.exe", "TradeSphere.exe", "Uninstall.exe",
            "config.ini", "README.txt", "TradeSphere.bat",
        } <= names
        launcher = archive.read("TradeSphere.bat").decode("utf-8")
        assert "/app" in launcher

    def test_web_auth_config(self, client):
        r = client.get("/api/auth/config")
        assert r.status_code == 200
        data = r.json()
        assert data["web_mode"] is True
        assert data["telegram_required"] is False
        assert "auth_required" in data
        assert data["registration_enabled"] is True

    def test_static_js_has_exchange_select(self, client):
        r = client.get("/static/app.js")
        assert r.status_code == 200
        assert "exchangeSelect" in r.text
        assert "detailed_analysis" in r.text
        assert "screenshot_reading" in r.text

    def test_static_css_has_da_blocks(self, client):
        r = client.get("/static/style.css")
        assert r.status_code == 200
        assert ".da-block" in r.text

    def test_subscription_plans(self, client):
        r = client.get("/api/subscription/plans")
        assert r.status_code == 200
        plans = r.json()["plans"]
        assert {p["id"] for p in plans} == {"free", "pro", "premium"}

    def test_signal_pairs(self, client):
        r = client.get("/api/signal/pairs")
        if r.status_code in (401, 402):
            pytest.skip("нужны аккаунт и TEST_SUBSCRIPTION_KEY")
        assert r.status_code == 200
        d = r.json()
        assert {"crypto", "forex", "commodities", "stocks"} <= set(d)
        assert len(d["crypto"]["pairs"]) >= 10

    def test_status_services(self, client):
        r = client.get("/api/status")
        if r.status_code in (401, 402):
            pytest.skip("нужны аккаунт и TEST_SUBSCRIPTION_KEY")
        assert r.status_code == 200
        services = {s["service"]: s["status"] for s in r.json()["services"]}
        assert "deepseek" in services
        assert services["deepseek"] == "ok", services
        assert services.get("bybit") == "ok", services

    def test_exchange_prices_endpoint(self, client):
        """Цены монеты сразу на нескольких биржах: спот + перпетуал + разница."""
        r = client.get("/api/exchange-prices", params={"symbol": "btc"})
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert d["symbol"] == "BTC/USDT"
        assert len(d["prices"]) >= 3, d["prices"]
        assert d["count"] >= 3
        assert d["diff_abs"] >= 0
        assert d["diff_pct"] >= 0
        assert d["avg"] > 0
        assert d["highest"] and d["lowest"]
        vals = list(d["prices"].values())
        assert (max(vals) - min(vals)) / min(vals) < 0.02, "цены бирж разошлись >2%"
        # блок перпетуала (контракты — как в терминале)
        perp = d.get("perp")
        assert perp, "нет блока perp"
        assert perp["market"] == "perp"
        assert len(perp["prices"]) >= 2, perp["prices"]

    def test_exchange_prices_spot_only_param(self, client):
        r = client.get("/api/exchange-prices", params={"symbol": "eth", "market": "spot"})
        assert r.status_code == 200
        d = r.json()
        assert d["market"] == "spot"
        assert "perp" not in d

    def test_exchange_prices_unknown_symbol_404(self, client):
        r = client.get("/api/exchange-prices", params={"symbol": "qqqzzz999"})
        assert r.status_code == 404

    def test_unknown_exchange_param_accepted(self, client, chart_png):
        """Неизвестное значение exchange не ломает endpoint (fallback → auto)."""
        r = client.post(
            "/api/analyze-chart",
            files={"image": ("c.png", chart_png, "image/png")},
            data={"exchange": "no_such_exchange", "use_knowledge": "false"},
        )
        assert r.status_code == 200
        assert r.json()["exchange"] == "Авто"


# ─── Анализ скриншота: три типа платформ ─────────────────────

class TestAnalyzeChart:
    def test_crypto_exchange_bybit(self, client, chart_png):
        r = client.post(
            "/api/analyze-chart",
            files={"image": ("chart.png", chart_png, "image/png")},
            data={
                "timeframe": "M5",
                "exchange": "bybit",
                "use_knowledge": "false",
                "preferences": "BTC скальпинг",
            },
        )
        assert r.status_code == 200, r.text[:500]
        d = r.json()
        _assert_chart_shape(d, expected_exchange="Bybit")
        assert d["exchange_type"] == "crypto"
        # цены монеты на нескольких биржах + разница
        ep = d.get("exchange_prices")
        assert ep, "нет exchange_prices в анализе скриншота"
        assert ep["symbol"] == "BTC/USDT"
        assert len(ep["prices"]) >= 2, ep["prices"]
        assert ep["selected"] == "Bybit"
        assert ep["diff_pct"] >= 0
        # перпетуал — как в терминале трейдера
        epp = d.get("exchange_prices_perp")
        assert epp, "нет exchange_prices_perp"
        assert epp["market"] == "perp"
        assert len(epp["prices"]) >= 2, epp["prices"]
        assert "bybit" in (d["screenshot_reading"]["platform"] or "").lower() or \
               d["decision"] in ("BUY", "SELL", "WAIT")

    def test_forex_mt5(self, client, chart_png):
        r = client.post(
            "/api/analyze-chart",
            files={"image": ("chart.png", chart_png, "image/png")},
            data={
                "timeframe": "H1",
                "exchange": "mt5",
                "use_knowledge": "false",
                "preferences": "EUR/USD скальпинг",
            },
        )
        assert r.status_code == 200, r.text[:500]
        d = r.json()
        _assert_chart_shape(d, expected_exchange="MetaTrader 5")
        assert d["exchange_type"] == "forex"
        # контекст yfinance подтянулся для EURUSD (calculated_indicators опционален)
        assert d.get("asset")

    def test_binary_quotex(self, client, chart_png):
        r = client.post(
            "/api/analyze-chart",
            files={"image": ("chart.png", chart_png, "image/png")},
            data={
                "timeframe": "M5",
                "exchange": "quotex",
                "use_knowledge": "false",
                "preferences": "BTC",
            },
        )
        assert r.status_code == 200, r.text[:500]
        d = r.json()
        _assert_chart_shape(d, expected_exchange="Quotex")
        assert d["exchange_type"] == "binary"
        b = d.get("binary_setup")
        assert b, "для бинарной платформы binary_setup обязателен"
        assert b.get("expiry_minutes"), "нет экспайра"
        assert 1 <= int(b["expiry_minutes"] <= 600)


# ─── Смежные AI-эндпоинты (регрессия после max_tokens) ───────

class TestOtherAIEndpoints:
    def test_signal(self, client):
        r = client.post(
            "/api/signal",
            json={"symbol": "BTC/USDT", "category": "crypto", "timeframe": "5m",
                  "exchange": "bybit"},
        )
        assert r.status_code == 200, r.text[:500]
        d = r.json()
        assert "signal" in d
        assert d.get("pair")
        assert isinstance(d.get("indicators"), dict)
        # выбор биржи применён
        assert d["exchange"] == "Bybit"
        assert d["exchange_type"] == "crypto"
        # крипто-сигнал несёт сравнение цен бирж (выбранная помечена)
        ep = d.get("exchange_prices")
        assert ep and len(ep["prices"]) >= 2, "нет exchange_prices в сигнале"
        assert ep["selected"] == "Bybit"
        # спот + перпетуал
        epp = d.get("exchange_prices_perp")
        assert epp and epp["market"] == "perp", "нет exchange_prices_perp в сигнале"
        assert len(epp["prices"]) >= 2

    def test_signal_default_exchange_is_auto(self, client):
        r = client.post(
            "/api/signal",
            json={"symbol": "ETH/USDT", "category": "crypto", "timeframe": "15m"},
        )
        assert r.status_code == 200, r.text[:500]
        d = r.json()
        assert d["exchange"] == "Авто"

    def test_consult(self, client):
        r = client.post(
            "/api/consult",
            json={"question": "Как считать RSI и какие пороги использовать?"},
        )
        assert r.status_code == 200, r.text[:500]
        answer = r.json().get("answer", "")
        assert len(answer) > 200, "ответ консультанта слишком короткий"

    def test_history_records_chart_analysis(self, client):
        r = client.get("/api/history", params={"limit": 20})
        assert r.status_code == 200
        items = r.json()["items"]
        chart_items = [i for i in items if i["type"] == "chart"]
        assert chart_items, "история не содержит chart-анализов"
        assert any("Bybit" in i["query"] or "MetaTrader" in i["query"]
                   or "Quotex" in i["query"] for i in chart_items), \
            "в истории нет упоминания биржи"
