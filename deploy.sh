#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════
# TradeSphere — деплой/обновление на VPS (Docker Compose)
# Использование: ./deploy.sh
# ═══════════════════════════════════════════════════════════════
set -euo pipefail

cd "$(dirname "$0")"

echo "==> [1/4] Обновление кода (git pull)"
if [ -d .git ]; then
  git pull --ff-only
else
  echo "    (нет .git — обновление кода пропущено, используется текущая папка)"
fi

echo "==> [2/4] Проверка .env"
if [ ! -f .env ]; then
  echo "    ОШИБКА: файл .env не найден. Создайте его из .env.example"
  exit 1
fi

echo "==> [3/4] Сборка и перезапуск контейнера"
docker compose up -d --build --remove-orphans

echo "==> [4/4] Статус"
docker compose ps
sleep 3
curl -fsS http://127.0.0.1:8000/api/health && echo "" && echo "OK: сервис работает" || echo "ПРЕДУПРЕЖДЕНИЕ: health-check не ответил"
