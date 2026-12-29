"""GET /health for Railway (bot/health.py): only when PORT is set, 503 until
the bot polls, 200 {"status": "ok"} then; one route, nothing logged."""

import sqlite3
from types import SimpleNamespace

import aiohttp

from bot import backup_link, health


def _app(polling: bool) -> SimpleNamespace:
    return SimpleNamespace(polling=SimpleNamespace(alive=polling))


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
            app.polling.alive = True
            async with session.get("/health") as resp:
                assert resp.status == 200 and await resp.json() == {"status": "ok"}
            async with session.get("/") as resp:
                assert resp.status == 404                         # no other route
            async with session.post("/health") as resp:
                assert resp.status == 405
    finally:
        await runner.cleanup()
    assert "/health" not in caplog.text                           # no line per request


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
