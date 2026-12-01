import asyncio
import dataclasses
import shutil
from collections import deque
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from conftest import ADMIN_ID, COOKIE, STRANGER_ID, buttons, labels
from telegram import Chat, Message, Update, User
from telegram.error import BadRequest, Conflict, NetworkError
from telegram.ext import ApplicationHandlerStop, ConversationHandler

from bot import callbacks as cb
from bot import handlers, i18n, notifier, ui
from bot.db import Database, utcnow
from bot.scheduler import CollectOutcome, setup_scheduler

NBSP = " "


@pytest.fixture
async def sched(bot, config, db):
    return await setup_scheduler(bot, config, db)


async def press(make_update, make_context, data: str, **context_kwargs):
    update = make_update(callback=data)
    await handlers.on_callback(update, make_context(**context_kwargs))
    return update.callback_query


class _TelegramHTML(HTMLParser):
    """Fails on what Telegram refuses to parse: unknown or unbalanced tags."""

    ALLOWED = {"b", "i", "u", "s", "code", "pre", "a", "blockquote"}

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        assert tag in self.ALLOWED, f"<{tag}> is not Telegram HTML"
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack.pop() == tag, f"unbalanced </{tag}>"


def assert_telegram_html(text: str) -> None:
    parser = _TelegramHTML()
    parser.feed(text)
    parser.close()
    assert parser.stack == [], f"unclosed {parser.stack}"


# --- access ------------------------------------------------------------------

async def test_strangers_are_denied(make_update, make_context):
    update = make_update(user_id=STRANGER_ID)
    await handlers.cmd_home(update, make_context())
    assert update.message.replies == ["⛔ Доступ запрещён."]

    update = make_update(user_id=STRANGER_ID)
    await handlers.cmd_start(update, make_context())
    assert update.message.replies == ["Это личный бот: он отвечает только своему владельцу."]


async def test_stranger_button_press_is_answered_once_with_the_alert(make_update, make_context):
    update = make_update(user_id=STRANGER_ID, callback="home")
    await handlers.on_callback(update, make_context())
    assert update.callback_query.answers == [{"text": "⛔ Доступ запрещён.", "show_alert": True}]
    assert update.callback_query.edits == []


async def test_the_first_start_claims_the_bot(make_update, make_context, config, db):
    unclaimed = dataclasses.replace(config, admin_chat_id=None)
    context = make_context()
    context.bot_data["config"] = unclaimed

    update = make_update(user_id=STRANGER_ID)
    await handlers.cmd_start(update, context)
    assert unclaimed.admin_chat_id == STRANGER_ID
    assert await db.get_setting(handlers.OWNER_SETTING) == str(STRANGER_ID)
    assert update.message.replies[0].startswith("✅ Теперь этот бот твой")
    assert len(update.message.replies) == 2  # the greeting and the home screen

    # Everyone after the owner is a stranger, the former test admin included.
    other = make_update(user_id=ADMIN_ID)
    await handlers.cmd_start(other, context)
    assert other.message.replies == ["Это личный бот: он отвечает только своему владельцу."]


async def test_the_owner_is_restored_from_the_db_unless_pinned(config, db):
    await db.set_setting(handlers.OWNER_SETTING, "99")
    unclaimed = dataclasses.replace(config, admin_chat_id=None)
    await handlers.restore_owner(unclaimed, db)
    assert unclaimed.admin_chat_id == 99

    pinned = dataclasses.replace(config, admin_chat_id=ADMIN_ID)
    await handlers.restore_owner(pinned, db)
    assert pinned.admin_chat_id == ADMIN_ID  # the environment wins over the DB


async def test_nothing_is_sent_or_queued_before_the_owner_exists(bot, config, db):
    unclaimed = dataclasses.replace(config, admin_chat_id=None)
    assert await notifier.send(bot, unclaimed, db, "hello") is False
    await notifier.send_photo(bot, unclaimed, db, b"png", "chart")
    await notifier.send_document(bot, unclaimed, db, b"db", "backup.db", "backup")
    assert bot.messages == [] and bot.photos == [] and bot.documents == []
    assert await db.peek_notifications() == []
    assert await notifier.flush_queue(bot, unclaimed, db) == 0


# --- navigation --------------------------------------------------------------

async def test_every_button_answers_once_and_leads_back(make_update, make_context, bot, insert, monkeypatch):
    """Walk the whole menu from the home screen: no dead button, no dead end."""
    insert("telegram", 1000, 1)
    insert("telegram", 1010, 0)
    insert("youtube", 128, 0)

    async def collect(*args, **kwargs):
        return CollectOutcome()

    monkeypatch.setattr(handlers, "collect_and_report", collect)

    start = make_update()
    await handlers.cmd_home(start, make_context())
    seen: set[str] = set()
    queue = deque(buttons(start.message.markups[0]))
    while queue:
        data = queue.popleft()
        if data in seen:
            continue
        seen.add(data)
        assert len(data.encode()) <= 64, data                       # Telegram's callback_data limit
        if data in cb.CONVERSATION_ENTRIES:                         # answered by the next message
            continue
        photos = len(bot.photos)
        query = await press(make_update, make_context, data)
        if data == "set:lang:en":                                   # English: back, so the walk goes on in Russian
            await press(make_update, make_context, "set:lang:ru")
        assert len(query.answers) == 1, data                        # answered exactly once
        assert query.edits or query.answers[0]["text"] or len(bot.photos) > photos, f"{data} did nothing"
        for text, markup in zip(query.edits, query.markups, strict=True):
            assert_telegram_html(text)
            targets = buttons(markup)
            # The home screen and what returns to it (…:home) are the root of the tree.
            if markup is not None and data not in (ui.HOME, ui.NOW) and not data.endswith(f":{ui.HOME}"):
                assert any(label.startswith("← ") or label in ("🏠 Главная", "🏠 Home") for label in targets.values()), (
                    f"{data}: no way back"
                )
            queue.extend(targets)
    assert {ui.DYNAMICS, ui.TABLE, ui.SECURITY, "sec:ask:youtube:pwd", "set:hour:9", ui.MONITORS, "mute"} <= seen
    for data in (cb.ABOUT, cb.ICONS, cb.HELP):                                  # the inline twins of the bottom buttons
        query = await press(make_update, make_context, data)
        assert query.edits[0].startswith(("<b>📖", "<b>❓")) and buttons(query.markups[0]) == {"home": "🏠 Главная"}


async def test_home_is_the_state_with_the_next_run(make_update, make_context, insert):
    insert("telegram", 1000, 0)
    update = make_update()
    await handlers.cmd_home(update, make_context())
    text = update.message.replies[0]
    assert text.startswith(f"<b>📊 Соцсети · 1{NBSP}000 подписчиков</b>") and f"Telegram — 1{NBSP}000" in text
    assert "⏭ Следующий отчёт:" in text and "UTC" in text
    assert {"now", "dyn", "sec", "set", "mute"} <= set(buttons(update.message.markups[0]))


async def test_start_greets_and_sets_the_menu_button(make_update, make_context):
    update = make_update()
    await handlers.cmd_start(update, make_context())
    greeting, home = update.message.replies
    assert "Пока всё в порядке, я молчу" in greeting
    # The two marks of «🧾 Итоги недели» are taught before the first report has them.
    assert f"🎯 — сеть, которая за неделю перешагнула круглое число (1{NBSP}000, 5{NBSP}000, 10{NBSP}000…)" in greeting
    assert "↳ — подробности строки над ней" in greeting
    assert [b.text for b in update.message.markups[0].keyboard[0]] == ["🏠 Главная", "📖 Что я умею", "❓ Значки"]
    assert "📖 Что я умею" in greeting
    assert home.startswith("<b>📊 Соцсети")


def test_menu_button_of_older_versions_still_works():
    for label in (ui.HOME_BUTTON_TEXT, *ui.LEGACY_HOME_BUTTON_TEXTS, "🏠 Menu"):
        assert handlers._HOME_BUTTON.pattern.match(label)
    assert not handlers._HOME_BUTTON.pattern.match("Меню")


async def test_buttons_of_the_old_menu_open_the_new_one(make_update, make_context, insert):
    insert("telegram", 1000, 0)
    query = await press(make_update, make_context, "stats")         # renamed screen: mapped
    assert f"Telegram — 1{NBSP}000" in query.edits[0] and query.answers == [{"text": None, "show_alert": False}]

    query = await press(make_update, make_context, "history:all:7")
    assert "📋 Все платформы · 7 дн." in query.edits[0]

    query = await press(make_update, make_context, "quiet:toggle")  # gone: home, with a word why
    assert query.answers[0]["text"] == "Кнопка устарела — вот главная. Она всегда под полем ввода: «🏠 Главная»"
    assert query.edits[0].startswith("<b>📊 Соцсети")


async def test_unknown_text_and_commands_get_a_hint(make_update, make_context):
    update = make_update(text="привет")
    await handlers.on_unknown_text(update, make_context())
    assert update.message.replies[0] == "Не понял. Всё — кнопками под полем ввода: 🏠 Главная, 📖 Что я умею, ❓ Значки."
    assert update.message.markups[0].keyboard

    update = make_update(text="/foo")
    await handlers.on_unknown_command(update, make_context())
    assert update.message.replies == ["Такой команды нет. Все команды — в «📖 Что я умею» под полем ввода."]

    update = make_update(text="/cancel")                              # listed in «📖 Что я умею»: not «no such command»
    await handlers.on_unknown_command(update, make_context())
    assert update.message.replies == ["Отменять нечего: сейчас я ничего не жду."]


# --- followers ---------------------------------------------------------------

async def test_history_command(make_update, make_context, insert):
    insert("telegram", 1000, 0)
    update = make_update()
    await handlers.cmd_history(update, make_context("telegram", "7"))
    assert "📋 Telegram · 7 дн." in update.message.replies[0]
    assert {"✅ Telegram", "YouTube", "✅ 7 дн.", "30 дн."} <= set(labels(update.message.markups[0]))

    update = make_update()
    await handlers.cmd_history(update, make_context())
    assert "📋 Все платформы · 7 дн." in update.message.replies[0]

    for args in (("all", "365"), ("all", "0"), ("all", "-5")):
        update = make_update()
        await handlers.cmd_history(update, make_context(*args))
        assert "от 1 до 90" in update.message.replies[0]

    update = make_update()
    await handlers.cmd_history(update, make_context("tiktok", "7"))
    assert "Неизвестная платформа" in update.message.replies[0]


async def test_table_switches_platform_and_period_in_place(make_update, make_context, insert):
    insert("youtube", 128, 0)
    query = await press(make_update, make_context, "tbl:youtube:30")
    assert "📋 YouTube · 30 дн." in query.edits[0] and "<pre>" in query.edits[0]
    assert {"✅ YouTube", "✅ 30 дн.", "Все"} <= set(labels(query.markups[0]))

    query = await press(make_update, make_context, "tbl:myspace:9999")      # forged: the default table
    assert "📋 Все платформы · 7 дн." in query.edits[0]


async def test_week_command_sends_the_chart(make_update, make_context, insert):
    insert("telegram", 1000, 3)
    insert("telegram", 1010, 0)
    update = make_update()
    await handlers.cmd_week(update, make_context())
    assert update.message.replies[0].startswith("<b>📅 Неделя") and update.message.photos


async def test_chart_button_without_data_explains_why(make_update, make_context, bot):
    query = await press(make_update, make_context, "chart")
    assert "мало данных" in query.answers[0]["text"] and bot.photos == []


async def test_an_event_without_a_detail_does_not_break_the_security_screen(make_update, make_context, db):
    await db.add_event("mail:empty", "Google", "new_login", "")
    update = make_update()
    await handlers.cmd_security(update, make_context())
    assert "Последние события" in update.message.replies[0]


async def test_stats_show_the_security_score_while_hygiene_is_on(make_update, make_context, db, insert):
    insert("telegram", 1000, 0)
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert "🛡 Безопасность: пока ничего не проверено" in update.message.replies[0]

    await db.set_setting("monitor_hygiene", "off")
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert "🛡 Безопасность:" not in update.message.replies[0]


# --- collecting --------------------------------------------------------------

@pytest.mark.parametrize("via_button", [False, True])
async def test_manual_collect_sends_alerts(make_update, make_context, bot, monkeypatch, via_button):
    async def collect(*args, **kwargs):
        return CollectOutcome(spikes={"youtube": (126, 226)})

    monkeypatch.setattr(handlers, "collect_and_report", collect)
    if via_button:
        query = await press(make_update, make_context, "now")
        assert query.edits[0].startswith("⏳") and query.edits[-1].startswith("<b>📊 Соцсети")
    else:
        update = make_update()
        await handlers.cmd_now(update, make_context())
        assert update.message.replies[0].startswith("⏳")                  # then edited in place
        assert update.message.replies[-1].startswith("<b>📊 Соцсети")
    assert any("наплыв ботов" in m for m in bot.messages)


async def test_a_second_tap_while_collecting_does_not_collect_twice(make_update, make_context, monkeypatch):
    calls = []

    async def collect(*args, **kwargs):
        calls.append(1)
        return CollectOutcome()

    monkeypatch.setattr(handlers, "collect_and_report", collect)
    context = make_context()
    lock = handlers._collect_lock(context)
    await lock.acquire()
    update = make_update(callback="now")
    await handlers.on_callback(update, context)
    assert update.callback_query.answers[0]["text"].startswith("Уже собираю") and calls == []
    lock.release()


def test_updates_are_handled_concurrently_and_the_collect_lock_is_shared(config, db):
    """A /now that collects for half a minute must not hold every other button:
    PTB's default is one update after another. The scheduler gets the same
    lock, so the daily run and a manual one never collect at once."""
    from bot import main

    app = main.build_application(config, db)
    assert app.concurrent_updates > 1
    assert handlers.collect_lock(app.bot_data) is handlers.collect_lock(app.bot_data)


def test_an_old_command_name_still_answers(config, db):
    """/setquiet became /setshort in 1.17.1; whoever typed the old name keeps it."""
    from telegram.ext import CommandHandler

    from bot import main

    app = main.build_application(config, db)
    by_name = {name: h.callback for group in app.handlers.values() for h in group
               if isinstance(h, CommandHandler) for name in h.commands}
    assert by_name["setquiet"] is by_name["setshort"]


async def test_the_scheduled_run_waits_for_a_manual_collect(bot, config, db, monkeypatch):
    from bot import scheduler as sched

    order: list[str] = []

    async def collect(*args, **kwargs):
        order.append("collect")
        return CollectOutcome()

    monkeypatch.setattr(sched, "collect_and_report", collect)
    lock = handlers.collect_lock({})
    await lock.acquire()
    job = asyncio.ensure_future(sched._scheduled_job(bot, config, db, sched.AsyncIOScheduler(timezone=sched.UTC), lock))
    await asyncio.sleep(0)
    assert order == []                                   # waits, does not collect alongside
    lock.release()
    await job
    assert order == ["collect"]


async def test_failed_collect_keeps_the_menu(make_update, make_context, monkeypatch):
    async def collect(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(handlers, "collect_and_report", collect)
    query = await press(make_update, make_context, "now")
    assert query.edits[-1].startswith("⚠️ Собрать данные не получилось") and "now" in buttons(query.markups[-1])


# --- security ----------------------------------------------------------------

async def test_checklist_is_asked_one_question_at_a_time(make_update, make_context, db):
    update = make_update()
    await handlers.cmd_security(update, make_context())
    assert update.message.replies[0].startswith("<b>🛡 Безопасность: пока ничего не проверено</b>")
    assert buttons(update.message.markups[0])["sec:edit:youtube"] == "❓ YouTube · не проверено"

    query = await press(make_update, make_context, "sec:edit:youtube")
    assert "Пароль вводить не нужно" in query.edits[0] and "по письмам безопасности" in query.edits[0]
    assert "💡" in query.edits[0] and "уникальный пароль" in query.edits[0]       # advice, not a question
    assert buttons(query.markups[0])["sec:ask:youtube:2fa"] == "❓ 2FA: не проверено"
    assert "sec:ask:youtube:unique" not in buttons(query.markups[0])

    query = await press(make_update, make_context, "sec:ask:youtube:2fa")
    assert "вопрос 1 из 4" in query.edits[0] and "Как включена двухфакторная защита?" in query.edits[0]
    assert "sec:set:youtube:2fa:on" not in buttons(query.markups[0])           # only a mail says «on»

    query = await press(make_update, make_context, "sec:set:youtube:2fa:app")
    assert query.answers[0]["text"] == "Сохранено"
    assert "вопрос 2 из 4" in query.edits[0]                         # straight on to the next one

    for data in ("sec:set:youtube:backup:yes", "sec:set:youtube:recovery:no"):
        query = await press(make_update, make_context, data)
    assert "вопрос 4 из 4" in query.edits[0]
    query = await press(make_update, make_context, "sec:pwd:youtube:month")
    today = f"{utcnow():%d.%m}"
    assert query.edits[0].startswith("<b>🛡 YouTube: проверено 4 из 4</b>")      # all marked: back to the list
    assert f"✅ 2FA: приложение/ключ — отмечено тобой {today}" in query.edits[0]
    labels = buttons(query.markups[0])
    assert labels["sec:ask:youtube:2fa"] == "✅ 2FA: приложение/ключ"
    assert labels["sec:ask:youtube:recovery"] == "🟠 Почта и телефон актуальны: нет"
    assert labels["sec:ask:youtube:pwd"] == "✅ Смена пароля: около месяца назад"   # the range, not «30 дн.»
    assert f"✅ Смена пароля: около месяца назад — отмечено тобой {today}" in query.edits[0]
    assert await db.get_setting("hygiene_youtube_pwd") == "month"
    assert await db.get_setting("hygiene_reviewed_at") == utcnow().date().isoformat()

    query = await press(make_update, make_context, "sec:pwd:youtube:180")   # a 1.22.1 button in an old message
    assert await db.get_setting("hygiene_youtube_pwd") == "half"
    assert buttons(query.markups[0])["sec:ask:youtube:pwd"] == "✅ Смена пароля: около полугода назад"
    query = await press(make_update, make_context, "sec:pwd:youtube:today")
    assert await db.get_setting("hygiene_youtube_pwd") == utcnow().date().isoformat()   # a day: known exactly

    query = await press(make_update, make_context, "sec:set:youtube:2fa:sms")   # editing one: back to the list
    assert query.edits[0].startswith("<b>🛡 YouTube: проверено 4 из 4</b>")

    query = await press(make_update, make_context, "sec")
    assert "🟠 YouTube (Google-аккаунт канала) — проверено 4 из 4, 2 проблемы" in query.edits[0]


@pytest.mark.parametrize(
    "data",
    [
        "sec:set:youtube:2fa:maybe", "sec:set:youtube:nope:yes", "sec:pwd:youtube:7",
        "sec:set:youtube:2fa:on", "sec:set:linkedin:backup:yes", "sec:set:youtube:unique:yes",
        "sec:edit:myspace", "sec:ask:youtube:nope", "sec:x",
    ],
)
async def test_forged_security_callbacks_change_nothing(make_update, make_context, db, data):
    query = await press(make_update, make_context, data)
    assert query.edits == [] and len(query.answers) == 1
    assert await db.get_setting("hygiene_reviewed_at") is None


# --- monitors ----------------------------------------------------------------

async def test_monitors_screen_and_toggle(make_update, make_context, db):
    update = make_update()
    await handlers.cmd_modules(update, make_context())
    text = update.message.replies[0]
    assert "✅ Telegram — @test_channel" in text
    assert "➖ Письма безопасности — нужно: почта — 🔌 Подключения → ✉️ Письма безопасности" in text
    assert "mod:mail" not in buttons(update.message.markups[0])          # unavailable: no switch

    query = await press(make_update, make_context, "mod:profile")
    assert "⬜ Профиль" in query.edits[0] and query.answers[0]["text"] == "Профиль: выключено"
    assert buttons(query.markups[0])["mod:profile"] == "⬜ Профиль"
    assert await db.get_setting("monitor_profile") == "off"


# --- manual LinkedIn ---------------------------------------------------------

async def test_linkedin_command(make_update, make_context, db):
    update = make_update()
    await handlers.cmd_linkedin(update, make_context("4520"))
    latest = await db.get_latest("linkedin")
    assert (latest["count"], latest["source"]) == (4520, "manual")
    assert update.message.replies[0].startswith(f"✅ LinkedIn: 4{NBSP}520 — сохранено")

    update = make_update()
    await handlers.cmd_linkedin(update, make_context("many"))
    assert "целое число" in update.message.replies[0]


async def test_linkedin_conversation(make_update, make_context, db):
    update = make_update(text="4 520")
    assert await handlers.li_conv_number(update, make_context()) == ConversationHandler.END
    assert (await db.get_latest("linkedin"))["count"] == 4520

    update = make_update(text="abc")
    assert await handlers.li_conv_number(update, make_context()) == handlers.LI_AWAITING_NUMBER
    assert "не похоже на число" in update.message.replies[0]


async def test_a_far_off_linkedin_number_is_confirmed_first(make_update, make_context, db, insert):
    insert("linkedin", 4520, 1, source="manual")
    update = make_update(text="45200")                                    # an extra zero
    assert await handlers.li_conv_number(update, make_context()) == ConversationHandler.END
    assert "Проверь число" in update.message.replies[0]
    assert (await db.get_latest("linkedin"))["count"] == 4520
    assert "li:save:45200" in buttons(update.message.markups[0])

    query = await press(make_update, make_context, "li:save:45200")
    assert (await db.get_latest("linkedin"))["count"] == 45200 and query.answers[0]["text"] == "Сохранено"


async def test_linkedin_input_button_shows_only_while_it_is_typed_by_hand(make_update, make_context, db, insert):
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert ui.LI_ENTER in buttons(update.message.markups[0])

    await db.set_setting("linkedin_li_at", COOKIE)
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert ui.LI_ENTER in buttons(update.message.markups[0])      # a cookie, but the first number is typed in

    insert("linkedin", 4500, 0, source="cookie")
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert ui.LI_ENTER not in buttons(update.message.markups[0])

    await db.set_setting("cookie_expired_alerted", "1")                   # the cookie died
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert ui.LI_ENTER in buttons(update.message.markups[0])


async def test_another_button_mid_input_abandons_it(make_update, make_context, insert):
    insert("telegram", 1000, 0)
    update = make_update(callback="sec")
    assert await handlers.li_conv_other_button(update, make_context()) == ConversationHandler.END
    assert update.callback_query.edits[0].startswith("<b>🛡 Безопасность")


async def test_cancel_returns_home(make_update, make_context):
    update = make_update(callback=ui.LI_CANCEL)
    assert await handlers.li_conv_cancel(update, make_context()) == ConversationHandler.END
    assert update.callback_query.answers[0]["text"] == "Отменено"
    assert update.callback_query.edits[0].startswith("<b>📊 Соцсети")


# --- settings ----------------------------------------------------------------

async def test_settime(make_update, make_context, db, sched):
    update = make_update()
    await handlers.cmd_settime(update, make_context("09:30", scheduler=sched))
    assert await db.get_setting("report_time") == "09:30"
    assert str(sched.get_job("scheduled_report").trigger.fields[5]) == "9"   # hour field
    assert update.message.replies[0].startswith("✅ Отчёт теперь в 09:30 UTC")

    for args in (("25:00",), ("8",), ("08:00", "extra")):
        update = make_update()
        await handlers.cmd_settime(update, make_context(*args, scheduler=sched))
        assert "Неверный формат" in update.message.replies[0]

    update = make_update()
    await handlers.cmd_settime(update, make_context(scheduler=sched))       # no time: the picker
    assert "🕗 Время отчёта" in update.message.replies[0]


async def test_hour_picker(make_update, make_context, db, sched):
    query = await press(make_update, make_context, "set:time", scheduler=sched)
    assert buttons(query.markups[0])["set:hour:8"] == "✅ 08:00" and "Часы ниже — по UTC" in query.edits[0]
    assert "по Москве" not in query.edits[0] and "set:tz" in buttons(query.markups[0])
    query = await press(make_update, make_context, "set:hour:19", scheduler=sched)
    assert await db.get_setting("report_time") == "19:00"
    assert str(sched.get_job("scheduled_report").trigger.fields[5]) == "19"
    assert query.answers[0]["text"] == "Отчёт будет приходить в 19:00 UTC"
    assert "Сейчас: 19:00 UTC" in query.edits[0]                     # the picker again, the hour marked
    assert buttons(query.markups[0])["set:hour:19"] == "✅ 19:00"
    query = await press(make_update, make_context, "set:minute:30", scheduler=sched)
    assert await db.get_setting("report_time") == "19:30" and "Сейчас: 19:30 UTC" in query.edits[0]
    assert buttons(query.markups[0])["set:minute:30"] == "✅ :30"
    query = await press(make_update, make_context, "set:hour:7", scheduler=sched)   # the hour keeps the minutes
    assert await db.get_setting("report_time") == "07:30"


def _trigger(sched) -> tuple[str, str]:
    """The daily job's zone and hour."""
    trigger = sched.get_job("scheduled_report").trigger
    return str(trigger.timezone), str(trigger.fields[5])


async def test_timezone_picker(make_update, make_context, db, sched, insert):
    query = await press(make_update, make_context, "set", scheduler=sched)
    assert "🌍 Часовой пояс: UTC" in query.edits[0] and "set:tz" in buttons(query.markups[0])

    query = await press(make_update, make_context, "set:tz", scheduler=sched)
    picks = buttons(query.markups[0])
    assert picks["set:tz:UTC"] == "✅ UTC" and picks["set:tz:Europe/Moscow"] == "Москва +3"
    assert picks["set"] == "← Настройки" and "/settz" in query.edits[0]

    # Nobody set the schedule: the default 08:00 is on the owner's clock, so it
    # moves to the new zone (1.20.2; it used to stay at 08:00 UTC = 11:00 Moscow).
    query = await press(make_update, make_context, "set:tz:Europe/Moscow", scheduler=sched)
    assert await db.get_setting("report_tz") == "Europe/Moscow"
    assert await db.get_setting("report_time") is None and await db.get_setting("report_dow") is None
    assert _trigger(sched) == ("Europe/Moscow", "8")
    assert "✅ Часовой пояс: Москва (UTC+3)" in query.edits[0] and "по субботам, в 08:00\n" in query.edits[0]
    assert "в тот же момент" not in query.edits[0]

    query = await press(make_update, make_context, "set:time", scheduler=sched)    # the grid is in local hours
    assert buttons(query.markups[0])["set:hour:8"] == "✅ 08:00" and "UTC+3" in query.edits[0]
    query = await press(make_update, make_context, "set:hour:9", scheduler=sched)
    assert query.answers[0]["text"] == "Отчёт будет приходить в 09:00"
    assert _trigger(sched) == ("Europe/Moscow", "9")

    # Now the owner has a time of their own: another zone keeps its moment.
    query = await press(make_update, make_context, "set:tz:Asia/Tashkent", scheduler=sched)
    assert await db.get_setting("report_time") == "11:00" and _trigger(sched) == ("Asia/Tashkent", "11")
    assert "в тот же момент" in query.edits[0]

    insert("telegram", 1000, 0)
    update = make_update()
    await handlers.cmd_home(update, make_context())
    assert "⏭ Следующий отчёт:" in update.message.replies[0] and "UTC" not in update.message.replies[0]

    query = await press(make_update, make_context, "set:tz:Mars/Olympus", scheduler=sched)
    assert query.edits == [] and await db.get_setting("report_tz") == "Asia/Tashkent"


async def test_new_zone_moves_the_days_past_midnight(make_update, make_context, db, sched):
    """Saturday 22:00 UTC, saved by a version without zones, is Sunday 01:00 in Moscow."""
    await db.set_setting("report_time", "22:00")
    await db.set_setting("report_dow", "sat")
    await press(make_update, make_context, "set:tz:Europe/Moscow", scheduler=sched)
    assert (await db.get_setting("report_dow"), await db.get_setting("report_time")) == ("sun", "01:00")
    assert _trigger(sched) == ("Europe/Moscow", "1")


async def test_settz(make_update, make_context, db, sched):
    update = make_update()
    await handlers.cmd_settz(update, make_context("europe/berlin", scheduler=sched))
    assert await db.get_setting("report_tz") == "Europe/Berlin"
    assert update.message.replies[0].startswith("✅ Часовой пояс: Берлин (UTC+")
    assert _trigger(sched)[0] == "Europe/Berlin"

    update = make_update()
    await handlers.cmd_settime(update, make_context("09:30", scheduler=sched))   # read in the chosen zone
    assert update.message.replies[0].startswith("✅ Отчёт теперь в 09:30\n")
    assert _trigger(sched) == ("Europe/Berlin", "9")

    for args in (("Mars/Olympus",), ("MSK",), ("Europe/Moscow", "extra")):
        update = make_update()
        await handlers.cmd_settz(update, make_context(*args, scheduler=sched))
        assert update.message.replies[0].startswith("❌ Не знаю такой пояс")
    assert await db.get_setting("report_tz") == "Europe/Berlin"

    update = make_update()
    await handlers.cmd_settz(update, make_context(scheduler=sched))           # no zone: the picker
    assert "🌍 Часовой пояс" in update.message.replies[0]


async def test_setday(make_update, make_context, db, sched):
    update = make_update()
    await handlers.cmd_setday(update, make_context("Mon-Fri", scheduler=sched))
    assert await db.get_setting("report_dow") == "mon-fri"
    assert update.message.replies[0].startswith("✅ Отчёт: по будням")

    update = make_update()
    await handlers.cmd_setday(update, make_context("someday", scheduler=sched))
    assert update.message.replies[0].startswith("❌")


async def test_day_toggles_and_presets(make_update, make_context, db):
    query = await press(make_update, make_context, "set:days")
    assert buttons(query.markups[0])["set:day:sat"] == "✅ Сб" and "по субботам" in query.edits[0]

    await press(make_update, make_context, "set:day:mon")
    assert await db.get_setting("report_dow") == "mon,sat"
    query = await press(make_update, make_context, "set:day:sat")
    assert await db.get_setting("report_dow") == "mon" and "по понедельникам" in query.edits[0]

    query = await press(make_update, make_context, "set:day:mon")           # the last day stays
    assert query.answers[0]["text"] == "Нужен хотя бы один день" and query.edits == []
    assert await db.get_setting("report_dow") == "mon"

    query = await press(make_update, make_context, "set:days:sat,sun")
    assert await db.get_setting("report_dow") == "sat,sun" and buttons(query.markups[0])["set:days:sat,sun"] == "✅ Выходные"
    query = await press(make_update, make_context, "set:days:junk")
    assert query.edits == [] and await db.get_setting("report_dow") == "sat,sun"


async def test_short_when_unchanged_command_and_toggle(make_update, make_context, db):
    await handlers.cmd_setshort(make_update(), make_context("on"))
    assert await db.get_setting("quiet_if_no_change") == "1"
    # The old name still answers, unlisted: /setquiet read like the quiet hours.
    assert handlers.COMMANDS[handlers.ALIASES["setquiet"]] is handlers.cmd_setshort
    assert "setquiet" not in handlers.COMMANDS
    query = await press(make_update, make_context, "set:quiet")
    assert await db.get_setting("quiet_if_no_change") == "0"
    assert "Настройки" in query.edits[0] and query.answers[0]["text"] == "Коротко без изменений: выключено"
    assert buttons(query.markups[0])["set:quiet"] == "⬜ Коротко без изменений"


async def test_mute_and_unmute_commands(make_update, make_context, db, bot):
    update = make_update()
    await handlers.cmd_mute(update, make_context("junk"))
    assert update.message.replies[0].startswith("Использование: /mute")
    await handlers.cmd_mute(update, make_context("30d"))
    assert update.message.replies[1].startswith("Максимум — 7 дней")
    assert await notifier.mute_until(db) is None
    await handlers.cmd_mute(update, make_context())                  # the default: 8 hours
    assert update.message.replies[2].startswith("🔕 Молчу до ") and "/unmute" in update.message.replies[2]
    assert "🔔 Когда писать" in update.message.replies[2]
    deadline = await notifier.mute_until(db)
    assert deadline is not None and timedelta(hours=7, minutes=59) < deadline - utcnow() <= timedelta(hours=8)

    await notifier.send(bot, make_context().bot_data["config"], db, "🟠 held")
    assert bot.messages == []
    await handlers.cmd_unmute(update, make_context())
    assert update.message.replies[3].startswith("🔔 Снова пишу обо всём.")
    assert await notifier.mute_until(db) is None
    assert bot.messages and "🟠 held" in bot.messages[0]            # delivered at once, not in a minute


async def test_when_to_write_screen(make_update, make_context, db, bot):
    query = await press(make_update, make_context, "set:when")
    assert "🔔 Когда писать" in query.edits[0] and "Тихие часы: выключены" in query.edits[0]
    targets = buttons(query.markups[0])
    assert targets["set:qh:23-8"] == "🌙 23:00–08:00" and targets["set:qh:off"] == "✅ 🌙 выкл"
    assert "set:mute:off" not in targets

    query = await press(make_update, make_context, "set:qh:23-8")
    assert await db.get_setting("quiet_hours") == "23-8" and query.answers[0]["text"] == "Сохранено"
    assert buttons(query.markups[0])["set:qh:23-8"] == "✅ 🌙 23:00–08:00"
    assert "Тихие часы: 23:00–08:00" in query.edits[0]
    query = await press(make_update, make_context, "set:qh:25-3")       # not offered: ignored
    assert query.edits == [] and await db.get_setting("quiet_hours") == "23-8"

    query = await press(make_update, make_context, "set:mute:1h")
    assert await notifier.mute_until(db) is not None
    assert query.edits[0].startswith("🔕 Молчу до ") and "set:mute:off" in buttons(query.markups[0])
    home = make_update()
    await handlers.cmd_home(home, make_context())
    assert "🔕 Тишина до " in home.message.replies[0]
    query = await press(make_update, make_context, "set:mute:off")
    assert await notifier.mute_until(db) is None and query.edits[0].startswith("🔔 Снова пишу обо всём.")

    query = await press(make_update, make_context, "set:qh:off")
    assert await db.get_setting("quiet_hours") == "off"
    settings = await press(make_update, make_context, "set")
    assert "🔔 Когда писать: всегда" in settings.edits[0]


# --- cookie ------------------------------------------------------------------

@pytest.fixture
def fake_linkedin(monkeypatch):
    calls: list[dict] = []
    result = {"value": (4530, "cookie")}

    async def collect(session, profile_url=None, li_at=None, prev=None):
        calls.append({"li_at": li_at, "prev": prev})
        return result["value"]

    monkeypatch.setattr(handlers, "collect_linkedin", collect)
    return result, calls


async def test_setcookie_deletes_the_message_even_when_rejected(make_update, make_context, db, fake_linkedin):
    result, _ = fake_linkedin
    update = make_update()
    await handlers.cmd_setcookie(update, make_context("short"))
    assert update.message.deleted and "слишком короткое" in update.effective_chat.sent[0]

    result["value"] = (None, "cookie_expired")
    update = make_update()
    await handlers.cmd_setcookie(update, make_context(COOKIE))
    assert update.message.deleted and "LinkedIn отклонил cookie" in update.effective_chat.sent[-1]
    assert await db.get_setting("linkedin_li_at") is None


async def test_setcookie_saves_cookie_but_guards_the_baseline(make_update, make_context, db, insert, fake_linkedin):
    result, calls = fake_linkedin
    insert("linkedin", 4500, 3)
    result["value"] = (120000, "cookie")                       # someone else's counter
    update = make_update()
    await handlers.cmd_setcookie(update, make_context(COOKIE))
    assert calls[-1] == {"li_at": COOKIE, "prev": 4500}
    assert await db.get_setting("linkedin_li_at") == COOKIE
    assert (await db.get_latest("linkedin"))["count"] == 4500
    assert "число не записано" in update.effective_chat.sent[-1]
    assert_telegram_html(update.effective_chat.sent[-1])

    result["value"] = (4530, "cookie")
    await handlers.cmd_setcookie(make_update(), make_context(COOKIE))
    assert (await db.get_latest("linkedin"))["count"] == 4530


async def test_setcookie_without_a_baseline_asks_to_confirm_the_first_number(make_update, make_context, db, fake_linkedin):
    result, _ = fake_linkedin
    result["value"] = (120000, "cookie")                       # may well be someone else's counter
    update = make_update()
    await handlers.cmd_setcookie(update, make_context(COOKIE))
    assert await db.get_setting("linkedin_li_at") == COOKIE and await db.get_latest("linkedin") is None
    assert "/linkedin 120000" in update.effective_chat.sent[-1]
    assert "li:enter" in buttons((await ui.home(db, make_context().bot_data["config"])).keyboard)


async def test_cookieage(make_update, make_context, db):
    update = make_update()
    await handlers.cmd_cookieage(update, make_context())
    assert "cookie не задан" in update.message.replies[0]

    await db.set_setting("linkedin_li_at", COOKIE)
    await db.set_setting("linkedin_li_at_set_at", (utcnow() - timedelta(days=40)).isoformat())
    update = make_update()
    await handlers.cmd_cookieage(update, make_context())
    assert "установлен 40 дн. назад" in update.message.replies[0]


# --- restore -----------------------------------------------------------------

def _document(source_path: str, size: int = 1024):
    async def download_to_drive(path):
        shutil.copy(source_path, path)

    async def get_file():
        return SimpleNamespace(download_to_drive=download_to_drive)

    return SimpleNamespace(file_size=size, get_file=get_file)


async def test_restore_without_a_file_explains_how(make_update, make_context):
    update = make_update(text="/restore")
    await handlers.cmd_restore(update, make_context())
    assert "подтверди кнопкой" in update.message.replies[0] and "/restore" in update.message.replies[0]


async def test_restore_as_reply_to_the_backup(make_update, make_context, db, sched, tmp_path):
    backup = Database(str(tmp_path / "backup.db"))
    await backup.init()
    await backup.upsert("youtube", 128)
    await backup.set_setting("report_time", "09:15")

    update = make_update(text="/restore")
    update.message.reply_to_message = SimpleNamespace(document=_document(backup._db_path))
    await handlers.cmd_restore(update, make_context(scheduler=sched))

    assert update.message.replies[-1].startswith("✅ Восстановлено, добавлено записей: 1.")
    assert (await db.get_latest("youtube"))["count"] == 128
    assert str(sched.get_job("scheduled_report").trigger.fields[5]) == "9"   # backup's report time applied


async def test_restore_rejects_a_foreign_file(make_update, make_context, tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_text("not a database " * 100)
    update = make_update()
    update.message.document = _document(str(junk))
    await handlers.cmd_restore(update, make_context())
    assert update.message.replies[-1].startswith("❌ Не похоже на бэкап")


async def test_restore_refuses_files_telegram_cannot_serve(make_update, make_context, tmp_path):
    update = make_update()
    update.message.document = _document(str(tmp_path / "x.db"), size=handlers.RESTORE_MAX_BYTES + 1)
    await handlers.cmd_restore(update, make_context())
    assert "20 МБ" in update.message.replies[0]


# --- errors ------------------------------------------------------------------

def _real_update(user_id: int) -> Update:
    user = User(user_id, "someone", is_bot=False)
    chat = Chat(user_id, Chat.PRIVATE)
    return Update(1, message=Message(1, datetime.now(UTC), chat, from_user=user, text="/now"))


async def test_errors_reach_the_admin_only(make_context, bot):
    context = make_context()
    context.error = RuntimeError("boom")
    await handlers.on_error(_real_update(ADMIN_ID), context)
    assert len(bot.messages) == 1 and "(RuntimeError)" in bot.messages[0] and "Попробуй ещё раз" in bot.messages[0]

    await handlers.on_error(_real_update(STRANGER_ID), context)
    await handlers.on_error(None, context)                         # job/polling errors: log only
    assert len(bot.messages) == 1


async def test_polling_conflict_during_deploy_is_quiet(make_context, bot):
    context = make_context()
    context.error = Conflict("terminated by other getUpdates request")
    await handlers.on_error(None, context)
    assert bot.messages == []


async def test_polling_network_error_is_quiet(make_context, bot, caplog):
    context = make_context()
    context.error = NetworkError("httpx.ConnectError")
    await handlers.on_error(None, context)
    assert bot.messages == [] and "retrying" in caplog.text and "Traceback" not in caplog.text


async def test_a_failing_screen_still_answers_the_press(make_update, make_context, monkeypatch):
    async def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(ui, "settings", broken)
    update = make_update(callback="set")
    with pytest.raises(RuntimeError):
        await handlers.on_callback(update, make_context())
    assert len(update.callback_query.answers) == 1                  # no endless spinner on the button


# --- updates queued during a restart -----------------------------------------

async def test_late_button_answer_does_not_block_the_action(make_update, make_context, insert):
    insert("telegram", 1000, 0)
    update = make_update(callback="home")

    async def too_old(*args, **kwargs):
        raise BadRequest("Query is too old and response timeout expired or query id is invalid")

    update.callback_query.answer = too_old
    await handlers.on_callback(update, make_context())
    assert f"Telegram — 1{NBSP}000" in update.callback_query.edits[0]      # pressed during the restart, still done


async def test_other_answer_errors_still_surface(make_update, make_context):
    update = make_update(callback="home")

    async def broken(*args, **kwargs):
        raise BadRequest("Chat not found")

    update.callback_query.answer = broken
    with pytest.raises(BadRequest, match="Chat not found"):
        await handlers.on_callback(update, make_context())


@pytest.mark.parametrize(("age_minutes", "dropped"), [(1, False), (9, False), (11, True), (600, True)])
async def test_queued_messages_are_handled_unless_stale(make_update, make_context, age_minutes, dropped):
    update = make_update(text="/now")
    update.message.date = utcnow() - timedelta(minutes=age_minutes)
    if dropped:
        with pytest.raises(ApplicationHandlerStop):
            await handlers.drop_stale_messages(update, make_context())
    else:
        assert await handlers.drop_stale_messages(update, make_context()) is None


@pytest.mark.parametrize("text", ["/setcookie " + COOKIE, "/igtoken@test_bot EAAB" + "x" * 60])
async def test_a_stale_command_with_a_secret_is_deleted_and_explained(make_update, make_context, text):
    update = make_update(text=text)
    update.message.date = utcnow() - timedelta(minutes=30)
    with pytest.raises(ApplicationHandlerStop):
        await handlers.drop_stale_messages(update, make_context())
    assert update.message.deleted and "Пришли его заново" in update.effective_chat.sent[0]

    # The bare command carries nothing, a stranger's message is nobody's business: dropped in silence.
    for stale in (make_update(text="/setcookie"), make_update(user_id=STRANGER_ID, text=text)):
        stale.message.date = utcnow() - timedelta(minutes=30)
        with pytest.raises(ApplicationHandlerStop):
            await handlers.drop_stale_messages(stale, make_context())
        assert not stale.message.deleted and stale.effective_chat.sent == []


async def test_button_presses_are_never_dropped_as_stale(make_update, make_context):
    # A press has no send time of its own: the menu it sits on may be days old.
    assert await handlers.drop_stale_messages(make_update(callback="home"), make_context()) is None


async def test_a_non_russian_telegram_makes_a_new_bot_english(make_update, make_context, config, db, bot, monkeypatch):
    """BOT_LANG empty: the first /start of an owner whose Telegram is not
    Russian switches the bot — greeting included — says so once, and a
    schedule nobody set moves to UTC. A restart keeps the language."""
    for name in ("BOT_LANG", "TIMEZONE", "REPORT_TZ"):
        monkeypatch.delenv(name, raising=False)
    unclaimed = dataclasses.replace(config, admin_chat_id=None)
    context = make_context()
    context.bot_data["config"] = unclaimed
    update = make_update(user_id=STRANGER_ID)
    update.effective_user.language_code = "de"
    await handlers.cmd_start(update, context)

    assert i18n.language() == "en" and unclaimed.lang == "en"
    assert update.message.replies[0].startswith("✅ This bot is yours now")
    assert update.message.replies[1].startswith("🗣 I speak English, as your Telegram does.")
    assert buttons(update.message.markups[1]) == {"set:lang": "🗣 Language"}
    assert await db.get_setting("report_tz") == "UTC"

    i18n.set_language("ru")                                 # a restart: BOT_LANG is still empty
    restarted = dataclasses.replace(config, admin_chat_id=None, lang="ru")
    await handlers.restore_language(restarted, db)
    assert i18n.language() == "en" and restarted.lang == "en"


@pytest.mark.parametrize(("code", "env", "stored", "expected"), [
    ("ru", "", None, "ru"), ("ru-RU", "", None, "ru"), (None, "", None, "ru"), ("pt-br", "", None, "en"),
    ("en", "ru", None, "ru"),                               # BOT_LANG=ru was written on purpose
    ("en", "", "ru", "ru"),                                 # the chat already chose
])
async def test_which_telegram_language_switches_the_bot(config, db, monkeypatch, code, env, stored, expected):
    monkeypatch.setenv("BOT_LANG", env)
    if stored:
        await db.set_setting(handlers.LANG_SETTING, stored)
    switched, _ = await handlers.adopt_owner_language(code, config, db)
    assert switched == (expected == "en")
    assert config.lang == expected and i18n.language() == expected


async def test_a_zone_the_bot_wrote_itself_is_still_asked_for(make_context, config, db, monkeypatch, insert):
    """The first /start of an English Telegram stores UTC so the schedule stays
    put, but nobody chose it: the home screen keeps asking for a zone until the
    owner picks one (the guide's step 6 relies on that button)."""
    from bot import ui

    for name in ("BOT_LANG", "TIMEZONE", "REPORT_TZ"):
        monkeypatch.delenv(name, raising=False)
    assert await handlers.adopt_owner_language("en", config, db) == (True, True)
    assert await db.get_setting("report_tz") == "UTC" and not await handlers.zone_chosen(db)
    insert("telegram", 1000, 0)
    home = await ui.home(db, config)
    assert "🌍 Choose the time zone" in str(home.keyboard)
    # The owner picks one in ⚙️ Settings: it counts as chosen, the line goes.
    monkeypatch.setattr(handlers, "_apply_schedule", lambda context: _noop())
    await handlers._set_report_tz(make_context(), ZoneInfo("Asia/Tashkent"))
    assert await handlers.zone_chosen(db)
    assert "🌍" not in str((await ui.home(db, config)).keyboard)


async def _noop():
    return None


async def test_an_english_owner_keeps_a_zone_that_was_chosen(config, db, monkeypatch):
    monkeypatch.setenv("BOT_LANG", "")
    monkeypatch.setenv("TIMEZONE", "Asia/Almaty")
    assert await handlers.adopt_owner_language("en", config, db) == (True, False)
    assert await db.get_setting("report_tz") is None


async def test_the_language_button_is_a_choice_not_a_switch(make_update, make_context, config, db, bot):
    query = await press(make_update, make_context, "set:lang")                # one tap: the choice, nothing changed
    assert i18n.language() == "ru" and await db.get_setting(handlers.LANG_SETTING) is None
    assert "Сейчас: русский" in query.edits[0]
    assert buttons(query.markups[0]) == {"set:lang:ru": "✅ Русский", "set:lang:en": "English", "set": "← Настройки"}
    sent = len(bot.messages)
    query = await press(make_update, make_context, "set:lang:ru")             # the language it speaks: no change
    assert i18n.language() == "ru" and len(bot.messages) == sent
    query = await press(make_update, make_context, "set:lang:en")
    assert i18n.language() == "en" and await db.get_setting(handlers.LANG_SETTING) == "en"
    assert "🗣 Language: English" in query.edits[0]
    assert bot.messages[-1] == "Language: English. The buttons under the input field are updated."
    query = await press(make_update, make_context, "set:lang")
    assert buttons(query.markups[0])["set:lang:ru"] == "Русский"              # each language by its own name
    assert buttons(query.markups[0])["set:lang:en"] == "✅ English"
    await press(make_update, make_context, "set:lang:ru")
    assert i18n.language() == "ru"


# ── The first five minutes (1.12.0) ─────────────────────────────────────────

NO_NETWORKS = {"telegram_channel_id": None, "youtube_channel_id": None, "youtube_api_key": None,
               "instagram_username": None, "linkedin_profile_url": None}


async def test_a_fresh_bot_says_where_to_start_and_opens_connections(make_update, make_context, config, db):
    fresh = dataclasses.replace(config, admin_chat_id=None, **NO_NETWORKS)
    context = make_context()
    context.bot_data["config"] = fresh
    update = make_update(user_id=STRANGER_ID)
    await handlers.cmd_start(update, context)

    greeting, connections_screen = update.message.replies
    assert greeting.startswith("✅ Теперь этот бот твой") and "С чего начать:" in greeting
    assert "⏱ Сторож — после первой сети я предложу его сам" in greeting   # BOT_PRINCIPLES §6
    assert connections_screen.startswith("Начнём: выбери сеть, которую подключить первой.")
    assert "🔌 Подключения" in connections_screen and buttons(update.message.markups[1])["conn:tg"] == "➕ Telegram"


async def test_a_bot_with_a_network_greets_with_the_home_screen(make_update, make_context):
    update = make_update()
    await handlers.cmd_start(update, make_context())
    greeting, home = update.message.replies
    assert "С чего начать" not in greeting and home.startswith("<b>📊 Соцсети")


async def test_an_empty_home_points_to_a_network_and_has_a_button_per_item(make_update, make_context, config, db,
                                                                            monkeypatch):
    monkeypatch.setenv("REPORT_TZ", "")                       # a fresh install: no zone on the host either
    fresh = dataclasses.replace(config, **NO_NETWORKS)
    screen = await ui.home(db, fresh)
    assert "Данных пока нет: сначала подключи сеть — кнопка ниже." in screen.text
    assert "• сеть — пока ни одна не подключена" in screen.text
    keys = buttons(screen.keyboard)
    assert "now" not in keys                                  # nothing to collect yet
    assert keys["conn"] == "🔌 Подключить сеть"                 # one way to connections, not two
    assert keys["set:tz"] == "🌍 Выбрать часовой пояс"


async def test_every_setup_item_has_its_own_button(config, db, monkeypatch):
    monkeypatch.setenv("REPORT_TZ", "")
    with_instagram = dataclasses.replace(config, instagram_username="semyon")
    todo = await ui.setup_todo(db, with_instagram)
    assert [callback for callback, _, _ in todo] == ["set:tz", "ig", "li"]
    home_buttons = buttons((await ui.home(db, with_instagram)).keyboard)
    for callback, _, label in todo:
        assert home_buttons[callback] == label


@pytest.mark.parametrize(("code", "zone"), [
    ("uz", "Asia/Tashkent"), ("kk", "Asia/Almaty"), ("ky", "Asia/Bishkek"), ("tg", "Asia/Dushanbe"), ("be-BY", "Europe/Minsk"),
])
async def test_neighbours_keep_russian_and_get_their_zone(config, db, monkeypatch, code, zone):
    for name in ("BOT_LANG", "TIMEZONE", "REPORT_TZ"):
        monkeypatch.delenv(name, raising=False)
    assert await handlers.adopt_owner_language(code, config, db) == (False, True)
    assert config.lang == "ru" and i18n.language() == "ru"
    assert await db.get_setting("report_tz") == zone


async def test_a_chosen_zone_beats_the_country_zone(config, db, monkeypatch):
    monkeypatch.delenv("BOT_LANG", raising=False)
    monkeypatch.setenv("TIMEZONE", "Europe/Berlin")
    assert await handlers.adopt_owner_language("uz", config, db) == (False, False)
    assert await db.get_setting("report_tz") is None


async def test_settz_takes_a_city(make_update, make_context, db):
    update = make_update()
    await handlers.cmd_settz(update, make_context("new", "york"))
    assert await db.get_setting("report_tz") == "America/New_York"
    update = make_update()
    await handlers.cmd_settz(update, make_context("Ташкент"))
    assert await db.get_setting("report_tz") == "Asia/Tashkent"


async def test_the_watchdog_off_question_names_the_fallback(config):
    plain = ui.watchdog_off_confirm()
    assert "healthchecks.io поставь на паузу" in plain.text and "настроек хостинга" not in plain.text
    assert "Буду отмечаться по ссылке из настроек хостинга." in ui.watchdog_off_confirm(fallback=True).text


async def test_a_zone_set_on_the_host_is_not_asked_for_again(config, db, monkeypatch):
    """TIMEZONE (or REPORT_TZ, its old name) on the host is a chosen zone:
    «Осталось настроить» doesn't ask for one, as the greeting doesn't."""
    monkeypatch.setenv("REPORT_TZ", "")
    assert "set:tz" in [callback for callback, _, _ in await ui.setup_todo(db, config)]
    monkeypatch.setenv("TIMEZONE", "Asia/Tashkent")
    assert "set:tz" not in [callback for callback, _, _ in await ui.setup_todo(db, config)]
    monkeypatch.setenv("TIMEZONE", "")
    await db.set_setting("report_tz", "Asia/Tashkent")                 # chosen in the chat
    assert "set:tz" not in [callback for callback, _, _ in await ui.setup_todo(db, config)]
