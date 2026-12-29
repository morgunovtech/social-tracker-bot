"""The one door for notifications: what rings, what waits, and the digest
after the silence (bot/notifier.py)."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from botkit.delivery import DIGEST_BUTTONS, Letter, State
from botkit.testing import check_store
from conftest import opened, refuse_everything, waiting
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, TimedOut

from bot import letters, notifier
from bot.db import HELD_KEEP_DAYS, Database, utcnow
from bot.letters import Letters
from bot.notifier import Priority, flush_queue, parse_duration, parse_quiet_hours, send

NIGHT = datetime(2026, 11, 23, 2, 30, tzinfo=UTC)   # 02:30 UTC — inside 23-8
DAY = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def clock(monkeypatch):
    """Freeze the notifier's clock."""
    state = {"now": DAY}
    for module in (notifier, letters):
        monkeypatch.setattr(module, "utcnow", lambda: state["now"])
    return state


# --- parsing ------------------------------------------------------------------

@pytest.mark.parametrize(
    ("arg", "expected"),
    [
        ("1h", timedelta(hours=1)), ("8H", timedelta(hours=8)), ("30m", timedelta(minutes=30)),
        ("1d", timedelta(days=1)), ("45", timedelta(minutes=45)), (" ", None), ("", None), (None, None),
        ("0h", None), ("-1h", None), ("abc", None), ("99999999999d", None), ("1w", None),
    ],
)
def test_parse_duration(arg, expected):
    assert parse_duration(arg) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("23-8", (23, 8)), ("0-9", (0, 9)), ("off", None), (None, None), ("", None), ("25-3", None), ("8-8", None), ("x-y", None)],
)
def test_parse_quiet_hours(raw, expected):
    assert parse_quiet_hours(raw) == expected


def test_quiet_hours_wrap_midnight():
    assert notifier.in_hours((23, 8), 23) and notifier.in_hours((23, 8), 3) and not notifier.in_hours((23, 8), 8)
    assert notifier.in_hours((0, 9), 0) and not notifier.in_hours((0, 9), 9) and not notifier.in_hours((0, 9), 23)


def test_priority_follows_the_icon():
    assert notifier.priority_for(["🟠 Telegram: −50", "🎯 LinkedIn перешагнул 1 000!"]) is Priority.NORMAL
    assert notifier.priority_for(["🟠 Telegram: новая аватарка", "🔴 Telegram: похоже на взлом — новый админ X"]) is Priority.CRITICAL
    assert notifier.priority_for("🛡 Профиль\n\n🔴 Telegram: профиль не читается") is Priority.CRITICAL
    assert notifier.priority_for("the 🔴 is not at the start of a line") is Priority.NORMAL
    assert notifier.priority_for("⚠️ не смог проверить\nℹ️ факт") is Priority.NORMAL


# --- what rings, what waits ----------------------------------------------------

async def test_by_day_everything_is_delivered_and_only_critical_rings(bot, config, db):
    await send(bot, config, db, "🔴 hijack", Priority.CRITICAL)
    await send(bot, config, db, "🟠 change")
    await send(bot, config, db, "📊 report", Priority.DIGEST)
    assert bot.messages == ["🔴 hijack", "🟠 change", "📊 report"]
    assert bot.silent == [False, True, True]
    assert await db.peek_notifications() == []


async def test_quiet_hours_hold_normal_but_not_critical_or_digest(bot, config, db, clock):
    await notifier.set_quiet_hours(db, "23-8")
    clock["now"] = NIGHT
    assert await notifier.in_quiet_hours(db, config)
    assert await send(bot, config, db, "🟠 change")                       # queued, still True
    await send(bot, config, db, "🔴 hijack", Priority.CRITICAL)
    await send(bot, config, db, "📊 report", Priority.DIGEST)
    assert bot.messages == ["🔴 hijack", "📊 report"] and bot.silent == [False, True]
    assert [r["text"] for r in await db.peek_notifications()] == ["🟠 change"]


async def test_quiet_hours_are_in_the_owners_zone(bot, config, db, clock):
    await notifier.set_quiet_hours(db, "23-8")
    await db.set_setting("report_tz", "Asia/Almaty")                       # UTC+5: 02:30 UTC is 07:30, 03:30 UTC is 08:30
    clock["now"] = NIGHT
    assert await notifier.in_quiet_hours(db, config)
    clock["now"] = NIGHT + timedelta(hours=1)
    assert not await notifier.in_quiet_hours(db, config)


async def test_mute_holds_everything_but_critical(bot, config, db, clock):
    deadline = await notifier.set_mute(db, timedelta(hours=8))
    assert deadline == DAY + timedelta(hours=8)
    assert await notifier.mute_until_local(db, config) == "20:00"
    await send(bot, config, db, "🟠 change")
    await send(bot, config, db, "📊 report", Priority.DIGEST)
    await send(bot, config, db, "🔴 hijack", Priority.CRITICAL)
    assert bot.messages == ["🔴 hijack"] and bot.silent == [False]
    assert [r["text"] for r in await db.peek_notifications()] == ["🟠 change", "📊 report"]
    # The mute runs out by itself.
    clock["now"] = DAY + timedelta(hours=9)
    assert await notifier.mute_until(db) is None
    await send(bot, config, db, "🟠 later")
    assert bot.messages[-1] == "🟠 later"


async def test_unmute_and_a_far_deadline(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(days=2))
    assert await notifier.mute_until_local(db, config) == "25\xa0ноя 12:00"
    await notifier.set_mute(db, None)
    assert await notifier.mute_until(db) is None and not await notifier.deferred(db, config, Priority.NORMAL)


async def test_silence_status(config, db, clock):
    assert await notifier.silence_status(db, config) is None
    await notifier.set_quiet_hours(db, "23-8")
    assert await notifier.silence_status(db, config) is None
    clock["now"] = NIGHT
    assert await notifier.silence_status(db, config) == "🌙 Тихие часы до 08:00"
    await notifier.set_mute(db, timedelta(hours=1))
    assert await notifier.silence_status(db, config) == "🔕 Молчу до 03:30"


# --- the digest ----------------------------------------------------------------

def _alert(head: str) -> str:
    """A held alert in the one shape: headline, meaning, steps, the technical line."""
    return f"{head}\n\nЧто это значит.\n\nЧто делать:\n• шаг\n\nТех.: деталь"


def _details(markup) -> dict[str, str]:
    """The «ℹ️ N» buttons under a digest: label → callback data."""
    return {b.text: b.callback_data for row in markup.inline_keyboard for b in row if b.text.startswith("ℹ️")}


async def test_digest_comes_as_one_message_when_the_silence_ends(bot, config, db, clock):
    await notifier.set_quiet_hours(db, "23-8")
    clock["now"] = NIGHT
    await send(bot, config, db, "🟠 Telegram: −50 подписчиков за день")
    await send(bot, config, db, "🛡 В пакетах бота нашлись известные уязвимости:\n  • aiohttp 1: X")
    assert await flush_queue(bot, config, db) == 0                        # still night: nothing moves
    assert bot.messages == []
    clock["now"] = DAY
    assert await flush_queue(bot, config, db) == 2
    (digest,) = bot.messages
    assert digest.startswith("🌙 Накопилось, пока было тихо:\n\n")
    assert "1. 02:30 · 🟠 Telegram: −50 подписчиков за день\n2. 02:30 · 🛡 В пакетах бота нашлись известные уязвимости\n" in digest
    assert "aiohttp" not in digest                                        # the headline only
    assert list(_details(bot.markups[0])) == ["ℹ️ 2"]                     # item 1 has nothing behind its line
    assert bot.silent == [True]
    assert await db.peek_notifications() == []
    assert await flush_queue(bot, config, db) == 0                        # nothing comes twice


async def test_the_digest_is_headlines_red_then_orange_with_a_button_each(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, "✅ YouTube: данные снова собираются. Ничего делать не нужно.")
    await send(bot, config, db, _alert("🟠 Telegram: −50 подписчиков за день"), actions=("dyn",), monitor="followers")
    await send(bot, config, db, _alert("🔴 Telegram: похоже на взлом — новый админ X"), actions=("sec",))
    await send(bot, config, db, _alert("🟠 Instagram: пришёл код входа"), actions=("sec",), monitor="mail")
    await notifier.set_mute(db, None)
    assert await flush_queue(bot, config, db) == 4
    (digest,) = bot.messages
    assert digest.split("\n")[2:6] == [
        "1. 12:00 · 🔴 Telegram: похоже на взлом — новый админ X",
        "2. 12:00 · 🟠 Telegram: −50 подписчиков за день",
        "3. 12:00 · 🟠 Instagram: пришёл код входа",
        "4. 12:00 · ✅ YouTube: данные снова собираются. Ничего делать не нужно.",
    ]
    assert "Что делать" not in digest and "Тех.:" not in digest
    assert digest.endswith("ℹ️ N — пункт целиком, с его кнопками.")
    held = {r["text"].split("\n")[0]: r["id"] for r in await _all_rows(db)}
    assert _details(bot.markups[0]) == {
        "ℹ️ 1": f"dg:{held['🔴 Telegram: похоже на взлом — новый админ X']}",
        "ℹ️ 2": f"dg:{held['🟠 Telegram: −50 подписчиков за день']}",
        "ℹ️ 3": f"dg:{held['🟠 Instagram: пришёл код входа']}",
    }
    # Under the buttons, the digest's shared row: every screen its items lead to, «🔕»; «🏠 Главная» last.
    shared = [b.callback_data for b in bot.markups[0].inline_keyboard[-2]]
    assert shared == ["open:sec", "open:dyn", "mute:8h"]
    # The one-liner had nothing more: it is done with; the others wait for «ℹ️ N».
    assert len(held) == 3 and await db.peek_notifications() == []


async def _all_rows(db) -> list[dict]:
    import sqlite3

    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute("SELECT * FROM pending_notifications ORDER BY id")]


async def test_info_n_sends_the_item_whole_with_its_own_buttons(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    full = _alert("🟠 Telegram: −50 подписчиков за день")
    await send(bot, config, db, full, actions=("dyn",), monitor="followers")
    await notifier.set_mute(db, None)
    await flush_queue(bot, config, db)
    row_id = int(_details(bot.markups[0])["ℹ️ 1"].split(":")[1])
    clock["now"] = DAY + timedelta(hours=3)
    text, markup = await opened(bot, config, db, row_id)
    assert text == f"🕒 12:00\n{full}"                                     # when it happened, not when opened
    assert [b.callback_data for row in markup.inline_keyboard for b in row] == [
        "open:dyn", "mute:8h", "mod:followers:off", "open:home"]
    assert (await opened(bot, config, db, row_id))[0] == text              # a second tap works the same


async def test_the_full_texts_are_kept_for_a_week(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, _alert("🟠 one"))
    await notifier.set_mute(db, None)
    await flush_queue(bot, config, db)
    row_id = int(_details(bot.markups[0])["ℹ️ 1"].split(":")[1])
    assert await Letters(db).shelved(row_id, DAY + timedelta(days=HELD_KEEP_DAYS, minutes=-1)) is not None
    assert await Letters(db).shelved(row_id, DAY + timedelta(days=HELD_KEEP_DAYS, minutes=1)) is None
    assert (await db.prune(DAY + timedelta(days=HELD_KEEP_DAYS, minutes=1)))["pending_notifications"] == 1
    assert await _all_rows(db) == []


async def test_nothing_held_is_lost_across_a_restart(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, _alert("🟠 one"))
    await send(bot, config, db, _alert("🟠 two"))
    await notifier.set_mute(db, None)
    send_message, bot.send_message = bot.send_message, refuse_everything
    assert await flush_queue(bot, config, db) == 0                        # the digest did not go out
    bot.send_message = send_message

    # The process restarts: a new connection to the same file, a fresh notifier state.
    restarted = Database(db._db_path)
    await restarted.init()
    assert len(await restarted.peek_notifications()) == 2
    assert await flush_queue(bot, config, restarted) == 2
    row_id = int(_details(bot.markups[0])["ℹ️ 2"].split(":")[1])

    again = Database(db._db_path)
    await again.init()
    text, _ = await opened(bot, config, again, row_id)
    assert text.endswith(_alert("🟠 two"))


async def test_only_the_card_of_a_comment_comes_whole_after_the_digest(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    markup = InlineKeyboardMarkup([[InlineKeyboardButton("📄 Лог сборки", url="https://example.com/log")]])
    await send(bot, config, db, "🟠 first")
    await send(bot, config, db, "🟠 Новая версия бота не запустилась", reply_markup=markup)
    await send(bot, config, db, "🔴 Комментарии: мошенничество", reply_markup=markup, monitor=notifier.CARDS)
    await send(bot, config, db, "📊 " + "x" * 4200, Priority.DIGEST)
    await send(bot, config, db, "🟠 last")
    await notifier.set_mute(db, None)
    assert await flush_queue(bot, config, db) == 5
    digest, card = bot.messages
    assert "1. 12:00 · 🟠 first\n2. 12:00 · 🟠 Новая версия бота не запустилась\n3. 12:00 · 🟠 last\n4. 12:00 · 📊 " in digest
    details = _details(bot.markups[0])
    assert len(digest) < 1000 and list(details) == ["ℹ️ 2", "ℹ️ 4"]       # its own button, a clipped line
    assert card == "🕒 12:00\n🔴 Комментарии: мошенничество"
    assert bot.markups[1].inline_keyboard[0][0].url == "https://example.com/log"
    text, markup = await opened(bot, config, db, int(details["ℹ️ 2"].split(":")[1]))
    assert text == "🕒 12:00\n🟠 Новая версия бота не запустилась"
    assert markup.inline_keyboard[0][0].url == "https://example.com/log"
    text, _ = await opened(bot, config, db, int(details["ℹ️ 4"].split(":")[1]))
    assert len(text) <= 4096 and "📊 xxx" in text


async def test_a_long_backlog_continues_with_the_numbers(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    for i in range(DIGEST_BUTTONS + 2):
        await send(bot, config, db, _alert(f"🟠 item {i + 1}"))
    await notifier.set_mute(db, None)
    assert await flush_queue(bot, config, db) == DIGEST_BUTTONS + 2
    first, second = bot.messages
    assert list(_details(bot.markups[0])) == [f"ℹ️ {n}" for n in range(1, DIGEST_BUTTONS + 1)]
    assert [len(row) for row in bot.markups[0].inline_keyboard[:2]] == [4, 4]
    assert second.startswith("🌙 (продолжение)\n\n9. 12:00 · 🟠 item 9\n10. 12:00 · 🟠 item 10")
    assert list(_details(bot.markups[1])) == ["ℹ️ 9", "ℹ️ 10"]


async def test_a_failed_digest_keeps_the_rows(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, "🟠 one")
    await notifier.set_mute(db, None)
    bot.send_message = refuse_everything
    assert await flush_queue(bot, config, db) == 0
    assert [r["text"] for r in await db.peek_notifications()] == ["🟠 one"]


async def test_the_database_keeps_letters_as_the_delivery_expects(db):
    await check_store(Letters(db), Letter("🟠 a", html=False, extra={"actions": ["dyn"], "monitor": "followers"}))


# --- when Telegram is away --------------------------------------------------------

async def test_what_telegram_did_not_take_comes_later_and_says_so(bot, config, db, clock):
    take, bot.send_message = bot.send_message, refuse_everything
    assert (await send(bot, config, db, "🟠 one", actions=("dyn",))).state is State.KEPT
    assert (await send(bot, config, db, "🔴 two", Priority.CRITICAL)).state is State.KEPT
    await notifier.flush_outbox(bot, config, db)
    assert await waiting(db) == ["🟠 one", "🔴 two"]
    restarted = Database(db._db_path)
    await restarted.init()
    bot.send_message, clock["now"] = take, DAY + timedelta(minutes=7)
    await notifier.flush_outbox(bot, config, restarted)
    assert bot.messages == [f"⏳ Задержалось с 12:00, отправляю сейчас:\n\n{text}" for text in ("🟠 one", "🔴 two")]
    assert bot.silent == [True, False] and "open:dyn" in str(bot.markups[0]) and await waiting(restarted) == []


async def test_buttons_telegram_refuses_do_not_cost_the_message(bot, config, db):
    take = bot.send_message

    async def refuse_buttons(**kwargs):
        if kwargs["reply_markup"]:
            raise BadRequest("Button_url_invalid")
        return await take(**kwargs)
    bot.send_message = refuse_buttons
    assert (await send(bot, config, db, "🟠 one")).state is State.SENT
    assert bot.messages[0].startswith("🟠 one\n(кнопки")


async def test_the_end_of_a_quiet_trouble_is_written_into_its_message(bot, config, db):
    first = await send(bot, config, db, "🟠 down", opens="x", actions=("dyn",))
    assert (await send(bot, config, db, "✅ up", closes="x")).state is State.WRITTEN
    [(message_id, text, _)] = bot.edits
    assert message_id == first.message_id and text == "✅ up\n\nБыло:\n🟠 down" and len(bot.messages) == 1
    await send(bot, config, db, "🔴 down", Priority.CRITICAL, opens="x")
    await send(bot, config, db, "✅ up", Priority.CRITICAL, closes="x")       # a 🔴 rang: so does its end
    assert bot.messages[-2:] == ["🔴 down", "✅ up"] and len(bot.edits) == 1


async def test_an_answer_that_did_not_come_back_is_sent_again_with_a_note(bot, config, db):
    take = bot.send_message

    async def lost(**kwargs):
        raise TimedOut()
    bot.send_message = lost
    assert await send(bot, config, db, "🟠 one")
    bot.send_message = take
    await notifier.flush_outbox(bot, config, db)
    assert len(bot.messages) == 1 and bot.messages[0].startswith("⚠️ Если это сообщение уже было — это повтор")


async def test_the_log_names_no_one(bot, config, db, caplog):
    caplog.set_level("INFO")
    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, "🟠 mail of ann@example.test", monitor="mail")
    await notifier.set_mute(db, None)
    bot.send_message = refuse_everything
    await send(bot, config, db, "🟠 mail of ann@example.test", monitor="mail")
    assert "ann@" not in caplog.text and caplog.text.count("mail") == 2


async def test_an_older_db_gets_the_column_and_keeps_its_queue(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE pending_notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
                     "markup TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        conn.execute("INSERT INTO pending_notifications (text) VALUES ('🟠 held before the update')")
    db = Database(str(path))
    await db.init()
    await db.init()                                            # twice: every start runs it
    assert [r["text"] for r in await db.peek_notifications()] == ["🟠 held before the update"]


async def test_backup_leaves_the_queue_behind(db, tmp_path):
    letters = Letters(db)
    await letters.quiet_add(Letter("shown in a digest"))
    await letters.quiet_done([], {1})
    await letters.quiet_add(Letter("held"))
    await letters.outbox_add(Letter("not taken"))
    await db.set_setting("alert_msg:mail", "{}")
    copy = tmp_path / "copy.db"
    await db.snapshot_without_secrets(str(copy))
    import sqlite3
    with closing(sqlite3.connect(copy)) as conn, conn:
        for rows in ("pending_notifications", "outbox", "settings WHERE key LIKE 'alert_msg:%'"):
            assert conn.execute(f"SELECT COUNT(*) FROM {rows}").fetchone()[0] == 0


async def test_files_are_silent_and_never_wait(bot, config, db, clock):
    await notifier.set_mute(db, timedelta(hours=1))
    await notifier.send_document(bot, config, db, b"db", "f.db", "backup")
    assert bot.documents[0]["silent"]

async def test_two_flushes_at_once_deliver_the_queue_once(bot, config, db, clock):
    import asyncio

    await notifier.set_mute(db, timedelta(hours=1))
    await send(bot, config, db, "🟠 held", Priority.NORMAL)
    await notifier.set_mute(db, None)
    # The minute job and /unmute at the same moment: one of them has the queue, the other steps aside.
    results = await asyncio.gather(flush_queue(bot, config, db), flush_queue(bot, config, db))
    assert sorted(results) == [0, 1] and len(bot.messages) == 1       # one digest, not two


async def test_a_database_that_does_not_answer_holds_no_message_back(bot, config, db, monkeypatch):
    async def broken(*args):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(db, "get_setting", broken)
    assert await notifier.send(bot, config, db, "🟠 a", Priority.NORMAL, monitor="followers")
    assert bot.messages == ["🟠 a"] and bot.silent == [True]
    assert (await notifier._courier(bot, config, db).desk.stamp(utcnow())).endswith("UTC")


async def test_what_a_closed_chat_did_not_take_comes_when_it_opens(bot, config, db, monkeypatch):
    """The owner blocked the bot for a day: an alert told once is not lost, and a full outbox says how many were."""
    monkeypatch.setattr("bot.letters.OUTBOX_MAX", 2)
    send = bot.send_message

    async def blocked(*args, **kwargs):
        raise Forbidden("bot was blocked by the user")
    monkeypatch.setattr(bot, "send_message", blocked)
    for text in ("🟠 a", "🟠 b", "🔴 c"):
        assert await notifier.send(bot, config, db, text, notifier.priority_for(text))
    await notifier.flush_outbox(bot, config, db)
    assert bot.messages == []
    monkeypatch.setattr(bot, "send_message", send)
    monkeypatch.setattr(notifier._courier(bot, config, db), "_sleep", _no_wait)
    await notifier.flush_outbox(bot, config, db)
    assert len(bot.messages) == 3 and "🔴 c" in bot.messages[1] and "1" in bot.messages[2]
    await notifier.flush_outbox(bot, config, db)
    assert len(bot.messages) == 3


async def _no_wait(seconds):
    return None
