from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Dict

from aiohttp import web, ClientSession

from config import tz, RENDER_EXTERNAL_URL, KEEPALIVE_INTERVAL_MIN

START_TIME = datetime.now(tz())
STATS: Dict[str, Any] = {
    "updates": 0,
}


async def track_update(update, context):
    # Хэндлер без ответов — просто считает события
    try:
        STATS["updates"] = int(STATS.get("updates", 0)) + 1
    except Exception:
        STATS["updates"] = 0


def _build_app(app_telegram) -> web.Application:
    async def health(_request):
        return web.json_response({"status": "ok"})

    async def ping(_request):
        return web.Response(text="pong")

    async def stats(_request):
        now = datetime.now(tz())
        uptime = (now - START_TIME).total_seconds()
        from config import PONDS, FISH_SPECIES, REMINDER_HOURS
        payload = {
            "status": "ok",
            "uptime_sec": int(uptime),
            "updates": int(STATS.get("updates", 0)),
            "reminder_hours": REMINDER_HOURS,
            "ponds": len(PONDS),
            "fish_species": len(FISH_SPECIES),
            "tz": str(tz().key if hasattr(tz(), 'key') else tz()),
        }
        return web.json_response(payload)

    app = web.Application()
    app.add_routes([
        web.get("/health", health),
        web.get("/ping", ping),
        web.get("/stats", stats),
    ])
    return app


async def start_server(app_telegram, host: str = "0.0.0.0", port: int = 8080):
    app = _build_app(app_telegram)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host=host, port=port)
    await site.start()


async def start_self_ping(app_telegram):
    # Если указан внешний URL — шлём self-ping каждые KEEPALIVE_INTERVAL_MIN минут
    if not RENDER_EXTERNAL_URL:
        return

    async def _loop():
        url = RENDER_EXTERNAL_URL.rstrip("/") + "/ping"
        async with ClientSession() as session:
            while True:
                try:
                    async with session.get(url, timeout=10) as resp:
                        await resp.text()
                except Exception:
                    pass
                await asyncio.sleep(max(60, KEEPALIVE_INTERVAL_MIN * 60))

    # Запускаем фоновую задачу
    app_telegram.create_task(_loop())
