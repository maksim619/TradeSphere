# ═══════════════════════════════════════════════════════════════
# TradeSphere — сетевые тесты (нужен доступ к биржам)
# ═══════════════════════════════════════════════════════════════

import asyncio

import pytest

from api.exchange import fetch_candles_for_analysis, fetch_candles_for_platform, fetch_ohlcv_exchange

pytestmark = pytest.mark.network


def _run(coro):
    return asyncio.run(coro)


class TestMultiExchange:
    def test_binance_candles(self):
        candles = _run(fetch_ohlcv_exchange("btc", "5m", 60, "binance"))
        assert len(candles) >= 30
        times = [c["time"] for c in candles]
        assert times == sorted(times), "свечи должны быть по возрастанию"
        assert candles[-1]["close"] > 0

    def test_bybit_candles(self):
        candles = _run(fetch_ohlcv_exchange("btc", "5m", 60, "bybit"))
        assert len(candles) >= 30
        times = [c["time"] for c in candles]
        assert times == sorted(times), "Bybit: свечи должны быть отсортированы"
        for key in ("open", "high", "low", "close", "volume"):
            assert isinstance(candles[-1][key], float)

    def test_okx_candles(self):
        candles = _run(fetch_ohlcv_exchange("btc", "5m", 60, "okx"))
        assert len(candles) >= 30
        times = [c["time"] for c in candles]
        assert times == sorted(times), "OKX: свечи должны быть отсортированы"

    def test_cross_exchange_price_agreement(self):
        """Цены трёх бирж не должны расходиться более чем на 2%."""
        results = {}
        for ex in ("binance", "bybit", "okx"):
            candles = _run(fetch_ohlcv_exchange("btc", "1m", 5, ex))
            assert candles, ex
            results[ex] = candles[-1]["close"]
        prices = list(results.values())
        spread = (max(prices) - min(prices)) / min(prices)
        assert spread < 0.02, f"расхождение {spread:.2%}: {results}"

    def test_unknown_exchange_falls_back(self):
        candles = _run(fetch_ohlcv_exchange("btc", "5m", 30, "kraken"))
        assert len(candles) >= 30  # фоллбэк на Binance


class TestPlatformCandles:
    def test_seconds_timeframe_maps_to_minutes(self):
        # Pocket Option и т.п. имеют секундные ТФ — публичные биржи нет
        candles = _run(fetch_candles_for_platform("btc", "5s", "binance"))
        assert len(candles) >= 5

    def test_default_tf(self):
        candles = _run(fetch_candles_for_analysis("eth", "auto"))
        assert len(candles) >= 30

    def test_4h_interval_each_exchange(self):
        for ex in ("binance", "bybit", "okx"):
            candles = _run(fetch_ohlcv_exchange("eth", "4h", 40, ex))
            assert len(candles) >= 30, ex

    def test_invalid_symbol_returns_empty_or_fallback(self):
        candles = _run(fetch_ohlcv_exchange("qqqqzzz", "5m", 10, "okx"))
        assert isinstance(candles, list)


class TestExchangePrices:
    def test_prices_from_multiple_exchanges(self):
        from api.exchange import fetch_exchange_prices
        prices = _run(fetch_exchange_prices("btc"))
        assert len(prices) >= 3, f"меньше 3 бирж ответили: {prices}"
        for p in prices.values():
            assert p > 0

    def test_prices_agree_within_two_percent(self):
        from api.exchange import fetch_exchange_prices
        prices = _run(fetch_exchange_prices("btc"))
        vals = list(prices.values())
        spread = (max(vals) - min(vals)) / min(vals)
        assert spread < 0.02, f"цены разошлись на {spread:.2%}: {prices}"

    def test_prices_eth(self):
        from api.exchange import fetch_exchange_prices
        prices = _run(fetch_exchange_prices("eth"))
        assert len(prices) >= 3

    def test_perp_prices_exist_and_match_terminals(self):
        """Перпетуал (USDT-контракты) — что видит трейдер в терминале."""
        from api.exchange import fetch_exchange_prices
        perp = _run(fetch_exchange_prices("btc", market="perp"))
        assert len(perp) >= 2, f"меньше 2 бирж с перпетуалом: {perp}"
        for p in perp.values():
            assert p > 0

    def test_perp_close_to_spot(self):
        """Перпетуал отличается от спота не более чем на 2% (basis)."""
        from api.exchange import fetch_exchange_prices
        spot = _run(fetch_exchange_prices("btc", market="spot"))
        perp = _run(fetch_exchange_prices("btc", market="perp"))
        assert spot and perp
        for ex, p in perp.items():
            if ex in spot:
                delta = abs(p - spot[ex]) / spot[ex]
                assert delta < 0.02, f"{ex}: перпетуал {p} vs спот {spot[ex]} = {delta:.2%}"
