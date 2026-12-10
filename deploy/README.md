# TradeSphere — масштабирование

## Что уже поддерживает код

- `DATABASE_URL=postgresql://...` — PostgreSQL вместо SQLite.
- `REDIS_URL=redis://...` — общий rate-limit, кэш и лимит AI между инстансами.
- `RUN_BACKGROUND_TASKS=false` — web-инстансы не запускают сканер.
- `worker.py` — отдельный worker фонового сканера.
- `/metrics` — Prometheus-метрики.
- `AI_MAX_CONCURRENCY` и `AI_QUEUE_TIMEOUT` — общий лимит AI через Redis.
- `WEB_PORT` — порт каждого инстанса.

## Docker Compose

```bash
cd deploy
# в ../.env должны быть DEEPSEEK_API_KEY и POSTGRES_PASSWORD
docker compose -f docker-compose.scale.yml up -d --build
```

Схема:

```text
Cloudflare/Ingress
        ↓
      Nginx
        ↓
app1 … app8  (8 × Uvicorn)
        ↓
PostgreSQL + Redis
        ↑
worker.py (сканер)
```

Telegram-бот выключен по умолчанию. При необходимости он запускается
профилем `telegram` и требует `TELEGRAM_ENABLED=true`.

Nginx слушает `8080`, Grafana — `3000`, Prometheus — `9090`.

## Kubernetes

```bash
kubectl apply -f k8s.yaml
```

Перед применением замените:

- `image: ghcr.io/your-org/tradesphere:latest`;
- `host: tradesphere.example.com`;
- создайте Secret `tradesphere-secrets` с `DATABASE_URL`, `REDIS_URL`, `DEEPSEEK_API_KEY`.

HPA держит 8–16 подов по CPU 70%. PVC `tradesphere-data` должен поддерживать `ReadWriteMany`, потому что всем подам нужен общий `.settings.key`.

## Важно

- PostgreSQL/Redis в Kubernetes должны быть управляемыми сервисами или отдельными StatefulSet.
- Без `DATABASE_URL` приложение продолжает работать на SQLite — это режим разработки.
- Без `REDIS_URL` лимиты и кэш локальные для одного процесса.
- Перед production-запуском выполните миграцию данных SQLite → PostgreSQL.
- Telegram не требуется для работы сайта и терминала.
