"""🔕 The noise counter (bot/noise.py): what the bot wrote by itself and what the owner reacted to."""

from __future__ import annotations

import dataclasses
import sqlite3
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import ADMIN_ID, STRANGER_ID

from bot import handlers, monitors, noise, notifier
from bot.db import COUNTING_SINCE, utc_stamp, utcnow
from bot.monitors import replies
from bot.notifier import Priority

EVER = timedelta(days=400)


async def _counts(db) -> dict:
    return await db.sent_counts(utcnow() - EVER, utcnow() + timedelta(minutes=1))


def _age(db, days: int) -> None:
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("UPDATE sent_messages SET sent_at = datetime(sent_at, ?)", (f"-{days} days",))


async def test_what_goes_out_by_itself_is_counted_by_its_check(bot, config, db):
    await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    await notifier.send(bot, config, db, "🔴 b", Priority.CRITICAL, monitor="profile")
    await notifier.send(bot, config, db, "c", Priority.NORMAL, kind="links")
    await notifier.send(bot, config, db, "d", Priority.NORMAL, asked=True)             # an answer is no noise
    await notifier.send_photo(bot, config, db, b"png", "e", kind=noise.REPORT)
    await notifier.send_photo(bot, config, db, b"png", "f", asked=True, kind=noise.REPORT)
    assert await _counts(db) == {"followers": (1, 0), "profile": (1, 0), "links": (1, 0), "report": (1, 0)}


async def test_a_held_message_is_counted_when_it_goes_out(bot, config, db):
    await notifier.set_mute(db, timedelta(hours=1))
    await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    assert await _counts(db) == {}
    await notifier.send(bot, config, db, "🟠 b", Priority.NORMAL, monitor="links")
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)
    assert await _counts(db) == {noise.DIGEST: (1, 0)}                                 # two in one message: one


async def test_a_message_is_never_lost_to_the_count(bot, config, db, monkeypatch):
    async def broken(*args):
        raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(db, "add_sent", broken)
    assert await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL) and len(bot.messages) == 1


@pytest.mark.parametrize("button, counts", [
    ("open:st", True), ("more:3:ab", True), ("ib:done:4", True), ("cm:ok:1", True),
    ("open:home", False), ("mute:8h", False), ("mod:followers:off", False)])
def test_the_way_home_and_the_way_to_silence_are_no_reaction(button, counts):
    assert noise.is_reaction(button) is counts


def _update(user=ADMIN_ID, chat=ADMIN_ID, button=None, reply_to=None):
    message = SimpleNamespace(message_id=1)
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user), effective_chat=SimpleNamespace(id=chat),
        callback_query=SimpleNamespace(data=button, message=message) if button else None,
        message=SimpleNamespace(reply_to_message=SimpleNamespace(message_id=reply_to)) if reply_to else None)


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
    _age(db, 1)                                                                        # yesterday's reminder…
    await db.add_awaiting("youtube", "b", utcnow() - timedelta(hours=9), text="y")
    assert await replies.remind(bot, config, db)
    assert await _counts(db) == {"replies": (2, 0)}
    await noise.answered(db, await db.resolve_awaiting("youtube", "b"))
    assert await _counts(db) == {"replies": (2, 1)}                                    # …is not the one that named it
    await db.add_awaiting("youtube", "c", utcnow(), text="z")
    await noise.answered(db, await db.resolve_awaiting("youtube", "c"))                # never named
    await noise.answered(db, None)
    assert await _counts(db) == {"replies": (2, 1)}


async def test_a_reminder_held_for_the_morning_is_credited_and_a_scan_is_not(bot, config, db):
    await db.add_sent(1, "replies")                                                    # the reminder of another day
    _age(db, 1)
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), text="x")
    await notifier.set_mute(db, timedelta(hours=1))
    assert await replies.remind(bot, config, db) and bot.messages == []
    await db._run("UPDATE awaiting_replies SET reminded_at = datetime('now', '-3 hours'), seen_at = datetime('now', '-9 hours')")
    await db.add_sent(2, "replies")                                                    # out at last
    await db.add_awaiting("github", "old", utcnow() - timedelta(days=3), text="z", reminded=True)
    await noise.answered(db, await db.resolve_awaiting("github", "old"))               # found by the scan
    assert await _counts(db) == {"replies": (2, 0)}
    await noise.answered(db, await db.resolve_awaiting("youtube", "a"))
    assert await _counts(db) == {"replies": (2, 1)}
    assert await db._value("SELECT message_id FROM sent_messages WHERE reacted_at IS NOT NULL") == 2


async def test_the_week_line_waits_for_a_whole_week(db):
    since, until = utcnow() - timedelta(days=7), utcnow() + timedelta(minutes=1)
    await db.add_sent(1, "followers")
    assert await noise.week_line(db, since, until) == ""
    await db.set_setting(COUNTING_SINCE, utc_stamp(since - timedelta(hours=1)))
    assert await noise.week_line(db, since, until) == "🔕 Писал тебе 1 раз, ты отреагировал на 0"


async def test_a_check_nobody_needs_is_offered_once(db, config):
    config = dataclasses.replace(config, anthropic_api_key="k")
    for i in range(3):
        await db.add_sent(i, "followers")
        await db.add_sent(10 + i, "profile")                                           # a guard: never
        await db.add_sent(20 + i, "links")
        await db.add_sent(30 + i, noise.INBOX)                                         # not a check
    await db.add_sent(40, "collection")                                                # one message says nothing
    await db.mark_reacted(20)
    assert await noise.useless(db, config) == []                                       # counting for a minute only
    await db.set_setting(COUNTING_SINCE, utc_stamp(utcnow() - timedelta(days=31)))
    found = await noise.useless(db, config)
    assert found == [("followers", 3)]
    assert noise.offer_line(found).startswith("💡 «") and "3 сообщения" in noise.offer_line(found)
    await noise.mark_offered(db, found)
    assert await noise.useless(db, config) == [] and noise.offer_line([]) == ""
    # A report every day: the next check waits a week for its turn.
    for i in range(3):
        await db.add_sent(50 + i, "links")
    await db.add_sent(60, "links")
    await db._run("UPDATE sent_messages SET reacted_at = NULL")
    now = utcnow()
    assert await noise.useless(db, config, now + timedelta(days=1)) == []
    assert [kind for kind, _ in await noise.useless(db, config, now + timedelta(days=7))] == ["links"]


def test_every_guard_is_a_check():
    assert set(monitors.BY_ID) >= noise.GUARDS


async def test_the_counts_do_not_travel_with_a_backup(db, tmp_path):
    await db.add_sent(1, "followers")
    await db.add_awaiting("youtube", "a", utcnow(), text="x")
    copy = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(copy)
    with closing(sqlite3.connect(copy)) as conn:
        for table in ("sent_messages", "comment_arrivals"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert not conn.execute("SELECT 1 FROM settings WHERE key = ?", (COUNTING_SINCE,)).fetchone()
