"""🔕 The noise counter (bot/noise.py): what the bot wrote by itself and what the owner reacted to."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import ADMIN_ID, STRANGER_ID, counted

from bot import handlers, monitors, noise, notifier
from bot.db import COUNTING_SINCE, Database, utcnow
from bot.monitors import replies
from bot.notifier import Priority


async def _counts(db) -> dict:
    return await noise.counter(db).by_kind(noise.MONTH)


async def test_what_goes_out_by_itself_is_counted_by_its_check(bot, config, db):
    await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    await notifier.send(bot, config, db, "🔴 b", Priority.CRITICAL, monitor="profile")
    await notifier.send(bot, config, db, "c", Priority.NORMAL, kind="links")
    await notifier.send(bot, config, db, "d", Priority.NORMAL, asked=True)             # an answer is no noise
    await notifier.send(bot, config, db, "e", photo=b"png", counts=False)              # the report he ordered
    assert await _counts(db) == {"followers": (1, 0), "profile": (1, 0), "links": (1, 0)}
    assert (await noise.counter(db).lately(1)).said == 3


async def test_a_held_message_is_counted_when_it_goes_out(bot, config, db):
    await notifier.set_mute(db, timedelta(hours=1))
    await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    assert await _counts(db) == {}
    await notifier.send(bot, config, db, "🟠 b", Priority.NORMAL, monitor="links")
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)
    assert (await noise.counter(db).lately(1)).said == 1                               # two in one message: one
    assert await _counts(db) == {"followers": (1, 0), "links": (1, 0)}


async def test_a_message_is_never_lost_to_the_count(bot, config, db, monkeypatch):
    async def broken(*args):
        raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(db, "set_setting", broken)
    assert await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL) and len(bot.messages) == 1


@pytest.mark.parametrize("button, counts", [
    ("open:st", True), ("more:3:ab", True), ("ib:done:4", True), ("cm:ok:1", True),
    ("open:home", False), ("mute:8h", False), ("mod:followers:off", False)])
def test_the_way_home_and_the_way_to_silence_are_no_reaction(button, counts):
    assert noise.is_reaction(button) is counts


def _update(user=ADMIN_ID, chat=ADMIN_ID, button=None, reply_to=None):
    message, sender = SimpleNamespace(message_id=1, chat=SimpleNamespace(id=chat)), SimpleNamespace(id=user)
    return SimpleNamespace(
        callback_query=SimpleNamespace(data=button, message=message, from_user=sender) if button else None,
        message=SimpleNamespace(reply_to_message=SimpleNamespace(message_id=reply_to), chat=message.chat, from_user=sender)
        if reply_to else None)


async def test_a_press_or_a_reply_of_the_owner_counts(bot, config, db, make_context):
    async def seen(update) -> int:
        await handlers.note_reaction(update, make_context())
        return (await _counts(db))["followers"][1]
    await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    await notifier.send(bot, config, db, "🟠 b", Priority.NORMAL, monitor="followers")
    assert await seen(_update(button="open:home")) == 0
    assert await seen(_update(user=STRANGER_ID, button="open:st")) == 0
    assert await seen(_update(chat=-100, button="open:st")) == 0                       # a group's message 1 is another one
    assert await seen(_update(button="open:st")) == 1
    assert await seen(_update(button="open:st")) == 1                                  # the same message again
    assert await seen(_update(reply_to=2)) == 2


async def test_an_answered_comment_makes_its_reminder_useful(bot, config, db):
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), text="x")
    assert await replies.remind(bot, config, db)
    await db.add_awaiting("youtube", "b", utcnow() - timedelta(hours=9), text="y")
    assert await replies.remind(bot, config, db)
    assert await _counts(db) == {"replies": (2, 0)}
    await noise.answered(db, await db.resolve_awaiting("youtube", "b"))
    assert await _counts(db) == {"replies": (2, 1)}                                    # the last one, which named it
    await db.add_awaiting("youtube", "c", utcnow(), text="z")
    await noise.answered(db, await db.resolve_awaiting("youtube", "c"))                # never named
    await noise.answered(db, None)
    assert await _counts(db) == {"replies": (2, 1)}


async def test_a_reminder_held_for_the_morning_is_credited_and_a_scan_is_not(bot, config, db):
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), text="x")
    await notifier.set_mute(db, timedelta(hours=1))
    assert await replies.remind(bot, config, db) and bot.messages == []
    await db._run("UPDATE awaiting_replies SET reminded_at = datetime('now', '-3 hours'), seen_at = datetime('now', '-9 hours')")
    await counted(db, (500, "replies", 2, False))                                      # the reminder of another day
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)                                        # out at last
    await noise.counter(db).said(900, ["replies"], False)                              # the next one did not name it
    await db.add_awaiting("github", "old", utcnow() - timedelta(days=3), text="z", reminded=True)
    await noise.answered(db, await db.resolve_awaiting("github", "old"))               # found by the scan
    assert await _counts(db) == {"replies": (3, 0)}
    await noise.answered(db, await db.resolve_awaiting("youtube", "a"))
    assert await _counts(db) == {"replies": (3, 1)}
    [today] = [rows for day, rows in (await noise.counter(db)._read())["days"].items() if len(rows) == 2]
    assert [bool(row[3]) for row in today] == [True, False]                            # the one that named it


async def test_the_number_under_a_digest_is_a_reaction_to_its_own_line(bot, config, db, make_context):
    await notifier.set_mute(db, timedelta(hours=1))
    for monitor in ("followers", "links"):
        await notifier.send(bot, config, db, "🟠 a\n\nb", Priority.NORMAL, monitor=monitor)
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)
    button = next(b.callback_data for row in bot.markups[0].inline_keyboard for b in row if b.text == "ℹ️ 2")
    await handlers.note_reaction(_update(button=button), make_context())
    assert await _counts(db) == {"followers": (1, 0), "links": (1, 1)}


async def test_the_week_line_is_of_the_reports_week_and_waits_for_a_whole_one(db, config):
    today = utcnow().date()
    week = (today - timedelta(days=7), today - timedelta(days=1))
    await counted(db, (1, "followers", 1, False), since=6)
    assert await noise.week_line(db, config, week) == ""
    await counted(db, (1, "followers", 1, False), (2, "followers", 0, True), (3, "links", 8, True), since=8)
    assert await noise.week_line(db, config, week) == "🔕 Писал тебе 1 раз, ты отреагировал на 0"
    later = (week[0] + timedelta(days=1), today)                                       # whatever day it is by then
    assert await noise.week_line(db, config, later) == "🔕 Писал тебе 2 раза, ты отреагировал на 1"
    await counted(db)
    assert await noise.week_line(db, config, week) == ""


async def test_the_older_count_is_kept_by_the_owners_day(tmp_path):
    path = str(tmp_path / "old.db")
    await Database(path).init()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("DROP TABLE outbox; PRAGMA user_version = 0;")
        conn.execute("DELETE FROM settings WHERE key = ?", (noise.KEY,))
        conn.execute("UPDATE settings SET value = '2026-12-01 22:00:00' WHERE key = ?", (COUNTING_SINCE,))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('report_tz', 'Asia/Tashkent')")
        conn.execute("INSERT INTO sent_messages (message_id, kind, sent_at) VALUES (1, 'replies', '2026-12-28 21:30:00')")
    db = Database(path)
    await db.init()
    data = json.loads(await db.get_setting(noise.KEY))
    assert data["since"] == "2026-12-02" and list(data["days"]) == ["2026-12-29"]


async def test_a_check_nobody_needs_is_offered_once(db, config):
    config = dataclasses.replace(config, anthropic_api_key="k")
    said = [(10 * n + i, kind, 2, False) for n, kind in enumerate(("followers", "profile", "links")) for i in range(3)]
    said += [(40, "collection", 2, False), (20, "links", 1, True)]                     # profile is a guard; one says nothing
    await counted(db, *said, since=5)
    assert await noise.useless(db, config) == []                                       # counting for five days only
    await counted(db, *said, since=31)
    found = await noise.useless(db, config)
    assert found == [("followers", 3)]
    assert noise.offer_line(found).startswith("💡 «") and "3 сообщения" in noise.offer_line(found)
    await noise.mark_offered(db, found)
    assert await noise.useless(db, config) == [] and noise.offer_line([]) == ""
    # A report every day: the next check waits a week for its turn.
    await counted(db, *((i, "links", 2, False) for i in range(4)), since=31)
    now = utcnow()
    assert await noise.useless(db, config, now + timedelta(days=1)) == []
    assert await noise.useless(db, config, now + timedelta(days=7)) == [("links", 4)]


async def test_what_the_older_version_counted_goes_on(tmp_path):
    path = str(tmp_path / "old.db")
    db = Database(path)
    await db.init()
    day = (utcnow() - timedelta(days=2)).strftime("%Y-%m-%d 10:00:00")
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("DROP TABLE outbox; PRAGMA user_version = 0;")
        conn.execute("DELETE FROM settings WHERE key = ?", (noise.KEY,))
        conn.execute("UPDATE settings SET value = ? WHERE key = ?", (day, COUNTING_SINCE))
        conn.executemany("INSERT INTO sent_messages (message_id, kind, sent_at, reacted_at) VALUES (?, ?, ?, ?)", [
            (1, "followers", day, None), (2, "links", day, day), (3, "digest", day, day), (4, "report", day, None),
            (5, "inbox", day, None)])
    db = Database(path)
    await db.init()
    count = noise.counter(db)
    assert await count.by_kind(30) == {"followers": (1, 0), "links": (1, 1)}
    found = await count.lately(30)
    assert (found.said, found.reacted, found.since.isoformat()) == (3, 2, day[:10])
    with closing(sqlite3.connect(path)) as conn:                                       # the previous version still reads its own
        assert conn.execute("SELECT COUNT(*) FROM sent_messages").fetchone() == (5,)
    assert len(list((tmp_path / "backups").glob("schema-v000-*.db"))) == 1


async def test_the_counts_do_not_travel_with_a_backup(db, tmp_path):
    await counted(db, (1, "followers", 0, False))
    await db.add_awaiting("youtube", "a", utcnow(), text="x")
    copy = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(copy)
    with closing(sqlite3.connect(copy)) as conn:
        for table in ("sent_messages", "comment_arrivals"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert not conn.execute("SELECT 1 FROM settings WHERE key IN (?, ?)", (COUNTING_SINCE, noise.KEY)).fetchone()


def test_every_guard_is_a_check():
    assert set(monitors.BY_ID) >= noise.GUARDS


async def test_a_note_of_the_digest_class_is_counted_and_a_planned_report_is_not(bot, config, db):
    await notifier.send(bot, config, db, "🔗 a", Priority.DIGEST, kind="links")
    await notifier.send(bot, config, db, "🧾 b", Priority.DIGEST, counts=False)
    await notifier.send(bot, config, db, "🧾 c", Priority.DIGEST, asked=True)
    assert await _counts(db) == {"links": (1, 0)} and (await noise.counter(db).lately(1)).said == 1


async def test_a_line_of_no_check_says_nothing_about_the_others(bot, config, db):
    await notifier.set_mute(db, timedelta(hours=1))
    await notifier.send(bot, config, db, "🟠 настройки\n\nподробно", Priority.NORMAL)
    await notifier.send(bot, config, db, "🟠 подписчики\n\nподробно", Priority.NORMAL, monitor="followers")
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)
    first = bot.markups[-1].inline_keyboard[0][0]
    assert first.text == "ℹ️ 1"
    await noise.pressed(db, len(bot.messages), first.callback_data)
    assert await _counts(db) == {"followers": (1, 0)} and (await noise.counter(db).lately(1)).reacted == 1
