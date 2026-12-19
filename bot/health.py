"""GET /health for the platform's healthcheck (Railway): 200 once the bot
polls Telegram, 503 before that and while it stops. Served only when PORT is
set (Railway injects it); no data in the body, no access log. With a public
domain there is a second route, the database copy (bot/backup_link.py).

It runs on the bot's own event loop (aiohttp is already a dependency) and asks
python-telegram-bot itself whether it is polling, so there is no flag to keep
in step."""

from __future__ import annotations

import asyncio
import logging
import os

from aiohttp import web
from telegram.ext import Application

from bot import backup_link

logger = logging.getLogger(__name__)


def polling(app: Application) -> bool:
    """Running, and the polling task alive. A token revoked while the bot runs
    ends that task with InvalidToken but leaves both `running` flags True, so
    the task itself is asked; python-telegram-bot keeps it in a private slot
    (tests/test_health.py fails if a release renames it)."""
    updater = app.updater
    if not (app.running and updater is not None and updater.running):
        return False
    task = getattr(updater, "_Updater__polling_task", None)
    return task is None or not task.done()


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

    one_copy = asyncio.Lock()

    async def backup(request: web.Request) -> web.Response:
        if not backup_link.matches(request.match_info["token"], app.bot_data["config"].bot_token):
            return web.Response(status=403, text="Forbidden")
        try:
            async with one_copy:
                data = await backup_link.copy_bytes(app.bot_data["db"])
        except Exception:
            logger.exception("Copy for the server failed")
            return web.Response(status=503, text="no copy now, try later")
        logger.info("DB copy taken by its address (%d bytes)", len(data))
        return web.Response(body=data, content_type="application/vnd.sqlite3",
                            headers={"Cache-Control": "no-store"})

    server = web.Application()
    server.router.add_get("/health", health)
    if backup_link.domain():
        # No HEAD: link checkers and chat previews send it.
        server.router.add_get("/backup/{token}", backup, allow_head=False)
    runner = web.AppRunner(server, access_log=None, shutdown_timeout=1)
    await runner.setup()
    await web.TCPSite(runner, port=int(port)).start()
    logger.info("Health endpoint on port %s", port)
    return runner
