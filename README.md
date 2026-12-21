# TradeSphere — настольное AI-приложение трейдера для Windows

Полноценная программа для Windows без сайта, браузера, веб-сервера, аккаунтов,
подписок и платежей. Работает локально и подключается к интернету напрямую
(биржи, рыночные данные, новости и выбранная нейросеть).

## Возможности

- **Анализ графика** — скриншот → решение BUY / SELL / WAIT, вход, стоп-лосс,
  тейк-профиты, уверенность и детальный разбор.
- **Торговые сигналы** — свечи с 7 бирж, 20+ индикаторов, конфлюэнс, R/R, уровни.
- **Сравнение цен** — спот и перпетуал, разница и basis.
- **Прогноз активов** — крипта, акции, NFT с учётом новостей.
- **Консультант** — ответы по теханализу и риск-менеджменту.
- **База знаний** — статьи по URL и PDF учитываются в ответах AI.
- **Калькулятор позиции** — размер позиции, маржа, плечо, прибыль и R/R.
- **Настройки AI** — 25 нейросетей, вставка API-ключа из буфера, модель,
  vision-модель, Base URL, проверка подключения и загрузка моделей.
- **Язык интерфейса** — русский и английский (переключается в настройках,
  интерфейс, справка, подсказки и ответы AI перестраиваются сразу).
- **Настройки новостей** — 12 новостных сервисов с описанием и ссылкой, где
  получить ключ; вставка ключа из буфера; проверка загрузки новостей.
- **Настройки бирж** — выбор активных бирж.

## Android-версия

Приложение работает и на Android: `main.py` автоматически запускает мобильный
интерфейс Kivy (`app/mobile_kivy.py`) на телефоне и настольный Tkinter на ПК.
Функции те же: 25 нейросетей, 12 новостных сервисов, анализ графиков, сигналы,
сравнение цен, прогноз, консультант, знания, калькулятор, выбор языка RU/EN.

APK собирается автоматически в GitHub Actions (workflow
`.github/workflows/build-android.yml`) через Buildozer либо вручную на
Linux/WSL:

```bash
pip install buildozer cython==0.29.36
buildozer -v android debug
```

Готовый файл: `bin/tradesphere-*-debug.apk`. Установка на телефон: разрешить
установку из неизвестных источников и открыть APK. Настройки и база хранятся
в приватной папке приложения.

## Запуск

### Готовая программа (Windows)

Запустите `dist\TradeSphere.exe`. Настройки и база: `%APPDATA%\TradeSphere`.

Пересобрать exe:

```powershell
.venv\Scripts\python.exe -m pip install pyinstaller
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
```

### Из исходников

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Или `start.bat` (запускает без консоли).

## Настройка нейросети

Раздел **«НАСТРОЙКИ»** → **«НЕЙРОСЕТЬ (AI)»**:
1. Выберите провайдера из 25 нейросетей.
2. Вставьте API-ключ: «ВСТАВИТЬ», Ctrl+V или правый клик → «Вставить».
3. Выберите модель и vision-модель для скриншотов.
4. Нажмите «ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ» и «СОХРАНИТЬ НАСТРОЙКИ».

Поддерживаются: DeepSeek, OpenAI (ChatGPT), Anthropic (Claude), Google Gemini,
OpenRouter, Groq, Mistral, xAI (Grok), Together, Perplexity, Fireworks, DeepInfra,
Cerebras, SambaNova, Nebius, Novita, Moonshot (Kimi), Zhipu (GLM),
Alibaba Qwen (DashScope), MiniMax, SiliconFlow, Hyperbolic, Ollama, LM Studio
и свой OpenAI-совместимый сервер.

## Настройка новостей

Раздел **«НАСТРОЙКИ»** → **«НОВОСТНЫЕ СЕРВИСЫ»**. Для каждого сервиса есть
описание лимитов, ссылка «ОТКРЫТЬ САЙТ» и кнопки «ВСТАВИТЬ» / «ОЧИСТИТЬ».

| Сервис | Бесплатный лимит | Где взять ключ |
|---|---|---|
| NewsAPI.org | 100 запросов/день | https://newsapi.org/register |
| GNews | 100 запросов/день | https://gnews.io/ |
| NewsData.io | 200 кредитов/день | https://newsdata.io/register |
| Marketaux | 100 запросов/день | https://www.marketaux.com/ |
| Finnhub | 60 запросов/мин | https://finnhub.io/register |
| Alpha Vantage | 25 запросов/день | https://www.alphavantage.co/support/#api-key |
| Polygon.io | 5 запросов/мин | https://polygon.io/dashboard/signup |
| Currents API | 600 запросов/день | https://currentsapi.services/en/register |
| Mediastack | 500 запросов/месяц | https://mediastack.com/signup |
| CryptoPanic | бесплатный тариф | https://cryptopanic.com/developers/api/ |
| Financial Modeling Prep | 250 запросов/день | https://site.financialmodelingprep.com/developer/docs |
| Tiingo | 1000 запросов/день | https://www.tiingo.com/account/api/token |

Можно выбрать активный сервис или «Авто (любой с ключом)». Кнопка
«ПРОВЕРИТЬ НОВОСТИ» проверяет загрузку. Ключи также можно задать в `.env`
как fallback (шаблон — `.env.example`).

## Структура

```
TradeSphere/
├── main.py                     # точка входа
├── start.bat                   # запуск без консоли (Windows)
├── requirements.txt
├── pyproject.toml
├── .env / .env.example         # резервные ключи (необязательно)
├── assets/                     # эмблема и иконка
├── app/
│   ├── main.py                 # интерфейс Tkinter в стиле терминала
│   ├── core.py                 # анализ, сигналы, прогнозы, знания
│   ├── formatting.py           # форматирование и неоновая подсветка
│   ├── settings_store.py       # настройки в SQLite
│   ├── logging_config.py
│   ├── prompts.py
│   ├── trading_knowledge.py
│   ├── ai/                     # 25 AI-провайдеров и клиент
│   ├── market/                 # биржи, индикаторы, новости, кэш
│   │   └── news.py             # 12 новостных API
│   └── storage/                # SQLite и база знаний
├── scripts/
│   └── build_exe.ps1           # сборка dist/TradeSphere.exe
└── dist/
    └── TradeSphere.exe         # готовая Windows-программа
```
