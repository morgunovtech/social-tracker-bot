"""The contact bot of 📥 Входящие: the address the websites give strangers
instead of the owner's personal Telegram.

A second bot (its own @BotFather token, INBOX_BOT_TOKEN or sent in the chat)
run inside this process next to SocialTracker: an App of its own (bot/app.py), polled
in the same event loop, started at boot and again the moment the token is
connected. watch() starts it again when Telegram did not let it start and
tells the owner once: until 1.46.0 a refused start was only a line in the log,
while people went on writing to a bot nobody read. What a visitor writes
becomes an item of bot/inbox.py; the owner answers on SocialTracker's card
and this bot carries the answer back.

The visitor sees a person's greeting, one honest line that AI sorts the
messages (only while a Claude key is connected), «Получил, отвечу здесь же»
once an hour at most, and the owner's answers. Texts are the owner's,
approved by him (docs/connect/inbox.md): change them only with his word.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from aiogram import Bot, F
from aiogram.enums import ChatType
from aiogram.exceptions import AiogramError, TelegramConflictError, TelegramForbiddenError
from aiogram.filters import CommandStart
from aiogram.types import ErrorEvent, Message

from bot import callbacks, humanize, inbox, monitors, notifier
from bot.app import TOKEN_REFUSED, App, is_command, is_written
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import t
from bot.notifier import Priority

logger = logging.getLogger(__name__)

MONITOR_ID = "contact_bot"            # its switch in 🩺 Проверки: the messages only, never the checks
APP_KEY = "inbox_app"      # the running contact bot in SocialTracker's bot_data
USERNAME_KEY = "inbox_bot_username"   # its @username as Telegram gave it at the last start (settings)
ERROR_KEY = "inbox_app_error"         # in SocialTracker's bot_data: why the last start failed (an exception's name)
LOCK_KEY = "inbox_app_lock"           # one start, stop or look at a time: the owner may change the token during a look
# The outage as watch() keeps it (settings; «fail» in the name keeps it out of a restored backup).
FAILS, FAIL_SINCE, FAIL_LAST = "inbox_bot_fails", "inbox_bot_fail_since", "inbox_bot_fail_last"
FAIL_ERROR = "inbox_bot_fail_error"       # why it does not work; empty again when the owner's token started it
FAIL_ALERTED = "inbox_bot_fail_alerted"   # what the owner was told (_kind); the recovery is owed
WATCH_EVERY = timedelta(minutes=5)
ALERT_AFTER = 3            # failed looks in a row (~10 min) before the owner hears; a refused token — the first one
# Kept in the settings since 1.46.0 under these names, whatever the library calls its exceptions (_name).
REFUSED = "InvalidToken"
TAKEN = "Conflict"         # somebody else reads this bot with the same token, or it has a webhook
POLL_ERROR_LASTS = 90      # seconds: the library tries again every few, so an older error is over
LABEL = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
RATE = 5                   # a visitor's messages posted to the owner per RATE_WINDOW; more are only kept
RATE_WINDOW = 10 * 60
ACK_EVERY = 60 * 60        # «Получил…» once an hour at most

# What visitors read, by the language of their Telegram: the owner's words (approved 2026-12-17).
TEXTS = {
    "ru": {
        "hello": "Привет! Это Семён Моргунов. Пишите сюда что угодно: ошибку на сайте, вопрос, предложение. "
                 "Сообщения читаю я сам, а бот помогает ничего не потерять и ответить быстрее. "
                 "Обычно отвечаю в течение дня.",
        "ai": "Чтобы ничего не потерялось, сообщения сортирует ИИ. Больше текст никуда не уходит.",
        "ack": "Получил, отвечу здесь же.",
        "text_only": "Пока принимаю только текст.",
        "invite": "Если удобно, напишите мне напрямую: @{username}",
    },
    "en": {
        "hello": "Hi! This is Semyon Morgunov. Write here about anything: a bug on the site, a question, "
                 "an offer. I read every message myself; the bot helps me lose nothing and answer sooner. "
                 "I usually reply within a day.",
        "ai": "So that nothing gets lost, AI sorts the messages. The text goes nowhere else.",
        "ack": "Got it, I'll answer right here.",
        "text_only": "For now I can only take text.",
        "invite": "If it's easier, write to me directly: @{username}",
    },
}


def lang_of(code: str | None) -> str:
    return "ru" if (code or "").lower().split("-")[0] == "ru" else "en"


def say(lang: str, key: str, **values: str) -> str:
    return TEXTS.get(lang, TEXTS["en"])[key].format(**values)


@dataclass
class Visitors:
    """What the contact bot remembers in memory only: the label a visitor
    came with until their first message, when it last said «Получил», and
    their recent messages for the rate limit. A restart forgets it; nothing
    of it is worth a table."""
    labels: dict[int, str] = field(default_factory=dict)
    acked: dict[int, float] = field(default_factory=dict)
    recent: dict[int, deque] = field(default_factory=dict)

    def over_limit(self, user_id: int, now: float) -> bool:
        times = self.recent.setdefault(user_id, deque())
        while times and now - times[0] > RATE_WINDOW:
            times.popleft()
        times.append(now)
        return len(times) > RATE

    def should_ack(self, user_id: int, now: float) -> bool:
        # Never acknowledged yet is not «an hour ago at 0»: the monotonic clock
        # starts near zero on a fresh machine, and the first message went unanswered.
        last = self.acked.get(user_id)
        if last is not None and now - last < ACK_EVERY:
            return False
        self.acked[user_id] = now
        return True


def _name(error: BaseException) -> str:
    if isinstance(error, TOKEN_REFUSED):
        return REFUSED
    return TAKEN if isinstance(error, TelegramConflictError) else type(error).__name__


async def on_start(message: Message, app: App) -> None:
    """/start, with the label of the link that brought the visitor (t.me/<bot>?start=consulting)."""
    user = message.from_user
    if user is None:
        return
    config, visitors = app.bot_data["config"], app.bot_data["visitors"]
    _, _, label = (message.text or "").partition(" ")
    label = (label.split() or [""])[0]
    if LABEL.match(label):
        visitors.labels[user.id] = label.lower()
    lang = lang_of(user.language_code)
    text = say(lang, "hello")
    if config.anthropic_api_key:
        text += "\n\n" + say(lang, "ai")
    await message.answer(text)


async def on_message(message: Message, app: App) -> None:
    """A visitor's text (or a caption): an item of 📥 Входящие, or added to their open one."""
    user = message.from_user
    if user is None:
        return
    config, db, owner_bot, visitors = (app.bot_data[key] for key in ("config", "db", "owner_bot", "visitors"))
    lang = lang_of(user.language_code)
    text = (message.text or message.caption or "").strip()
    if not text:
        await message.answer(say(lang, "text_only"))
        return
    now = time.monotonic()
    item_id = await inbox.receive(
        owner_bot, config, db, source=inbox.TG, sender=str(user.id), text=text,
        username=user.username or "", name=user.full_name or "", lang=lang,
        label=visitors.labels.pop(user.id, ""), quiet=visitors.over_limit(user.id, now),
    )
    if item_id is not None and visitors.should_ack(user.id, now):
        await message.answer(say(lang, "ack"))


async def on_error(event: ErrorEvent) -> None:
    logger.error("Contact bot: %s", type(event.exception).__name__, exc_info=event.exception)


def build(config: Config, db: Database, owner_bot: Bot) -> App:
    """The contact bot. Private chats only: in a group it answers nobody.
    Raises TokenValidationError for a token of the wrong shape."""
    app = App.of(config.inbox_bot_token)
    app.bot_data.update(config=config, db=db, owner_bot=owner_bot, visitors=Visitors())
    app.dp["app"] = app
    app.dp.message.filter(F.chat.type == ChatType.PRIVATE)
    app.dp.message.register(on_start, F.text, CommandStart(ignore_case=True))
    app.dp.message.register(on_message, _written)
    app.dp.errors.register(on_error)
    return app


async def _written(message: Message) -> bool:
    """What a person wrote or sent: no other command, no service message (a pin, a timer)."""
    return not is_command(message) and is_written(message)


async def start(owner_app: App) -> str | None:
    """Run the contact bot beside SocialTracker (a running one is stopped
    first): its @username, or None without a token or when Telegram refuses it."""
    async with _lock(owner_app):
        username = await _start(owner_app)
        if username is not None:
            await owner_app.bot_data["db"].set_setting(FAIL_ERROR, "")
        return username


async def stop(owner_app: App) -> None:
    async with _lock(owner_app):
        await _stop(owner_app)


def _lock(owner_app: App) -> asyncio.Lock:
    return owner_app.bot_data.setdefault(LOCK_KEY, asyncio.Lock())


async def _start(owner_app: App) -> str | None:
    config: Config = owner_app.bot_data["config"]
    db: Database = owner_app.bot_data["db"]
    await _stop(owner_app)
    owner_app.bot_data.pop(ERROR_KEY, None)
    if not config.inbox_bot_token:
        await _forget_outage(db)
        return None
    app = None
    try:
        app = build(config, owner_app.bot_data["db"], owner_app.bot)
        username = (await app.bot.me()).username or ""
    except (*TOKEN_REFUSED, AiogramError) as e:
        logger.error("Contact bot not started: %s", type(e).__name__)
        owner_app.bot_data[ERROR_KEY] = _name(e)
        if app is not None:
            await _close(app)
        return None
    app.start(["message"], at_once=1)       # one after another: a visitor's messages keep their order
    owner_app.bot_data[APP_KEY] = app
    await db.set_setting(USERNAME_KEY, username)
    logger.info("Contact bot running")
    return username


async def _stop(owner_app: App) -> None:
    app: App | None = owner_app.bot_data.pop(APP_KEY, None)
    if app is not None:
        await _close(app)


async def _close(app: App) -> None:
    try:
        await app.close()
    except Exception:
        logger.exception("Contact bot did not stop cleanly")


def running(bot_data: dict) -> App | None:
    return bot_data.get(APP_KEY)


# ── Is it alive ─────────────────────────────────────────────────────────────

async def _forget_outage(db: Database) -> None:
    for key in (FAILS, FAIL_SINCE, FAIL_LAST, FAIL_ERROR, FAIL_ALERTED):
        if await db.get_setting(key):
            await db.set_setting(key, "")


async def down(db: Database, config: Config) -> str | None:
    """Why the contact bot does not work, once the owner was told; None while it does (or is not set up)."""
    if not config.inbox_bot_token or not await db.get_setting(FAIL_ALERTED):
        return None
    return await db.get_setting(FAIL_ERROR) or None


async def _look(owner_app: App) -> str | None:
    """None when the contact bot works, else the error's name. One that is not
    running is started; a running one is asked who it is: a token revoked
    since the start leaves its polling asking in vain. get_me alone is not
    enough: with the token in use elsewhere it answers, and the messages do
    not come — the polling's own last error tells."""
    app = running(owner_app.bot_data)
    if app is None:
        try:
            if await _start(owner_app) is not None:
                return None
        except Exception as e:
            logger.exception("Contact bot start failed")
            return type(e).__name__
        return owner_app.bot_data.get(ERROR_KEY, "error")
    try:
        await app.bot.get_me()
    except TOKEN_REFUSED as e:
        await _stop(owner_app)      # nothing will come to it: the next look starts it anew
        return _name(e)
    except AiogramError as e:       # the polling itself goes on trying
        return _name(e)
    if not app.running:
        await _stop(owner_app)
        return "error"
    error = app.polling.error
    return _name(error) if error is not None and time.monotonic() - app.polling.error_at < POLL_ERROR_LASTS else None


def _kind(error: str) -> str:
    """What the owner has to do about it: a new token (refused, taken) or nothing yet (silent)."""
    return {REFUSED: "refused", TAKEN: "taken"}.get(error, "silent")


async def watch(owner_app: App) -> None:
    """At the start and every WATCH_EVERY: the contact bot works, or it is
    started again and the owner hears once that it does not — and once that it
    works again. 🟠, not 🔴: Telegram keeps what people wrote for a day.
    All of it under the lock: a new token starts its bot after the old one's
    outage is written down, never in the middle of it."""
    async with _lock(owner_app):
        await _watch(owner_app)


async def _watch(owner_app: App) -> None:
    config, db = owner_app.bot_data["config"], owner_app.bot_data["db"]
    token = config.inbox_bot_token
    if not token:
        return
    ran = running(owner_app.bot_data) is not None
    error = await _look(owner_app)
    if config.inbox_bot_token != token:
        return          # the owner is changing the token right now: the next look tells
    now = utcnow()
    if error is None:
        if not ran and await db.get_setting(FAIL_ALERTED):
            return      # started a moment ago: whether its polling gets anything, the next look knows
        await _back(owner_app.bot, config, db, now)
        return
    fails = int(await db.get_setting(FAILS) or 0) + 1
    if fails == 1:
        await db.set_setting(FAIL_SINCE, now.isoformat())
    await db.set_setting(FAILS, str(fails))
    await db.set_setting(FAIL_LAST, now.isoformat())
    await db.set_setting(FAIL_ERROR, error)
    kind, told = _kind(error), await db.get_setting(FAIL_ALERTED)
    # Told of a lost connection («nothing to do»), the owner still has to hear that a new token is needed.
    if told and (kind == told or kind == "silent"):
        return
    if kind != "refused" and fails < ALERT_AFTER:
        return
    if config.inbox_bot_token != token:
        return          # replaced while the outage was written down: the new bot's start clears it
    title, key = {
        "refused": (t("🟠 Бот для сайтов не работает: Telegram не принимает его токен"), "contact_bot_token"),
        "taken": (t("🟠 Бот для сайтов не работает: его токен использует другая программа"), "contact_bot_taken"),
        "silent": (t("🟠 Бот для сайтов не работает: не получается связаться с Telegram"), "contact_bot_silent"),
    }[kind]
    if await _tell(owner_app.bot, config, db, humanize.alert(title, key, error), opens=MONITOR_ID):
        await db.set_setting(FAIL_ALERTED, kind)


async def _back(bot: Bot, config: Config, db: Database, now: datetime) -> None:
    """It works: the recovery the owner is owed, then the outage is forgotten."""
    if await db.get_setting(FAIL_ALERTED):
        since, last = await db.get_setting(FAIL_SINCE), await db.get_setting(FAIL_LAST)
        how_long = humanize.lasted(parse_utc(since) if since else None, parse_utc(last) if last else None, now,
                                   await notifier.owner_tz(db, config), WATCH_EVERY)
        if not await _tell(bot, config, db, humanize.recovery(t("✅ Бот для сайтов снова работает"), how_long),
                           closes=MONITOR_ID):
            return
    await _forget_outage(db)


async def _tell(bot: Bot, config: Config, db: Database, text: str, *, opens: str | None = None,
                closes: str | None = None) -> bool:
    """False when it did not go out: the next look tries again. Switched off in
    🩺 Проверки, it counts as told: the screens show the outage, no message comes."""
    if not await monitors.is_on(db, config, MONITOR_ID):
        return True
    return bool(await notifier.send(bot, config, db, text, Priority.NORMAL, actions=(callbacks.INBOX,),
                                    monitor=MONITOR_ID, opens=opens, closes=closes))


# ── The owner's side: what goes to a visitor ────────────────────────────────

SENT, BLOCKED, OFF, FAILED = "sent", "blocked", "off", "failed"


async def send(bot_data: dict, item: dict, text: str) -> str:
    """The owner's words to the visitor of a Telegram item, from the contact bot."""
    app = running(bot_data)
    if app is None:
        return OFF
    try:
        await app.bot.send_message(int(item["sender"]), text)
    except TelegramForbiddenError:
        return BLOCKED
    except AiogramError as e:
        logger.warning("Answer to a visitor not delivered: %s", type(e).__name__)
        return FAILED
    return SENT


async def invite(bot_data: dict, item: dict, owner_username: str) -> str:
    """«Если удобно, напишите мне напрямую: @…» in the visitor's language."""
    return await send(bot_data, item, say(item["lang"] or "ru", "invite", username=owner_username))
