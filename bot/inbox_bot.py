"""The contact bot of 📥 Входящие: the address the websites give strangers
instead of the owner's personal Telegram.

A second bot (its own @BotFather token, INBOX_BOT_TOKEN or sent in the chat)
run inside this process next to SocialTracker: its own Application, polled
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

from telegram import Bot, Update
from telegram.error import Conflict, Forbidden, InvalidToken, TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from bot import callbacks, humanize, inbox, monitors, notifier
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
POLL_KEY = "inbox_app_poll_error"     # the last error of its polling: (an exception's name, time.monotonic())
# The outage as watch() keeps it (settings; «fail» in the name keeps it out of a restored backup).
FAILS, FAIL_SINCE, FAIL_LAST = "inbox_bot_fails", "inbox_bot_fail_since", "inbox_bot_fail_last"
FAIL_ERROR = "inbox_bot_fail_error"       # why it does not work; empty again when the owner's token started it
FAIL_ALERTED = "inbox_bot_fail_alerted"   # what the owner was told (_kind); the recovery is owed
WATCH_EVERY = timedelta(minutes=5)
ALERT_AFTER = 3            # failed looks in a row (~10 min) before the owner hears; a refused token — the first one
REFUSED = InvalidToken.__name__
TAKEN = Conflict.__name__  # somebody else reads this bot with the same token, or it has a webhook
POLL_ERROR_LASTS = 90      # seconds: the library tries again every 30 at most, so an older error is over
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


def _deps(context: ContextTypes.DEFAULT_TYPE) -> tuple[Config, Database, Bot, Visitors]:
    data = context.bot_data
    return data["config"], data["db"], data["owner_bot"], data["visitors"]


async def on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/start, with the label of the link that brought the visitor (t.me/<bot>?start=consulting)."""
    config, _, _, visitors = _deps(context)
    user, message = update.effective_user, update.effective_message
    if user is None or message is None:
        return
    if context.args and LABEL.match(context.args[0]):
        visitors.labels[user.id] = context.args[0].lower()
    lang = lang_of(user.language_code)
    text = say(lang, "hello")
    if config.anthropic_api_key:
        text += "\n\n" + say(lang, "ai")
    await message.reply_text(text)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """A visitor's text (or a caption): an item of 📥 Входящие, or added to their open one."""
    config, db, owner_bot, visitors = _deps(context)
    user, message = update.effective_user, update.effective_message
    if user is None or message is None:
        return
    lang = lang_of(user.language_code)
    text = (message.text or message.caption or "").strip()
    if not text:
        await message.reply_text(say(lang, "text_only"))
        return
    now = time.monotonic()
    item_id = await inbox.receive(
        owner_bot, config, db, source=inbox.TG, sender=str(user.id), text=text,
        username=user.username or "", name=user.full_name or "", lang=lang,
        label=visitors.labels.pop(user.id, ""), quiet=visitors.over_limit(user.id, now),
    )
    if item_id is not None and visitors.should_ack(user.id, now):
        await message.reply_text(say(lang, "ack"))


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Contact bot: %s", type(context.error).__name__, exc_info=context.error)


def build(config: Config, db: Database, owner_bot: Bot) -> Application:
    """The contact bot's Application. Updates one after another, so a
    visitor's messages keep their order. Private chats only: in a group it
    answers nobody."""
    app = Application.builder().token(config.inbox_bot_token).build()
    app.bot_data.update(config=config, db=db, owner_bot=owner_bot, visitors=Visitors())
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", on_start, filters=private))
    app.add_handler(MessageHandler(private & ~filters.COMMAND & ~filters.StatusUpdate.ALL, on_message))
    app.add_error_handler(on_error)
    return app


async def start(owner_app: Application) -> str | None:
    """Run the contact bot beside SocialTracker (a running one is stopped
    first): its @username, or None without a token or when Telegram refuses it."""
    async with _lock(owner_app):
        username = await _start(owner_app)
        if username is not None:
            await owner_app.bot_data["db"].set_setting(FAIL_ERROR, "")
        return username


async def stop(owner_app: Application) -> None:
    async with _lock(owner_app):
        await _stop(owner_app)


def _lock(owner_app: Application) -> asyncio.Lock:
    return owner_app.bot_data.setdefault(LOCK_KEY, asyncio.Lock())


async def _start(owner_app: Application) -> str | None:
    config: Config = owner_app.bot_data["config"]
    db: Database = owner_app.bot_data["db"]
    await _stop(owner_app)
    owner_app.bot_data.pop(ERROR_KEY, None)
    owner_app.bot_data.pop(POLL_KEY, None)
    if not config.inbox_bot_token:
        await _forget_outage(db)
        return None
    app = build(config, owner_app.bot_data["db"], owner_app.bot)

    def polling_failed(error: TelegramError) -> None:
        logger.warning("Contact bot polling: %s", type(error).__name__)
        owner_app.bot_data[POLL_KEY] = (type(error).__name__, time.monotonic())

    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(allowed_updates=[Update.MESSAGE], drop_pending_updates=False,
                                        error_callback=polling_failed)
    except (InvalidToken, TelegramError) as e:
        logger.error("Contact bot not started: %s", type(e).__name__)
        owner_app.bot_data[ERROR_KEY] = type(e).__name__
        try:   # a running Application refuses shutdown(): stop it first, or it lingers
            if app.running:
                await app.stop()
            await app.shutdown()
        except Exception:
            logger.exception("Contact bot not cleaned up after a failed start")
        return None
    owner_app.bot_data[APP_KEY] = app
    await db.set_setting(USERNAME_KEY, app.bot.username or "")
    logger.info("Contact bot running")
    return app.bot.username


async def _stop(owner_app: Application) -> None:
    app: Application | None = owner_app.bot_data.pop(APP_KEY, None)
    if app is None:
        return
    try:
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()
    except Exception:
        logger.exception("Contact bot did not stop cleanly")


def running(bot_data: dict) -> Application | None:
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


async def _look(owner_app: Application) -> str | None:
    """None when the contact bot works, else the error's name. One that is not
    running is started; a running one is asked who it is: a token revoked
    since the start ends its polling without a word. get_me alone is not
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
    except InvalidToken as e:
        await _stop(owner_app)      # its polling has ended: the next look starts it anew
        return type(e).__name__
    except TelegramError as e:      # the polling itself goes on trying
        return type(e).__name__
    if not app.updater.running:
        await _stop(owner_app)
        return "error"
    error, at = owner_app.bot_data.get(POLL_KEY, ("", 0.0))
    return error if error and time.monotonic() - at < POLL_ERROR_LASTS else None


def _kind(error: str) -> str:
    """What the owner has to do about it: a new token (refused, taken) or nothing yet (silent)."""
    return {REFUSED: "refused", TAKEN: "taken"}.get(error, "silent")


async def watch(owner_app: Application) -> None:
    """At the start and every WATCH_EVERY: the contact bot works, or it is
    started again and the owner hears once that it does not — and once that it
    works again. 🟠, not 🔴: Telegram keeps what people wrote for a day.
    All of it under the lock: a new token starts its bot after the old one's
    outage is written down, never in the middle of it."""
    async with _lock(owner_app):
        await _watch(owner_app)


async def _watch(owner_app: Application) -> None:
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
    except Forbidden:
        return BLOCKED
    except TelegramError as e:
        logger.warning("Answer to a visitor not delivered: %s", type(e).__name__)
        return FAILED
    return SENT


async def invite(bot_data: dict, item: dict, owner_username: str) -> str:
    """«Если удобно, напишите мне напрямую: @…» in the visitor's language."""
    return await send(bot_data, item, say(item["lang"] or "ru", "invite", username=owner_username))
