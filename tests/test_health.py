"""GET /health for Railway (bot/health.py): only when PORT is set, 503 until
python-telegram-bot polls, 200 {"status": "ok"} then; one route, nothing logged."""

import asyncio
import sqlite3
from types import SimpleNamespace

import aiohttp

from bot import backup_link, health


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


async def _get(app, path: str, method: str = "GET") -> tuple[int, bytes]:
    runner = await health.start(app, "0")
    port = next(a[1] for a in runner.addresses if len(a) == 2)
    try:
        async with aiohttp.ClientSession(f"http://127.0.0.1:{port}") as session, session.request(method, path) as resp:
            return resp.status, await resp.read()
    finally:
        await runner.cleanup()


async def test_the_copy_is_served_only_with_a_domain_and_the_token(config, db, monkeypatch, tmp_path, caplog):
    await db.upsert("telegram", 1234)
    await db.set_setting("instagram_token", "IGsecret-value")
    app = _app(True)
    app.bot_data = {"config": config, "db": db}
    path = f"/backup/{backup_link.token(config.bot_token)}"
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    assert (await _get(app, path))[0] == 404                      # no domain: no such route
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "bot.up.railway.app")
    for wrong in ("/backup/x", "/backup/%D1%8F", path[:-1]):
        assert (await _get(app, wrong))[0] == 403
    assert (await _get(app, path, "HEAD"))[0] == 405
    status, data = await _get(app, path)
    assert status == 200 and data.startswith(b"SQLite format 3") and b"IGsecret-value" not in data
    copy = tmp_path / "copy.db"
    copy.write_bytes(data)
    con = sqlite3.connect(copy)
    try:
        assert con.execute("SELECT count FROM followers").fetchall() == [(1234,)]
    finally:
        con.close()
    assert path not in caplog.text


async def test_a_failed_copy_is_503(config, monkeypatch):
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "bot.up.railway.app")
    app = _app(True)
    app.bot_data = {"config": config, "db": None}
    assert (await _get(app, f"/backup/{backup_link.token(config.bot_token)}"))[0] == 503
