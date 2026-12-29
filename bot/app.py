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
    TelegramConflictError,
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


# The kinds of message Telegram writes itself: a join, a pin, a changed title. Anything else a person wrote or
# sent, a kind this aiogram does not know included: better an odd line in the inbox than a visitor nobody heard.
_SERVICE = frozenset("""
    boost_added channel_chat_created chat_background_set chat_owner_changed chat_owner_left chat_shared
    checklist_tasks_added checklist_tasks_done community_chat_added community_chat_joined community_chat_removed
    connected_website delete_chat_photo direct_message_price_changed forum_topic_closed forum_topic_created
    forum_topic_edited forum_topic_reopened general_forum_topic_hidden general_forum_topic_unhidden gift
    gift_upgrade_sent giveaway_completed giveaway_created group_chat_created left_chat_member managed_bot_created
    message_auto_delete_timer_changed migrate_from_chat_id migrate_to_chat_id new_chat_members new_chat_photo
    new_chat_title paid_message_price_changed paid_messages_waived pinned_message poll_option_added
    poll_option_deleted proximity_alert_triggered refunded_payment suggested_post_approval_failed
    suggested_post_approved suggested_post_declined suggested_post_paid suggested_post_refunded
    supergroup_chat_created ton_wallet_transfer unique_gift user_shared users_shared video_chat_ended
    video_chat_participants_invited video_chat_scheduled video_chat_started web_app_data write_access_allowed
""".split())


class Stop(Exception):
    """This update is dealt with: no handler after this one sees it."""


async def take_webhook_off(bot: Bot) -> None:
    """A webhook left on the bot would keep every update from it; what was sent while the bot was down for a deploy is kept."""
    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except AiogramError as e:       # getUpdates says it stayed, and Polling tries again
        logger.warning("The webhook was not taken off: %s", type(e).__name__)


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
            if isinstance(e, TelegramConflictError) and "webhook" in e.message.lower():
                await take_webhook_off(bot)         # aiogram asks for updates again, never for this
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
        order)."""
        try:
            await take_webhook_off(self.bot)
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
    return message.content_type not in _SERVICE


def is_command(message: Message) -> bool:
    first = message.entities[0] if message.entities else None
    return first is not None and first.type == "bot_command" and first.offset == 0
