"""GET /health for Railway (bot/health.py): only when PORT is set, 503 until
python-telegram-bot polls, 200 {"status": "ok"} then; one route, nothing logged."""

import asyncio
from types import SimpleNamespace

import aiohttp

from bot import health


def _app(polling: bool) -> SimpleNamespace:
    return SimpleNamespace(running=polling, updater=SimpleNamespace(running=polling))


async def test_no_port_no_server(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    assert await health.start(_app(True)) is None
    assert await health.start(_app(True), "http") is None


async def test_503_until_polling_then_200(caplog):
    app = _app(False)
    runner = await health.start(app, "0")                        # any free port
    port = next(a[1] for a in runner.addresses if len(a) == 2)   # IPv4's: port 0 differs per family
    try:
        async with aiohttp.ClientSession(f"http://127.0.0.1:{port}") as session:
            async with session.get("/health") as resp:
                assert resp.status == 503
            app.running = app.updater.running = True
            async with session.get("/health") as resp:
                assert resp.status == 200 and await resp.json() == {"status": "ok"}
            async with session.get("/") as resp:
                assert resp.status == 404                         # no other route
            async with session.post("/health") as resp:
                assert resp.status == 405
    finally:
        await runner.cleanup()
    assert "/health" not in caplog.text                           # no line per request


async def test_a_polling_task_that_ended_is_not_healthy():
    """A token revoked mid-run ends the polling task with InvalidToken and
    leaves the running flags True: the task decides. The slot is private to
    python-telegram-bot — this fails if a release renames it."""
    from telegram.ext import Updater

    assert hasattr(Updater, "_Updater__polling_task")
    app = _app(True)
    app.updater._Updater__polling_task = asyncio.get_running_loop().create_future()
    assert health.polling(app)
    app.updater._Updater__polling_task.set_result(None)
    assert not health.polling(app)
