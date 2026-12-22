"""What the bot sends out is watched too (bot/monitors/outgoing.py): the
counts to the site, the lines to TofsDevOps, the watchdog's mark."""

from __future__ import annotations

import dataclasses
import json
from datetime import timedelta

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import actions, whole

from bot import monitors, scheduler, status, summary, tofs_status, ui, watchdog
from bot.db import utcnow
from bot.monitors import outgoing
from bot.monitors.outgoing import ALERT_AFTER, SITE, TOFS, WATCHDOG, record


@pytest.fixture
async def site():
    """A site's ingest endpoint and a TofsDevOps heartbeat: .status says what they answer."""
    state = {"status": 200, "received": []}

    async def handle(request):
        state["received"].append(request.method)
        return web.Response(status=state["status"], text="ok" if state["status"] < 300 else "nope")

    app = web.Application()
    app.router.add_route("*", "/api/ingest/subscribers", handle)
    app.router.add_route("*", "/api/heartbeat/s3cr3t/socialtracker", handle)
    server = TestServer(app)
    await server.start_server()
    yield server, state
    await server.close()


async def _age(db, target: str, by: timedelta) -> None:
    """Move the first failure of the series back in time."""
    data = await outgoing.state(db, target)
    since = outgoing._when(data["fail_since"]) - by
    data["fail_since"] = since.isoformat()
    await db.set_setting(outgoing._key(target), json.dumps(data))


async def test_a_day_without_a_landed_push_is_one_warning_and_its_end_one_recovery(bot, config, db):
    await record(bot, config, db, SITE, None, "s.example.com")
    await record(bot, config, db, SITE, "rejected:401", "s.example.com")
    assert bot.messages == []                                   # one failure is not a day
    await _age(db, SITE, ALERT_AFTER)
    await record(bot, config, db, SITE, "rejected:401", "s.example.com")
    assert len(bot.messages) == 1
    text = await whole(db, bot)
    assert text.startswith("🟠 s.example.com не принимает цифры подписчиков уже 23 ч: отвечает ошибкой 401")
    assert "SOCIALBOT_INGEST_TOKEN" in text and "Тех.: последняя удачная" in text and "rejected:401" in text
    assert bot.silent == [True]
    assert actions(bot.markups[0]) == {
        "open:set": "⚙️ Настройки", "mute:8h": "🔕 Помолчать 8 ч", "mod:outgoing:off": "⚙️ Не присылать такие",
        "open:home": "🏠 Главная",
    }
    await record(bot, config, db, SITE, "timeout", "s.example.com")
    assert len(bot.messages) == 1                               # once until it recovers
    await record(bot, config, db, SITE, None, "s.example.com",
                 receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert bot.messages[-1].startswith("✅ s.example.com снова принимает цифры подписчиков. Не принимал 23 ч")
    await record(bot, config, db, SITE, None, "s.example.com")
    assert len(bot.messages) == 2


async def test_a_short_failure_that_recovered_says_nothing(bot, config, db):
    await record(bot, config, db, TOFS, "rejected:400")
    await record(bot, config, db, TOFS, None)
    assert bot.messages == []


async def test_switched_off_it_keeps_count_but_says_nothing(bot, config, db):
    await monitors.set_switch(db, "outgoing", False)
    await record(bot, config, db, WATCHDOG, "not_found", "healthchecks.io")
    await _age(db, WATCHDOG, ALERT_AFTER)
    await record(bot, config, db, WATCHDOG, "not_found", "healthchecks.io")
    assert bot.messages == []
    await monitors.set_switch(db, "outgoing", True)            # on again: the day is already there
    await record(bot, config, db, WATCHDOG, "not_found", "healthchecks.io")
    assert bot.messages[-1].startswith("🟠 Сторож healthchecks.io не принимает отметки уже 23 ч: check не найден")


async def test_the_site_push_is_recorded(bot, config, db, site):
    server, state = site
    cfg = dataclasses.replace(config, site_ingest_url=str(server.make_url("/api/ingest/subscribers")),
                              site_ingest_token="t0k", linkedin_profile_url=None)
    await db.upsert("telegram", 1000)
    await db.upsert("youtube", 128)
    async with aiohttp.ClientSession() as session:
        await scheduler._push_subscribers(session, cfg, db, bot)
        assert (await outgoing.state(db, SITE))["ok_at"]
        state["status"] = 401
        await scheduler._push_subscribers(session, cfg, db, bot)
    data = await outgoing.state(db, SITE)
    assert data["error"] == "rejected:401" and data["where"] == "127.0.0.1"
    screen = await ui.settings(db, cfg)
    assert "📤 <b>Отправки</b>" in screen.text
    assert "⚠️ Цифры на сайт (127.0.0.1): не доходят с сегодня" in screen.text and "отвечает ошибкой 401" in screen.text


async def test_lines_tofsdevops_refuses_are_counted_even_when_the_mark_lands(bot, config, db, site, insert):
    server, state = site
    insert("telegram", 1000)
    address = str(server.make_url("/api/heartbeat/s3cr3t/socialtracker"))
    cfg = dataclasses.replace(config, healthcheck_url=address)
    state["status"] = 400                                       # a format TofsDevOps does not take; GET also 400 here
    delivery = await tofs_status.send(address, await tofs_status.build(db, cfg, {}), mark=True)
    assert delivery.lines_error == "rejected:400" and not delivery
    await scheduler._ping_healthcheck(cfg, db, bot, {})
    assert (await outgoing.state(db, TOFS))["error"] == "rejected:400"
    assert (await watchdog.last(db))["error"] == "tofs"
    state["status"] = 200
    await scheduler._ping_healthcheck(cfg, db, bot, {})
    assert (await outgoing.state(db, TOFS)).get("error") is None
    screen = await ui.settings(db, cfg)
    assert "✅ Строки в TofsDevOps: последняя удачная сегодня" in screen.text


async def test_a_healthchecks_mark_is_recorded(bot, config, db, site):
    server, _ = site
    cfg = dataclasses.replace(config, healthcheck_url=str(server.make_url("/api/ingest/subscribers")))
    await scheduler._ping_healthcheck(cfg, db, bot, {})
    assert (await outgoing.state(db, WATCHDOG))["ok_at"]
    assert "✅ Отметки сторожу (127.0.0.1): последняя удачная" in (await ui.settings(db, cfg)).text


async def test_settings_say_nothing_about_what_is_not_sent(config, db):
    assert "Отправки" not in (await ui.settings(db, config)).text


def test_the_host_never_carries_the_path_or_the_query():
    assert outgoing.host("https://s.morgunov.tech/api/ingest/subscribers?key=x") == "s.morgunov.tech"
    assert outgoing.host(None) == ""


@pytest.mark.parametrize("case", ["empty", "deferred", "part", "stale", "expired", "legacy", "fresh"])
async def test_site_delivery_and_freshness_are_independent(case, db, config):
    cfg = dataclasses.replace(config, site_ingest_url="https://example.test/a", site_ingest_token="t")
    now = utcnow()
    sample = {"collectedAt": now.isoformat(), "staleAfterDays": 2, "state": "fresh"}
    packet = {"enabled": ["telegram", "github"], "samples": {"telegram": sample}}
    reply = {"ok": True, "schema": 2, "accepted": ["telegram"], "deferred": [], "missing": [], "skipped": ["github"]}
    if case == "empty":
        packet["samples"] = {}
        reply.update(accepted=[], missing=["telegram"])
    if case == "deferred":
        reply.update(accepted=[], deferred=["telegram"])
    if case == "part":
        packet["enabled"].append("youtube")
        reply["missing"] = ["youtube"]
    if case == "stale":
        sample["state"] = "stale"
    if case == "expired":
        sample["collectedAt"] = (now - timedelta(days=3)).isoformat()
    error, receipt = scheduler.site_receipt("ok" if case == "legacy" else json.dumps(reply), packet)
    assert error is None
    await record(None, cfg, db, SITE, error, "example.test", receipt=receipt)
    current = await outgoing.state(db, SITE, cfg)
    assert current["ok_at"] and "fail_since" not in current
    good = case == "fresh"
    assert bool(outgoing.site_note(current, now)) != good
    assert outgoing.site_note(current, now + timedelta(days=3))
    row = (await status._deliveries(db, cfg, utcnow()))[0]
    assert row.line.startswith("✅" if good else "⚠️")
    assert ("Число подписчиков на сайте обновляется" in " ".join(await summary._bot(db, cfg))) == good
    assert (await outgoing.line(db, cfg, SITE)).startswith("✅" if good else "⚠️")


@pytest.mark.parametrize("new_url", ["https://elsewhere.test/a", "https://example.test/b", "https://example.test/a?x=2"])
async def test_changing_site_never_reuses_a_receipt_or_alert(new_url, config, db, bot):
    old = dataclasses.replace(config, site_ingest_url="https://example.test/a?secret=testvalue", site_ingest_token="t")
    new = dataclasses.replace(old, site_ingest_url=new_url)
    await record(None, old, db, SITE, None, "example.test", receipt={"accepted": ["telegram"]})
    assert "testvalue" not in await db.get_setting(outgoing._key(SITE))
    assert await outgoing.state(db, SITE, new) == {}
    assert "Приняты — Telegram" not in (await ui.settings(db, new)).text
    await record(None, old, db, SITE, "timeout", "example.test")
    await _age(db, SITE, ALERT_AFTER)
    await record(bot, new, db, SITE, "timeout", outgoing.host(new_url))
    current = await outgoing.state(db, SITE, new)
    assert current["error"] == "timeout" and not bot.messages
    assert "ok_at" not in current and "receipt" not in current
    assert await outgoing.state(db, SITE, old) == {}


async def test_unscoped_receipt_and_recovery_without_counts(config, db, bot):
    cfg = dataclasses.replace(config, site_ingest_url="https://example.test/a", site_ingest_token="t")
    await db.set_setting(outgoing._key(SITE), json.dumps({"where": "example.test", "receipt": {"legacy": True}}))
    assert await outgoing.state(db, SITE, cfg) == {}
    await record(bot, cfg, db, SITE, "timeout", "example.test")
    await _age(db, SITE, ALERT_AFTER)
    await record(bot, cfg, db, SITE, "timeout", "example.test")
    await record(bot, cfg, db, SITE, None, "example.test", receipt={"missing": ["telegram"]})
    assert len(bot.messages) == 2
    assert "не принял ни одного замера" in bot.messages[-1] and "✅" not in bot.messages[-1]


async def test_receiver_history_is_local_and_change_survives_restart_without_a_push(config, db, tmp_path):
    old = dataclasses.replace(config, site_ingest_url="https://example.test/a?secret=test", site_ingest_token="t")
    new = dataclasses.replace(old, site_ingest_url="https://example.test/b")
    await record(None, old, db, SITE, None, "example.test", receipt={"accepted": ["telegram"]})
    await outgoing.bind_site(db, old)
    assert (await outgoing.state(db, SITE, old))["ok_at"]
    copy = tmp_path / "chat.db"
    await db.snapshot_without_secrets(str(copy))
    assert outgoing._receiver(old).encode() not in copy.read_bytes()
    # Older backup writers could copy this row. A different bot cannot use
    # its digest to verify a guessed address without the installation key.
    assert outgoing._receiver(dataclasses.replace(old, bot_token="different")) != outgoing._receiver(old)
    assert old.bot_token not in await db.get_setting(outgoing._key(SITE))
    restored = type(db)(str(tmp_path / "restored.db"))
    await restored.init()
    await restored.restore_from(db._db_path)
    assert not await outgoing.state(restored, SITE)
    await outgoing.bind_site(db, new)
    await outgoing.bind_site(db, old)
    assert await outgoing.state(db, SITE, old) == {}


async def test_upgrade_closes_only_an_existing_same_host_alert_without_inventing_a_duration(config, db, bot):
    cfg = dataclasses.replace(config, site_ingest_url="https://example.test/path", site_ingest_token="t")
    prior = {"alerted": True, "where": "example.test", "receipt": {"accepted": ["youtube"]}}
    await db.set_setting(outgoing._key(SITE), json.dumps(prior))
    assert not await outgoing.state(db, SITE, dataclasses.replace(cfg, site_ingest_url="https://different.test"))
    await outgoing.bind_site(db, cfg)
    # 1.33.0 reads only "alerted": preserve it even before the next delivery.
    raw = json.loads(await db.get_setting(outgoing._key(SITE)))
    assert raw["alerted"] and raw["legacy_alert"] and "receipt" not in raw
    await record(bot, cfg, db, SITE, "timeout", "example.test")
    assert "receipt" not in await outgoing.state(db, SITE, cfg)
    await _age(db, SITE, ALERT_AFTER)
    await record(bot, cfg, db, SITE, "timeout", "example.test")
    assert not bot.messages
    for _ in range(2):
        await record(bot, cfg, db, SITE, None, "example.test",
                     receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert len(bot.messages) == 1 and "подтвердил новую доставку" in bot.messages[0]
    assert "Статус прежнего адреса неизвестен" in bot.messages[0]
