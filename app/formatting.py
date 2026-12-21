# ═══════════════════════════════════════════════════════════════
# TradeSphere — форматирование результатов для настольного UI
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations


_HEADING_PREFIXES = (
    "ЧТЕНИЕ СКРИНШОТА", "ДЕТАЛЬНЫЙ АНАЛИЗ", "СЦЕНАРИИ", "РАСЧИТАННЫЕ ИНДИКАТОРЫ",
    "ОБОСНОВАНИЕ", "ИНДИКАТОРЫ", "БИНАРНЫЕ ОПЦИОНЫ", "ИСТОЧНИКИ",
    "СРАВНЕНИЕ ЦЕН", "ЦЕНЫ НА БИРЖАХ", "ПРОГНОЗ", "СПОТ", "ПЕРПЕТУАЛ",
    "РИСКИ", "СИГНАЛ:", "РЕШЕНИЕ:",
    "SCREENSHOT READING", "DETAILED ANALYSIS", "SCENARIOS", "CALCULATED INDICATORS",
    "REASONING", "INDICATORS", "BINARY OPTIONS", "SOURCES", "PRICE COMPARISON",
    "EXCHANGE PRICES", "FORECAST", "SPOT", "PERPETUAL", "RISKS", "SIGNAL:", "DECISION:",
)


def line_highlight_tags(line: str) -> tuple[str, ...]:
    """Возвращает теги неоновой подсветки строки результата для UI."""
    s = (line or "").strip()
    if not s:
        return ()
    low = s.lower()

    if s.startswith("⚠") or s.startswith("ОШИБКА") or s.startswith("ERROR"):
        return ("red",) if s.startswith(("ОШИБКА", "ERROR")) else ("yellow",)

    if s.startswith(("РЕШЕНИЕ:", "СИГНАЛ:", "DECISION:", "SIGNAL:")):
        upper = s.upper()
        if any(k in upper for k in ("ПОКУПКА", "BUY")):
            return ("neon",)
        if any(k in upper for k in ("ПРОДАЖА", "SELL")):
            return ("red",)
        return ("yellow",)

    if s.startswith(("── ", "═══ ")) or any(
        s.upper().startswith(h) for h in _HEADING_PREFIXES
    ):
        return ("neon",)

    if s.startswith("#") and len(s) > 1 and s[1].isdigit():
        return ("neon",)

    if any(k in low for k in (
        "стоп-лосс", "stop-loss", "stop loss", "stop_loss", "риски", "риск:", "risks", "risk:",
        "отмена", "invalidation", "медвежий", "bear case", "bear_case", "sell", "продажа",
        "макс", "max", "убыток", "loss",
    )):
        return ("red",)

    if any(k in low for k in (
        "тейк-профит", "take-profit", "take profit", "take_profit", "прибыль", "profit",
        "покупка", "buy", "бычий", "bull case", "bull_case", "мин", "min", "рост", "growth",
        "вход:", "entry:",
    )):
        return ("neon",)

    if any(k in low for k in (
        "уверенность", "confidence", "r/r", "конфлюэнс", "confluence", "разница", "spread",
        "норма", "norm", "риск", "risk", "длительность", "duration", "экспайр", "expiry",
        "выплата", "payout", "otc",
    )):
        return ("yellow",)

    return ()


def _num(value, digits: int = 6) -> str:
    if value is None or value == "":
        return "—"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num == 0:
        return "0"
    if abs(num) >= 1000:
        return f"{num:,.2f}".replace(",", " ")
    if abs(num) >= 1:
        return f"{num:.4f}".rstrip("0").rstrip(".")
    text = f"{num:.{digits}f}".rstrip("0").rstrip(".")
    return text or "0"


def _pair_lines(data: dict) -> list[str]:
    if not data:
        return []
    lines = [
        f"Цена: {_num(data.get('current_price', data.get('price')))}",
    ]
    for label, key in (
        ("Неделя", "week_growth_percent"),
        ("Месяц", "month_growth_percent"),
        ("Год", "year_growth_percent"),
    ):
        pct = data.get(key)
        if pct is not None:
            target = data.get(key.replace("_growth_percent", "_target_price"))
            lines.append(f"{label}: +{pct}% → {_num(target)}")
    if data.get("risk_level"):
        lines.append(f"Риск: {data['risk_level']}")
    conf = data.get("probability", data.get("confidence"))
    if conf is not None:
        lines.append(f"Уверенность: {conf}%")
    return lines


def _prices_block(summary: dict | None, title: str) -> list[str]:
    if not summary or not summary.get("prices"):
        return []
    lines = [f"── {title} ──"]
    prices = sorted(summary["prices"].items(), key=lambda kv: kv[1], reverse=True)
    for name, price in prices:
        marks = []
        if name == summary.get("highest"):
            marks.append("макс")
        if name == summary.get("lowest"):
            marks.append("мин")
        if name == summary.get("selected"):
            marks.append("выбрана")
        mark = f"  [{', '.join(marks)}]" if marks else ""
        lines.append(f"  {name}: {_num(price)}{mark}")
    lines.append(
        f"  Разница: {_num(summary.get('diff_abs'))} ({summary.get('diff_pct', 0)}%)"
        f" · средняя: {_num(summary.get('avg'))}"
    )
    return lines


def format_prices_result(data: dict) -> str:
    lines = [f"СРАВНЕНИЕ ЦЕН · {data.get('symbol', '')}"]
    spot = {k: v for k, v in data.items() if k not in ("perp", "symbol")}
    if spot.get("prices"):
        lines.append("")
        lines.extend(_prices_block(spot, "СПОТ"))
    if data.get("perp") and data["perp"].get("prices"):
        lines.append("")
        lines.extend(_prices_block(data["perp"], "ПЕРПЕТУАЛ"))
    lines.append("")
    lines.append("Норма расхождения — до 0.05%. Выше — проверяйте ликвидность и сети.")
    return "\n".join(lines)


def format_analysis(data: dict) -> str:
    decision = str(data.get("decision", "WAIT")).upper()
    label = {"BUY": "ПОКУПКА", "SELL": "ПРОДАЖА"}.get(decision, "ОЖИДАНИЕ")
    lines = [f"РЕШЕНИЕ: {label} ({decision})"]
    info = []
    if data.get("asset"):
        info.append(f"Актив: {data['asset']}")
    if data.get("timeframe"):
        info.append(f"Таймфрейм: {data['timeframe']}")
    if data.get("exchange"):
        info.append(f"Биржа/платформа: {data['exchange']}")
    conf = data.get("probability", data.get("confidence"))
    if conf is not None:
        info.append(f"Уверенность: {conf}%")
    if data.get("position_size_percent"):
        info.append(f"Размер позиции: {data['position_size_percent']}% депозита")
    if data.get("trade_duration_minutes"):
        info.append(f"Длительность сделки: ~{data['trade_duration_minutes']} мин")
    lines.extend(info)

    if decision in ("BUY", "SELL"):
        lines.append("")
        lines.append(f"Вход: {_num(data.get('entry_price'))}")
        lines.append(f"Стоп-лосс: {_num(data.get('stop_loss'))}")
        tps = data.get("take_profits") or []
        lines.append("Тейк-профиты: " + (" / ".join(_num(tp) for tp in tps) if tps else "—"))
        if data.get("risk_reward"):
            lines.append(f"R/R: {data['risk_reward']}")
        if data.get("strategy_used"):
            lines.append(f"Стратегия: {data['strategy_used']}")
        if data.get("invalidation"):
            lines.append(f"Отмена сигнала: {data['invalidation']}")

    binary = data.get("binary_setup")
    if binary:
        lines.append("")
        lines.append("БИНАРНЫЕ ОПЦИОНЫ:")
        if binary.get("expiry_minutes"):
            lines.append(f"  Экспайр: {binary['expiry_minutes']} мин")
        if binary.get("payout_percent"):
            lines.append(f"  Выплата: {binary['payout_percent']}%")
        if binary.get("otc") is not None:
            lines.append(f"  OTC: {'да' if binary['otc'] else 'нет'}")
        if binary.get("note"):
            lines.append(f"  {binary['note']}")

    prices = _prices_block(data.get("exchange_prices"), "ЦЕНЫ НА БИРЖАХ · СПОТ")
    prices += _prices_block(data.get("exchange_prices_perp"), "ЦЕНЫ НА БИРЖАХ · ПЕРПЕТУАЛ")
    if prices:
        lines.append("")
        lines.extend(prices)

    sr = data.get("screenshot_reading")
    if isinstance(sr, dict):
        lines.append("")
        lines.append("ЧТЕНИЕ СКРИНШОТА:")
        for key, label_text in (
            ("platform", "Платформа"), ("ticker", "Тикер"),
            ("current_price", "Цена"), ("price_change", "Изменение"),
            ("last_candles", "Свечи"), ("volume_note", "Объём"),
        ):
            if sr.get(key) not in (None, "", []):
                lines.append(f"  {label_text}: {sr[key]}")
        if sr.get("supports"):
            lines.append("  Поддержки: " + " / ".join(map(str, sr["supports"])))
        if sr.get("resistances"):
            lines.append("  Сопротивления: " + " / ".join(map(str, sr["resistances"])))
        for ind in sr.get("indicators") or []:
            lines.append(f"  {ind.get('name', '')}: {ind.get('value', '—')} {ind.get('note', '')}".rstrip())
        for osc in sr.get("oscillators") or []:
            lines.append(f"  {osc.get('name', '')}: {osc.get('value', '—')} {osc.get('zone', '')}".rstrip())
        for pat in sr.get("patterns") or []:
            lines.append(f"  Паттерн: {pat}")

    da = data.get("detailed_analysis")
    if isinstance(da, dict):
        lines.append("")
        lines.append("ДЕТАЛЬНЫЙ АНАЛИЗ:")
        for key, label_text in (
            ("market_structure", "Структура рынка"), ("trend", "Тренд"),
            ("momentum", "Моментум"), ("volume", "Объём"), ("levels", "Уровни"),
            ("patterns", "Паттерны"), ("multi_timeframe", "Мульти-ТФ"),
            ("exchange_context", "Контекст биржи"), ("entry_logic", "Логика входа"),
        ):
            if da.get(key):
                lines.append(f"  {label_text}: {da[key]}")
        if da.get("risks"):
            lines.append("  Риски:")
            for risk in da["risks"]:
                lines.append(f"    • {risk}")

    scenarios = data.get("scenarios")
    if isinstance(scenarios, dict):
        lines.append("")
        lines.append("СЦЕНАРИИ:")
        if scenarios.get("bull_case"):
            lines.append(f"  Бычий: {scenarios['bull_case']}")
        if scenarios.get("bear_case"):
            lines.append(f"  Медвежий: {scenarios['bear_case']}")

    ci = data.get("calculated_indicators")
    if isinstance(ci, dict) and ci:
        lines.append("")
        lines.append("РАСЧИТАННЫЕ ИНДИКАТОРЫ:")
        names = (
            ("rsi", "RSI(14)"), ("stochastic_k", "Stochastic K"), ("adx", "ADX(14)"),
            ("bb_position", "BB Position, %"), ("atr", "ATR(14)"), ("ema_trend", "EMA Trend"),
            ("supertrend", "SuperTrend"), ("williams_r", "Williams %R"), ("mfi", "MFI"),
            ("cmf", "CMF"), ("psar", "PSAR"), ("ichimoku", "Ichimoku"),
            ("market_structure", "Структура"), ("vwap", "VWAP"), ("cci", "CCI(20)"),
            ("confluence", "Конфлюэнс, %"),
        )
        for key, label_text in names:
            val = ci.get(key)
            if val is not None:
                lines.append(f"  {label_text}: {val}")
        macd = ci.get("macd") or {}
        if macd.get("histogram") is not None:
            lines.append(f"  MACD hist: {macd['histogram']}")
        if ci.get("supports"):
            lines.append("  Поддержки: " + " / ".join(_num(x) for x in ci["supports"]))
        if ci.get("resistances"):
            lines.append("  Сопротивления: " + " / ".join(_num(x) for x in ci["resistances"]))
        for div in ci.get("divergences") or []:
            lines.append(f"  Дивергенция: {div}")

    if data.get("reasoning"):
        lines.append("")
        lines.append("ОБОСНОВАНИЕ:")
        lines.append(str(data["reasoning"]))
    for warning in data.get("warnings") or []:
        lines.append(f"⚠ {warning}")
    return "\n".join(lines)


def format_signal(data: dict) -> str:
    has_signal = bool(data.get("signal"))
    direction = str(data.get("direction") or "WAIT")
    lines = []
    if not has_signal:
        lines.append("СИГНАЛ: НЕ ТОРГОВАТЬ (нет достаточного конфлюэнса)")
    else:
        lines.append(f"СИГНАЛ: {direction}")
    lines.append(f"Актив: {data.get('pair', '—')} · TF: {data.get('timeframe', '—')}")
    if data.get("exchange"):
        lines.append(f"Биржа/платформа: {data['exchange']}")
    if data.get("exchanges"):
        lines.append("Источники: " + ", ".join(data["exchanges"]))
    conf = data.get("confidence")
    if conf is not None:
        lines.append(f"Уверенность: {conf}%")
    if has_signal:
        lines.append("")
        lines.append(f"Вход: {_num(data.get('entry_price'))}")
        lines.append(f"Стоп-лосс: {_num(data.get('stop_loss'))}")
        lines.append(f"Тейк-профит 1: {_num(data.get('take_profit_1'))}")
        if data.get("take_profit_2") is not None:
            lines.append(f"Тейк-профит 2: {_num(data.get('take_profit_2'))}")
        if data.get("risk_reward"):
            lines.append(f"R/R: {data['risk_reward']}")
        if data.get("trade_duration"):
            lines.append(f"Время сделки: {data['trade_duration']}")
        if data.get("confluence_score") is not None:
            lines.append(f"Конфлюэнс: {data['confluence_score']}/8")
        levels = data.get("key_levels") or {}
        if levels.get("support"):
            lines.append("Поддержки: " + " / ".join(_num(x) for x in levels["support"]))
        if levels.get("resistance"):
            lines.append("Сопротивления: " + " / ".join(_num(x) for x in levels["resistance"]))

    prices = _prices_block(data.get("exchange_prices"), "ЦЕНЫ НА БИРЖАХ · СПОТ")
    prices += _prices_block(data.get("exchange_prices_perp"), "ЦЕНЫ НА БИРЖАХ · ПЕРПЕТУАЛ")
    if prices:
        lines.append("")
        lines.extend(prices)

    ind = data.get("indicators") or {}
    if ind:
        lines.append("")
        lines.append("ИНДИКАТОРЫ:")
        for key, label_text in (
            ("rsi", "RSI(14)"), ("macd_hist", "MACD hist"), ("adx", "ADX(14)"),
            ("bb_position", "BB Position"), ("stoch_k", "Stochastic K"), ("atr", "ATR(14)"),
            ("supertrend", "SuperTrend"), ("ema_trend", "EMA Trend"), ("confluence", "Конфлюэнс, %"),
        ):
            if ind.get(key) is not None:
                lines.append(f"  {label_text}: {ind[key]}")

    if data.get("reasoning"):
        lines.append("")
        lines.append("ОБОСНОВАНИЕ:")
        lines.append(str(data["reasoning"]))
    if data.get("invalidation"):
        lines.append(f"Отмена сигнала: {data['invalidation']}")
    for warning in data.get("warnings") or []:
        lines.append(f"⚠ {warning}")
    return "\n".join(lines)


def format_recommend(data: dict) -> str:
    lines = []
    recs = data.get("recommendations") or []
    if recs:
        lines.append(f"ПРОГНОЗ АКТИВОВ ({len(recs)})")
        if data.get("overall_rationale"):
            lines.append(str(data["overall_rationale"]))
        for idx, rec in enumerate(recs, 1):
            lines.append("")
            lines.append(f"#{idx} {rec.get('asset', '—')}")
            lines.extend(f"  {line}" for line in _pair_lines(rec))
            if rec.get("rationale"):
                lines.append(f"  Обоснование: {rec['rationale']}")
    else:
        lines.append(f"ПРОГНОЗ: {data.get('asset', '—')}")
        lines.extend(f"  {line}" for line in _pair_lines(data))
        rationale = data.get("rationale") or data.get("overall_rationale")
        if rationale:
            lines.append(str(rationale))
    if data.get("sources"):
        lines.append("")
        lines.append("Источники:")
        for src in data["sources"]:
            lines.append(f"  • {src}")
    if len(lines) <= 1 and not data:
        lines.append("Нет данных для прогноза.")
    return "\n".join(lines)


def format_consult(data: dict) -> str:
    answer = data.get("answer") if isinstance(data, dict) else None
    if answer:
        return str(answer)
    return str(data)
