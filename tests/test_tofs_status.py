"""The lines this bot sends to the TofsDevOps main screen: one per network,
«is the channel there, is it read, are people coming»."""

import dataclasses
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import mail_event

from bot import monitors, scheduler, tofs_status
from bot.db import utcnow
from bot.i18n import plural
from bot.monitors import mail

NBSP = " "


@pytest.fixture
async def tofs():
    """A stand-in for TofsDevOps: records marks and statuses; /bad refuses
    any status with 400 the way a format mismatch would."""
    received: list[dict] = []

    async def heartbeat(request):
        body = await request.json() if request.method == "POST" else None
        received.append({"method": request.method, "body": body})
        if request.match_info["job"] == "bad" and request.method == "POST":
            return web.Response(status=400, text="bad status: items[0].level")
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_route("*", "/api/heartbeat/{secret}/{job}", heartbeat)
    server = TestServer(app)
    await server.start_server()
    yield server, received
    await server.close()


def _by_name(payload: dict) -> dict[str, dict]:
    return {i["name"]: i for i in payload["items"]}


async def test_a_line_per_network_says_how_it_is(config, db, insert):
    insert("telegram", 12322, days_ago=1)
    insert("telegram", 12340)
    insert("linkedin", 4520, days_ago=10, source="manual")
    payload = await tofs_status.build(db, config, {}, "social_tracker_bot")
    # The total of the last known counts heads the block — words only: TofsDevOps shows status icons only.
    assert payload["title"] == f"Соцсети · 16{NBSP}860 подписчиков"
    assert payload["open_url"] == "https://t.me/social_tracker_bot"
    items = _by_name(payload)
    assert list(items) == ["Telegram", "YouTube", "LinkedIn"]
    assert items["Telegram"] == {"name": "Telegram", "level": "ok", "text": f"12{NBSP}340, +18 за сутки"}
    assert items["YouTube"]["level"] == "unknown" and items["YouTube"]["text"] == "пока нет данных"
    assert items["LinkedIn"]["level"] == "warning" and "введено вручную 10 дн. назад" in items["LinkedIn"]["text"]


async def test_problems_are_lines_too(config, db, insert):
    insert("telegram", 12400, days_ago=1)
    insert("telegram", 12000)
    insert("youtube", 1200, days_ago=3)
    await db.set_setting("profile_fail_linkedin", "3")
    items = _by_name(await tofs_status.build(db, config, {"youtube": True}))
    assert items["Telegram"]["level"] == "warning" and f"{chr(0x2212)}400 за сутки" in items["Telegram"]["text"]
    # A small daily dip is not a problem: the same bar as the drop alert.
    await db.upsert("telegram", 11998)                                   # one row per day: update today
    items = _by_name(await tofs_status.build(db, config, {}))
    assert items["Telegram"]["level"] == "warning"                      # still −402 vs yesterday
    insert("youtube", 1159, days_ago=1)
    insert("youtube", 1157)
    assert _by_name(await tofs_status.build(db, config, {}))["YouTube"] == {
        "name": "YouTube", "level": "ok", "text": f"1{NBSP}157, {chr(0x2212)}2 за сутки"}
    assert items["YouTube"]["level"] == "warning" and "свежие данные собрать не удаётся" in items["YouTube"]["text"]
    assert items["LinkedIn"]["level"] == "critical" and "профиль не читается" in items["LinkedIn"]["text"]
    assert "open_url" not in await tofs_status.build(db, config, {})

    # Between two collections the last one's problems are remembered.
    await db.set_setting("profile_fail_linkedin", "0")
    await tofs_status.remember_errors(db, {"linkedin_cookie_expired": True})
    items = _by_name(await tofs_status.build(db, config))
    assert items["LinkedIn"] == {"name": "LinkedIn", "level": "warning", "text": "cookie истёк — пришли новый: ⚙️ → 🔌 Подключения → 💼 LinkedIn"}


async def test_the_daily_mark_carries_the_lines(config, db, insert, tofs):
    server, received = tofs
    insert("telegram", 12340)
    cfg = dataclasses.replace(config, healthcheck_url=str(server.make_url("/api/heartbeat/s3cr3t/socialtracker")))
    await scheduler._ping_healthcheck(cfg, db, None, {})
    assert received[-1]["method"] == "POST" and received[-1]["body"]["heartbeat"] is True
    assert _by_name(received[-1]["body"])["Telegram"]["level"] == "ok"


async def test_a_refused_status_does_not_cost_the_mark(config, db, insert, tofs, caplog):
    server, received = tofs
    insert("telegram", 12340)
    payload = await tofs_status.build(db, config, {})
    url = str(server.make_url("/api/heartbeat/s3cr3t/bad"))
    assert await tofs_status.send(url, payload, mark=True)
    assert [r["method"] for r in received] == ["POST", "GET"]            # the plain mark still went out
    assert "refused the status: HTTP 400" in caplog.text
    received.clear()
    assert not await tofs_status.send(url, payload, mark=False)          # a status-only update has no fallback
    assert [r["method"] for r in received] == ["POST"]


async def test_the_profile_check_refreshes_the_lines_without_a_mark(bot, config, db, insert, tofs, monkeypatch):
    server, received = tofs

    async def check(*args):
        return 0

    monkeypatch.setattr(scheduler.profile, "check", check)
    await scheduler._profile_job(bot, config, db)                         # no TofsDevOps address: nothing sent
    assert received == []
    cfg = dataclasses.replace(config, healthcheck_url=str(server.make_url("/api/heartbeat/s3cr3t/socialtracker")))
    insert("telegram", 12340)
    await scheduler._profile_job(bot, cfg, db)
    assert received[-1]["method"] == "POST" and received[-1]["body"]["heartbeat"] is False


async def test_no_data_no_total(config, db):
    payload = await tofs_status.build(db, config, {})
    assert payload["title"] == "Соцсети"                   # nothing to add up yet
    assert len(payload["title"]) <= 40                     # TofsDevOps cuts a longer title


def test_followers_are_counted_in_russian():
    assert [plural(n, "подписчик", "подписчика", "подписчиков") for n in (1, 2, 5, 11, 21, 22, 112, 6227)] == [
        "подписчик", "подписчика", "подписчиков", "подписчиков", "подписчик", "подписчика", "подписчиков",
        "подписчиков"]


async def test_no_change_no_zero(config, db, insert):
    """«129, 0 за сутки» says nothing the number does not."""
    insert("youtube", 129, days_ago=1)
    insert("youtube", 129)
    assert _by_name(await tofs_status.build(db, config, {}))["YouTube"]["text"] == "129"


def _with_worker(config):
    return dataclasses.replace(config, security_mail_url="https://mail.example.workers.dev", security_mail_token="t0ken")


async def _mail_line(db, config) -> dict:
    return _by_name(await tofs_status.build(db, config, {}))["Почта безопасности"]


async def test_no_worker_no_mail_line(config, db):
    items = _by_name(await tofs_status.build(db, dataclasses.replace(config, security_mail_url=None), {}))
    assert "Почта безопасности" not in items


async def test_the_security_mail_line(config, db):
    cfg = _with_worker(config)
    assert await _mail_line(db, cfg) == {"name": "Почта безопасности", "level": "unknown",
                                         "text": "воркер ещё не опрошен — первый опрос через 5 мин"}
    await db.set_setting(mail.POLLED_KEY, utcnow().isoformat())
    assert await _mail_line(db, cfg) == {"name": "Почта безопасности", "level": "ok",
                                         "text": "воркер отвечает, писем ещё не было"}
    await mail_event(db, "mail:old", "Security alert", days_ago=3)
    await mail_event(db, "mail:imap:1:7", "Security alert")              # the separate mailbox's, not the worker's
    assert (await _mail_line(db, cfg))["text"] == "воркер отвечает, последнее письмо 3 дн. назад"
    await mail_event(db, "mail:new", "Security alert")
    assert (await _mail_line(db, cfg))["text"] == "воркер отвечает, последнее письмо меньше суток назад"

    await db.set_setting("mail_fail_streak", "1")                         # one missed poll is a blip
    assert (await _mail_line(db, cfg))["level"] == "ok"
    await db.set_setting("mail_fail_streak", "2")
    assert await _mail_line(db, cfg) == {"name": "Почта безопасности", "level": "warning",
                                         "text": "воркер не ответил 2 раза подряд, опрос раз в 5 мин"}
    await db.set_setting("mail_fail_streak", "5")
    assert (await _mail_line(db, cfg))["text"] == "воркер не ответил 5 раз подряд, опрос раз в 5 мин"
    await db.set_setting("mail_fail_streak", str(mail.UNREACHABLE_AFTER))
    line = await _mail_line(db, cfg)
    assert line["level"] == "critical" and line["text"] == "воркер не отвечает 30 мин — письма безопасности не доходят"

    # Nothing failed, but nothing was polled either: the polling stalled.
    await db.set_setting("mail_fail_streak", "0")
    await db.set_setting(mail.POLLED_KEY, (utcnow() - timedelta(hours=2)).isoformat())
    assert await _mail_line(db, cfg) == {"name": "Почта безопасности", "level": "warning",
                                         "text": "воркер не опрашивался 2 ч — письма ждут у него"}


async def test_a_switched_off_mail_monitor_has_no_line(config, db):
    await monitors.set_switch(db, "mail", False)
    assert "Почта безопасности" not in _by_name(await tofs_status.build(db, _with_worker(config), {}))


async def test_the_lines_fit_what_tofsdevops_takes(config, db, insert):
    """TofsDevOps takes a name of ≤40 characters, a text of ≤120 and at most 10 lines."""
    cfg = dataclasses.replace(_with_worker(config), linkedin_profile_url="https://www.linkedin.com/in/x", telegram_channel_id="@x",
                              youtube_api_key="yt", youtube_channel_id="UC", instagram_username="x")
    for streak in ("0", "2", "6", "1000"):
        await db.set_setting("mail_fail_streak", streak)
        await db.set_setting(mail.POLLED_KEY, utcnow().isoformat())
        items = (await tofs_status.build(db, cfg, {"linkedin_baseline_needed": 123456}))["items"]
        assert len(items) <= 10
        for item in items:
            assert len(item["name"]) <= 40 and len(item["text"]) <= 120, item
