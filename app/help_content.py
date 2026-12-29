# TradeSphere — содержимое раздела «ПОМОЩЬ» (RU / EN)

HELP_RU = r"""# T R A D E S P H E R E
## Полное руководство пользователя · AI-терминал трейдера · Windows

~~Оглавление (нажмите на пункт для перехода):~~

[TOC]Быстрый старт за 5 шагов|sec_quick
[TOC]1. Настройка нейросети (AI)|sec_ai
[TOC]2. Новостные сервисы (12 API)|sec_news
[TOC]3. Биржи и рыночные данные|sec_ex
[TOC]4. Статус ONLINE/OFFLINE|sec_status
[TOC]5. Анализ графика по скриншоту|sec_chart
[TOC]6. Торговые сигналы|sec_signals
[TOC]7. Сравнение цен на биржах|sec_compare
[TOC]8. Прогноз активов|sec_forecast
[TOC]9. Консультант|sec_consult
[TOC]10. База знаний|sec_kb
[TOC]11. Калькулятор позиции|sec_calc
[TOC]12. Данные, безопасность, .env|sec_data
[TOC]13. Частые проблемы и решения|sec_help
[TOC]14. Советы и дисклеймер|sec_tips

> [quick] БЫСТРЫЙ СТАРТ ЗА 5 ШАГОВ
- **Шаг 1.** Откройте раздел __НАСТРОЙКИ__ в левом меню.
- **Шаг 2.** В блоке __НЕЙРОСЕТЬ (AI)__ выберите провайдера (например, DeepSeek или OpenAI), нажмите __ВСТАВИТЬ__ рядом с полем API-ключа или вставьте ключ через __Ctrl+V__.
- **Шаг 3.** Выберите модель (кнопка __ЗАГРУЗИТЬ МОДЕЛИ__ подтянет актуальный список) и нажмите __СОХРАНИТЬ НАСТРОЙКИ__, затем __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__.
- **Шаг 4.** При необходимости добавьте ключ новостного сервиса в блоке __НОВОСТНЫЕ СЕРВИСЫ__ и нажмите __СОХРАНИТЬ НОВОСТИ__.
- **Шаг 5.** В шапке должен гореть статус **ONLINE**, а рядом — строка **AI: Провайдер · Модель**. Теперь работают АНАЛИЗ, СИГНАЛЫ, ПРОГНОЗ и остальные разделы.
~~Подсказка: разделы СРАВНЕНИЕ ЦЕН и КАЛЬКУЛЯТОР работают даже без AI-ключа.~~

> [ai] 1. НЕЙРОСЕТЬ (AI) — ПОДКЛЮЧЕНИЕ И ВЫБОР
- **Выбор провайдера.** В выпадающем списке __Нейросеть / провайдер__ доступны 25 нейросетей:
  ~~Крипто/универсальные:~~ **DeepSeek**, **OpenAI (ChatGPT)**, **Anthropic (Claude)**, **Google Gemini**, **xAI (Grok)**.
  ~~Агрегаторы и быстрые API:~~ **OpenRouter** (сотни моделей в одном ключе), **Groq**, **Mistral AI**, **Together AI**, **Perplexity**.
  ~~Специализированные:~~ **Fireworks**, **DeepInfra**, **Cerebras**, **SambaNova**, **Nebius**, **Novita**, **Moonshot (Kimi)**, **Zhipu (GLM)**, **Alibaba Qwen (DashScope)**, **MiniMax**, **SiliconFlow**, **Hyperbolic**.
  ~~Локально без оплаты:~~ **Ollama** (http://localhost:11434/v1), **LM Studio** (http://localhost:1234/v1).
  ~~Свой сервер:~~ **Свой сервер (OpenAI-совместимый)** — укажите Base URL вида https://api.example.com/v1.
- **Вставка API-ключа.** Три способа: кнопка __ВСТАВИТЬ__ (берёт текст из буфера), сочетание __Ctrl+V__ (на macOS __Cmd+V__) или правый клик по полю → __Вставить__. При вставке автоматически удаляются пробелы, переносы строк и кавычки — ключ сохраняется корректно.
- **Безопасность ключа.** Ключ хранится локально в базе SQLite, в интерфейсе показывается только маска вида **sk-a****1234**. Повторно вводить его при запуске не нужно. Чтобы удалить ключ — отметьте __Удалить сохранённый ключ__ и нажмите __СОХРАНИТЬ НАСТРОЙКИ__.
- **Модель.** Выберите из списка провайдера или впишите название вручную. Кнопка __ЗАГРУЗИТЬ МОДЕЛИ__ делает запрос к API провайдера и обновляет список. Для DeepSeek по умолчанию используется **deepseek-flash** — по документации DeepSeek это модель DeepSeek-V4.1-Flash-1214, она поддерживает Vision (изображения); также доступна deepseek-v4-pro (без Vision).
- **VISION · АНАЛИЗ СКРИНШОТОВ.** Отдельный раздел в настройках со своим API-ключом и списком только vision-моделей (поддерживающих изображения). Для DeepSeek — **deepseek-flash** (DeepSeek-V4.1-Flash-1214, Vision), для OpenAI/Claude/Gemini/Groq/xAI/Mistral — их vision-модели. На базе OpenRouter добавлены бесплатные vision-модели с пометкой FREE: google/gemma-4-31b-it:free, google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, openrouter/free и др. Если vision-провайдер совпадает с основным AI, можно не вводить отдельный ключ — используется основной.
- **Base URL.** Обычно подставляется автоматически при выборе провайдера. Меняйте только для своего сервера или прокси.
- **Кнопки.** __СОХРАНИТЬ НАСТРОЙКИ__ — записать провайдера, ключ, модель и Base URL. __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__ — сохранить и проверить доступ к API (запрос списка моделей). __ЗАГРУЗИТЬ МОДЕЛИ__ — сохранить и получить живой список моделей.
~~Если ключ взят из .env (резервный вариант), под подсказкой появится пометка «сейчас используется ключ из .env». Сохранённый в настройках ключ всегда имеет приоритет.~~

> [news] 2. НОВОСТНЫЕ СЕРВИСЫ — 12 API
- **Как устроено.** Блок __НОВОСТНЫЕ СЕРВИСЫ__ работает так же, как выбор нейросети: в списке __Новостной сервис__ выберите сервис или режим **Авто (любой с ключом)**. Под списком появятся описание, бесплатный лимит и ссылка «Где взять», кнопка __ОТКРЫТЬ САЙТ__ откроет страницу регистрации.
- **Ключ.** Вставьте ключ кнопкой __ВСТАВИТЬ__ или __Ctrl+V__, затем __СОХРАНИТЬ НОВОСТИ__. У каждого сервиса хранится свой ключ — переключение между сервисами не затирает остальные. __ОЧИСТИТЬ__ удаляет ключ только выбранного сервиса.
- **Проверка.** __ПРОВЕРИТЬ НОВОСТИ__ сохраняет настройки и запрашивает свежие новости по теме «bitcoin market»; результат показывается под кнопками.
- **Авто-режим.** Использует выбранный сервис (если задан) или первый доступный ключ; при ошибке автоматически пробует следующий сервис с ключом.
- **Доступные сервисы и где взять ключ:**
* **NewsAPI.org** — 100 запросов/день (локальный запуск) — ((newsapi.org/register|https://newsapi.org/register))
* **GNews** — 100 запросов/день — ((gnews.io|https://gnews.io/))
* **NewsData.io** — 200 кредитов/день — ((newsdata.io/register|https://newsdata.io/register))
* **Marketaux** — 100 запросов/день, тональность — ((marketaux.com|https://www.marketaux.com/))
* **Finnhub** — 60 запросов/минуту — ((finnhub.io/register|https://finnhub.io/register))
* **Alpha Vantage** — 25 запросов/день, NEWS_SENTIMENT — ((alphavantage.co|https://www.alphavantage.co/support/#api-key))
* **Polygon.io** — 5 запросов/минуту — ((polygon.io|https://polygon.io/dashboard/signup))
* **Currents API** — 600 запросов/день — ((currentsapi.services|https://currentsapi.services/en/register))
* **Mediastack** — 500 запросов/месяц — ((mediastack.com|https://mediastack.com/signup))
* **CryptoPanic** — крипто-новости, бесплатный тариф — ((cryptopanic.com|https://cryptopanic.com/developers/api/))
* **Financial Modeling Prep** — 250 запросов/день — ((financialmodelingprep.com|https://site.financialmodelingprep.com/developer/docs))
* **Tiingo** — 1000 запросов/день — ((tiingo.com|https://www.tiingo.com/account/api/token))
- **Где используются.** Новости добавляются в контекст раздела **ПРОГНОЗ** (и новостной контекст AI). Если ключ не задан — прогноз строится без новостей, остальные разделы работают.

> [ex] 3. БИРЖИ И РЫНОЧНЫЕ ДАННЫЕ
- В блоке __БИРЖА__ выберите одну биржу (**Binance**, **Bybit**, **OKX**, **Bitget**, **KuCoin**, **Gate.io**, **HTX**) — тогда она используется исключительно везде: в сигналах, сравнении цен и анализе графика; или выберите «Все биржи» — и нажмите __СОХРАНИТЬ БИРЖУ__.
- Приватные ключи бирж не нужны: используются публичные API (свечи, цены спот/перпетуал). Выбранные биржи влияют на сравнение цен и сигналы.
- Для валют, сырья и акций данные берутся через yfinance; для форекса дополнительно пробует Investing.com.

> [status] 4. СТАТУС ONLINE / OFFLINE И АВТОПОДКЛЮЧЕНИЕ
- **Проверка интернета** выполняется при запуске и каждые 30 секунд (ping Binance). В шапке отображается **● ONLINE** (зелёный) или **● OFFLINE** (красный).
- **AI: Провайдер · Модель** — активная нейросеть. При старте программа сама делает прогрев подключения к API провайдера; при успехе появляется пометка **подключено**.
- !!Если в шапке «AI не настроен»!! — откройте НАСТРОЙКИ, вставьте ключ и сохраните. Без этого AI-разделы (Анализ, Сигналы, Прогноз, Консультант) не запустятся.

> [chart] 5. АНАЛИЗ ГРАФИКА ПО СКРИНШОТУ
- **Шаг 1. Скриншот.** Нажмите на область __НАЖМИТЕ, ЧТОБЫ ВЫБРАТЬ СКРИНШОТ__ и выберите файл **PNG / JPG / JPEG / WEBP / BMP** до 30 МБ, либо нажмите __ВСТАВИТЬ СКРИНШОТ__ / __Ctrl+V__ — изображение берётся прямо из буфера обмена (Windows Win+Shift+S или PrtSc). Файл проверяется на корректность, имя и размер появятся в области выбора.
- **Шаг 2. Биржа/платформа.** Выберите место, откуда скриншот:
* ~~Криптобиржи~~ (Binance, Bybit, OKX, Bitget, KuCoin, Gate.io, HTX, BitMEX) — учитываются funding, open interest, спот/перпетуал.
* ~~MT4 / MT5~~ — учитываются спред Bid/Ask, торговые сессии, серверное время брокера, свопы; свечи H1/H4 важнее мелких ТФ.
* ~~TradingView~~ — агрегированные данные, время UTC/локальное, объекты рисования.
* ~~Бинарные опционы~~ (Deriv, Pocket Option, Quotex, Olymp Trade, Binomo) — экспайр 3–5 свечей, OTC-котировки, заполняется блок **binary_setup**.
* ~~Авто / Другое~~ — платформа определяется по интерфейсу.
- **Шаг 3. Таймфрейм.** S5, S10, S15, S30, M1, M5, M15, M30, H1, H4, D1 или **Авто** — подсказка для AI.
- **Шаг 4. Пожелания.** Необязательно, но полезно: укажите тикер и стиль, например **BTC скальпинг**, **EURUSD H1**, **XAUUSD свинг**. Если в тексте найден актив (BTC, ETH, SOL, EURUSD, XAUUSD, AAPL и др.), программа автоматически подгружает реальные свечи, индикаторы и цены спот/перпетуал и сверяет их со скриншотом.
- **Шаг 5. База знаний.** Галочка __Использовать базу знаний__ добавляет релевантные статьи и PDF из раздела ЗНАНИЯ.
- **Шаг 6.** Нажмите __ЗАПУСТИТЬ АНАЛИЗ__. Изображение повышается по контрасту/резкости/яркости и отправляется в vision-модель.
- **Что показывает результат:**
* **Решение:** ПОКУПКА / ПРОДАЖА / ОЖИДАНИЕ, уверенность %, актив, таймфрейм.
* **Торговый план:** цена входа, стоп-лосс, тейк-профиты, R/R, стратегия, условие отмены.
* **Бинарные опционы:** экспайр, выплата %, OTC-флаг, примечание (для бинарных платформ).
* **Цены на биржах:** спот и перпетуал, максимум/минимум/средняя, расхождение.
* **Чтение скриншота:** платформа, тикер, цена, свечи, объём, поддержки/сопротивления, индикаторы, осцилляторы, паттерны.
* **Детальный анализ:** структура рынка, тренд, моментум, объём, уровни, мульти-ТФ, контекст биржи, логика входа, риски.
* **Сценарии:** бычий и медвежий; **рассчитанные индикаторы** (RSI, MACD, EMA, BB, ADX, ATR, Stochastic, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, уровни, дивергенции, конфлюэнс).
* **Предупреждения** — ограничения анализа и риски.
- **Цвета ответа:** **зелёный неон** — покупка, тейк-профит, прибыль, заголовки; !!красный!! — продажа, стоп-лосс, риски, ошибки; __жёлтый__ — предупреждения, R/R, уверенность, разница.
- **Кэш:** повторный анализ того же скриншота с теми же параметрами в течение 10 минут возвращается мгновенно.
~~Совет: используйте несжатый PNG, увеличивайте масштаб графика, указывайте тикер в пожеланиях — точность распознавания заметно выше.~~

> [signals] 6. ТОРГОВЫЕ СИГНАЛЫ
- **Параметры:** категория (**Крипта**, **Валюты**, **Сырьё**, **Акции**), актив (100 криптопар, 50+ валютных пар, металлы/энергия/сырьё, 118 акций), таймфрейм (**1m…1d**), биржа/платформа (только выбранная в настройках).
- **Данные:** для крипты — свечи с выбранной биржи (перпетуал), при недоступности параллельно с Binance, Bybit и OKX; для валют/сырья/акций — yfinance; для форекса дополнительно Investing.com.
- **Индикаторы:** RSI, MACD, EMA, Bollinger, ADX, Stochastic, ATR, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, поддержки/сопротивления, паттерны, дивергенции, конфлюэнс.
- **Результат:** сигнал ЕСТЬ / НЕТ, направление **ПОКУПКА/ПРОДАЖА**, уверенность, вход, стоп-лосс, тейк-профит 1 и 2, R/R, время сделки, конфлюэнс, ключевые уровни, цены на биржах, значения индикаторов, обоснование и условие отмены.
- !!Если подтверждений меньше 3 — AI выдаёт «НЕ ТОРГОВАТЬ»!! — это защита от слабых входов.

> [compare] 7. СРАВНЕНИЕ ЦЕН НА БИРЖАХ
- Введите монету (BTC, ETH, SOL… или свой тикер) и нажмите __СРАВНИТЬ ЦЕНЫ__. Раздел работает без AI-ключа.
- Опрашиваются 7 бирж по **СПОТ** и **ПЕРПЕТУАЛ** (USDT-контракты) параллельно.
- Показывается: цена каждой биржи, максимальная и минимальная, средняя, разница в долларах и %, пометка выбранной биржи.
- **Норма расхождения** крупных бирж — до 0.05%. Больше — узкая ликвидность, разные сети/токены или локальный арбитраж.

> [forecast] 8. ПРОГНОЗ АКТИВОВ
- Категория **crypto / stocks / nft** и запрос. Пустой запрос — подборка топ-активов; можно перечислить тикеры (**ETH, SOL, AVAX**) или задать вопрос (**3 монеты на год**).
- **Источники:** CoinGecko (топ-20, тренды, обзор рынка, снапшоты монет), выбранный новостной сервис (если задан ключ), база знаний.
- **Ответ:** список рекомендаций с ценой, целями на неделю/месяц/год (проценты и цены), уровнем риска, вероятностью, обоснованием; источники.

> [consult] 9. КОНСУЛЬТАНТ
- Введите вопрос по теханализу, стратегиям, риск-менеджменту, психологии или терминам и нажмите __СПРОСИТЬ__.
- AI отвечает текстом с учётом базы знаний: разбор ситуаций, объяснение индикаторов, расчёт рисков, план действий.

> [kb] 10. БАЗА ЗНАНИЙ
- **URL статьи:** вставьте ссылку http/https, при желании название, нажмите __ДОБАВИТЬ URL__ — страница скачивается, текст извлекается и разбивается на фрагменты.
- **PDF:** нажмите __ЗАГРУЗИТЬ PDF__, выберите файл до 20 МБ — текст извлекается и индексируется.
- Список источников показывает число фрагментов и дату. __УДАЛИТЬ ВЫБРАННОЕ__ удаляет один источник, __ОЧИСТИТЬ ВСЁ__ — всю базу. Лимит — 200 фрагментов.
- База используется в АНАЛИЗЕ ГРАФИКА (при включённой галочке), ПРОГНОЗЕ и КОНСУЛЬТАНТЕ.

> [calc] 11. КАЛЬКУЛЯТОР ПОЗИЦИИ
- Поля: **Депозит $**, **Риск на сделку %**, **Плечо**, **Цена входа**, **Стоп-лосс**, **Тейк-профит**, направление **LONG — покупка** / **SHORT — продажа**.
- Проверка корректности: для LONG стоп ниже входа, тейк выше; для SHORT — наоборот.
- Расчёт:
* Риск в деньгах = **Депозит × Риск% ÷ 100**.
* Размер позиции = **(Риск ÷ |Вход − Стоп|) × Вход**.
* Количество единиц = **Риск ÷ |Вход − Стоп|**.
* Маржа = **Размер позиции ÷ Плечо**; нужное плечо = **Позиция ÷ Депозит**.
* Потенциальная прибыль = **Количество × |Тейк − Вход|**; R/R = **|Тейк − Вход| ÷ |Вход − Стоп|**.
~~Пример: депозит $1000, риск 1% = $10; вход 65000, стоп 64000 → риск на единицу 1000 → 0.01 BTC, позиция $650, при плече 1x маржа $650.~~

> [data] 12. ГДЕ ХРАНЯТСЯ ДАННЫЕ И БЕЗОПАСНОСТЬ
- **База SQLite:** для установленного exe — **%APPDATA%\\TradeSphere\\tradesphere.db**; при запуске из исходников — `tradesphere.db` в корне проекта. Там настройки AI, ключи новостей, выбранные биржи, история запросов и база знаний.
- **Логи:** `%APPDATA%\\TradeSphere\\logs\\tradesphere.log` (ротация до 3 файлов по 5 МБ).
- **Файл .env** рядом с программой или в `%APPDATA%\\TradeSphere\\.env` может задавать резервные ключи: `DEEPSEEK_API_KEY`, `NEWSAPI_KEY`, `FINNHUB_API_KEY`, `GNEWS_API_KEY` и др. Сохранённые в приложении значения имеют приоритет.
- **Приватность:** приватные ключи бирж не используются и не запрашиваются. API-ключ нейросети отправляется только выбранному вами AI-провайдеру, ключ новостей — только выбранному новостному сервису.
- **Перенос/сброс:** скопируйте или удалите `tradesphere.db` (предварительно закройте программу), чтобы перенести или сбросить настройки и базу знаний.

> [help] 13. ЧАСТЫЕ ПРОБЛЕМЫ И РЕШЕНИЯ
x **«Нейросеть не настроена»** — откройте НАСТРОЙКИ, выберите провайдера, вставьте ключ, нажмите СОХРАНИТЬ НАСТРОЙКИ.
x **401 / 403** — неверный или просроченный API-ключ, закончились средства/лимит, либо провайдер недоступен в вашем регионе. Проверьте ключ в личном кабинете провайдера.
x **404** — неверная модель или Base URL. Нажмите ЗАГРУЗИТЬ МОДЕЛИ и выберите модель из списка; для своего сервера проверьте /v1 в адресе.
x **429 / rate limit** — исчерпан лимит запросов. Подождите или выберите другого провайдера/модель.
x **Таймаут / «недоступен после 3 попыток»** — нет интернета, провайдер временно недоступен или не запущен локальный сервер. Для Ollama проверьте http://localhost:11434/v1, для LM Studio — http://localhost:1234/v1.
x **Новости не загружаются** — проверьте ключ новостного сервиса кнопкой ПРОВЕРИТЬ НОВОСТИ; у бесплатных тарифов есть дневные лимиты; в режиме «Авто» программа пробует следующий сервис.
x **«Недостаточно данных для актива»** — биржа не отдала 30+ свечей: проверьте тикер (например BTC/USDT) и таймфрейм.
x **«Нет котировок по символу»** — проверьте правильность тикера (BTC, ETH, SOL…).
x **Скриншот читается плохо** — используйте несжатый PNG, увеличьте масштаб графика, выберите правильную биржу/платформу, укажите тикер в пожеланиях и выберите vision-модель.
x **DeepSeek и скриншоты** — убедитесь, что выбрана модель **deepseek-flash** (Vision, V4.1-Flash-1214) и в Vision-модели стоит **deepseek-flash** (подставляется автоматически). Модель deepseek-v4-pro картинки не принимает.
x **Скриншот не вставляется из буфера** — сначала сделайте снимок (Win+Shift+S / PrtSc), затем нажмите ВСТАВИТЬ СКРИНШОТ; либо выберите файл кнопкой выбора.
x **OFFLINE в шапке** — проверьте подключение к интернету; без сети рыночные данные и AI недоступны.
x **Медленный ответ** — выберите более быструю модель (Groq, DeepSeek, Gemini Flash) или уменьшите размер скриншота.
x **Ключ вставился с пробелами/кавычками** — нажмите ВСТАВИТЬ ещё раз: программа сама очищает пробелы, переносы и кавычки.

> [tips] 14. ПОЛЕЗНЫЕ СОВЕТЫ И ДИСКЛЕЙМЕР
- **Быстрая вставка:** ключи AI и новостей вставляются кнопкой __ВСТАВИТЬ__, через __Ctrl+V__ или правый клик → __Вставить__.
- **Проверка после изменений:** после смены провайдера, модели или ключа всегда нажимайте __ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ__.
- **Один ключ — один сервис:** можно сохранить ключи нескольких AI-провайдеров и новостных сервисов и переключаться между ними без повторного ввода.
- **Качество сигнала:** указывайте биржу, таймфрейм и тикер — AI точнее сверяет скриншот с реальными свечами и ценами.
- **Риск-менеджмент:** перед сделкой считайте объём в КАЛЬКУЛЯТОРЕ; используйте стоп-лосс и риск 1–2% на сделку.
! **ВАЖНО:** TradeSphere — аналитический инструмент, а не инвестиционная рекомендация. Нейросеть может ошибаться, рыночные данные могут запаздывать. Торгуйте только на сумму, потерю которой готовы принять, и всегда используйте стоп-лосс.
"""

HELP_EN = r"""# T R A D E S P H E R E
## Full User Guide · AI Trading Terminal · Windows

~~Table of contents (click an item to jump):~~

[TOC]Quick start in 5 steps|sec_quick
[TOC]1. AI provider setup|sec_ai
[TOC]2. News services (12 APIs)|sec_news
[TOC]3. Exchanges and market data|sec_ex
[TOC]4. ONLINE/OFFLINE status|sec_status
[TOC]5. Chart analysis from screenshot|sec_chart
[TOC]6. Trading signals|sec_signals
[TOC]7. Exchange price comparison|sec_compare
[TOC]8. Asset forecast|sec_forecast
[TOC]9. Consultant|sec_consult
[TOC]10. Knowledge base|sec_kb
[TOC]11. Position calculator|sec_calc
[TOC]12. Data, security, .env|sec_data
[TOC]13. Troubleshooting|sec_help
[TOC]14. Tips and disclaimer|sec_tips

> [quick] QUICK START IN 5 STEPS
- **Step 1.** Open **SETTINGS** in the left sidebar.
- **Step 2.** In **NEURAL NETWORK (AI)** choose a provider (DeepSeek, OpenAI, etc.), click __PASTE__ next to the API key field or press __Ctrl+V__.
- **Step 3.** Pick a model (__LOAD MODELS__ fetches the live list), click __SAVE SETTINGS__, then __TEST CONNECTION__.
- **Step 4.** Optionally add a news API key in __NEWS SERVICES__ and click __SAVE NEWS__.
- **Step 5.** The header should show **ONLINE** and **AI: Provider · Model**. Chart analysis, signals, forecast and other AI sections are now ready.
~~Tip: COMPARE PRICES and CALCULATOR work even without an AI key.~~

> [ai] 1. NEURAL NETWORK (AI) — CONNECTION AND SELECTION
- **Provider.** The __AI provider__ dropdown offers 25 neural networks:
  ~~General / crypto:~~ **DeepSeek**, **OpenAI (ChatGPT)**, **Anthropic (Claude)**, **Google Gemini**, **xAI (Grok)**.
  ~~Aggregators and fast APIs:~~ **OpenRouter** (hundreds of models with one key), **Groq**, **Mistral AI**, **Together AI**, **Perplexity**.
  ~~Specialized:~~ **Fireworks**, **DeepInfra**, **Cerebras**, **SambaNova**, **Nebius**, **Novita**, **Moonshot (Kimi)**, **Zhipu (GLM)**, **Alibaba Qwen (DashScope)**, **MiniMax**, **SiliconFlow**, **Hyperbolic**.
  ~~Local, no payment:~~ **Ollama** (http://localhost:11434/v1), **LM Studio** (http://localhost:1234/v1).
  ~~Custom:~~ **Custom server (OpenAI-compatible)** — enter a Base URL like https://api.example.com/v1.
- **Pasting the API key.** Three ways: __PASTE__ button (from clipboard), __Ctrl+V__ (__Cmd+V__ on macOS), or right-click the field → __Paste__. Spaces, line breaks and quotes are removed automatically.
- **Key security.** The key is stored locally in SQLite and shown only as a mask like **sk-a****1234**. To delete it, tick __Delete saved key__ and click __SAVE SETTINGS__.
- **Model.** Pick from the provider list or type a name manually. __LOAD MODELS__ requests the live model list from the provider API. DeepSeek defaults to **deepseek-flash**, which the DeepSeek docs identify as DeepSeek-V4.1-Flash-1214 with Vision (images) support; deepseek-v4-pro has no Vision.
- **VISION · SCREENSHOT ANALYSIS.** A separate settings section with its own API key and a list of vision-only models (image-capable). DeepSeek uses **deepseek-flash** (DeepSeek-V4.1-Flash-1214, Vision); OpenAI/Claude/Gemini/Groq/xAI/Mistral use their vision models. OpenRouter provides free vision models marked FREE: google/gemma-4-31b-it:free, google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-super-vl:free, openrouter/free and more. If the Vision provider matches the main AI provider, no separate key is needed — the main key is used.
- **Base URL.** Filled automatically; change only for a custom server or proxy.
- **Buttons.** __SAVE SETTINGS__ — store provider, key, model and Base URL. __TEST CONNECTION__ — save and verify API access (models request). __LOAD MODELS__ — save and load the current model list.
~~If the key comes from .env (fallback), a note says “currently using key from .env”. A key saved in settings always takes priority.~~

> [news] 2. NEWS SERVICES — 12 APIS
- **Layout.** __NEWS SERVICES__ works just like AI selection: choose a service in the __News service__ dropdown or **Auto (any with key)**. Below it you see the description, free limit, “Where to get” link, and the __OPEN SITE__ button.
- **Key.** Paste the key with __PASTE__ or __Ctrl+V__, then __SAVE NEWS__. Each service keeps its own key; switching services never overwrites other keys. __CLEAR__ removes only the selected service key.
- **Test.** __TEST NEWS__ saves settings and requests fresh news for “bitcoin market”; the result appears under the buttons.
- **Auto mode.** Uses the selected service if its key is set, otherwise the first available key; on error it tries the next configured service automatically.
- **Services and where to get a key:**
* **NewsAPI.org** — 100 requests/day (local run) — ((newsapi.org/register|https://newsapi.org/register))
* **GNews** — 100 requests/day — ((gnews.io|https://gnews.io/))
* **NewsData.io** — 200 credits/day — ((newsdata.io/register|https://newsdata.io/register))
* **Marketaux** — 100 requests/day, sentiment — ((marketaux.com|https://www.marketaux.com/))
* **Finnhub** — 60 requests/minute — ((finnhub.io/register|https://finnhub.io/register))
* **Alpha Vantage** — 25 requests/day, NEWS_SENTIMENT — ((alphavantage.co|https://www.alphavantage.co/support/#api-key))
* **Polygon.io** — 5 requests/minute — ((polygon.io|https://polygon.io/dashboard/signup))
* **Currents API** — 600 requests/day — ((currentsapi.services|https://currentsapi.services/en/register))
* **Mediastack** — 500 requests/month — ((mediastack.com|https://mediastack.com/signup))
* **CryptoPanic** — crypto news, free tier — ((cryptopanic.com|https://cryptopanic.com/developers/api/))
* **Financial Modeling Prep** — 250 requests/day — ((financialmodelingprep.com|https://site.financialmodelingprep.com/developer/docs))
* **Tiingo** — 1000 requests/day — ((tiingo.com|https://www.tiingo.com/account/api/token))
- **Usage.** News is added to FORECAST context and AI news context. Without a key, forecast works without news.

> [ex] 3. EXCHANGES AND MARKET DATA
- In __EXCHANGE__ choose one exchange (**Binance**, **Bybit**, **OKX**, **Bitget**, **KuCoin**, **Gate.io**, **HTX**) — it will be used exclusively everywhere (signals, price comparison, chart analysis) — or choose “All exchanges”, then click __SAVE EXCHANGE__.
- No private exchange keys are needed: public APIs are used for candles and spot/perpetual prices. Selected exchanges affect price comparison and signals.
- Forex, commodities and stocks use yfinance data; forex additionally tries Investing.com.

> [status] 4. ONLINE / OFFLINE AND AUTO-CONNECTION
- **Internet check** runs at startup and every 30 seconds (Binance ping). Header shows **● ONLINE** (green) or **● OFFLINE** (red).
- **AI: Provider · Model** is the active neural network. At startup the app warms up the provider connection and shows **connected** on success.
- !!If the header says “AI is not configured”!! — open SETTINGS, paste a key and save. AI sections will not start without it.

> [chart] 5. CHART ANALYSIS FROM A SCREENSHOT
- **Step 1. Screenshot.** Click __CLICK TO SELECT A SCREENSHOT__ and choose **PNG / JPG / JPEG / WEBP / BMP** up to 30 MB, or press __PASTE SCREENSHOT__ / __Ctrl+V__ to paste directly from the clipboard (Windows Win+Shift+S or PrtSc). The file is validated and its name/size is shown.
- **Step 2. Exchange/platform.** Choose where the screenshot came from:
* ~~Crypto exchanges~~ (Binance, Bybit, OKX, Bitget, KuCoin, Gate.io, HTX, BitMEX) — funding, open interest, spot/perpetual are taken into account.
* ~~MT4 / MT5~~ — Bid/Ask spread, trading sessions, broker server time, swaps; H1/H4 matter more than low timeframes.
* ~~TradingView~~ — aggregated data, UTC/local time, drawing objects.
* ~~Binary options~~ (Deriv, Pocket Option, Quotex, Olymp Trade, Binomo) — 3–5 candle expiry, OTC quotes, fills **binary_setup**.
* ~~Auto / Other~~ — platform is detected from the screenshot.
- **Step 3. Timeframe.** S5, S10, S15, S30, M1, M5, M15, M30, H1, H4, D1 or **Auto**.
- **Step 4. Preferences.** Optional but useful: ticker and style, e.g. **BTC scalping**, **EURUSD H1**, **XAUUSD swing**. If an asset is found (BTC, ETH, SOL, EURUSD, XAUUSD, AAPL, etc.), the app loads real candles, indicators and spot/perpetual prices to verify the screenshot.
- **Step 5. Knowledge base.** Tick __Use knowledge base__ to add relevant articles/PDF from KNOWLEDGE.
- **Step 6.** Click __RUN ANALYSIS__. The image contrast/sharpness/brightness is enhanced and sent to the vision model.
- **Result fields:**
* **Decision:** BUY / SELL / WAIT, confidence %, asset, timeframe.
* **Trade plan:** entry price, stop-loss, take-profits, R/R, strategy, invalidation.
* **Binary options:** expiry, payout %, OTC flag, note.
* **Exchange prices:** spot and perpetual, highest/lowest/average, spread.
* **Screenshot reading:** platform, ticker, price, candles, volume, supports/resistances, indicators, oscillators, patterns.
* **Detailed analysis:** market structure, trend, momentum, volume, levels, multi-TF, exchange context, entry logic, risks.
* **Scenarios:** bull and bear; **calculated indicators** (RSI, MACD, EMA, BB, ADX, ATR, Stochastic, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, levels, divergences, confluence).
* **Warnings** — analysis limitations and risks.
- **Colors:** **green neon** — buy, take-profit, profit, headings; !!red!! — sell, stop-loss, risks, errors; __yellow__ — warnings, R/R, confidence, spread.
- **Cache:** repeating the same screenshot with the same settings within 10 minutes returns instantly.
~~Tip: use lossless PNG, zoom the chart, specify the ticker in preferences — recognition accuracy is much higher.~~

> [signals] 6. TRADING SIGNALS
- **Parameters:** category (**Crypto**, **Currencies**, **Commodities**, **Stocks**), asset (100 crypto pairs, 50+ FX pairs, metals/energy/commodities, 118 stocks), timeframe (**1m…1d**), exchange/platform (only the one selected in settings).
- **Data:** crypto — candles from the selected exchange (perpetual), fallback Binance/Bybit/OKX; FX/commodities/stocks — yfinance; FX additionally tries Investing.com.
- **Indicators:** RSI, MACD, EMA, Bollinger, ADX, Stochastic, ATR, Williams %R, MFI, CMF, VWAP, CCI, SuperTrend, Ichimoku, PSAR, supports/resistances, patterns, divergences, confluence.
- **Result:** signal YES/NO, direction **BUY/SELL**, confidence, entry, stop-loss, take-profit 1/2, R/R, trade time, confluence, key levels, exchange prices, indicator values, reasoning and invalidation.
- !!If fewer than 3 confirmations — AI says “NO TRADE”!! — weak setups are filtered out.

> [compare] 7. EXCHANGE PRICE COMPARISON
- Enter a coin (BTC, ETH, SOL… or custom ticker) and click __COMPARE PRICES__. Works without an AI key.
- 7 exchanges are queried for **SPOT** and **PERPETUAL** (USDT contracts) in parallel.
- Shows each exchange price, highest/lowest/average, difference in USD and %, and marks the selected exchange.
- **Normal spread** on major exchanges is up to 0.05%. Higher means thin liquidity, different networks/tokens or local arbitrage.

> [forecast] 8. ASSET FORECAST
- Category **crypto / stocks / nft** and a query. Empty query — top picks; or list tickers (**ETH, SOL, AVAX**) or ask a question (**3 coins for a year**).
- **Sources:** CoinGecko (top-20, trending, market overview, coin snapshots), selected news service (if key is set), knowledge base.
- **Answer:** recommendations with price, week/month/year targets (percent and price), risk level, probability, rationale, and sources.

> [consult] 9. CONSULTANT
- Enter a question about technical analysis, strategies, risk management, psychology or terms and click __ASK__.
- AI answers in text using the knowledge base: situation analysis, indicator explanations, risk calculations, action plans.

> [kb] 10. KNOWLEDGE BASE
- **Article URL:** paste an http/https link, optional title, click __ADD URL__ — the page is downloaded, text extracted and chunked.
- **PDF:** click __UPLOAD PDF__, choose a file up to 20 MB — text is extracted and indexed.
- The list shows chunk count and date. __DELETE SELECTED__ removes one source, __CLEAR ALL__ wipes the base. Limit — 200 chunks.
- Used in CHART ANALYSIS (when ticked), FORECAST and CONSULTANT.

> [calc] 11. POSITION CALCULATOR
- Fields: **Deposit $**, **Risk per trade %**, **Leverage**, **Entry price**, **Stop-loss**, **Take-profit**, direction **LONG** / **SHORT**.
- Validation: LONG requires stop below entry and take above; SHORT — the opposite.
- Formulas:
* Risk in money = **Deposit × Risk% ÷ 100**.
* Position size = **(Risk ÷ |Entry − Stop|) × Entry**.
* Quantity = **Risk ÷ |Entry − Stop|**.
* Margin = **Position ÷ Leverage**; required leverage = **Position ÷ Deposit**.
* Potential profit = **Quantity × |Take − Entry|**; R/R = **|Take − Entry| ÷ |Entry − Stop|**.
~~Example: deposit $1000, risk 1% = $10; entry 65000, stop 64000 → risk per unit 1000 → 0.01 BTC, position $650, margin $650 at 1x.~~

> [data] 12. WHERE DATA IS STORED AND SECURITY
- **SQLite database:** installed exe — **%APPDATA%\TradeSphere\tradesphere.db**; running from source — `tradesphere.db` in the project root. It stores AI settings, news keys, selected exchanges, request history and the knowledge base.
- **Logs:** `%APPDATA%\TradeSphere\logs\tradesphere.log` (rotation up to 3 files, 5 MB each).
- **.env file** next to the app or in `%APPDATA%\TradeSphere\.env` can provide fallback keys: `DEEPSEEK_API_KEY`, `NEWSAPI_KEY`, `FINNHUB_API_KEY`, `GNEWS_API_KEY`, etc. Values saved in the app have priority.
- **Privacy:** no private exchange keys are used or requested. The AI key is sent only to your chosen AI provider, news keys — only to the selected news service.
- **Move/reset:** copy or delete `tradesphere.db` while the app is closed to move or reset settings and knowledge.

> [help] 13. TROUBLESHOOTING
x **“AI is not configured”** — open SETTINGS, choose a provider, paste the key, click SAVE SETTINGS.
x **401 / 403** — invalid or expired API key, no balance/quota, or provider unavailable in your region.
x **404** — wrong model or Base URL. Click LOAD MODELS and pick from the list; check /v1 in custom server URL.
x **429 / rate limit** — request limit reached. Wait or switch provider/model.
x **Timeout / “unavailable after 3 attempts”** — no internet, provider temporarily down, or local server not running. For Ollama check http://localhost:11434/v1, LM Studio — http://localhost:1234/v1.
x **News do not load** — check the news key with TEST NEWS; free tiers have daily limits; Auto mode tries the next service.
x **“Not enough data for asset”** — exchange returned fewer than 30 candles: check ticker (e.g. BTC/USDT) and timeframe.
x **“No quotes for symbol”** — check the ticker (BTC, ETH, SOL…).
x **Screenshot is read poorly** — use lossless PNG, zoom the chart, select the right exchange/platform, specify the ticker and choose a vision model.
x **DeepSeek and screenshots** — make sure model and Vision model are **deepseek-flash** (DeepSeek-V4.1-Flash-1214, supports images; selected automatically). deepseek-v4-pro does not support images.
x **Screenshot does not paste from clipboard** — take a screenshot first (Win+Shift+S / PrtSc), then click PASTE SCREENSHOT, or select the file with the picker.
x **OFFLINE in header** — check your internet connection; market data and AI require network.
x **Slow response** — choose a faster model (Groq, DeepSeek, Gemini Flash) or reduce screenshot size.
x **Key pasted with spaces/quotes** — click PASTE again; spaces, line breaks and quotes are cleaned automatically.

> [tips] 14. USEFUL TIPS AND DISCLAIMER
- **Fast paste:** AI and news keys can be pasted with __PASTE__, __Ctrl+V__ or right-click → __Paste__.
- **Verify changes:** after switching provider, model or key always click __TEST CONNECTION__.
- **Many keys:** save keys for multiple AI and news providers and switch between them without re-entering.
- **Better signals:** specify exchange, timeframe and ticker — AI verifies the screenshot against real candles and prices.
- **Risk management:** size trades in CALCULATOR; use stop-loss and risk 1–2% per trade.
! **IMPORTANT:** TradeSphere is an analytical tool, not investment advice. AI can make mistakes and market data may be delayed. Trade only with money you can afford to lose and always use a stop-loss.
"""


def get_help_text(lang: str) -> str:
    return HELP_EN if (lang or "ru").lower() == "en" else HELP_RU
