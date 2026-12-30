"""The bot as it runs on aiogram: real updates go through the real dispatcher,
and a session of the tests answers in Telegram's place. What each handler does
is tested beside its feature; here — which handler gets what, the dialogs, the
errors, the polling and the stop."""

from __future__ import annotations

import asyncio
import io
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.enums import ContentType
from aiogram.exceptions import TelegramConflictError
from aiogram.methods import (
    DeleteMessage,
    DeleteWebhook,
    EditMessageReplyMarkup,
    EditMessageText,
    GetMe,
    GetUpdates,
    SendMessage,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Document,
    InaccessibleMessage,
    Message,
    MessageEntity,
    MessageOriginChannel,
    PhotoSize,
    Update,
    User,
)
from conftest import ADMIN_ID, STRANGER_ID, bad_request, conflict, refused_token, timed_out

from bot import app as bot_app
from bot import callbacks as cb
from bot import handlers, main
from bot.app import App

TOKEN = "123456:" + "A" * 35
OWNER = User(id=ADMIN_ID, first_name="Owner", is_bot=False)
PRIVATE = Chat(id=ADMIN_ID, type="private")
CHANNEL = Chat(id=-1001, type="channel", title="Канал")


class Telegram(BaseSession):
    """Answers every request; .answers[method] — an error to raise or a list, one per request."""

    def __init__(self):
        super().__init__()
        self.asked: list = []
        self.answers: dict = {}
        self.closed = False

    async def make_request(self, bot, method, timeout=None):
        self.asked.append(method)
        answer = self.answers.get(type(method))
        if isinstance(answer, list):
            answer = answer.pop(0) if answer else None
        if isinstance(answer, Exception):
            raise answer
        if isinstance(method, GetUpdates):
            await asyncio.sleep(0.01)
            return answer or []
        if isinstance(method, GetMe):
            return User(id=1, is_bot=True, first_name="Bot", username="the_bot")
        if isinstance(method, SendMessage | EditMessageText):
            return Message(message_id=100 + len(self.asked), date=datetime.now(UTC), chat=PRIVATE, text=method.text).as_(bot)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        self.closed = True

    def said(self) -> list[str]:
        return [m.text for m in self.asked if isinstance(m, SendMessage | EditMessageText)]


@pytest.fixture
def telegram():
    return Telegram()


@pytest.fixture
async def app(telegram, config, db):
    app = App(Bot(TOKEN, session=telegram))
    telegram.middleware(app.polling)
    handlers.register_handlers(app, config, db)
    yield app
    await app.close()


@pytest.fixture
def seen(monkeypatch):
    """The name of every handler that ran: the handlers themselves do nothing, a step answers what .state says."""
    names: list[str] = []
    for name in ("li_conv_menu", "li_conv_command", "li_conv_number", "input_conv_value", "cmd_start", "cmd_menu",
                 "cmd_restore", "on_document", "_reply_button", "on_unknown_command", "on_unknown_text", "li_conv_start",
                 "input_conv_start", "li_conv_cancel", "input_conv_cancel", "li_conv_other_button", "on_callback"):
        opens = {"li_conv_start": handlers.LI_AWAITING_NUMBER, "input_conv_start": handlers.AWAITING_INPUT}

        async def ran(update, context, name=name, opens=opens):
            names.append(name)
            return opens.get(name, handlers.END)
        monkeypatch.setattr(handlers, name, ran)
    return names


def written(text: str | None = None, *, user=OWNER, date=None, **fields) -> Update:
    """A message to the bot; a command gets the entity Telegram marks it with."""
    if text and text.startswith("/"):
        fields["entities"] = [MessageEntity(type="bot_command", offset=0, length=len(text.split()[0]))]
    return Update(update_id=1, message=Message(
        message_id=1, date=date or datetime.now(UTC), chat=Chat(id=user.id, type="private"), from_user=user, text=text, **fields))


def pressed(data: str, *, message=None) -> Update:
    return Update(update_id=1, callback_query=CallbackQuery(
        id="1", from_user=OWNER, chat_instance="1", data=data,
        message=message or Message(message_id=5, date=datetime.now(UTC), chat=PRIVATE, text="x")))


def a_file(**fields) -> Update:
    return written(document=Document(file_id="f", file_unique_id="u", file_name="a.db"), **fields)


def a_photo(**fields) -> Update:
    return written(photo=[PhotoSize(file_id="f", file_unique_id="u", width=1, height=1)], **fields)


FORWARDED = MessageOriginChannel(date=datetime.now(UTC), chat=CHANNEL, message_id=3)


# --- which handler gets what ------------------------------------------------------------

@pytest.mark.parametrize("update, handler", [
    (written("/start"), "cmd_start"), (written("/START 123"), "cmd_start"), (written("/menu"), "cmd_menu"),
    (written("/restore"), "cmd_restore"), (a_file(caption="/restore"), "cmd_restore"),
    (a_file(caption="/restored"), "on_document"), (a_file(), "on_document"),
    (written(min(handlers.HOME_LABELS)), "_reply_button"), (written(max(handlers.ABOUT_LABELS)), "_reply_button"),
    (written("/nothing"), "on_unknown_command"), (written("привет"), "on_unknown_text"),
    (a_photo(caption="https://example.com"), "on_unknown_text"), (a_photo(forward_origin=FORWARDED), "on_unknown_text"),
    (pressed("open:home"), "on_callback"), (pressed(cb.LI_ENTER), "li_conv_start"),
    (pressed(cb.LC_URL), "input_conv_start"),
    # «Отмена» under a dialog long over is a press like any other.
    (pressed(cb.LI_CANCEL), "on_callback"), (pressed(cb.INPUT_CANCEL), "on_callback"),
])
async def test_every_update_has_its_handler(seen, app, update, handler):
    await app.dp.feed_update(app.bot, update)
    assert seen == [handler]


async def test_every_command_of_the_menu_is_taken_and_a_picture_alone_is_not(seen, app):
    for command in handlers.MENU_COMMANDS:
        await app.dp.feed_update(app.bot, written(f"/{command}"))
    assert seen == ["cmd_menu"] * len(handlers.MENU_COMMANDS)
    await app.dp.feed_update(app.bot, a_photo())
    assert len(seen) == len(handlers.MENU_COMMANDS)


# --- the dialogs ------------------------------------------------------------------------

@pytest.mark.parametrize("update, handler", [
    (written("123"), "li_conv_number"), (written(min(handlers.HOME_LABELS)), "li_conv_menu"),
    (written("/menu"), "li_conv_command"), (pressed(cb.LI_CANCEL), "li_conv_cancel"),
    (pressed("open:home"), "li_conv_other_button"), (pressed(cb.LC_URL), "input_conv_start"),
    (written("/start"), "cmd_start"), (a_file(), "on_document"),
])
async def test_what_a_number_dialog_takes(seen, app, update, handler):
    await app.dp.feed_update(app.bot, pressed(cb.LI_ENTER))
    await app.dp.feed_update(app.bot, update)
    assert seen == ["li_conv_start", handler]


@pytest.mark.parametrize("update, handler", [
    (written("a key"), "input_conv_value"), (a_photo(forward_origin=FORWARDED), "input_conv_value"),
    (written(min(handlers.HOME_LABELS)), "li_conv_menu"), (written("/menu"), "li_conv_command"),
    (pressed(cb.INPUT_CANCEL), "input_conv_cancel"), (pressed("open:home"), "li_conv_other_button"),
])
async def test_what_an_input_dialog_takes(seen, app, update, handler):
    await app.dp.feed_update(app.bot, pressed(cb.LC_URL))
    await app.dp.feed_update(app.bot, update)
    assert seen == ["input_conv_start", handler]


async def test_a_dialog_ends_with_its_last_step_and_with_silence(seen, app, monkeypatch):
    await app.dp.feed_update(app.bot, pressed(cb.LI_ENTER))
    await app.dp.feed_update(app.bot, written("1"))
    await app.dp.feed_update(app.bot, written("2"))
    assert seen == ["li_conv_start", "li_conv_number", "on_unknown_text"]
    now = time.monotonic()
    await app.dp.feed_update(app.bot, pressed(cb.LI_ENTER))
    monkeypatch.setattr(handlers.time, "monotonic", lambda: now + handlers.LI_CONV_TIMEOUT - 1)
    await app.dp.feed_update(app.bot, pressed(cb.LI_ENTER))             # asked again: the two minutes start anew
    monkeypatch.setattr(handlers.time, "monotonic", lambda: now + 2 * handlers.LI_CONV_TIMEOUT)
    await app.dp.feed_update(app.bot, written("3"))
    assert seen[-1] == "on_unknown_text"


async def test_a_slow_step_does_not_take_over_the_dialog_opened_meanwhile(app, telegram, db, monkeypatch):
    await app.dp.feed_update(app.bot, pressed(cb.TZ_OTHER))
    real, at_work, go_on = telegram.make_request, asyncio.Event(), asyncio.Event()

    async def slow(bot, method, timeout=None):
        if isinstance(method, SendMessage) and not at_work.is_set():
            at_work.set()
            await go_on.wait()
        return await real(bot, method, timeout)
    monkeypatch.setattr(telegram, "make_request", slow)
    step = asyncio.create_task(app.dp.feed_update(app.bot, written("Нигде")))         # asks again, slowly
    await asyncio.wait_for(at_work.wait(), 2)
    await app.dp.feed_update(app.bot, pressed(cb.LI_ENTER))
    go_on.set()
    await step
    assert app.user_data[ADMIN_ID][handlers.DIALOG].state == handlers.LI_AWAITING_NUMBER


@pytest.fixture
def checks(monkeypatch):
    """The keys sent for a check, in order; .answer lets one check go on, refused."""
    said = SimpleNamespace(keys=[], answer=asyncio.Semaphore(0))

    async def check_key(session, value):
        said.keys.append(value)
        async with asyncio.timeout(2):          # a test that fails must not hang
            await said.answer.acquire()
        return "key_invalid"
    monkeypatch.setattr(handlers.leaks, "check_key", check_key)
    return said


async def test_a_secret_typed_after_another_button_goes_where_that_button_said(app, checks, monkeypatch):
    tokens = []

    async def store_token(update, context, value):
        tokens.append(value)
    monkeypatch.setattr(handlers, "_store_token", store_token)
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    slow = asyncio.create_task(app.dp.feed_update(app.bot, written("a mistyped key")))
    await _until(lambda: checks.keys)
    await app.dp.feed_update(app.bot, pressed(cb.IG_TOKEN))
    checks.answer.release()
    await slow
    await app.dp.feed_update(app.bot, written("the token"))
    assert tokens == ["the token"] and checks.keys == ["a mistyped key"]


async def test_a_second_value_waits_for_the_check_of_the_first(app, checks, telegram):
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    first = asyncio.create_task(app.dp.feed_update(app.bot, written("one")))
    await _until(lambda: checks.keys)
    second = asyncio.create_task(app.dp.feed_update(app.bot, written("two")))
    await asyncio.sleep(0.1)
    assert checks.keys == ["one"] and not second.done()
    checks.answer.release()
    await _until(lambda: len(checks.keys) == 2)
    checks.answer.release()
    await asyncio.gather(first, second)
    assert checks.keys == ["one", "two"] and len([m for m in telegram.asked if isinstance(m, DeleteMessage)]) == 2
    assert app.user_data[ADMIN_ID][handlers.DIALOG].state == handlers.AWAITING_INPUT       # and the third is awaited
    third = asyncio.create_task(app.dp.feed_update(app.bot, written("three")))
    await _until(lambda: len(checks.keys) == 3)
    await app.dp.feed_update(app.bot, pressed(cb.INPUT_CANCEL))
    checks.answer.release()
    await third
    assert handlers.DIALOG not in app.user_data[ADMIN_ID]                               # cancelled stays cancelled


@pytest.mark.parametrize("meanwhile", [cb.IG_TOKEN, cb.INPUT_CANCEL])
async def test_a_secret_that_waited_too_long_goes_to_nobody_and_leaves_the_chat(app, checks, telegram, monkeypatch, meanwhile):
    others = []

    async def other(update, context, *value):
        others.append(update.message.text)
    monkeypatch.setattr(handlers, "_store_token", other)
    monkeypatch.setattr(handlers, "_check_links", other)
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    first = asyncio.create_task(app.dp.feed_update(app.bot, written("one")))
    await _until(lambda: checks.keys)
    second = asyncio.create_task(app.dp.feed_update(app.bot, written("two")))
    await asyncio.sleep(0.1)
    await app.dp.feed_update(app.bot, pressed(meanwhile))
    checks.answer.release()
    await asyncio.gather(first, second)
    assert checks.keys == ["one"] and not others
    assert len([m for m in telegram.asked if isinstance(m, DeleteMessage)]) == 2 and "ввод уже закончен" in telegram.said()[-1]


@pytest.mark.parametrize("lost", [False, True])
async def test_a_dialog_is_open_from_the_press_whatever_becomes_of_the_prompt(app, checks, telegram, monkeypatch, lost):
    tokens, show, go_on = [], handlers._show, asyncio.Event()

    async def store_token(update, context, value):
        tokens.append(value)

    async def slow(query, screen):
        if query.data == cb.IG_TOKEN:
            async with asyncio.timeout(2):
                await go_on.wait()
            if lost:
                raise timed_out()
        return await show(query, screen)
    monkeypatch.setattr(handlers, "_store_token", store_token)
    monkeypatch.setattr(handlers, "_show", slow)
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    prompt = asyncio.create_task(app.dp.feed_update(app.bot, pressed(cb.IG_TOKEN)))
    await asyncio.sleep(0.05)
    if lost:
        go_on.set()
        await prompt
    await app.dp.feed_update(app.bot, written("the token"))
    go_on.set()
    await prompt
    assert tokens == ["the token"] and not checks.keys


async def test_a_step_whose_question_got_no_reply_is_the_step_that_waits(app, telegram, monkeypatch):
    """The address was taken and the password asked for: the next message is the password."""
    kinds, store = [], handlers._store_mail

    async def store_mail(update, context, kind, value):
        kinds.append(kind)
        return await store(update, context, kind, value) if kind == "mail_box" else None

    async def lost(message, screen, **kwargs):
        raise timed_out()
    monkeypatch.setattr(handlers, "_store_mail", store_mail)
    await app.dp.feed_update(app.bot, pressed(cb.MAIL_BOX))
    with monkeypatch.context() as no_reply:
        no_reply.setattr(handlers, "_send", lost)
        await app.dp.feed_update(app.bot, written("box@gmail.com"))
    await app.dp.feed_update(app.bot, written("the password"))
    assert kinds == ["mail_box", "mail_box_pw"]


async def test_a_long_check_is_no_silence_of_the_owner(app, checks, telegram):
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    first = asyncio.create_task(app.dp.feed_update(app.bot, written("one")))
    await _until(lambda: checks.keys)
    app.user_data[ADMIN_ID][handlers.DIALOG].until = 0.0                # the two minutes ran out meanwhile
    second = asyncio.create_task(app.dp.feed_update(app.bot, written("two")))
    await asyncio.sleep(0.1)
    checks.answer.release()
    checks.answer.release()
    await asyncio.gather(first, second)
    assert checks.keys == ["one", "two"] and len([m for m in telegram.asked if isinstance(m, DeleteMessage)]) == 2


@pytest.fixture
def key_file(app, monkeypatch):
    """A key of Google as a file; .kept says what comes of a check, .meanwhile runs during one."""
    seen = SimpleNamespace(keys=[], kept=False, meanwhile=None, while_read=None)

    async def download(document):
        if seen.while_read:
            await seen.while_read()
        return io.BytesIO(b"in a file")

    async def store(update, context, kind, value):
        seen.keys.append((kind, value))
        if seen.meanwhile:
            await seen.meanwhile()
        return seen.kept
    monkeypatch.setattr(app.bot, "download", download)
    monkeypatch.setattr(handlers.reputation.google, "parse_key", lambda raw: raw)
    monkeypatch.setattr(handlers, "_store_rep_key", store)
    seen.update = written(document=Document(file_id="f", file_unique_id="u", file_name="key.json", file_size=2))
    return seen


@pytest.mark.parametrize("button", [cb.REP_KEYS["rep_google"], None])
async def test_a_key_sent_as_a_file_and_refused_is_waited_for_again(app, key_file, button):
    async def time_runs_out():
        if dialog := app.user_data[ADMIN_ID].get(handlers.DIALOG):
            dialog.until = 0.0
    key_file.meanwhile = time_runs_out
    if button:
        await app.dp.feed_update(app.bot, pressed(button))
    await app.dp.feed_update(app.bot, key_file.update)
    key_file.meanwhile = None
    await app.dp.feed_update(app.bot, written("as text"))
    assert key_file.keys == [("rep_google", "in a file"), ("rep_google", "as text")]


async def test_a_refused_file_is_waited_for_again_though_the_question_got_no_reply(app, key_file):
    async def lost():
        raise timed_out()
    key_file.meanwhile = lost
    await app.dp.feed_update(app.bot, key_file.update)
    key_file.meanwhile = None
    await app.dp.feed_update(app.bot, written("as text"))
    assert key_file.keys == [("rep_google", "in a file"), ("rep_google", "as text")]


@pytest.mark.parametrize("button", [cb.REP_KEYS["rep_google"], cb.TZ_OTHER, None])
async def test_a_button_pressed_while_a_file_is_read_wins(app, key_file, telegram, button):
    async def another_button():
        await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    key_file.while_read = another_button
    if button:
        await app.dp.feed_update(app.bot, pressed(button))
    await app.dp.feed_update(app.bot, key_file.update)
    assert not key_file.keys and app.user_data[ADMIN_ID]["awaiting"] == "leak_key"
    assert any(isinstance(m, DeleteMessage) for m in telegram.asked) and "ввод уже закончен" in telegram.said()[-1]


async def test_an_input_opened_and_cancelled_while_a_file_is_read_stays_cancelled(app, key_file, telegram):
    async def opened_and_cancelled():
        await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
        await app.dp.feed_update(app.bot, pressed(cb.INPUT_CANCEL))
    key_file.while_read = opened_and_cancelled
    await app.dp.feed_update(app.bot, key_file.update)
    assert not key_file.keys and handlers.DIALOG not in app.user_data[ADMIN_ID]
    assert any(isinstance(m, DeleteMessage) for m in telegram.asked) and "ввод уже закончен" in telegram.said()[-1]


async def test_a_forwarded_file_with_a_key_is_read(app, key_file):
    await app.dp.feed_update(app.bot, pressed(cb.REP_KEYS["rep_google"]))
    sent = key_file.update.message.model_copy(update={"forward_origin": FORWARDED})
    await app.dp.feed_update(app.bot, Update(update_id=1, message=sent))
    assert key_file.keys == [("rep_google", "in a file")]


async def test_a_question_asked_again_by_an_ended_input_says_so(app, checks, telegram):
    for meanwhile in (cb.IG_TOKEN, cb.INPUT_CANCEL, None):
        await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
        slow = asyncio.create_task(app.dp.feed_update(app.bot, written("a mistyped key")))
        await _until(checks.answer.locked)
        await asyncio.sleep(0.05)
        if meanwhile:
            await app.dp.feed_update(app.bot, pressed(meanwhile))
        checks.answer.release()
        await slow
        refused = [text for text in telegram.said() if "HIBP не принял ключ" in text][-1]
        assert ("этот ввод уже закончен" in refused) is bool(meanwhile)


async def test_a_key_sent_as_a_file_is_the_button_and_the_value_at_once(app, key_file):
    key_file.kept = True
    for button in (cb.REP_KEYS["rep_google"], cb.TZ_OTHER):
        await app.dp.feed_update(app.bot, pressed(button))
        await app.dp.feed_update(app.bot, key_file.update)
        assert handlers.DIALOG not in app.user_data[ADMIN_ID]

    async def another_button():
        await app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY))
    key_file.kept, key_file.meanwhile = False, another_button
    await app.dp.feed_update(app.bot, key_file.update)
    assert app.user_data[ADMIN_ID]["awaiting"] == "leak_key"


async def test_a_message_that_waited_for_a_public_name_is_a_message_like_any_other(app, telegram, monkeypatch):
    links, at_work, go_on = [], asyncio.Event(), asyncio.Event()

    async def store_connection(update, context, kind, value):
        at_work.set()
        async with asyncio.timeout(2):
            await go_on.wait()

    async def check_links(update, context):
        links.append(update.message.text)
        return True
    monkeypatch.setattr(handlers, "_store_connection", store_connection)
    monkeypatch.setattr(handlers, "_check_links", check_links)
    await app.dp.feed_update(app.bot, pressed(cb.CONN_ADD["github"]))
    first = asyncio.create_task(app.dp.feed_update(app.bot, written("octocat")))
    await _until(at_work.is_set)
    second = asyncio.create_task(app.dp.feed_update(app.bot, written("https://two.example")))
    await asyncio.sleep(0.1)
    go_on.set()
    await asyncio.gather(first, second)
    assert links == ["https://two.example"] and not any(isinstance(m, DeleteMessage) for m in telegram.asked)


async def test_a_second_link_is_checked_though_the_first_one_ended_the_dialog(app, monkeypatch):
    """What is no secret goes to the handlers after the dialog, like any message."""
    checked, go_on = [], asyncio.Event()

    async def check_links(update, context):
        checked.append(update.message.text)
        async with asyncio.timeout(2):
            await go_on.wait()
        return True
    monkeypatch.setattr(handlers, "_check_links", check_links)
    await app.dp.feed_update(app.bot, pressed(cb.LC_URL))
    first = asyncio.create_task(app.dp.feed_update(app.bot, written("https://one.example")))
    await _until(lambda: checked)
    second = asyncio.create_task(app.dp.feed_update(app.bot, written("https://two.example")))
    await asyncio.sleep(0.1)
    go_on.set()
    await asyncio.gather(first, second)
    assert checked == ["https://one.example", "https://two.example"]


async def test_another_button_ends_the_dialog_before_its_own_work(app, monkeypatch):
    texts, go_on, at_work = [], asyncio.Event(), asyncio.Event()

    async def on_callback(update, context):
        at_work.set()
        async with asyncio.timeout(2):
            await go_on.wait()

    async def check_links(update, context):
        texts.append(update.message.text)
        return True
    monkeypatch.setattr(handlers, "on_callback", on_callback)
    monkeypatch.setattr(handlers, "_check_links", check_links)
    await app.dp.feed_update(app.bot, pressed(cb.LEAK_EMAILS))
    slow = asyncio.create_task(app.dp.feed_update(app.bot, pressed(cb.REPUTATION)))
    await _until(at_work.is_set)
    await app.dp.feed_update(app.bot, written("https://one.example"))
    go_on.set()
    await slow
    assert texts == ["https://one.example"]


async def test_of_two_buttons_the_last_one_pressed_opens_the_dialog(app, monkeypatch):
    """Even when the answer to the first one takes longer."""
    show, go_on = handlers._show, asyncio.Event()

    async def slow_at_first(query, screen):
        if query.data == cb.LEAK_KEY:
            async with asyncio.timeout(2):
                await go_on.wait()
        return await show(query, screen)
    monkeypatch.setattr(handlers, "_show", slow_at_first)
    first = asyncio.create_task(app.dp.feed_update(app.bot, pressed(cb.LEAK_KEY)))
    await asyncio.sleep(0.05)
    await app.dp.feed_update(app.bot, pressed(cb.IG_TOKEN))
    go_on.set()
    await first
    assert app.user_data[ADMIN_ID]["awaiting"] == "token"


async def test_a_card_too_old_to_read_still_changes_its_buttons(app, telegram, config, db):
    item = await handlers.inbox.receive(app.bot, config, db, source=handlers.inbox.TG, sender="7001", text="x",
                                        username="", name="Анна", lang="ru")
    old = InaccessibleMessage(chat=PRIVATE, message_id=5, date=0)
    for action in ("s", "b"):
        await app.dp.feed_update(app.bot, pressed(f"{cb.INBOX}:{action}:{item}", message=old))
        edit = telegram.asked[-1]
        assert isinstance(edit, EditMessageReplyMarkup) and edit.message_id == 5


async def test_a_stranger_leaves_nothing_behind(seen, app, telegram):
    stranger = User(id=STRANGER_ID, first_name="S", is_bot=False)
    await app.dp.feed_update(app.bot, written("x", user=stranger))
    assert app.user_data == {}


async def test_a_dialog_from_the_press_to_the_answer(app, telegram, db):
    """No fakes between the update and the request: the prompt is an edit of the pressed message, the value is kept."""
    await app.dp.feed_update(app.bot, pressed(handlers.cb.TZ_OTHER))
    assert telegram.said() and isinstance(telegram.asked[-1], EditMessageText) and telegram.asked[-1].message_id == 5
    await app.dp.feed_update(app.bot, written("Нигде"))
    await app.dp.feed_update(app.bot, written("Asia/Tashkent"))
    assert await db.get_setting("report_tz") == "Asia/Tashkent"
    assert app.user_data == {ADMIN_ID: {}}


# --- before every handler ---------------------------------------------------------------

async def test_groups_channels_edits_and_stale_messages_never_reach_the_owners_handlers(seen, app, db):
    group, visitor = Chat(id=-100, type="supergroup"), User(id=5, first_name="V", is_bot=False)
    now = datetime.now(UTC)
    joined = ChatMemberUpdated(chat=CHANNEL, from_user=visitor, date=now, old_chat_member=ChatMemberLeft(user=visitor),
                               new_chat_member=ChatMemberMember(user=visitor))
    said = Message(message_id=1, date=now, chat=group, from_user=visitor, text="hi")
    for update in (Update(update_id=1, message=said), Update(update_id=2, edited_message=said),
                   Update(update_id=3, chat_member=joined), Update(update_id=4, edited_message=written("/menu").message),
                   written("/menu", date=now - handlers.PENDING_MAX_AGE - timedelta(seconds=5))):
        await app.dp.feed_update(app.bot, update)
    await app.drain()
    assert seen == []
    # Joins, leaves and reactions are not delivered unless asked for.
    assert {"chat_member", "message_reaction_count", "channel_post", "message", "callback_query"} <= set(handlers.ALLOWED_UPDATES)
    assert set(handlers.ALLOWED_UPDATES) <= set(Update.model_fields)


async def test_a_failure_before_the_handler_does_not_cost_the_answer(seen, app, telegram, monkeypatch):
    async def broken(update, context):
        raise RuntimeError("boom")
    monkeypatch.setattr(handlers, "note_reaction", broken)
    await app.dp.feed_update(app.bot, written("/menu"))
    assert seen == ["cmd_menu"] and "RuntimeError" in telegram.said()[0]


# --- errors -----------------------------------------------------------------------------

async def test_the_owner_hears_of_a_failure_and_a_stranger_does_not(app, telegram, monkeypatch, caplog):
    async def broken(update, context):
        raise RuntimeError("boom")
    monkeypatch.setattr(handlers, "note_reaction", broken)
    app.spawn(broken(None, None), written("x"))
    await app.drain()
    assert len(telegram.said()) == 1 and "Unhandled error" in caplog.text
    app.spawn(broken(None, None), written("x", user=User(id=STRANGER_ID, first_name="S", is_bot=False)))
    app.spawn(broken(None, None))
    await app.drain()
    assert len(telegram.said()) == 1


async def test_a_press_on_a_message_too_old_to_change_is_answered(app, telegram):
    gone = InaccessibleMessage(chat=PRIVATE, message_id=5, date=0)
    telegram.answers[EditMessageText] = bad_request("message can't be edited")
    await app.dp.feed_update(app.bot, pressed("open:home", message=gone))
    assert any(type(m).__name__ == "AnswerCallbackQuery" for m in telegram.asked)


# --- polling ----------------------------------------------------------------------------

async def _until(true) -> None:
    async with asyncio.timeout(5):
        while not true():
            await asyncio.sleep(0.005)


async def test_the_bot_polls_until_closed(seen, app, telegram):
    telegram.answers[GetUpdates] = [[written("/menu")]]
    assert not app.polling.alive and not app.running
    app.start(["message"], at_once=1)
    await _until(lambda: seen)
    assert app.running and app.polling.alive and seen == ["cmd_menu"]
    [webhook] = [m for m in telegram.asked if isinstance(m, DeleteWebhook)]
    assert webhook.drop_pending_updates is False                         # what came during a deploy is kept
    assert next(m for m in telegram.asked if isinstance(m, GetUpdates)).allowed_updates == ["message"]
    await app.close()
    assert telegram.closed and not app.running and not app.polling.alive


async def test_a_bot_closed_at_once_and_one_never_started(telegram, app):
    app.start(["message"], at_once=1)
    await app.close()
    assert not app.running


async def test_a_long_job_does_not_hold_the_next_press(app, telegram, monkeypatch):
    release, done = asyncio.Event(), []

    async def on_callback(update, context):
        if update.callback_query.data == "now":
            await release.wait()
        done.append(update.callback_query.data)
    monkeypatch.setattr(handlers, "on_callback", on_callback)
    fresh = App(Bot(TOKEN, session=telegram))
    handlers.register_handlers(fresh, app.bot_data["config"], app.bot_data["db"])
    telegram.answers[GetUpdates] = [[pressed("now"), pressed("open:home")]]
    fresh.start(["callback_query"], at_once=main.AT_ONCE)
    await _until(lambda: done)
    assert done == ["open:home"]
    release.set()
    await _until(lambda: len(done) == 2)
    await fresh.close()


async def test_a_failed_poll_is_said_once_and_its_end_too(app, telegram, caplog):
    """A deploy overlaps the old instance for a few seconds: no traceback, no word to the owner."""
    caplog.set_level("INFO")
    ask = GetUpdates()
    telegram.answers[GetUpdates] = [conflict(), conflict(), timed_out()]
    for _ in range(3):
        with pytest.raises(Exception):  # noqa: B017 — whatever it is goes on to aiogram
            await app.bot(ask)
        assert app.polling.alive and app.polling.failing
    await app.bot(ask)
    assert not app.polling.failing and app.polling.error is not None
    lines = [r.message for r in caplog.records if r.name == "bot.app"]
    assert lines == ["Polling: TelegramConflictError — trying again", "Polling: TelegramNetworkError — trying again",
                     "Polling works again"]
    assert "Traceback" not in caplog.text and telegram.said() == []


async def test_a_webhook_that_stayed_is_taken_off_while_polling(seen, app, telegram):
    """Taking it off failed at the start: every getUpdates is a conflict until somebody does it."""
    telegram.answers[DeleteWebhook] = [timed_out(), timed_out()]
    left = "Conflict: can't use getUpdates method while webhook is active; use deleteWebhook to delete the webhook first"
    telegram.answers[GetUpdates] = [TelegramConflictError(GetUpdates(), left)] * 2 + [[written("/menu")]]
    ask = GetUpdates()
    app.start(["message"], at_once=1)
    await _until(lambda: seen)
    await app.close()
    removals = [m for m in telegram.asked if isinstance(m, DeleteWebhook)]
    assert len(removals) == 3 and not any(m.drop_pending_updates for m in removals)
    telegram.answers[GetUpdates] = [conflict()]
    with pytest.raises(TelegramConflictError):
        await app.bot(ask)
    assert isinstance(telegram.asked[-1], GetUpdates)                   # another instance: no webhook to take off


async def test_a_token_revoked_while_the_bot_runs_is_not_healthy(app, telegram):
    telegram.answers[GetUpdates] = refused_token()
    with pytest.raises(type(refused_token())):
        await app.bot(GetUpdates())
    assert not app.polling.alive


async def test_polling_that_ended_by_itself_says_why(app, telegram, caplog):
    telegram.answers[GetMe] = refused_token()
    app.start(["message"], at_once=1)
    await _until(lambda: not app.running)
    await asyncio.sleep(0)
    assert "Polling ended: TelegramUnauthorizedError" in caplog.text


# --- the stop ---------------------------------------------------------------------------

async def test_background_work_gets_its_seconds_and_no_more(app, monkeypatch):
    monkeypatch.setattr(bot_app, "DRAIN", 0.05)
    done = []

    async def quick():
        done.append(1)
    app.spawn(quick())
    slow = app.spawn(asyncio.sleep(60))
    await app.drain()
    await asyncio.sleep(0)
    assert done == [1] and slow.cancelled()


async def test_a_bot_that_could_not_start_is_closed(telegram, config, db, monkeypatch):
    app = App(Bot(TOKEN, session=telegram))
    telegram.answers[GetMe] = timed_out()
    monkeypatch.setattr(main, "build_application", lambda config, db: app)
    with pytest.raises(type(timed_out())):
        await main.run(config, db)
    assert telegram.closed


WRITTEN = {"text", "animation", "audio", "checklist", "contact", "dice", "document", "game", "giveaway", "giveaway_winners",
           "invoice", "live_photo", "location", "paid_media", "passport_data", "photo", "poll", "rich_message", "sticker",
           "story", "successful_payment", "venue", "video", "video_note", "voice", "widget", "unknown"}


def test_every_kind_of_message_is_somebodys_writing_or_a_service_message():
    """A new aiogram with a new kind stops here: a service message goes to bot.app._SERVICE, the rest to this list."""
    kinds = {str(kind.value) for kind in ContentType} - {"any"}
    assert kinds - bot_app._SERVICE == WRITTEN and bot_app._SERVICE <= kinds
    for kind in kinds - {"unknown"}:
        some = Message.model_construct(**{kind: "x"})
        assert some.content_type == kind and bot_app.is_written(some) is (kind in WRITTEN), kind
