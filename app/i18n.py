# ═══════════════════════════════════════════════════════════════
# TradeSphere — локализация интерфейса (Русский / English)
# Настройка хранится в SQLite (app_settings, ключ "language").
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import re

import app.settings_store as settings_store

LANG_SETTING = "language"
SUPPORTED = ("ru", "en")

EN: dict[str, str] = {
    # Навигация и шапка
    "📈  АНАЛИЗ": "📈  ANALYSIS",
    "💱  СРАВНЕНИЕ": "💱  COMPARE",
    "⚡  СИГНАЛЫ": "⚡  SIGNALS",
    "💡  ПРОГНОЗ": "💡  FORECAST",
    "🎓  КОНСУЛЬТАНТ": "🎓  CONSULTANT",
    "📚  ЗНАНИЯ": "📚  KNOWLEDGE",
    "🧮  КАЛЬКУЛЯТОР": "🧮  CALCULATOR",
    "⚙  НАСТРОЙКИ": "⚙  SETTINGS",
    "❓  ПОМОЩЬ": "❓  HELP",
    "  AI-ТЕРМИНАЛ": "  AI TERMINAL",
    "РАЗДЕЛЫ": "SECTIONS",
    "ПОДКЛЮЧЕНИЕ...": "CONNECTING...",
    "AI не настроен — откройте «Настройки»": "AI is not configured — open Settings",
    "AI не настроен": "AI is not configured",
    " · подключено": " · connected",
    " · ошибка подключения": " · connection error",
    # Панели
    "> АНАЛИЗ ГРАФИКА": "> CHART ANALYSIS",
    "> РЕЗУЛЬТАТ": "> RESULT",
    "> СРАВНЕНИЕ ЦЕН НА БИРЖАХ": "> EXCHANGE PRICE COMPARISON",
    "> ТОРГОВЫЕ СИГНАЛЫ": "> TRADING SIGNALS",
    "> ПРОГНОЗ АКТИВОВ": "> ASSET FORECAST",
    "> ТОРГОВЫЙ КОНСУЛЬТАНТ": "> TRADING CONSULTANT",
    "> ОТВЕТ": "> ANSWER",
    "> ДОБАВИТЬ В БАЗУ": "> ADD TO KNOWLEDGE BASE",
    "> МОЯ БАЗА ЗНАНИЙ": "> MY KNOWLEDGE BASE",
    "> КАЛЬКУЛЯТОР ПОЗИЦИИ": "> POSITION CALCULATOR",
    "⚙ НЕЙРОСЕТЬ (AI)": "⚙ NEURAL NETWORK (AI)",
    "📰 НОВОСТНЫЕ СЕРВИСЫ": "📰 NEWS SERVICES",
    "🏦 БИРЖИ": "🏦 EXCHANGES",
    "🌐 ЯЗЫК / LANGUAGE": "🌐 LANGUAGE",
    "> ПОМОЩЬ · ПОЛНОЕ РУКОВОДСТВО": "> HELP · FULL GUIDE",
    # Общие сообщения и подсказки
    "Выполняется запрос...": "Running request...",
    "Вставить": "Paste",
    "Копировать": "Copy",
    "Вырезать": "Cut",
    "Очистить": "Clear",
    "Авто": "Auto",
    "Другое": "Other",
    "Авто (любой с ключом)": "Auto (any with key)",
    "нет": "none",
    "Ошибка: ": "Error: ",
    "Проверяю подключение...": "Testing connection...",
    "Загружаю список моделей...": "Loading models...",
    "Проверяю новостной сервис...": "Testing news service...",
    # Анализ графика
    "📷  НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ": "📷  CLICK TO SELECT A SCREENSHOT",
    "PNG · JPG · WEBP · BMP  или  Ctrl+V для вставки из буфера":
        "PNG · JPG · WEBP · BMP  or  Ctrl+V to paste from clipboard",
    "ВСТАВИТЬ СКРИНШОТ": "PASTE SCREENSHOT",
    "ВЫБРАТЬ ИЗ ГАЛЕРЕИ": "PICK FROM GALLERY",
    "Скриншот не выбран": "No screenshot selected",
    "Анализ уже выполняется. Дождитесь результата.":
        "Analysis is already running. Please wait for the result.",
    "Нейросеть не настроена. Откройте НАСТРОЙКИ, выберите провайдера, вставьте API-ключ и нажмите СОХРАНИТЬ НАСТРОЙКИ.":
        "AI is not configured. Open SETTINGS, choose a provider, paste the API key and click SAVE SETTINGS.",
    "AI не настроен — откройте НАСТРОЙКИ": "AI is not configured — open SETTINGS",
    "Анализ не запущен: DeepSeek не читает изображения — выберите vision-совместимую нейросеть в НАСТРОЙКАХ":
        "Analysis not started: DeepSeek cannot read images — choose a vision-capable AI in SETTINGS",
    "DeepSeek не читает изображения. Для анализа скриншотов выберите провайдера с vision-моделью: OpenAI, Claude, Gemini, OpenRouter, Groq, xAI или Mistral. Открыть НАСТРОЙКИ сейчас?":
        "DeepSeek cannot read images. For screenshot analysis choose a provider with a vision model: OpenAI, Claude, Gemini, OpenRouter, Groq, xAI or Mistral. Open SETTINGS now?",
    "ОШИБКА: выбран DeepSeek — он не принимает изображения. Откройте НАСТРОЙКИ → НЕЙРОСЕТЬ (AI), выберите OpenAI / Claude / Gemini / OpenRouter / Groq / xAI / Mistral (Vision-модель подставится автоматически), сохраните и повторите анализ.":
        "ERROR: DeepSeek is selected — it does not accept images. Open SETTINGS → NEURAL NETWORK (AI), choose OpenAI / Claude / Gemini / OpenRouter / Groq / xAI / Mistral (the Vision model is selected automatically), save and run analysis again.",
    "Отправляю скриншот в AI...": "Sending screenshot to AI...",
    "Анализ завершён.": "Analysis completed.",
    "Ошибка анализа": "Analysis error",
    "PNG": "PNG",
    "JPEG": "JPEG",
    "Файл не найден.": "File not found.",
    "Не удалось принять изображение: ": "Could not accept image: ",
    "Поддерживаются PNG, JPG, WEBP, BMP. Выберите скриншот или вставьте его из буфера (Ctrl+V).":
        "Supported: PNG, JPG, WEBP, BMP. Select a screenshot or paste it from the clipboard (Ctrl+V).",
    "Не удалось вставить изображение: ": "Could not paste image: ",
    "В буфере обмена нет изображения. Сделайте скриншот (Win+Shift+S или PrtSc) и нажмите «ВСТАВИТЬ СКРИНШОТ» или Ctrl+V.":
        "Clipboard has no image. Take a screenshot (Win+Shift+S or PrtSc) and click PASTE SCREENSHOT or press Ctrl+V.",
    "DeepSeek не читает изображения. Открыть НАСТРОЙКИ и выбрать vision-совместимую нейросеть (OpenAI, Claude, Gemini, OpenRouter, Groq)?":
        "DeepSeek cannot read images. Open SETTINGS and choose a vision-capable AI (OpenAI, Claude, Gemini, OpenRouter, Groq)?",
    "▸ AI анализирует график... обычно 10–60 секунд.": "▸ AI is analyzing the chart... usually 10–60 seconds.",
    "Биржа / платформа": "Exchange / platform",
    "Таймфрейм": "Timeframe",
    "Пожелания (BTC, EURUSD, стиль...)": "Preferences (BTC, EURUSD, style...)",
    "Использовать базу знаний": "Use knowledge base",
    "▶  ЗАПУСТИТЬ АНАЛИЗ": "▶  RUN ANALYSIS",
    "Выберите скриншот графика": "Select a chart screenshot",
    "Изображения": "Images",
    "Все файлы": "All files",
    " КБ  ·  нажмите, чтобы заменить": " KB  ·  click to replace",
    # Сравнение
    "Цена монеты сразу на всех биржах: СПОТ и ПЕРПЕТУАЛ. Норма расхождения — до 0.05%.":
        "Coin price across all exchanges: SPOT and PERPETUAL. Normal spread — up to 0.05%.",
    "Монета": "Coin",
    "▶  СРАВНИТЬ ЦЕНЫ": "▶  COMPARE PRICES",
    "▸ Загружаю цены со всех бирж (спот и перпетуал)...": "▸ Loading prices from all exchanges (spot and perpetual)...",
    # Сигналы
    "AI-агент анализирует индикаторы в реальном времени и выдаёт сигнал: КУПИТЬ или ПРОДАТЬ.":
        "AI agent analyzes indicators in real time and issues a signal: BUY or SELL.",
    "Категория": "Category",
    "Актив": "Asset",
    "Биржа / платформа": "Exchange / platform",
    "Крипта": "Crypto",
    "Криптовалюты": "Crypto",
    "Валюты": "Currencies",
    "Сырьё": "Commodities",
    "Акции": "Stocks",
    "Все биржи": "All exchanges",
    "Биржа": "Exchange",
    "🏦 БИРЖА": "🏦 EXCHANGE",
    "БИРЖА": "EXCHANGE",
    "СОХРАНИТЬ БИРЖУ": "SAVE EXCHANGE",
    "Выберите одну биржу — она будет использоваться исключительно везде (сигналы, сравнение цен, анализ графика), или «Все биржи».":
        "Choose one exchange — it will be used exclusively everywhere (signals, price comparison, chart analysis), or All exchanges.",
    "Выберите одну биржу — она используется исключительно везде (сигналы, сравнение цен, анализ графика), или «Все биржи».":
        "Choose one exchange — it is used exclusively everywhere (signals, price comparison, chart analysis), or All exchanges.",
    "⚡  ПОЛУЧИТЬ СИГНАЛ": "⚡  GET SIGNAL",
    "▸ Загружаю свечи, считаю индикаторы и запрашиваю AI...": "▸ Loading candles, calculating indicators and asking AI...",
    "Выберите актив": "Select an asset",
    # Прогноз
    "Выберите категорию и задайте вопрос или перечислите активы. Пример: «ETH, SOL, AVAX».":
        "Choose a category and ask a question or list assets. Example: “ETH, SOL, AVAX”.",
    "Запрос": "Query",
    "▶  ПОЛУЧИТЬ ПРОГНОЗ": "▶  GET FORECAST",
    "▸ Собираю рыночные данные и запрашиваю прогноз у AI...": "▸ Collecting market data and asking AI for a forecast...",
    # Консультант
    "Ваш вопрос": "Your question",
    "▶  СПРОСИТЬ": "▶  ASK",
    "▸ AI готовит ответ...": "▸ AI is preparing an answer...",
    "Введите вопрос": "Enter a question",
    # Знания
    "URL статьи": "Article URL",
    "Название (необязательно)": "Title (optional)",
    "📄 ДОБАВИТЬ URL": "📄 ADD URL",
    "📕 ЗАГРУЗИТЬ PDF": "📕 UPLOAD PDF",
    "УДАЛИТЬ ВЫБРАННОЕ": "DELETE SELECTED",
    "ОЧИСТИТЬ ВСЁ": "CLEAR ALL",
    "ОБНОВИТЬ": "REFRESH",
    "Введите URL": "Enter URL",
    "Загружаю статью...": "Loading article...",
    "Выберите PDF": "Select PDF",
    "Читаю PDF...": "Reading PDF...",
    "Выберите источник в списке": "Select a source in the list",
    "Очистить всю базу знаний?": "Clear the entire knowledge base?",
    "Без названия": "Untitled",
    # Калькулятор
    "Депозит, $": "Deposit, $",
    "Риск на сделку, %": "Risk per trade, %",
    "Плечо": "Leverage",
    "Цена входа": "Entry price",
    "Стоп-лосс": "Stop-loss",
    "Тейк-профит": "Take-profit",
    "Направление": "Direction",
    "LONG — покупка": "LONG — buy",
    "SHORT — продажа": "SHORT — sell",
    "Введите данные и нажмите «Рассчитать».": "Enter data and click “Calculate”.",
    "РАССЧИТАТЬ": "CALCULATE",
    "Рассчитайте объём сделки от депозита и риска. 🛡 Стоп-лосс ограничивает убыток. 🎯 Тейк-профит фиксирует прибыль.":
        "Calculate position size from deposit and risk. 🛡 Stop-loss limits loss. 🎯 Take-profit locks in profit.",
    "Заполните все поля числами.": "Fill in all fields with numbers.",
    "Все значения должны быть положительными.": "All values must be positive.",
    "Для LONG: стоп-лосс ниже входа, тейк-профит выше входа.":
        "For LONG: stop-loss below entry, take-profit above entry.",
    "Для SHORT: стоп-лосс выше входа, тейк-профит ниже входа.":
        "For SHORT: stop-loss above entry, take-profit below entry.",
    # Настройки AI
    "Язык интерфейса": "Interface language",
    "Выберите нейросеть, введите API-ключ и модель — программа сама подключится к интернету и будет использовать выбранный AI.":
        "Choose an AI provider, paste your API key and model — the app connects to the internet automatically and uses the selected AI.",
    "Нейросеть / провайдер": "AI provider",
    "Модель": "Model",
    "Vision-модель (скриншоты)": "Vision model (screenshots)",
    "API-ключ": "API key",
    "API-ключ Vision": "Vision API key",
    "Vision-провайдер": "Vision provider",
    "Vision-модель (только для скриншотов)": "Vision model (screenshots only)",
    "Удалить ключ Vision": "Delete Vision key",
    "СОХРАНИТЬ VISION": "SAVE VISION",
    "ПРОВЕРИТЬ VISION": "TEST VISION",
    "Отдельный раздел и отдельный API-ключ только для анализа скриншотов. Здесь только модели с поддержкой изображений (Vision). Для OpenRouter доступны бесплатные модели с пометкой FREE.":
        "Separate section and separate API key for screenshot analysis only. Only image-capable (Vision) models are listed here. OpenRouter provides free models marked FREE.",
    "Vision для скриншотов не настроена. Откройте НАСТРОЙКИ → VISION · АНАЛИЗ СКРИНШОТОВ, выберите модель и вставьте API-ключ.":
        "Vision for screenshots is not configured. Open SETTINGS → VISION · SCREENSHOT ANALYSIS, choose a model and paste the API key.",
    "Vision не настроена — откройте НАСТРОЙКИ": "Vision is not configured — open SETTINGS",
    "Настройки Vision сохранены.": "Vision settings saved.",
    "Сохранено, но ключ Vision не настроен.": "Saved, but Vision key is not configured.",
    "Проверяю подключение Vision...": "Testing Vision connection...",
    "Vision-подключение установлено.": "Vision connection established.",
    "Ключ Vision удалён.": "Vision key deleted.",
    "Буфер обмена пуст — скопируйте API-ключ Vision и нажмите «ВСТАВИТЬ».":
        "Clipboard is empty — copy the Vision API key and click PASTE.",
    "OpenRouter: бесплатные vision-модели (FREE): google/gemma-4-31b-it:free, google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, openrouter/free и другие. Ключ: openrouter.ai/keys":
        "OpenRouter: free vision models (FREE): google/gemma-4-31b-it:free, google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, openrouter/free and more. Key: openrouter.ai/keys",
    "ВСТАВИТЬ": "PASTE",
    "ПРОБЕЛ": "SPACE",
    "СКРЫТЬ": "HIDE",
    "Base URL (необязательно)": "Base URL (optional)",
    "Удалить сохранённый ключ": "Delete saved key",
    "СОХРАНИТЬ НАСТРОЙКИ": "SAVE SETTINGS",
    "ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ": "TEST CONNECTION",
    "ЗАГРУЗИТЬ МОДЕЛИ": "LOAD MODELS",
    "Очистить": "Clear",
    "Сохранённый ключ: ": "Saved key: ",
    " — оставьте поле пустым, чтобы не менять": " — leave blank to keep unchanged",
    "Ключ не требуется (локальный сервер)": "No key required (local server)",
    "Введите API-ключ (": "Enter API key (",
    "). Где получить: ": "). Where to get it: ",
    " · сейчас используется ключ из .env": " · currently using key from .env",
    " (из .env)": " (from .env)",
    "Буфер обмена пуст — скопируйте API-ключ и нажмите «ВСТАВИТЬ».":
        "Clipboard is empty — copy the API key and click PASTE.",
    "Ключ вставлен из буфера (": "Key pasted from clipboard (",
    " символов). Нажмите «СОХРАНИТЬ НАСТРОЙКИ».": " characters). Click SAVE SETTINGS.",
    "Настройки сохранены.": "Settings saved.",
    "Сохранено, но подключение не настроено (нет ключа или модели).":
        "Saved, but connection is not configured (missing key or model).",
    "Подключение установлено.": "Connection established.",
    "Загружено моделей: ": "Models loaded: ",
    ". Выберите нужную и сохраните настройки.": ". Choose one and save settings.",
    "Биржи для сравнения цен и сигналов (публичные API, ключи не нужны).":
        "Exchanges for price comparison and signals (public APIs, no keys needed).",
    "СОХРАНИТЬ БИРЖИ": "SAVE EXCHANGES",
    "Биржи сохранены. Активных: ": "Exchanges saved. Active: ",
    "Нейросеть не настроена. Открыть раздел «НАСТРОЙКИ» сейчас?":
        "AI is not configured. Open SETTINGS now?",
    # Новости
    "Выберите новостной сервис, вставьте API-ключ и нажмите «СОХРАНИТЬ НОВОСТИ». Ключи используются в разделе «ПРОГНОЗ». Пустое поле не меняет сохранённый ключ.":
        "Choose a news service, paste the API key and click SAVE NEWS. Keys are used in FORECAST. An empty field keeps the saved key.",
    "Новостной сервис": "News service",
    "Где взять": "Where to get",
    "ОТКРЫТЬ САЙТ": "OPEN SITE",
    "ОЧИСТИТЬ": "CLEAR",
    "СОХРАНИТЬ НОВОСТИ": "SAVE NEWS",
    "ПРОВЕРИТЬ НОВОСТИ": "TEST NEWS",
    "Авто: используется выбранный сервис с ключом; при ошибке программа автоматически пробует следующий доступный сервис.":
        "Auto: uses the selected service with a key; on error, the app automatically tries the next available service.",
    "Активных сервисов: ": "Active services: ",
    "Сначала выберите новостной сервис в списке.": "Select a news service from the list first.",
    "Буфер обмена пуст — скопируйте API-ключ новостного сервиса.":
        "Clipboard is empty — copy the news service API key.",
    "Ключ для ": "Key for ",
    " вставлен (": " pasted (",
    " символов). Нажмите «СОХРАНИТЬ НОВОСТИ».": " characters). Click SAVE NEWS.",
    "Ключ ": "Key ",
    " удалён.": " deleted.",
    "Выберите сервис, чтобы открыть страницу получения ключа.":
        "Select a service to open the page where you can get a key.",
    "Настройки новостей сохранены. Активных сервисов: ": "News settings saved. Active services: ",
    # AI provider labels / hints
    "OpenRouter (все модели)": "OpenRouter (all models)",
    "Ollama (локально)": "Ollama (local)",
    "LM Studio (локально)": "LM Studio (local)",
    "Свой сервер (OpenAI-совместимый)": "Custom server (OpenAI-compatible)",
    "не требуется": "not required",
    "Не указан API-ключ для ": "API key is not set for ",
    ". Добавьте ключ в разделе «НАСТРОЙКИ».": ". Add the key in SETTINGS.",
    ". Введите ключ в разделе «НАСТРОЙКИ» и сохраните.": ". Enter the key in SETTINGS and save.",
    "Не указан base URL провайдера": "Provider base URL is not set",
    "Укажите base URL для своего сервера": "Specify base URL for your server",
    "Укажите модель для своего сервера": "Specify a model for your server",
    "Base URL должен начинаться с http:// или https://": "Base URL must start with http:// or https://",
    "Подключение к ": "Connected to ",
    " установлено. Доступно моделей: ": ". Models available: ",
    # Новостные описания
    "Крупный новостной поиск по всем темам. Бесплатно 100 запросов/день (Developer-план работает при локальном запуске на ПК). Регистрация: newsapi.org/register → скопируйте API Key.":
        "Large general news search. Free 100 requests/day (Developer plan works when running locally on PC). Register at newsapi.org/register → copy API Key.",
    "Мировые новости с поиском по ключевым словам. Бесплатно 100 запросов/день. Вход через Google/GitHub на gnews.io → Dashboard → API Token.":
        "World news search by keywords. Free 100 requests/day. Sign in via Google/GitHub at gnews.io → Dashboard → API Token.",
    "Новости и финансовые сюжеты, поиск по запросу. Бесплатно 200 кредитов/день. Регистрация на newsdata.io → API Key в личном кабинете.":
        "News and financial stories, search by query. Free 200 credits/day. Register at newsdata.io → API Key in dashboard.",
    "Финансовые новости с оценкой тональности по активам. Бесплатно 100 запросов/день. Регистрация на marketaux.com → Dashboard → API Token.":
        "Financial news with asset sentiment. Free 100 requests/day. Register at marketaux.com → Dashboard → API Token.",
    "Новости рынков, компаний и крипты. Бесплатно 60 запросов/минуту. Регистрация на finnhub.io/register → Dashboard → API Key.":
        "Market, company and crypto news. Free 60 requests/minute. Register at finnhub.io/register → Dashboard → API Key.",
    "Финансовые новости с тональностью (NEWS_SENTIMENT). Бесплатно 25 запросов/день. Форма получения бесплатного ключа на alphavantage.co/support/#api-key.":
        "Financial news with sentiment (NEWS_SENTIMENT). Free 25 requests/day. Get a free key at alphavantage.co/support/#api-key.",
    "Новости акций и рынков в реальном времени. Бесплатно 5 запросов/минуту. Регистрация на polygon.io → Dashboard → API Keys.":
        "Real-time stock and market news. Free 5 requests/minute. Register at polygon.io → Dashboard → API Keys.",
    "Поиск новостей по ключевым словам. Бесплатно 600 запросов/день. Регистрация на currentsapi.services → API Key.":
        "Keyword news search. Free 600 requests/day. Register at currentsapi.services → API Key.",
    "Новостной агрегатор по миру. Бесплатно 500 запросов/месяц (без HTTPS). Регистрация на mediastack.com → Dashboard → Access Key.":
        "Global news aggregator. Free 500 requests/month (HTTP only). Register at mediastack.com → Dashboard → Access Key.",
    "Новости криптовалют с голосами сообщества. Есть бесплатный тариф. Раздел Developers API на cryptopanic.com → получить auth token.":
        "Crypto news with community votes. Free tier available. Developers API section at cryptopanic.com → get auth token.",
    "Финансовые новости компаний и рынка. Бесплатно 250 запросов/день. Регистрация на financialmodelingprep.com → Dashboard → API Key.":
        "Company and market financial news. Free 250 requests/day. Register at financialmodelingprep.com → Dashboard → API Key.",
    "Новости рынков и аналитика. Бесплатно 1000 запросов/день. Регистрация на tiingo.com → Account → API Token.":
        "Market news and analytics. Free 1000 requests/day. Register at tiingo.com → Account → API Token.",
    # Форматирование результата
    "ПОКУПКА": "BUY",
    "ПРОДАЖА": "SELL",
    "ОЖИДАНИЕ": "WAIT",
    "ЧТЕНИЕ СКРИНШОТА:": "SCREENSHOT READING:",
    "ДЕТАЛЬНЫЙ АНАЛИЗ:": "DETAILED ANALYSIS:",
    "СЦЕНАРИИ:": "SCENARIOS:",
    "РАСЧИТАННЫЕ ИНДИКАТОРЫ:": "CALCULATED INDICATORS:",
    "ОБОСНОВАНИЕ:": "REASONING:",
    "ИНДИКАТОРЫ:": "INDICATORS:",
    "БИНАРНЫЕ ОПЦИОНЫ:": "BINARY OPTIONS:",
    "ИСТОЧНИКИ:": "SOURCES:",
    "СИГНАЛ: НЕ ТОРГОВАТЬ (нет достаточного конфлюэнса)":
        "SIGNAL: NO TRADE (insufficient confluence)",
    "Нет данных для прогноза.": "No forecast data.",
    "Норма расхождения — до 0.05%. Выше — проверяйте ликвидность и сети.":
        "Normal spread is up to 0.05%. Higher — check liquidity and networks.",
    "СПОТ": "SPOT",
    "ПЕРПЕТУАЛ": "PERPETUAL",
    "ЦЕНЫ НА БИРЖАХ · СПОТ": "EXCHANGE PRICES · SPOT",
    "ЦЕНЫ НА БИРЖАХ · ПЕРПЕТУАЛ": "EXCHANGE PRICES · PERPETUAL",
    "ЦЕНЫ НА БИРЖАХ · СПОТ": "EXCHANGE PRICES · SPOT",
    "ЧТЕНИЕ СКРИНШОТА": "SCREENSHOT READING",
    "ДЕТАЛЬНЫЙ АНАЛИЗ": "DETAILED ANALYSIS",
    "СЦЕНАРИИ": "SCENARIOS",
    "РАСЧИТАННЫЕ ИНДИКАТОРЫ": "CALCULATED INDICATORS",
    "ОБОСНОВАНИЕ": "REASONING",
    "ИНДИКАТОРЫ": "INDICATORS",
    "РИСКИ": "RISKS",
    "БИНАРНЫЕ ОПЦИОНЫ": "BINARY OPTIONS",
    "ИСТОЧНИКИ": "SOURCES",
    "СРАВНЕНИЕ ЦЕН": "PRICE COMPARISON",
    "ЦЕНЫ НА БИРЖАХ": "EXCHANGE PRICES",
    "ПРОГНОЗ": "FORECAST",
    # Подписи строк результата
    "Актив: ": "Asset: ",
    "Таймфрейм: ": "Timeframe: ",
    "Биржа/платформа: ": "Exchange/platform: ",
    "Уверенность: ": "Confidence: ",
    "Размер позиции: ": "Position size: ",
    "Длительность сделки: ~": "Trade duration: ~",
    "Вход: ": "Entry: ",
    "Стоп-лосс: ": "Stop-loss: ",
    "Тейк-профиты: ": "Take-profits: ",
    "Тейк-профит 1: ": "Take-profit 1: ",
    "Тейк-профит 2: ": "Take-profit 2: ",
    "Стратегия: ": "Strategy: ",
    "Отмена сигнала: ": "Signal invalidation: ",
    "Время сделки: ": "Trade time: ",
    "Конфлюэнс: ": "Confluence: ",
    "Конфлюэнс, %: ": "Confluence, %: ",
    "Риск: ": "Risk: ",
    "Цена: ": "Price: ",
    "Неделя: ": "Week: ",
    "Месяц: ": "Month: ",
    "Год: ": "Year: ",
    "Источники:": "Sources:",
    "Поддержки: ": "Supports: ",
    "Сопротивления: ": "Resistances: ",
    "  Поддержки: ": "  Supports: ",
    "  Сопротивления: ": "  Resistances: ",
    "  Паттерн: ": "  Pattern: ",
    "  Бычий: ": "  Bull case: ",
    "  Медвежий: ": "  Bear case: ",
    "  Дивергенция: ": "  Divergence: ",
    "  Обоснование: ": "  Reasoning: ",
    "  Структура рынка: ": "  Market structure: ",
    "  Структура: ": "  Structure: ",
    "  Тренд: ": "  Trend: ",
    "  Моментум: ": "  Momentum: ",
    "  Объём: ": "  Volume: ",
    "  Уровни: ": "  Levels: ",
    "  Паттерны: ": "  Patterns: ",
    "  Мульти-ТФ: ": "  Multi-TF: ",
    "  Контекст биржи: ": "  Exchange context: ",
    "  Логика входа: ": "  Entry logic: ",
    "  Риски:": "  Risks:",
    "  Экспайр: ": "  Expiry: ",
    "  Выплата: ": "  Payout: ",
    "  Разница: ": "  Spread: ",
    "%), средняя: ": "%), average: ",
    "-мин": "-min",
    " мин": " min",
    "% депозита": "% of deposit",
    " ед.": " units",
    "да": "yes",
    "нет": "no",
    "макс": "max",
    "мин": "min",
    "выбрана": "selected",
    " фр. · ": " chunks · ",
    "Источников в базе: ": "Sources in knowledge base: ",
    "Добавлено: ": "Added: ",
    " фрагментов)": " chunks)",
    "Удалить «": "Delete “",
}

_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^РЕШЕНИЕ: ПОКУПКА \((BUY)\)$"), "DECISION: BUY"),
    (re.compile(r"^РЕШЕНИЕ: ПРОДАЖА \((SELL)\)$"), "DECISION: SELL"),
    (re.compile(r"^РЕШЕНИЕ: ОЖИДАНИЕ \((WAIT)\)$"), "DECISION: WAIT"),
    (re.compile(r"^РЕШЕНИЕ: (.+)$"), r"DECISION: \1"),
    (re.compile(r"^СИГНАЛ: ПОКУПКА$"), "SIGNAL: BUY"),
    (re.compile(r"^СИГНАЛ: ПРОДАЖА$"), "SIGNAL: SELL"),
    (re.compile(r"^СИГНАЛ: (.+)$"), r"SIGNAL: \1"),
    (re.compile(r"^ПРОГНОЗ АКТИВОВ \((\d+)\)$"), r"ASSET FORECAST (\1)"),
    (re.compile(r"^ПРОГНОЗ: (.+)$"), r"FORECAST: \1"),
    (re.compile(r"^СРАВНЕНИЕ ЦЕН · (.+)$"), r"PRICE COMPARISON · \1"),
    (re.compile(r"^── (.+) ──$"), r"── \1 ──"),
    (re.compile(r"^Сохранённый ключ: (.*)$"), r"Saved key: \1"),
    (re.compile(r"^Введите API-ключ \((.*)$"), r"Enter API key (\1"),
    (re.compile(r"^Ключ вставлен из буфера \((\d+) символов\)\. Нажмите «СОХРАНИТЬ НАСТРОЙКИ»\.$"),
     r"Key pasted from clipboard (\1 characters). Click SAVE SETTINGS."),
    (re.compile(r"^Загружено моделей: (\d+)\. Выберите нужную и сохраните настройки\.$"),
     r"Models loaded: \1. Choose one and save settings."),
    (re.compile(r"^Ключ для (.+) вставлен \((\d+) символов\)\. Нажмите «СОХРАНИТЬ НОВОСТИ»\.$"),
     r"Key for \1 pasted (\2 characters). Click SAVE NEWS."),
    (re.compile(r"^Ключ (.+) удалён\.$"), r"Key \1 deleted."),
    (re.compile(r"^Биржи сохранены\. Активных: (\d+)\.$"), r"Exchanges saved. Active: \1."),
    (re.compile(r"^Настройки новостей сохранены\. Активных сервисов: (\d+)\.$"),
     r"News settings saved. Active services: \1."),
    (re.compile(r"^Добавлено: (.+) \((\d+) фрагментов\)$"), r"Added: \1 (\2 chunks)"),
    (re.compile(r"^Источников в базе: (\d+)$"), r"Sources in knowledge base: \1"),
    (re.compile(r"^Ключ Vision вставлен из буфера \((\d+) символов\)\. Нажмите «СОХРАНИТЬ VISION»\.$"),
     r"Vision key pasted from clipboard (\1 characters). Click SAVE VISION."),
    (re.compile(r"^Сохранённый ключ Vision: (.*)$"), r"Saved Vision key: \1"),
    (re.compile(r"^Введите API-ключ Vision \((.*)$"), r"Enter Vision API key (\1"),
    (re.compile(r"^Ошибка: (.+)$"), r"Error: \1"),
    (re.compile(r"^ОШИБКА: (.+)$"), r"ERROR: \1"),
    (re.compile(r"^Не удалось принять изображение: (.+)$"), r"Could not accept image: \1"),
    (re.compile(r"^Не удалось вставить изображение: (.+)$"), r"Could not paste image: \1"),
    (re.compile(r"^Не удалось прочитать файл: (.+)$"), r"Could not read file: \1"),
    (re.compile(r"^Скриншот принят: (.+) — готов к анализу$"),
     r"Screenshot accepted: \1 — ready for analysis"),
    (re.compile(r"^Ошибка анализа: (.+)$"), r"Analysis error: \1"),
    (re.compile(r"^⚠ (.+)$"), r"⚠ \1"),
    (re.compile(r"^Сохранённый ключ: (.*) — оставьте поле пустым, чтобы не менять$"),
     r"Saved key: \1 — leave blank to keep unchanged"),
    (re.compile(r"^РИСК НА СДЕЛКУ:"), "RISK PER TRADE:"),
    (re.compile(r"^РАЗМЕР ПОЗИЦИИ:"), "POSITION SIZE:"),
    (re.compile(r"^КОЛИЧЕСТВО:"), "QUANTITY:"),
    (re.compile(r"^МАРЖА ПРИ ПЛЕЧЕ (.+):"), r"MARGIN AT \1 LEVERAGE:"),
    (re.compile(r"^НУЖНОЕ ПЛЕЧО:"), "REQUIRED LEVERAGE:"),
    (re.compile(r"^ПОТЕНЦИАЛЬНАЯ ПРИБЫЛЬ:"), "POTENTIAL PROFIT:"),
]

_SUBSTITUTIONS: list[tuple[str, str]] = [
    ("Выбрана биржа: ", "Selected exchange: "),
    ("Выбраны все биржи: ", "All exchanges selected: "),
    ("— используется только она.", "— only it is used."),
    ("— только она.", "— only it."),
    ("АНАЛИЗ СКРИНШОТОВ", "SCREENSHOT ANALYSIS"),
    ("используется основной API-ключ", "uses main API key"),
    ("ключ из .env", "key from .env"),
    ("Модель не поддерживает анализ изображений", "Model does not support image analysis"),
    ("Провайдер не поддерживает анализ изображений", "Provider does not support image analysis"),
    ("Vision-модель", "Vision model"),
    ("Vision-провайдер", "Vision provider"),
    ("API-ключ Vision", "Vision API key"),
    ("ключ Vision", "Vision key"),
    ("[макс", "[max"),
    ("макс", "max"),
    ("выбрана", "selected"),
    ("мин", "min"),
    (" · нет", " · none"),
    ("ЦЕНЫ НА БИРЖАХ · СПОТ", "EXCHANGE PRICES · SPOT"),
    ("ЦЕНЫ НА БИРЖАХ · ПЕРПЕТУАЛ", "EXCHANGE PRICES · PERPETUAL"),
    ("ЦЕНЫ НА БИРЖАХ", "EXCHANGE PRICES"),
    ("СРАВНЕНИЕ ЦЕН", "PRICE COMPARISON"),
    ("ЧТЕНИЕ СКРИНШОТА", "SCREENSHOT READING"),
    ("ДЕТАЛЬНЫЙ АНАЛИЗ", "DETAILED ANALYSIS"),
    ("РАСЧИТАННЫЕ ИНДИКАТОРЫ", "CALCULATED INDICATORS"),
    ("БИНАРНЫЕ ОПЦИОНЫ", "BINARY OPTIONS"),
    ("ОБОСНОВАНИЕ", "REASONING"),
    ("ИНДИКАТОРЫ", "INDICATORS"),
    ("ИСТОЧНИКИ", "SOURCES"),
    ("СЦЕНАРИИ", "SCENARIOS"),
    ("ПРОГНОЗ", "FORECAST"),
    ("СПОТ", "SPOT"),
    ("ПЕРПЕТУАЛ", "PERPETUAL"),
    ("Актив:", "Asset:"),
    ("Таймфрейм:", "Timeframe:"),
    ("Биржа/платформа:", "Exchange/platform:"),
    ("Уверенность:", "Confidence:"),
    ("Размер позиции:", "Position size:"),
    ("Длительность сделки:", "Trade duration:"),
    ("Вход:", "Entry:"),
    ("Стоп-лосс:", "Stop-loss:"),
    ("Тейк-профиты:", "Take-profits:"),
    ("Тейк-профит 1:", "Take-profit 1:"),
    ("Тейк-профит 2:", "Take-profit 2:"),
    ("Тейк-профит", "Take-profit"),
    ("Стратегия:", "Strategy:"),
    ("Отмена сигнала:", "Signal invalidation:"),
    ("Время сделки:", "Trade time:"),
    ("Конфлюэнс, %:", "Confluence, %:"),
    ("Конфлюэнс:", "Confluence:"),
    ("Риск:", "Risk:"),
    ("Риски:", "Risks:"),
    ("Цена:", "Price:"),
    ("Изменение:", "Change:"),
    ("Свечи:", "Candles:"),
    ("Объём:", "Volume:"),
    ("Платформа:", "Platform:"),
    ("Тикер:", "Ticker:"),
    ("Поддержки:", "Supports:"),
    ("Сопротивления:", "Resistances:"),
    ("Паттерны:", "Patterns:"),
    ("Паттерн:", "Pattern:"),
    ("Структура рынка:", "Market structure:"),
    ("Структура:", "Structure:"),
    ("Тренд:", "Trend:"),
    ("Моментум:", "Momentum:"),
    ("Уровни:", "Levels:"),
    ("Мульти-ТФ:", "Multi-TF:"),
    ("Контекст биржи:", "Exchange context:"),
    ("Логика входа:", "Entry logic:"),
    ("Бычий:", "Bull case:"),
    ("Медвежий:", "Bear case:"),
    ("Экспайр:", "Expiry:"),
    ("Выплата:", "Payout:"),
    ("Дивергенция:", "Divergence:"),
    ("Источники:", "Sources:"),
    ("Неделя:", "Week:"),
    ("Месяц:", "Month:"),
    ("Год:", "Year:"),
    ("Разница:", "Spread:"),
    ("средняя:", "average:"),
    ("фр.", "chunks"),
    ("символов", "characters"),
    ("фрагментов", "chunks"),
    ("Активных сервисов:", "Active services:"),
    ("Активных:", "Active:"),
    ("Загружено моделей:", "Models loaded:"),
    ("Норма расхождения", "Normal spread"),
    ("Сохранённый ключ:", "Saved key:"),
    ("оставьте поле пустым, чтобы не менять", "leave blank to keep unchanged"),
    ("Введите API-ключ", "Enter API key"),
    ("Где получить:", "Where to get:"),
    ("сейчас используется ключ из .env", "currently using key from .env"),
    ("нажмите", "click"),
    ("Нажмите", "Click"),
    ("Подключение", "Connection"),
    ("установлено", "established"),
    ("Доступно моделей:", "Models available:"),
    ("моделей", "models"),
    ("ключ", "key"),
    ("Ключ", "Key"),
    ("ошибка", "error"),
    ("Ошибка", "Error"),
    ("не задан", "not set"),
    ("не настроен", "not configured"),
    ("сохранён", "saved"),
    ("сохранены", "saved"),
    ("Проверяю", "Testing"),
    ("Загружаю", "Loading"),
    ("Выберите", "Select"),
    ("выберите", "select"),
    ("Введите", "Enter"),
    ("введите", "enter"),
]


def get_language() -> str:
    try:
        lang = (settings_store.get_setting(LANG_SETTING, "ru") or "ru").strip().lower()
    except Exception:
        lang = "ru"
    return lang if lang in SUPPORTED else "ru"


def set_language(lang: str) -> str:
    lang = (lang or "ru").strip().lower()
    if lang not in SUPPORTED:
        raise ValueError("Unsupported language: " + str(lang))
    settings_store.set_setting(LANG_SETTING, lang)
    return lang


def ui(ru: str, en: str) -> str:
    return en if get_language() == "en" else ru


def localize_line(line: str) -> str:
    if line in EN:
        return EN[line]
    for pattern, repl in _PATTERNS:
        if pattern.search(line):
            line = pattern.sub(repl, line)
    for old, new in _SUBSTITUTIONS:
        if old in line:
            line = line.replace(old, new)
    return line


def localize_text(text: str) -> str:
    if not text or get_language() != "en":
        return text
    return "\n".join(localize_line(line) for line in text.split("\n"))
