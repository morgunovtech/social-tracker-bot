"""Test environment: env vars are set BEFORE bot.config is imported, so every
test sees the same deterministic configuration and a developer's local .env
(load_dotenv never overrides variables that are already set) can't leak in.
Optional integrations are set to "" on purpose: no test may push to a real
site, ping a real watchdog or use a real cookie."""

import os
import pathlib
import re

os.environ.update({
    "BOT_TOKEN": "123456:TEST",
    "ADMIN_CHAT_ID": "42",
    "TELEGRAM_CHANNEL_ID": "@test_channel",
    "YOUTUBE_API_KEY": "test-key",
    "YOUTUBE_CHANNEL_ID": "UCtest",
    "INSTAGRAM_USERNAME": "",
    "INSTAGRAM_ACCESS_TOKEN": "",
    "LINKEDIN_PROFILE_URL": "https://www.linkedin.com/in/test/",
    "LINKEDIN_LI_AT": "",
    "GITHUB_USERNAME": "",
    "LINKEDIN_STALE_DAYS": "7",
    "REPORT_HOUR": "8",
    "REPORT_HOUR_UTC": "",
    "REPORT_TZ": "UTC",
    "TIMEZONE": "",
    "REPORT_MINUTE": "0",
    "REPORT_DOW": "sat",
    "QUIET_IF_NO_CHANGE": "0",
    "BOT_LANG": "",
    "SITE_INGEST_URL": "",
    "SOCIALBOT_INGEST_TOKEN": "",
    "HEALTHCHECK_URL": "",
    "UPDATE_WATCH": "0",
    "APP_COMMIT": "",
    "RAILWAY_GIT_COMMIT_SHA": "",
    "GITHUB_REPOSITORY": "",
    "RAILWAY_GIT_REPO_OWNER": "",
    "RAILWAY_GIT_REPO_NAME": "",
    "GITHUB_TOKEN": "",
    "SECURITY_MAIL_URL": "",
    "SECURITY_MAIL_TOKEN": "",
    "ANTHROPIC_API_KEY": "",
    "COMMENTS_MODEL": "",
    "COMMENTS_CHAT_ID": "",
})

import asyncio  # noqa: E402
import dataclasses  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import sqlite3  # noqa: E402
from contextlib import closing  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from aiogram.exceptions import (  # noqa: E402
    ClientDecodeError,
    TelegramBadRequest,
    TelegramConflictError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from aiogram.methods import GetMe  # noqa: E402
from botkit.noise import KEY  # noqa: E402

from bot import handlers, humanize, i18n, notifier  # noqa: E402
from bot.app import Context  # noqa: E402
from bot.config import Config  # noqa: E402
from bot.db import Database, utcnow  # noqa: E402
from bot.letters import Letters  # noqa: E402
from bot.monitors.mail import Mail, headline  # noqa: E402
from bot.scheduler import setup_scheduler  # noqa: E402

ADMIN_ID = 42
STRANGER_ID = 7
COOKIE = "AQEDA" + "x" * 80


# What Telegram answers instead of doing it, worded as the Bot API words it.

def bad_request(says: str) -> TelegramBadRequest:
    return TelegramBadRequest(GetMe(), f"Bad Request: {says[0].lower()}{says[1:]}")


def forbidden(says: str = "bot was blocked by the user") -> TelegramForbiddenError:
    return TelegramForbiddenError(GetMe(), f"Forbidden: {says}")


def timed_out() -> TelegramNetworkError:
    """No answer came: the request may have been done. aiogram keeps the cause in .original."""
    error = TelegramNetworkError(GetMe(), "Request timeout error")
    error.original = TimeoutError()
    return error


def unreadable() -> ClientDecodeError:
    """A gateway's page came instead of Telegram's answer: aiogram reads the body before it looks at the code."""
    return ClientDecodeError("Failed to decode object", ValueError(), "<html>502 Bad Gateway</html>")


def retry_after(seconds: int) -> TelegramRetryAfter:
    """Up to 30 s are waited out on the spot (botkit.delivery), in a test too: more than that in one that sends."""
    return TelegramRetryAfter(GetMe(), "Too Many Requests", seconds)


def refused_token() -> TelegramUnauthorizedError:
    return TelegramUnauthorizedError(GetMe(), "Unauthorized")


def conflict() -> TelegramConflictError:
    return TelegramConflictError(GetMe(), "Conflict: terminated by other getUpdates request")


# The tags Telegram's HTML mode knows; outside it they reach the chat as they are.
_HTML_TAG = re.compile(r"</?(?:b|i|u|s|code|pre|a|blockquote|tg-spoiler)(?:\s[^>]*)?>")


class FakeBot:
    """Records what the bot would have sent; .silent says whether each message
    came without a sound (disable_notification), in the order of .messages."""

    def __init__(self):
        self.messages: list[str] = []
        self.silent: list[bool] = []
        self.markups: list = []
        self.edits: list[tuple] = []        # (message id, text, keyboard)
        self.photos: list[dict] = []
        self.documents: list[dict] = []
        # The discussion group (tests/test_comments.py): what the bot did there.
        self.deleted: list[tuple[int, int]] = []
        self.banned: list[tuple[int, int]] = []
        self.unbanned: list[tuple[int, int]] = []
        self.banned_chats: list[tuple[int, int]] = []     # ban_chat_sender_chat: a channel writing as itself
        self.unbanned_chats: list[tuple[int, int]] = []
        self.files: dict[str, bytes] = {}
        self.chats: dict = {}
        self.admins: list = []
        self.fail_with: Exception | None = None
        self.gone: set[tuple[int, int]] = set()     # comments somebody else has deleted
        self.probe_error: Exception | None = None   # what the question «is it still there» ends with instead

    async def send_message(self, chat_id, text, **kwargs):
        # A message without a parse mode shows its tags as they are: the
        # reputation report reached the chat as «<b>Репутация…</b>» (1.18.1).
        if kwargs.get("parse_mode") is None:
            assert not _HTML_TAG.search(text), f"HTML in a plain-text message: {text[:80]!r}"
        self.messages.append(text)
        self.silent.append(bool(kwargs.get("disable_notification")))
        self.markups.append(kwargs.get("reply_markup"))
        return SimpleNamespace(message_id=len(self.messages))

    async def edit_message_text(self, text, chat_id=None, message_id=None, **kwargs):
        if kwargs.get("parse_mode") is None:
            assert not _HTML_TAG.search(text), f"HTML in a plain-text message: {text[:80]!r}"
        self.edits.append((message_id, text, kwargs.get("reply_markup")))

    async def send_photo(self, chat_id, photo, caption=None, **kwargs):
        if kwargs.get("parse_mode") is None:
            assert not _HTML_TAG.search(caption or ""), f"HTML in a plain caption: {caption[:80]!r}"
        self.photos.append({"photo": photo.data, "caption": caption, "silent": bool(kwargs.get("disable_notification")),
                            "markup": kwargs.get("reply_markup")})
        return SimpleNamespace(message_id=10_000 + len(self.photos))

    async def send_document(self, chat_id, document, caption=None, **kwargs):
        self.documents.append({
            "document": document.data, "filename": document.filename, "caption": caption,
            "silent": bool(kwargs.get("disable_notification")),
        })

    async def get_chat(self, chat_id):
        return self.chats[chat_id]

    async def get_chat_administrators(self, chat_id):
        return self.admins

    # The bot itself in a channel (platforms.telegram.channel_info).
    id = 1000
    member_status = "administrator"

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status=self.member_status)

    async def get_file(self, file_id):
        return SimpleNamespace(file_size=len(self.files[file_id]), file_path=file_id)

    async def download_file(self, file_path):
        return io.BytesIO(self.files[file_path])

    async def download(self, document, destination=None):
        """A document of a test carries its bytes in .content (fake_document)."""
        if destination is None:
            return io.BytesIO(document.content)
        pathlib.Path(destination).write_bytes(document.content)

    async def delete_message(self, chat_id, message_id):
        if self.fail_with:
            raise self.fail_with
        self.deleted.append((chat_id, message_id))

    async def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None):
        """Somebody else's message: Telegram always refuses, and how it refuses tells whether it is there."""
        raise self.probe_error or bad_request(
            "Message to edit not found" if (chat_id, message_id) in self.gone else "Message can't be edited")

    async def ban_chat_member(self, chat_id, user_id, **kwargs):
        if self.fail_with:
            raise self.fail_with
        self.banned.append((chat_id, user_id))

    async def unban_chat_member(self, chat_id, user_id, **kwargs):
        self.unbanned.append((chat_id, user_id))

    async def ban_chat_sender_chat(self, chat_id, sender_chat_id):
        if self.fail_with:
            raise self.fail_with
        self.banned_chats.append((chat_id, sender_chat_id))

    async def unban_chat_sender_chat(self, chat_id, sender_chat_id):
        self.unbanned_chats.append((chat_id, sender_chat_id))

    # The ☰ command list and the menu button at startup (bot/main.py).
    async def delete_my_commands(self, **kwargs):
        self.calls = [*getattr(self, "calls", []), "delete_my_commands"]

    async def set_my_commands(self, commands, scope=None, **kwargs):
        self.calls = [*getattr(self, "calls", []), "set_my_commands"]
        self.commands = ([(c.command, c.description) for c in commands], scope.chat_id if scope else None)

    async def set_chat_menu_button(self, **kwargs):
        self.calls = [*getattr(self, "calls", []), "set_chat_menu_button"]


async def refuse_everything(*args, **kwargs):
    """Telegram is not reachable: bot.send_message = refuse_everything."""
    raise RuntimeError("Telegram is down")


async def waiting(db) -> list[str]:
    """What Telegram has not taken yet, the oldest first."""
    return [letter.text for letter in await Letters(db).outbox_peek()]


async def opened(bot, config, db, row_id: int) -> tuple[str, object]:
    """«ℹ️ N» under a digest: the text and the keyboard that come."""
    assert await notifier.open_line(bot, config, db, row_id)
    return bot.messages[-1], bot.markups[-1]


async def counted(db, *said: tuple, since: int = 60) -> None:
    """The noise counter as if it had run for `since` days; said: (message id, kind, days ago, reacted)."""
    def day(ago: int) -> str:
        return (utcnow().date() - timedelta(days=ago)).isoformat()
    days: dict[str, list] = {}
    for message_id, kind, ago, reacted in said:
        days.setdefault(day(ago), []).append([message_id, [kind], 0, [kind] if reacted else []])
    await db.set_setting(KEY, json.dumps({"since": day(since), "days": days}))


def fake_document(content: bytes, name: str | None = None, size: int | None = None) -> SimpleNamespace:
    return SimpleNamespace(file_size=len(content) if size is None else size, file_name=name,
                           mime_type="application/octet-stream", content=content)


class FakeMessage:
    """An incoming message; what is said below it and later edits of that land in .replies,
    their inline keyboards in .markups."""

    def __init__(self, text: str = "", chat=None, user=None):
        self.text = text
        self.caption = None
        self.entities = self.caption_entities = self.reply_markup = None
        self.date = None
        self.message_id = 1
        self.chat = chat or SimpleNamespace(id=ADMIN_ID, type="private")
        self.from_user = user
        self.document = None
        self.reply_to_message = None
        self.replies: list[str] = []
        self.markups: list = []
        self.photos: list[bytes] = []
        self.previews: list = []                    # link_preview_options of the edits
        self.deleted = False

    async def answer(self, text, **kwargs):
        self.replies.append(text)
        self.markups.append(kwargs.get("reply_markup"))
        return FakeSent(self)

    reply = answer

    async def delete(self):
        self.deleted = True


class FakeSent:
    """A message the bot sent: editing it is recorded on the message it replied to."""

    def __init__(self, parent: FakeMessage):
        self.parent = parent

    async def edit_text(self, text, **kwargs):
        self.parent.replies.append(text)
        self.parent.previews.append(kwargs.get("link_preview_options"))
        self.parent.markups.append(kwargs.get("reply_markup"))


class FakeApp:
    """App.spawn as the handlers use it: the coroutine runs as a task on the
    loop, and a test awaits .tasks[-1] to see its effect."""

    def __init__(self, bot=None, bot_data=None):
        self.bot, self.bot_data = bot, bot_data
        self.tasks: list[asyncio.Task] = []

    def spawn(self, coroutine, update=None):
        task = asyncio.ensure_future(coroutine)
        self.tasks.append(task)
        return task


class FakeQuery:
    """A press on a button under message 1 of the chat; the edits of that message land here."""

    def __init__(self, data: str, chat=None, user=None):
        self.data = data
        self.from_user = user
        self.message = SimpleNamespace(chat=chat or SimpleNamespace(id=ADMIN_ID, type="private"), message_id=1)
        self.bot = SimpleNamespace(edit_message_text=self._edit)
        self.answers: list[dict] = []
        self.edits: list[str] = []
        self.markups: list = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append({"text": text, "show_alert": show_alert})

    async def _edit(self, text, chat_id, message_id, **kwargs):
        self.edits.append(text)
        self.markups.append(kwargs.get("reply_markup"))


@pytest.fixture
async def sched(bot, config, db):
    return await setup_scheduler(bot, config, db)


async def press(make_update, make_context, data: str, **context_kwargs):
    update = make_update(callback=data)
    await handlers.on_callback(update, make_context(**context_kwargs))
    return update.callback_query


async def mail_event(db, uid: str, subject: str, days_ago: int = 0) -> None:
    """A security mail logged the way the mail monitor logs it."""
    mail = Mail(id=uid, sender="no-reply@accounts.google.com", subject=subject, text="")
    await db.add_event(uid, "Google", "security_alert", humanize.dump(headline(mail)))
    if days_ago:
        with closing(sqlite3.connect(db._db_path)) as conn, conn:
            at = (utcnow() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("UPDATE security_events SET occurred_at = ? WHERE uid = ?", (at, uid))


async def whole(db, bot, i: int = -1) -> str:
    """The whole of a sent alert: what «ℹ️ Подробнее» keeps behind a short
    🟠 (bot/notifier.py, _short), or the message itself."""
    markup = bot.markups[i]
    for row in (markup.inline_keyboard if markup else []):
        for b in row:
            if b.callback_data.startswith("more:"):
                return await db.alert_details(int(b.callback_data.split(":")[1]))
    return bot.messages[i]


def buttons(markup) -> dict[str, str]:
    """callback_data -> label of an inline keyboard."""
    if markup is None:
        return {}
    return {b.callback_data: b.text for row in markup.inline_keyboard for b in row}


def actions(markup) -> dict[str, str]:
    """buttons() without «ℹ️ Подробнее», which a short 🟠 adds to its row."""
    return {data: label for data, label in buttons(markup).items() if not data.startswith("more:")}


def labels(markup) -> list[str]:
    return [b.text for row in markup.inline_keyboard for b in row]


@pytest.fixture(autouse=True)
def _russian_again():
    """«🗣 Язык / Language» in ⚙️ Настройки switches the process-wide chat
    language: a test that pressed it must not hand English to the next one."""
    yield
    i18n.set_language("ru")


@pytest.fixture
def config(tmp_path) -> Config:
    return dataclasses.replace(Config.from_env(), db_path=str(tmp_path / "followers.db"))


@pytest.fixture
async def db(config) -> Database:
    database = Database(config.db_path)
    await database.init()
    return database


@pytest.fixture
def bot() -> FakeBot:
    return FakeBot()


@pytest.fixture
def insert(db):
    """Insert a follower row collected `days_ago` days back (UTC) — counted
    from `now` when a test pins the clock, else from the real one."""

    def _insert(
        platform: str, count: int, days_ago: int = 0, source: str = "api", now: datetime | None = None,
    ) -> None:
        ts = ((now or utcnow()).astimezone(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        with closing(sqlite3.connect(db._db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO followers (platform, count, source, collected_at) VALUES (?, ?, ?, ?)",
                (platform, count, source, ts),
            )

    return _insert


@pytest.fixture
def make_update():
    """Build a fake Update for a command, a plain message or a button press."""

    def _make(user_id: int = ADMIN_ID, text: str = "", callback: str | None = None):
        user, chat = SimpleNamespace(id=user_id), SimpleNamespace(id=user_id, type="private")
        query = FakeQuery(callback, chat, user) if callback is not None else None
        return SimpleNamespace(message=None if query else FakeMessage(text, chat, user), callback_query=query)

    return _make


@pytest.fixture
def make_context(bot, config, db):
    def _make(scheduler=None):
        bot_data = {"config": config, "db": db}
        if scheduler is not None:
            bot_data["scheduler"] = scheduler
        return Context(FakeApp(bot, bot_data))

    return _make
