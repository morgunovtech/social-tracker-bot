"""One bot as it runs: aiogram's Bot and Dispatcher, what its handlers share,
the work they leave in the background, and how its polling is doing. Both bots
of this process are one of these (bot/main.py, bot/inbox_bot.py)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, field

from aiogram import Bot, Dispatcher
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import (
    AiogramError,
    TelegramNotFound,
    TelegramUnauthorizedError,
)
from aiogram.methods import GetUpdates
from aiogram.types import Message
from aiogram.utils.token import TokenValidationError

logger = logging.getLogger(__name__)

# Telegram answers a revoked token with 401 and a mistyped one with 404; one of the wrong shape aiogram refuses itself.
TOKEN_REFUSED = (TelegramUnauthorizedError, TelegramNotFound, TokenValidationError)
DRAIN = 10      # seconds the running handlers and background work get when the bot stops


# What counts as writing without a word of text (a caption comes with one of them); the rest are service
# messages: a join, a pin, a changed title.
_WRITTEN = ("animation", "audio", "contact", "dice", "document", "game", "location", "paid_media", "photo", "poll",
            "sticker", "story", "venue", "video", "video_note", "voice")


class Stop(Exception):
    """This update is dealt with: no handler after this one sees it."""


class Polling(BaseRequestMiddleware):
    """What became of getUpdates. aiogram asks again for ever and tells nobody
    but its log; the health endpoint and the watch over the contact bot need
    to know."""

    def __init__(self) -> None:
        self.asked = False                      # from the first getUpdates until the bot stops
        self.failing = False                    # the last one failed
        self.error: Exception | None = None     # the last failure, over or not
        self.error_at = 0.0                     # time.monotonic()

    async def __call__(self, make_request, bot, method):
        if not isinstance(method, GetUpdates):
            return await make_request(bot, method)
        self.asked = True
        try:
            result = await make_request(bot, method)
        except asyncio.CancelledError:
            self.asked = False
            raise
        except Exception as e:
            # A second instance (a deploy overlaps for a few seconds) or no network: aiogram tries again.
            if not (self.failing and type(e) is type(self.error)):
                logger.warning("Polling: %s — trying again", type(e).__name__)
            self.failing, self.error, self.error_at = True, e, time.monotonic()
            raise
        if self.failing:
            logger.info("Polling works again")
        self.failing = False
        return result

    @property
    def alive(self) -> bool:
        """Not before the first question, not while stopping, and not with a
        token revoked while the bot runs: nothing will come any more."""
        return self.asked and not (self.failing and isinstance(self.error, TOKEN_REFUSED))


def _said_why(task: asyncio.Task) -> None:
    """Polling that ended by itself: whoever watches .running starts the bot again, the log says why."""
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("Polling ended: %s", type(error).__name__)


@dataclass
class App:
    bot: Bot
    dp: Dispatcher = field(default_factory=lambda: Dispatcher(disable_fsm=True))
    bot_data: dict = field(default_factory=dict)
    # What a dialog keeps between two messages of a person (bot/handlers.py).
    user_data: dict[int, dict] = field(default_factory=dict)
    polling: Polling = field(default_factory=Polling)
    on_error: Callable[[object, Exception], Awaitable[None]] | None = None      # (the update, the error)
    _work: set[asyncio.Task] = field(default_factory=set)
    _poll: asyncio.Task | None = None

    @classmethod
    def of(cls, token: str) -> App:
        """Raises TokenValidationError for a token of the wrong shape."""
        app = cls(Bot(token))
        app.bot.session.middleware(app.polling)
        # A failed getUpdates is said once, by Polling; a line for every update is noise.
        logging.getLogger("aiogram.dispatcher").setLevel(logging.CRITICAL)
        logging.getLogger("aiogram.event").setLevel(logging.WARNING)
        return app

    def spawn(self, coroutine: Coroutine, update: object = None) -> asyncio.Task:
        """Work that must not hold up the next update; its error is told as a handler's."""
        async def run() -> None:
            try:
                await coroutine
            except Exception as e:
                if self.on_error is None:
                    raise
                await self.on_error(update, e)

        task = asyncio.create_task(run())
        self._work.add(task)            # the loop itself keeps only a weak reference
        task.add_done_callback(self._work.discard)
        return task

    async def poll(self, allowed_updates: Sequence[str], *, at_once: int, signals: bool = False) -> None:
        """Until stopped; at_once updates are handled at a time (1 keeps their
        order). A webhook left on the bot would keep every update from it; what
        was sent while the bot was down for a deploy is kept."""
        try:
            try:
                await self.bot.delete_webhook(drop_pending_updates=False)
            except AiogramError as e:       # with a webhook left, getUpdates says so itself: a conflict
                logger.warning("The webhook was not taken off: %s", type(e).__name__)
            await self.dp.start_polling(self.bot, allowed_updates=list(allowed_updates), handle_signals=signals,
                                        close_bot_session=False, tasks_concurrency_limit=at_once,
                                        tasks_shutdown_timeout=DRAIN)
        finally:
            self.polling.asked = False

    def start(self, allowed_updates: Sequence[str], *, at_once: int) -> None:
        """poll() beside what already runs in this loop, until close()."""
        self._poll = asyncio.create_task(self.poll(allowed_updates, at_once=at_once))
        self._poll.add_done_callback(_said_why)

    @property
    def running(self) -> bool:
        return self._poll is not None and not self._poll.done()

    async def drain(self) -> None:
        """The work in the background gets DRAIN seconds to finish."""
        if not self._work:
            return
        _, late = await asyncio.wait(self._work, timeout=DRAIN)
        for task in late:
            task.cancel()

    async def close(self) -> None:
        if self._poll is not None and not self._poll.done():
            try:
                await self.dp.stop_polling()
            except RuntimeError:            # it had no time to begin
                self._poll.cancel()
            await asyncio.wait({self._poll})
        await self.drain()
        await self.bot.session.close()


@dataclass
class Context:
    """What a handler gets besides the message or the press."""
    app: App
    user_data: dict = field(default_factory=dict)
    error: Exception | None = None      # for an error handler

    @property
    def bot(self) -> Bot:
        return self.app.bot

    @property
    def bot_data(self) -> dict:
        return self.app.bot_data


def chat_of(update):
    """The chat an update happened in; None when it has none."""
    for name in ("message", "edited_message", "channel_post", "my_chat_member", "chat_member", "message_reaction",
                 "message_reaction_count"):
        if (event := getattr(update, name, None)) is not None:
            return event.chat
    message = getattr(getattr(update, "callback_query", None), "message", None)
    return message.chat if message is not None else None


def user_of(update):
    """Who sent it; None for a channel."""
    for name in ("message", "edited_message", "callback_query", "my_chat_member", "chat_member"):
        if (event := getattr(update, name, None)) is not None:
            return event.from_user
    reaction = getattr(update, "message_reaction", None)
    return reaction.user if reaction is not None else None


def is_written(message: Message) -> bool:
    """A person wrote or sent it, whatever it is; joining, leaving and the like are not writing."""
    return bool(message.text) or any(getattr(message, kind, None) for kind in _WRITTEN)


def is_command(message: Message) -> bool:
    first = message.entities[0] if message.entities else None
    return first is not None and first.type == "bot_command" and first.offset == 0
