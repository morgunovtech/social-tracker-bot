"""GET /health for the platform's healthcheck (railway.json): 200 once the bot
polls Telegram, 503 before that and while it stops. Served only when PORT is
set (Railway injects it); one route, no data in the body, no access log.

It runs on the bot's own event loop (aiohttp is already a dependency) and asks
python-telegram-bot itself whether it is polling, so there is no flag to keep
in step."""

from __future__ import annotations

import logging
import os

from aiohttp import web
from telegram.ext import Application

logger = logging.getLogger(__name__)


def polling(app: Application) -> bool:
    return bool(app.running and app.updater is not None and app.updater.running)


async def start(app: Application, port: str | None = None) -> web.AppRunner | None:
    """Listen on PORT; None (nothing listens) when it is not set or not a number."""
    port = (os.environ.get("PORT", "") if port is None else port).strip()
    if not port.isdigit():
        if port:
            logger.warning("PORT is not a number — no health endpoint")
        return None

    async def health(_request: web.Request) -> web.Response:
        if polling(app):
            return web.json_response({"status": "ok"})
        return web.json_response({"status": "starting"}, status=503)

    server = web.Application()
    server.router.add_get("/health", health)
    runner = web.AppRunner(server, access_log=None, shutdown_timeout=1)
    await runner.setup()
    await web.TCPSite(runner, port=int(port)).start()
    logger.info("Health endpoint on port %s", port)
    return runner
