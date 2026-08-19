# ═══════════════════════════════════════════════════════════════
# TradeSphere — multi-stage Docker образ
# ═══════════════════════════════════════════════════════════════

# ─── Build stage: установка зависимостей в venv ───────────────
FROM python:3.12-slim AS builder

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# ─── Runtime stage ────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH" \
    DATA_DIR=/app/data

# Копируем venv (доступен для всех, включая не-root пользователя)
COPY --from=builder /opt/venv /opt/venv

# Не-root пользователь (безопасность)
RUN addgroup --system app && adduser --system --ingroup app app && \
    mkdir -p /app/data && chown -R app:app /app

# Исходники (без .env, .venv, БД, кэша — исключены через .dockerignore)
COPY --chown=app:app . .

USER app

EXPOSE 8000

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5)" || exit 1

CMD ["python", "web_app.py"]
