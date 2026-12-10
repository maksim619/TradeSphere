"""Отдельный worker фонового сканера для кластера.

Запускается отдельным контейнером:
    python worker.py
"""

from __future__ import annotations

import asyncio
import logging

from web_app import _background_scan_loop, close_session


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    try:
        await _background_scan_loop()
    finally:
        await close_session()


if __name__ == "__main__":
    asyncio.run(main())
