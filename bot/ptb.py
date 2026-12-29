"""The transport of botkit.delivery over python-telegram-bot: what each of
Telegram's answers means for a message. The twin of botkit.tg (aiogram)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import timedelta

import httpx
from botkit.delivery import Answer, Got
from telegram import Bot, InlineKeyboardMarkup, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut

logger = logging.getLogger(__name__)

PHOTO_TIMEOUT = 60    # seconds: a slow upload is waited for, not sent again
# About the chat, not about this form of the message: nothing will be taken there now.
_CLOSED = ("chat not found", "not enough rights", "have no rights", "chat_write_forbidden", "chat was deactivated")
# The request never left; every other broken connection may have lost only the answer.
_NEVER_LEFT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol, httpx.ProxyError)
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def keyboard(raw: str | None) -> InlineKeyboardMarkup | None:
    if not raw:
        return None
    try:
        return InlineKeyboardMarkup.de_json(json.loads(raw), None)
    except (ValueError, TypeError, KeyError, AttributeError):
        logger.error("A stored keyboard does not read — sending without it")
        return None


def answer_of(error: Exception) -> Answer:
    # The type and Telegram's own words only: a network error may carry the API address with the token.
    why = type(error).__name__
    match error:
        case RetryAfter():
            wait = error.retry_after
            return Answer(Got.LATER, wait=wait.total_seconds() if isinstance(wait, timedelta) else wait, why=why)
        case Forbidden():
            return Answer(Got.GONE, why=error.message)
        case BadRequest():          # a NetworkError too: asked about first
            gone = any(words in error.message.lower() for words in _CLOSED)
            return Answer(Got.GONE if gone else Got.REFUSED, why=error.message)
        case NetworkError():
            cause = error.__cause__
            lost = isinstance(error, TimedOut) if cause is None else isinstance(cause, httpx.TransportError)
            return Answer(Got.MAYBE if lost and not isinstance(cause, _NEVER_LEFT) else Got.LATER, why=why)
    return Answer(Got.LATER, why=why)


class PtbTransport:
    """bot() and chat() are read at every request."""

    def __init__(self, bot: Callable[[], Bot], chat: Callable[[], int | None]) -> None:
        self._bot, self._chat = bot, chat

    async def _ask(self, method: str, **values) -> Answer:
        try:
            sent = await getattr(self._bot(), method)(chat_id=self._chat(), **values)
        except Exception as e:
            return answer_of(e)
        return Answer(Got.DELIVERED, getattr(sent, "message_id", None))

    async def text(self, text: str, *, buttons: str | None, html: bool, silent: bool, preview: bool) -> Answer:
        return await self._ask("send_message", text=text, reply_markup=keyboard(buttons),
                               parse_mode=ParseMode.HTML if html else None, disable_notification=silent,
                               link_preview_options=None if preview else _NO_PREVIEW)

    async def photo(self, photo: bytes, caption: str, *, buttons: str | None, html: bool, silent: bool) -> Answer:
        return await self._ask("send_photo", photo=photo, caption=caption, reply_markup=keyboard(buttons),
                               parse_mode=ParseMode.HTML if html else None, disable_notification=silent,
                               read_timeout=PHOTO_TIMEOUT, write_timeout=PHOTO_TIMEOUT)

    async def edit(self, message_id: int, text: str, *, buttons: str | None, html: bool) -> Answer:
        answer = await self._ask("edit_message_text", message_id=message_id, text=text, reply_markup=keyboard(buttons),
                                 parse_mode=ParseMode.HTML if html else None, link_preview_options=_NO_PREVIEW)
        same = answer.got is Got.REFUSED and "not modified" in answer.why.lower()
        return Answer(Got.DELIVERED, message_id) if same else answer
