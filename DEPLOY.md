# Деплой TradeSphere на хостинг в зоне RU

Гайд по развёртыванию TradeSphere (FastAPI + SQLite) на российском VPS с возможностью
последующих обновлений в одну команду.

---

## 1. Выбор хостинга (RU-зона)

Подходит любой VPS с публичным IPv4 в российских дата-центрах. Рекомендуемые:

| Провайдер | Сайт | Минимум | Примечание |
|---|---|---|---|
| Timeweb Cloud | timeweb.cloud | 1 vCPU / 1 GB / 10 GB SSD | проще всего, Docker из коробки, почасовая оплата |
| Vscale (Selectel) | vscale.io | 1 vCPU / 1 GB | стабильный, RU-ЦОД |
| Beget VPS | beget.com | 1 vCPU / 1 GB | дёшево |
| reg.ru VPS | reg.ru | 1 vCPU / 1 GB | удобно сразу взять домен .ru |
| AEZA | aeza.net | 1 vCPU / 1 GB | дёшево, RU-ЦОД |

Минимальная конфигурация: **1 vCPU, 1 GB RAM, 10 GB SSD**. ОС: **Ubuntu 22.04/24.04**.

Домен в зоне `.ru` (необязательно, но желательно для HTTPS) регистрируется там же
или у регистратора; A-запись домена указывает на IP VPS.

---

## 2. Подготовка сервера (одна команда)

Подключитесь по SSH (`ssh root@<IP>`) и выполните:

```bash
# Docker + git
curl -fsSL https://get.docker.com | sh
apt-get update && apt-get install -y git curl

# Проект
mkdir -p /opt/tradesphere && cd /opt/tradesphere
git clone <URL_РЕПОЗИТОРИЯ> .
```

> Если репозитория нет — загрузите файлы через `scp -r . root@<IP>:/opt/tradesphere/`
> (предварительно `git init && git add -A && git commit` локально, чтобы работали обновления).

---

## 3. Конфигурация

Создайте `.env` на сервере из шаблона и заполните ключи:

```bash
cd /opt/tradesphere
cp .env.example .env
nano .env
```

Минимум для сервера:
- `DEEPSEEK_API_KEY` — единственный AI-ключ.
- `DEEPSEEK_DIRECT_MODEL` — текстовая модель DeepSeek, по умолчанию `deepseek-flash`.
- `DEEPSEEK_EFFORT` — `low` для скорости, `high` для глубины анализа.
- `DEEPSEEK_VISION_MODEL` — vision-модель DeepSeek для скриншотов, если поддерживается API.
- `TRUST_PROXY_HEADERS=true` — только если приложение стоит за вашим Caddy/Nginx/Cloudflare, иначе rate-limit будет считать всех одним IP.

API-ключи задаются только в `.env`. В приложении остался только выбор бирж — вкладка **🏦 БИРЖИ**; данные бирж публичные и ключей не требуют.

Сайт и терминал — публичные, без Telegram. Лендинг: `/`, терминал: `/app`.
Для установки как приложения нужен HTTPS-домен (PWA).
Windows-версия скачивается с `/download/windows` — ZIP с `Setup.exe`.
Установщик создаёт ярлыки на рабочем столе и в меню «Пуск», приложение
открывается в отдельном окне Chrome/Edge.
Telegram-бот по умолчанию отключён (`TELEGRAM_ENABLED=false`).

Терминал и API требуют аккаунт и подписку: `REQUIRE_AUTH=true`,
`REQUIRE_SUBSCRIPTION=true`. Пользователи регистрируются на `/auth`.
Для входа через Google/Яндекс/ВКонтакте/Facebook задайте `*_CLIENT_ID`/`*_CLIENT_SECRET`
и добавьте callback-URL `/api/auth/oauth/<provider>/callback` в консоли провайдера.
Выдавайте ключи через `tools/create_subscription.py` или
`/api/admin/subscriptions` с `ADMIN_TOKEN`. Для тестового сервера можно
временно задать `REQUIRE_AUTH=false` и/или `REQUIRE_SUBSCRIPTION=false`.

Для онлайн-оплаты заполните ключи ЮKassa, Robokassa, CloudPayments, Payeer и/или
FreeKassa и укажите их webhook URL вида
`https://<домен>/api/payments/<provider>`. После оплаты подписка выдаётся
автоматически и привязывается к аккаунту.

---

## 4. Запуск (Docker Compose — рекомендуется)

```bash
cd /opt/tradesphere
docker compose up -d --build
docker compose ps          # контейнер tradesphere: Up (healthy)
curl http://127.0.0.1:8000/api/health   # {"status":"ok",...}
```

Приложение доступно на `http://<IP>:8000`. Данные (БД, кэш, логи) хранятся в
томе `tradesphere_data` и переживают перезапуск контейнера.

---

## 5. HTTPS и домен

Рекомендуется поставить перед приложением reverse-proxy. Самый простой вариант — **Caddy**
(автоматический Let's Encrypt):

```bash
apt-get install -y caddy
cat > /etc/caddy/Caddyfile <<'EOF'
tradesphere.example.ru {
    reverse_proxy 127.0.0.1:8000
}
EOF
systemctl reload caddy
```

Либо Nginx + certbot (стандартный вариант). После этого приложение открывается по `https://tradesphere.example.ru`.

---

## 6. Обновление приложения (дальнейшие обновления)

### Вариант А — вручную, одной командой

```bash
cd /opt/tradesphere && ./deploy.sh
```

Скрипт делает `git pull` → пересборку → перезапуск → health-check.

### Вариант Б — автоматически из GitHub (CI/CD)

1. Залейте проект в GitHub (приватный репозиторий).
2. Добавьте секреты в `Settings → Secrets and variables → Actions`:
   - `SSH_HOST` — IP сервера
   - `SSH_USER` — `root`
   - `SSH_KEY` — приватный SSH-ключ (`cat ~/.ssh/id_ed25519`)
   - `SSH_PORT` — `22`
3. Разрешите вход по ключу: `ssh-copy-id root@<IP>`.
4. Всё: `git push` в `main` → GitHub Actions сам выкатит обновление
   (воркфлоу в `.github/workflows/deploy.yml`).

---

## 7. Альтернатива: деплой без Docker (systemd)

Для экономии RAM (VPS на 1 GB):

```bash
cd /opt/tradesphere
python3 -m venv venv
venv/bin/pip install -r requirements.txt

sudo useradd -r -s /usr/sbin/nologin tradesphere
sudo cp tradesphere.service /etc/systemd/system/
sudo mkdir -p /opt/tradesphere/data && sudo chown -R tradesphere:tradesphere /opt/tradesphere

sudo systemctl daemon-reload
sudo systemctl enable --now tradesphere
sudo journalctl -u tradesphere -f   # логи
```

Обновление: `git pull && sudo systemctl restart tradesphere`.

---

## Безопасность (обязательно)

- `.env` и `.dockerignore` исключают секреты из git и образа — не коммитьте `.env`.
- VPS: закройте всё кроме 22 (SSH), 80, 443. Порт 8000 наружу открывать не нужно —
  обращайтесь к приложению через Caddy/Nginx.
- Создайте резервную копию тома: `docker run --rm -v tradesphere_data:/d -v $PWD:/backup alpine tar czf /backup/tradesphere_data.tar.gz -C /d .`
- API-ключи хранятся только в `.env`, не в SQLite. Резервная копия БД не содержит секретов.
- Вкладка «БИРЖИ» не требует пароля: она меняет только список публичных источников цен.
