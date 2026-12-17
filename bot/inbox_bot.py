"""The contact bot of 📥 Входящие: the address the websites give strangers
instead of the owner's personal Telegram.

A second bot (its own @BotFather token, INBOX_BOT_TOKEN or sent in the chat)
run inside this process next to SocialTracker: its own Application, polled
in the same event loop, started at boot and again the moment the token is
connected. What a visitor writes becomes an item of bot/inbox.py; the owner
answers on SocialTracker's card and this bot carries the answer back.

The visitor sees a person's greeting, one honest line that AI sorts the
messages (only while a Claude key is connected), «Получил, отвечу здесь же»
once an hour at most, and the owner's answers. Texts are the owner's,
approved by him (docs/connect/inbox.md): change them only with his word.
"""

from __future__ import annotations

import logging
import re
import time
from collections import deque
from dataclasses import dataclass, field

from telegram import Bot, Update
from telegram.error import Forbidden, InvalidToken, TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from bot import inbox
from bot.config import Config
from bot.db import Database

logger = logging.getLogger(__name__)

APP_KEY = "inbox_app"      # the running contact bot in SocialTracker's bot_data
USERNAME_KEY = "inbox_bot_username"   # its @username as Telegram gave it at the last start (settings)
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
    config: Config = owner_app.bot_data["config"]
    await stop(owner_app)
    if not config.inbox_bot_token:
        return None
    app = build(config, owner_app.bot_data["db"], owner_app.bot)
    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(allowed_updates=[Update.MESSAGE], drop_pending_updates=False)
    except (InvalidToken, TelegramError) as e:
        logger.error("Contact bot not started: %s", type(e).__name__)
        try:   # a running Application refuses shutdown(): stop it first, or it lingers
            if app.running:
                await app.stop()
            await app.shutdown()
        except Exception:
            logger.exception("Contact bot not cleaned up after a failed start")
        return None
    owner_app.bot_data[APP_KEY] = app
    await owner_app.bot_data["db"].set_setting(USERNAME_KEY, app.bot.username or "")
    logger.info("Contact bot running")
    return app.bot.username


async def stop(owner_app: Application) -> None:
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
