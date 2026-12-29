# TradeSphere для iPhone / iPad

Приложение TradeSphere теперь подготовлено для iOS (Kivy + kivy-ios):
- интерфейс и функции те же, что на Android: анализ графиков (VISION),
  сигналы (100 криптовалют + 118 акций + валюты + сырьё), сравнение цен,
  прогноз (crypto/stocks/nft), консультант, база знаний, калькулятор,
  настройки AI/VISION/новостей, выбор одной биржи, кликабельное оглавление.
- данные и настройки хранятся в `~/Documents/TradeSphere` внутри песочницы приложения.
- папка приложения видна в «Файлах» на iPhone (UIFileSharingEnabled), туда можно
  сохранять скриншоты для анализа.
- HTTPS-запросы используют встроенный `assets/cacert.pem` (SSL работает).
- вставка API-ключей из буфера iOS (UIPasteboard).
- открытие сайтов новостных сервисов через UIApplication.
- портретная ориентация на iPhone и iPad.

## Сборка IPA

Сборка iOS возможна только на macOS с Xcode (Linux/Windows не поддерживаются Apple).

### Вариант 1: GitHub Actions (без своего Mac)

В репозитории есть workflow `.github/workflows/build-ios.yml`:
1. Откройте вкладку **Actions** → **Build iOS IPA (unsigned)** → **Run workflow**.
2. После сборки скачайте артефакт `TradeSphere-iOS-IPA`
   (внутри `TradeSphere-unsigned.ipa`).

### Вариант 2: локально на macOS

```bash
bash scripts/build_ios.sh
```

## Установка на iPhone

Готовая сборка — **unsigned IPA**. Установить её можно, подписав своим Apple ID:

- **Sideloadly** (Windows/macOS): подключите iPhone, перетащите
  `TradeSphere-unsigned.ipa`, введите Apple ID и установите.
- **AltStore** (Windows/macOS): добавьте IPA в AltStore и установите
  (сертификат действует 7 дней, затем обновляется).
- Либо подпишите и установите через Xcode на Mac (нужен Apple ID / Developer).

После установки откройте «Настройки» → выберите провайдера и вставьте
API-ключ (VISION — для скриншотов; DeepSeek — `deepseek-flash`,
бесплатные модели OpenRouter — с пометкой FREE).

## Скриншоты на iPhone

В iOS используется файловый выбор: сохраните скриншот в приложение «Файлы»
(или в папку TradeSphere в «Файлах»), затем в разделе «АНАЛИЗ ГРАФИКА»
нажмите «ВЫБРАТЬ СКРИНШОТ» и выберите файл.

ВАЖНО: TradeSphere — аналитический инструмент, не инвестиционная рекомендация.
