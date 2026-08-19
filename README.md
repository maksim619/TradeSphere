# TradeSphere — AI Trading Analyst (Web)

Веб-терминал трейдера-аналитика с ИИ. Запуск через браузер.

## Возможности

- **Анализ графиков** — загрузи скриншот, получи сигнал BUY/SELL/WAIT с тейк-профитами и стоп-лоссом
- **Рекомендации** — AI анализирует новости и рынок, предлагает активы для покупки
- **Консультант** — задай вопрос по трейдингу, получи экспертный ответ
- **База знаний** — загружай статьи (URL) и PDF, аналитик будет их использовать
- **История** — все запросы сохраняются в SQLite

## Установка

```bash
cd TradeSphere

# Poetry (рекомендуется)
poetry install

# Или pip
pip install -r requirements.txt
```

## Настройка

Скопируй `.env.example` в `.env` и заполни ключи:

```bash
cp .env.example .env
```

Необходимые ключи:
- `OPENROUTER_API_KEY` — ключ OpenRouter (для AI-анализа)
- `NEWSAPI_KEY` — ключ NewsAPI (для новостей, бесплатно 100 запр/день)

## Запуск

```bash
python web_app.py
# Открыть: http://localhost:8000
```

## Структура проекта

```
TradeSphere/
├── web_app.py              # FastAPI веб-сервер (точка входа)
├── database.py             # SQLite (история + база знаний)
├── knowledge_manager.py    # Чанкинг и сохранение знаний
├── knowledge_retriever.py  # Поиск релевантных знаний
├── prompts.py              # Системные промты для AI
├── api/
│   ├── openrouter.py       # OpenRouter API (GPT, Claude)
│   ├── brave.py            # NewsAPI (новости)
│   ├── coingecko.py        # CoinGecko (крипторынок)
│   ├── market_context.py   # yfinance (индексы, акции)
│   ├── web_reader.py       # Парсинг веб-страниц
│   └── pdf_reader.py       # Извлечение текста из PDF
├── web_static/
│   ├── index.html          # Интерфейс
│   ├── style.css           # CSS
│   └── app.js              # JavaScript
├── .env.example            # Шаблон переменных окружения
├── pyproject.toml          # Poetry конфигурация
└── requirements.txt        # pip зависимости
```

## API эндпоинты

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/api/health` | Health-check |
| POST | `/api/analyze-chart` | Анализ графика по фото |
| POST | `/api/signal` | Торговый сигнал (AI-агент) |
| POST | `/api/recommend` | Рекомендация актива |
| POST | `/api/consult` | Вопрос консультанту |
| GET | `/api/knowledge` | Список базы знаний |
| POST | `/api/knowledge/url` | Добавить статью по URL |
| POST | `/api/knowledge/pdf` | Загрузить PDF |
| DELETE | `/api/knowledge/{id}` | Удалить фрагмент |
| POST | `/api/knowledge/clear` | Очистить базу знаний |
| GET | `/api/history` | История запросов |
| POST | `/api/history/clear` | Очистить историю |
