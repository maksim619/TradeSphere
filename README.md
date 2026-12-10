# TradeSphere — AI-терминал трейдера (Web + PWA)

Веб-терминал трейдера-аналитика с искусственным интеллектом. Работает в браузере,
устанавливается как приложение (PWA) и не требует Telegram.

## Что это

TradeSphere помогает разобрать торговый график и подготовить план сделки:

- **Анализ скриншотов** — загрузите график, получите решение BUY / SELL / WAIT,
  вход, стоп-лосс, тейк-профиты, уверенность и детальный разбор.
- **Торговые сигналы** — 20+ рассчитанных индикаторов, конфлюэнс, R/R и уровни.
- **Сравнение цен** — 7 бирж, спот и перпетуал, разница и basis.
- **Прогноз активов** — идеи по крипте, акциям и сырью с горизонтом неделя/месяц/год.
- **Консультант** — ответы по теханализу, стратегиям и риск-менеджменту.
- **База знаний** — статьи по URL и PDF подставляются в контекст AI.
- **Калькулятор позиции** — размер позиции, маржа, плечо, прибыль и R/R.

Аналитический инструмент, не инвестиционная рекомендация. AI может ошибаться.

## Страницы

| Путь | Назначение |
|------|------------|
| `/` | Рекламный лендинг: возможности, принцип работы, установка |
| `/auth` | Вход и регистрация (`/login`, `/register` — алиасы) |
| `/app` | Веб-терминал (PWA) |
| `/manifest.webmanifest` | Манифест установки |
| `/sw.js` | Service worker (офлайн-оболочка, API не кэшируется) |
| `/download/windows` | ZIP с Windows-ярлыком приложения |

Скачивание: кнопка **«Скачать для Windows»** на лендинге отдаёт ZIP с
`Setup.exe`. Установщик копирует приложение в
`%LOCALAPPDATA%\\TradeSphere`, создаёт ярлыки на рабочем столе и в меню «Пуск»,
добавляет запись в «Приложения и возможности» и умеет удалять себя.
Ссылка: `/download/windows`.

Установка PWA: кнопка **«Установить PWA»** на лендинге или в шапке терминала.
Android — меню браузера → «Установить приложение»; iPhone — Safari → «Поделиться» →
«На экран “Домой”».

## Регистрация и вход

- Страница `/auth` — вход и регистрация по email и паролю.
- Пароли хранятся как PBKDF2-SHA256 (390 000 итераций, соль).
- Сессии — серверные, токен в HttpOnly-cookie `ts_session` (30 дней).
- Аккаунт хранит привязанную подписку; один ключ привязывается к одному аккаунту.
- Вход доступен с любого устройства; выход — в терминале на экране подписки
  или в разделе «Помощь».
- `REQUIRE_AUTH=true` — терминал и API требуют аккаунт.
  `REQUIRE_AUTH=false` — режим без обязательного входа.

### Вход через Google, Яндекс, ВКонтакте и Facebook

Задайте пары ключей в `.env`:

```env
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
YANDEX_CLIENT_ID=
YANDEX_CLIENT_SECRET=
VK_CLIENT_ID=
VK_CLIENT_SECRET=
FACEBOOK_CLIENT_ID=
FACEBOOK_CLIENT_SECRET=
```

В настройках OAuth-приложения пропишите callback:

```text
https://<домен>/api/auth/oauth/google/callback
https://<домен>/api/auth/oauth/yandex/callback
https://<домен>/api/auth/oauth/vk/callback
https://<домен>/api/auth/oauth/facebook/callback
```

Для локального запуска — `http://localhost:8000/api/auth/oauth/<provider>/callback`.

Проверить настройку:

```bash
.venv\Scripts\python.exe tools\oauth_status.py
```
Кнопки соцсетей появляются на `/auth` только для настроенных провайдеров.
OAuth-аккаунт с подтверждённым email привязывается к существующему аккаунту
с тем же email; иначе создаётся новый. Ключ подписки, введённый до OAuth-входа,
активируется автоматически после входа.

## Подписка

Сайт и описание — бесплатно. Терминал и API требуют аккаунт и активную подписку:

| Тариф | Цена | AI-запросов в день |
|-------|------|--------------------|
| PRO | 990 ₽/мес | 30 |
| PREMIUM | 2 490 ₽/мес | 100 |

Пользователь регистрируется на `/auth`, затем в терминале оплачивает подписку
онлайн или активирует выданный ключ. Подписка привязывается к аккаунту.
API также принимает `X-Session-Token` и `X-Subscription-Key` для интеграций.

### Онлайн-оплата

Поддерживаются платёжные системы для России и СНГ:

| Провайдер | Способы | Переменные |
|-----------|---------|------------|
| ЮKassa | карты, СБП, ЮMoney | `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY` |
| СБП | Система быстрых платежей | через ЮKassa: `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY` |
| Robokassa | карты, СБП, кошельки | `ROBOKASSA_LOGIN`, `ROBOKASSA_PASSWORD1`, `ROBOKASSA_PASSWORD2` |
| CloudPayments | карты, СБП | `CLOUDPAYMENTS_PUBLIC_ID`, `CLOUDPAYMENTS_API_SECRET` |
| Payeer | кошельки, криптовалюта | `PAYEER_SHOP_ID`, `PAYEER_SECRET` |
| FreeKassa | карты, СБП, криптовалюта | `FREEKASSA_MERCHANT_ID`, `FREEKASSA_SECRET1`, `FREEKASSA_SECRET2` |

Провайдер появляется в терминале, когда заполнены его ключи.
Проверить настройку платёжных систем:

```bash
.venv\Scripts\python.exe tools\payment_status.py
```
 СБП использует ЮKassa: отдельная кнопка «СБП» появляется вместе с ЮKassa при условии, что в личном кабинете ЮKassa включён способ оплаты СБП.

Webhook / Result URL:

```text
https://<домен>/api/payments/yookassa
https://<домен>/api/payments/robokassa
https://<домен>/api/payments/cloudpayments
https://<домен>/api/payments/payeer
https://<домен>/api/payments/freekassa
```

В терминале пользователь сначала выбирает тариф, после этого появляются
все подключённые способы оплаты. После успешной оплаты подписка выдаётся
автоматически и атомарно: платёж отмечается оплаченным, создаётся/продлевается
подписка, ключ привязывается к аккаунту и показывается пользователю **один раз**.
Повторный webhook не создаёт дубль, а ключ нельзя привязать к другому аккаунту.

### Выдача ключа вручную

Выдать ключ:

```bash
.venv\Scripts\python.exe tools\create_subscription.py --email user@mail.ru --plan pro --days 30
```

Другие команды:

```bash
python tools/create_subscription.py --requests
python tools/create_subscription.py --issue-request 1
python tools/create_subscription.py --list
python tools/create_subscription.py --revoke 2
python tools/create_subscription.py --extend 2 --days 30
```

Управление через HTTP (если задан `ADMIN_TOKEN`):

- `POST /api/admin/subscriptions` — `{email, plan, days, note}`, заголовок `X-Admin-Token`;
- `GET /api/admin/subscription-requests` — заявки с сайта;
- `POST /api/admin/subscription-requests/{id}/issue` — выдать ключ по заявке;
- `POST /api/admin/subscriptions/{id}/revoke` — отозвать.

`REQUIRE_SUBSCRIPTION=false` отключает обязательную подписку (режим владельца).
`REQUIRE_SUBSCRIPTION=true` — рабочее значение по умолчанию.

## Запуск

```bash
cd TradeSphere
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

python web_app.py
# Сайт:     http://localhost:8000
# Терминал: http://localhost:8000/app
```

После запуска откройте `/auth`, зарегистрируйте аккаунт и активируйте ключ
подписки в терминале. Выдать ключ:

```bash
.venv\Scripts\python.exe tools\create_subscription.py --email owner@example.com --plan premium --days 365
```

Или `start.bat` в Windows.

## Настройка

Все ключи и модели задаются в `.env` (шаблон — `.env.example`).

Минимум:

```env
DEEPSEEK_API_KEY=...
# DEEPSEEK_DIRECT_MODEL=deepseek-flash
# DEEPSEEK_VISION_MODEL=
# DEEPSEEK_EFFORT=low
```

Остальное:

- `NEWSAPI_KEY` — необязательный ключ новостей;
- `WEB_PORT` — порт (по умолчанию 8000);
- `RATE_MAX` / `RATE_WINDOW` — лимит API на IP (по умолчанию 60/мин);
- `ENABLED_EXCHANGES` — начальный список бирж;
- `DATABASE_URL` — PostgreSQL, иначе SQLite;
- `REDIS_URL` — общий rate-limit, кэш и лимит AI;
- `DATA_DIR` — каталог данных (БД, кэш, логи).

**Telegram отключён.** `TELEGRAM_ENABLED` по умолчанию `false`; веб-доступ не требует
авторизации. Биржи Binance, Bybit, OKX, Bitget, KuCoin, Gate.io и HTX используют
публичные API без ключей. Выбор бирж сохраняется в SQLite.

## Структура

```
TradeSphere/
├── web_app.py              # FastAPI: лендинг, терминал, API, сканер
├── database.py             # SQLite/PostgreSQL: история, знания, rate-limit
├── db_compat.py            # совместимость SQLite / PostgreSQL
├── settings_store.py       # выбор бирж
├── web_accounts.py         # регистрация, пароли, сессии, OAuth-связи
├── web_oauth.py            # Google / Яндекс / ВКонтакте OAuth
├── subscriptions.py        # веб-подписки: ключи, сроки, лимиты
├── tools/create_subscription.py
├── payments.py             # адаптеры ЮKassa, Robokassa, CloudPayments, Payeer, FreeKassa
├── web_payments.py         # платежи аккаунтов и выдача подписки
├── telegram_auth.py        # legacy-таблицы пользователей (Telegram отключён)
├── telegram_bot.py         # legacy-бот, по умолчанию не запускается
├── prompts.py              # системные промты AI
├── trading_knowledge.py    # энциклопедия трейдинга для AI
├── api/
│   ├── openrouter.py       # DeepSeek: текст + vision
│   ├── deepseek_client.py  # DeepSeek для фонового сканера
│   ├── exchange.py         # свечи и цены 7 бирж, спот/перпетуал
│   ├── indicators.py       # 20+ индикаторов, конфлюэнс, уровни
│   ├── signal_scanner.py   # фоновый сканер сигналов
│   ├── market_digest.py    # рыночный дайджест
│   ├── coingecko.py        # CoinGecko
│   ├── brave.py            # NewsAPI
│   ├── market_context.py   # yfinance: индексы, акции, сырьё
│   ├── investing_parser.py # Investing.com (форекс)
│   ├── web_reader.py       # текст статей по URL
│   └── pdf_reader.py       # текст PDF
├── assets/windows/         # Setup.exe, ярлык, иконка, удаление
├── tools/windows_app/      # C# исходники и build.ps1
├── web_static/
│   ├── index.html          # лендинг
│   ├── landing.css / .js
│   ├── auth.html / .css / .js  # вход и регистрация
│   ├── app.html            # терминал
│   ├── app.js / style.css
│   ├── manifest.webmanifest
│   ├── sw.js
│   ├── favicon.svg
│   └── icons/
├── deploy/                 # Docker Compose cluster, Nginx, K8s
├── tests/
└── worker.py               # отдельный worker сканера (кластер)
```

## API

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/api/health` | Health-check |
| POST | `/api/auth/register` | Регистрация |
| POST | `/api/auth/login` | Вход |
| POST | `/api/auth/logout` | Выход |
| GET | `/api/auth/config` | Конфигурация веб-режима и OAuth |
| GET | `/api/auth/me` | Текущий аккаунт и подписка |
| GET | `/api/auth/oauth/{provider}/start` | Начать OAuth-вход |
| GET | `/api/auth/oauth/{provider}/callback` | Callback OAuth |
| GET | `/api/plan` | Тариф и статус подписки |
| GET | `/api/subscription/plans` | Тарифы |
| GET | `/api/subscription` | Статус текущей подписки |
| GET | `/api/payments/providers` | Доступные платёжные системы |
| POST | `/api/payments/create` | Создать платёж и получить ссылку |
| GET | `/api/payments/key` | Получить выданный ключ один раз |
| POST | `/api/payments/yookassa` | Webhook ЮKassa |
| POST | `/api/payments/robokassa` | Result URL Robokassa |
| POST | `/api/payments/cloudpayments` | Webhook CloudPayments |
| POST | `/api/payments/payeer` | Result URL Payeer |
| POST | `/api/payments/freekassa` | Notification FreeKassa |
| POST | `/api/subscription/activate` | Активировать ключ |
| POST | `/api/subscription/logout` | Выйти из подписки |
| POST | `/api/subscription/request` | Заявка на подписку |
| POST | `/api/analyze-chart` | Анализ графика по фото |
| POST | `/api/signal` | Торговый сигнал |
| POST | `/api/recommend` | Прогноз актива |
| POST | `/api/consult` | Вопрос консультанту |
| GET | `/api/exchange-prices` | Цены на биржах (спот + перпетуал) |
| GET | `/api/signal/pairs` | Активы по категориям |
| GET/PUT | `/api/settings` | Биржи |
| GET | `/api/market-digest` | Рыночный дайджест |
| GET | `/api/knowledge` | База знаний |
| POST | `/api/knowledge/url` | Добавить статью |
| POST | `/api/knowledge/pdf` | Загрузить PDF |
| DELETE | `/api/knowledge/{id}` | Удалить источник |
| POST | `/api/knowledge/clear` | Очистить базу |
| GET | `/api/history` | История запросов |
| POST | `/api/history/clear` | Очистить историю |

## Масштабирование

- `DATABASE_URL` — PostgreSQL;
- `REDIS_URL` — общий лимит и кэш;
- `RUN_BACKGROUND_TASKS=false` на web-инстансах;
- `python worker.py` — отдельный worker сканера;
- `deploy/docker-compose.scale.yml` — 8 app-инстансов, Nginx, PostgreSQL, Redis,
  worker, Prometheus и Grafana;
- `deploy/k8s.yaml` — поды, HPA, worker, Ingress.

Без `DATABASE_URL` приложение работает на SQLite.

## Тесты

```bash
.venv\Scripts\python -m pytest -q -m "not network and not e2e"
```

E2E-тесты запускаются против работающего сервера на `http://127.0.0.1:8000`
(маркер `e2e`). Telegram для них не нужен. Для защищённых API задайте
`TEST_SESSION_TOKEN` и `TEST_SUBSCRIPTION_KEY` или запустите тестовый сервер с
`REQUIRE_AUTH=false` и `REQUIRE_SUBSCRIPTION=false`.
