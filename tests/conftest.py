# ═══════════════════════════════════════════════════════════════
# TradeSphere — общие фикстуры тестов
# ═══════════════════════════════════════════════════════════════

import io
import math
import os

import httpx
import pytest
from dotenv import load_dotenv
from PIL import Image, ImageDraw

load_dotenv()

BASE_URL = os.getenv("TRADESPHERE_BASE_URL", "http://127.0.0.1:8000")


@pytest.fixture(scope="session")
def chart_png() -> bytes:
    """Синтетический скриншот терминала (похож на торговый график)."""
    img = Image.new("RGB", (1280, 720), (10, 14, 12))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, 1280, 36], fill=(16, 24, 20))
    dr.text((14, 10),
            "BTCUSDT.P  Bybit Perpetual   77550.10  +0.45%   5m",
            fill=(0, 255, 102))
    y = 500
    for i in range(40):
        x = 40 + i * 28
        o = y + int(40 * math.sin(i / 3))
        c = y + int(40 * math.sin((i + 1) / 3))
        hi, lo = min(o, c) - 18, max(o, c) + 14
        col = (0, 220, 90) if c < o else (255, 70, 90)
        dr.line([x + 6, hi, x + 6, lo], fill=col, width=2)
        dr.rectangle([x, min(o, c), x + 12, max(o, c)], fill=col)
    dr.line([40, 300, 1240, 300], fill=(255, 80, 80), width=1)
    dr.line([40, 480, 1240, 480], fill=(80, 160, 255), width=1)
    dr.text((1150, 290), "78200", fill=(255, 80, 80))
    dr.text((1150, 470), "77100", fill=(80, 160, 255))
    dr.text((40, 640), "RSI(14) 62.4    MACD +18.2    Vol 2.1x",
            fill=(200, 220, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="session")
def server_up():
    """E2E-тесты пропускаются, если сервер на :8000 не запущен."""
    try:
        r = httpx.get(f"{BASE_URL}/api/health", timeout=5)
        if r.status_code != 200:
            pytest.skip(f"сервер недоступен: HTTP {r.status_code}")
    except httpx.HTTPError as e:
        pytest.skip(f"сервер недоступен: {e}")
    return BASE_URL


@pytest.fixture(scope="session")
def client(server_up):
    key = os.getenv("TEST_SUBSCRIPTION_KEY", "").strip()
    session = os.getenv("TEST_SESSION_TOKEN", "").strip()
    headers = {}
    if key:
        headers["X-Subscription-Key"] = key
    if session:
        headers["X-Session-Token"] = session
    with httpx.Client(base_url=server_up, timeout=150, headers=headers) as c:
        yield c
