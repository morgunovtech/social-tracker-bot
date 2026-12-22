"""A 🟠 alert comes short — its headline and «Что делать» — with the whole
behind «ℹ️ Подробнее» that grows the same message in place; a 🔴 comes whole
(~/BOT_PRINCIPLES.md §3, the owner's decision of 2026-12-16)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from conftest import labels, press
from telegram import Chat, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import db as db_module
from bot import humanize, i18n, notifier
from bot.callbacks import actions_markup
from bot.notifier import Priority

ORANGE = humanize.alert(["🟠 YouTube: новый вход в аккаунт", "«New sign-in on Mac»"], "profile_change", "письмо от google.com")
RED = humanize.alert("🔴 Telegram: новый админ", "profile_hijack", "проверка профиля")


def _more(markup) -> str:
    [data] = [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data.startswith("more:")]
    return data


def test_an_orange_alert_has_a_short_form_and_a_red_one_has_none():
    assert isinstance(ORANGE, humanize.Brief)
    assert ORANGE.short.startswith("🟠 YouTube: новый вход в аккаунт\n\nЧто делать:\n• ")
    assert "«New sign-in on Mac»" not in ORANGE.short and "Тех.:" not in ORANGE.short
    assert "«New sign-in on Mac»" in ORANGE and "Обычно это" in ORANGE and "Тех.:" in ORANGE
    assert not isinstance(RED, humanize.Brief)


async def test_a_short_alert_goes_with_details_last_and_the_tap_grows_it(bot, config, db, make_update, make_context):
    assert await notifier.send(bot, config, db, ORANGE, Priority.NORMAL, actions=("security",), monitor="mail")
    assert bot.messages[-1] == ORANGE.short
    assert labels(bot.markups[-1])[-2:] == ["ℹ️ Подробнее", "🏠 Главная"]   # what to do comes first
    data = _more(bot.markups[-1])
    update = make_update(callback=data)
    update.callback_query.message = Message(1, datetime.now(UTC), Chat(1, "private"), text=ORANGE.short,
                                            reply_markup=bot.markups[-1])
    from bot import handlers
    await handlers.on_callback(update, make_context())
    query = update.callback_query
    assert query.edits == [str(ORANGE)]
    assert "ℹ️ Подробнее" not in labels(query.markups[0]) and "⚙️ Не присылать такие" in labels(query.markups[0])


async def test_a_red_alert_goes_whole(bot, config, db):
    assert await notifier.send(bot, config, db, RED, Priority.CRITICAL)
    assert bot.messages[-1] == RED and "ℹ️ Подробнее" not in labels(bot.markups[-1])


async def test_a_held_short_alert_is_one_line_in_the_digest_and_whole_behind_its_number(bot, config, db):
    await notifier.set_mute(db, timedelta(hours=1))
    assert await notifier.send(bot, config, db, ORANGE, Priority.NORMAL)
    await notifier.set_mute(db, None)
    await notifier.flush_queue(bot, config, db)
    [digest] = bot.messages
    assert "🟠 YouTube: новый вход в аккаунт" in digest and "Что делать" not in digest
    [[button]] = [row for row in bot.markups[0].inline_keyboard if row[0].text == "ℹ️ 1"]
    item = await notifier.held_item(db, config, int(button.callback_data.split(":")[1]))
    assert item is not None and item[0].endswith(str(ORANGE))


async def test_without_a_place_for_details_the_whole_goes(bot, config, db, monkeypatch):
    async def refuse(text):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(db, "save_alert_details", refuse)
    assert await notifier.send(bot, config, db, ORANGE, Priority.NORMAL)
    assert bot.messages[-1] == ORANGE and "ℹ️ Подробнее" not in labels(bot.markups[-1])


async def test_old_details_and_a_button_from_before_a_restore_say_they_are_gone(make_context, make_update, db, monkeypatch):
    monkeypatch.setattr(db_module, "DETAILS_MAX", 2)
    ids = [await db.save_alert_details(f"t{i}") for i in range(3)]
    assert await db.alert_details(ids[0]) is None and await db.alert_details(ids[2]) == "t2"
    for data in (f"more:{ids[0]}:{notifier.details_tag('t0')}", f"more:{ids[2]}:{notifier.details_tag('другая')}"):
        query = await press(make_update, make_context, data)
        assert "Подробностей уже нет" in query.answers[0]["text"] and query.edits == []


async def test_the_other_buttons_stay_above_details():
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("a", callback_data="open:st")]])
    text, markup = await notifier._short(_NoDb(), "полно", "коротко", kb)
    assert text == "коротко" and labels(markup) == ["a", "ℹ️ Подробнее"]


class _NoDb:
    async def save_alert_details(self, text: str) -> int:
        return 7


async def test_the_short_form_and_the_button_speak_english(bot, config, db):
    i18n.set_language("en")
    orange = humanize.alert("🟠 YouTube: new sign-in", "profile_change", "x")
    assert await notifier.send(bot, config, db, orange, Priority.NORMAL, actions=("security",))
    assert "What to do:" in bot.messages[-1] and labels(bot.markups[-1])[-2:] == ["ℹ️ Details", "🏠 Home"]


def test_the_button_fits_telegram():
    assert len(f"more:{10**9}:{notifier.details_tag('x')}".encode()) <= 64
    assert [b.callback_data for row in actions_markup(()).inline_keyboard for b in row] == ["open:home"]


async def test_the_whole_of_short_alerts_stays_out_of_the_backup(db, tmp_path):
    await db.save_alert_details("🟠 a\nполно")
    copy = tmp_path / "copy.db"
    await db.snapshot_without_secrets(str(copy))
    with closing(sqlite3.connect(copy)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM alert_details").fetchone() == (0,)


async def test_a_gone_or_long_alert_gets_its_whole_below_in_parts(bot, db, make_update, make_context):
    long = "🟠 a\n" + "\n".join(f"• утечка {i} " + "x" * 60 for i in range(100))
    details_id = await db.save_alert_details(long)
    query = await press(make_update, make_context, f"more:{details_id}:{notifier.details_tag(long)}")
    assert query.edits == [] and len(bot.messages) == 2                 # no message to grow: below, in two parts
    assert all(len(m) <= notifier.TELEGRAM_LIMIT for m in bot.messages) and "\n".join(bot.messages) == long

