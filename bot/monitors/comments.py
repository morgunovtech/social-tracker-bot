"""Comments of the channel: content the whole group gets blocked for.

A channel's discussion group is where drug shops, porn bots and «double
your crypto» accounts land, and a single such comment left standing is a
reason for Telegram to block the group — the channel's owner finds out from
a subscriber, hours later. The bot is already an admin of the channel; made
an admin of the discussion group too, it sees every comment, asks the
classifier (bot/classifier.py) what it is, and sends the owner a card for
anything that is not plainly fine: what was written, by whom, why it was
flagged, and three buttons — delete, delete and ban, «all fine».

A card waits two minutes (WAIT): a group often has another antispam bot, and
a card about a comment that bot has just deleted is noise. Gone by then —
silence; still there, or Telegram did not say — the card (look_again).

Two kinds the owner can have deleted at once, without the wait and without a
card (both off by default): what endangers children — sexualization, recruiting
or luring teenagers — from a chosen confidence, whoever but an admin or a channel wrote it;
and fraud from FRAUD_FROM, only as the author's first message in the group.
They are counted in the weekly summary and listed on «🧹 Удалил сам»; a
deletion that failed is told at once. Nothing else is deleted without a tap, and
nobody is banned without one: the owner's taps are the labels (confirmed / false alarm) that the accuracy
table in 💬 Комментарии is built from. A category the group is blocked for
at high confidence rings (🔴); the rest is quiet (🟠) and waits for the
digest at night. Spam is reported quietly too.

Failures are «could not check», never «fine»: when the API is down the
owner hears once, and once more when it is back.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections import Counter, OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from weakref import WeakValueDictionary

import aiohttp
import anthropic
from aiogram import Bot
from aiogram.exceptions import (
    AiogramError,
    ClientDecodeError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import callbacks, classifier, drafts, humanize, monitors, notifier, promo
from bot.app import is_written
from bot.classifier import REFUSED, UNSURE, Sample, Verdict
from bot.config import Config
from bot.db import Database, parse_utc, utc_stamp, utcnow, version_stamp
from bot.i18n import t
from bot.monitors import CRITICAL, WARNING, clean, defang
from bot.notifier import Priority

logger = logging.getLogger(__name__)

MONITOR_ID = "comments"
# Callback data of the card buttons: cm:<action>:<review id>.
CALLBACK = callbacks.COMMENTS
# A 🔴 card (rings through quiet hours) needs a blocked-for category at least
# this sure; anything flagged below is a 🟠 card.
CRITICAL_CONFIDENCE = 70
# The discussion group is looked up through the channel; how long the answer is kept.
GROUP_TTL = timedelta(hours=6)
GROUP_RETRY = timedelta(minutes=30)      # when the lookup failed or there is no group
ADMINS_TTL = timedelta(minutes=30)
EXCERPT_LEN = 300
STORED_TEXT_LEN = 1000
# Consecutive classifier failures before the owner hears about it.
API_FAIL_AFTER = 3
API_FAIL_KEY = "comments_api_fails"
API_FAIL_SINCE_KEY = "comments_api_fail_since"
# Comments classified at once. Every message in the group is reviewed as a
# task of its own, so a spam wave of two hundred messages used to be two
# hundred parallel API calls with pictures; now three at a time, the rest wait.
CONCURRENCY = 3
# The day the owner was told the daily limit (daily_limit) is reached.
LIMIT_NOTIFIED_KEY = "comments_limit_notified"
# The limit chosen with the buttons on 💬 Комментарии; it beats COMMENTS_DAILY_LIMIT.
LIMIT_KEY = "comments_daily_limit"
LIMIT_CHOICES = (100, 300, 1000, 0)   # 0 — no limit
# How long a flagged comment waits for its card: another bot of the group may delete it first.
WAIT = timedelta(minutes=2)
# So long the bot notes who writes in a group before it takes anyone for a newcomer.
NEWCOMERS_AFTER = timedelta(days=30)
WATCHED = "comments_watched"        # {"chat", "since", "last", "asked"}: the bot has seen this group without a break from … to …
WATCH_NOTED = timedelta(hours=1)    # how often that is checked and written
WATCH_BREAK = timedelta(days=1)     # not seen for longer: who wrote meanwhile is not known, the month starts anew
LOOKS_AT_ONCE = 30      # comments asked about in one run of look_again: it runs twice a minute
# From which confidence a comment that endangers children is removed without asking; 0 — never.
AUTO_CATEGORY = "csam"
AUTO_KEY = "comments_csam_auto"
AUTO_CHOICES = (0, 90, 85, 80)
# The same for fraud in the author's first message in the group.
FRAUD_CATEGORY = "fraud"
FRAUD_KEY = "comments_fraud_auto"
FRAUD_FROM = 80
FRAUD_CHOICES = (0, FRAUD_FROM)
# The owner or the bot has dealt with the comment: its edits are not looked at.
GONE = ("deleted", "banned", "banned_only")
# A removal that sent no card for this long was cut off (a restart, a crash): report_interrupted.
INTERRUPTED_AFTER = timedelta(minutes=5)
# Of how many edited comments the versions are remembered, and how many of each (Watch.versions).
VERSIONS_KEPT, VERSIONS_EACH = 500, 50
# Where Telegram takes reports of child abuse; the Bot API has no way to report a message.
ABUSE_EMAIL = "stopCA@telegram.org"

# Not a model answer: the model said ok, but the author's name is an advertisement over a stock phrase (bot/promo.py).
PROMO_NAME = "promo_name"
# Cards that say nothing about the model being right or wrong: they stay out of the accuracy.
UNRATED = (UNSURE, PROMO_NAME)

# Category → what the card and the table call it (Russian key, t() at render).
LABELS = {
    "drugs": "наркотики",
    "sexual": "порнография",
    "csam": "опасность для детей",
    "extremism": "экстремизм или терроризм",
    "fraud": "мошенничество",
    "spam": "спам или реклама",
    REFUSED: "модель отказалась оценивать",
    UNSURE: "не уверен, посмотри сам",
    PROMO_NAME: "похоже на рекламный аккаунт",
}
MEDIA_LABELS = {
    "photo": "📷 фото", "video": "🎬 видео", "animation": "🎬 GIF", "sticker": "🩵 стикер",
    "document": "📎 файл",
}
ATTACHMENTS = ("video", "animation", "sticker", "document")
# What the owner did, as the card shows it afterwards.
ACTIONS = {
    "deleted": "🗑 Удалено",
    "banned": "🔨 Удалено, автор забанен",
    "banned_only": "🔨 Автор забанен, но удаление сообщения не подтвердилось",
    "unbanned": "↩️ Бан снят, сообщение удалено",
}
# A removal the bot began by itself and does not know the end of.
UNFINISHED = "⚠️ Начал удалять, но не знаю, удалён ли комментарий. Проверь по ссылке."


@dataclass
class Watch:
    """The bot's view of the discussion group, kept in bot_data between updates."""

    client: anthropic.AsyncAnthropic | None = None
    client_key: str | None = None   # the key the client was made with: a new key from the chat makes a new one
    group_id: int | None = None
    group_title: str = ""
    group_username: str = ""
    channel_id: int | None = None   # the channel the group belongs to: its own voice is not reviewed
    group_checked_at: datetime | None = None
    group_source: str = ""          # the connection the group was looked up from (connection())
    admins: set[int] = field(default_factory=set)
    admins_at: datetime | None = None
    semaphore: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(CONCURRENCY))
    # The comment review and the unanswered list read the group side by side: one lookup, both wait for it.
    group_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    promo_lock: asyncio.Lock = field(default_factory=asyncio.Lock)   # two comments at once: one card per author
    # The versions of a comment that came, by message and second: Telegram's edit time has no finer step.
    versions: OrderedDict[tuple[int, int], list[tuple[datetime, str]]] = field(default_factory=OrderedDict)
    # The comments being looked at now, by how many versions: what is known of theirs is not forgotten.
    active: Counter[tuple[int, int]] = field(default_factory=Counter)
    replies_seen: str = ""          # the connection whose group the unanswered list heard from this run


@dataclass(frozen=True)
class Comment:
    """A comment as the review needs it, extracted from the Telegram message."""

    chat_id: int
    message_id: int
    user_id: int | None               # None for a comment written under a channel's name
    user_name: str
    text: str
    media: str
    forwarded: bool
    image_file_id: str | None
    edited_at: datetime | None = None   # Telegram's edit_date: when this version of the text was written
    sender_chat_id: int | None = None   # the channel that wrote it, when a channel did
    sticker_set: str = ""               # the name of the sticker's set: what a report needs once the message is gone
    answers_to: str = ""                # the text of the post or message it replies to, mentions masked


def _edited_at(message: Message) -> datetime | None:
    """aiogram gives the time of an edit as Telegram's number of seconds."""
    return datetime.fromtimestamp(message.edit_date, UTC) if message.edit_date is not None else None


def arrived(watch: Watch, message: Message) -> datetime | None:
    """Note this version of the message, before anything is awaited, and give it a time of its own: a second
    text of the same second is a millisecond later. The last text again (Telegram re-delivered it) keeps its
    time; an older text again is a new version: the author put it back. None — a message not edited, or Telegram did not say when."""
    at = _edited_at(message)
    if at is None:
        return None
    media = message.photo[-1] if message.photo else next(
        (m for kind in ATTACHMENTS if (m := getattr(message, kind, None)) is not None), None)
    media_id = getattr(media, "file_unique_id", "")
    text = hashlib.sha256(f"{message.text or message.caption or ''}\0{media_id}".encode()).hexdigest()
    key = (message.chat.id, message.message_id)
    known = watch.versions.setdefault(key, [])
    watch.versions.move_to_end(key)
    spare = len(watch.versions) - VERSIONS_KEPT
    if spare > 0:   # never of a comment being looked at: its older version would pass for the last one
        for old in [k for k in watch.versions if k != key and not watch.active[k]][:spare]:
            del watch.versions[old]
    same_second = [version for version in known if version[0].replace(microsecond=0) == at.replace(microsecond=0)]
    moment = at.replace(microsecond=0)
    if same_second:
        last, digest = same_second[-1]
        if digest == text:
            return last
        moment = last + timedelta(milliseconds=1)
    known.append((moment, text))
    del known[:-VERSIONS_EACH]
    return moment


def _outdated(watch: Watch, comment: Comment) -> bool:
    """Has a newer version of this comment come already, judged or still with the model?"""
    known = watch.versions.get((comment.chat_id, comment.message_id), ())
    return any(comment.edited_at is None or moment > comment.edited_at for moment, _ in known)


# ── The group and its admins ────────────────────────────────────────────────

async def group_id(bot: Bot, config: Config, watch: Watch) -> int | None:
    """The discussion group: COMMENTS_CHAT_ID, or the channel's linked group.
    Looked up at most once per GROUP_TTL; None when there is none. A second
    caller during a lookup waits for its answer instead of a cached None."""
    async with watch.group_lock:
        return await _group_id(bot, config, watch)


def connection(config: Config) -> str:
    """The connection a discussion group is looked up from: the group set by hand, or the channel."""
    return str(config.comments_chat_id or config.telegram_channel_id or "")


async def _group_id(bot: Bot, config: Config, watch: Watch) -> int | None:
    now = utcnow()
    source = connection(config)
    # The cache belongs to the connection it was looked up for: another channel is looked up at once.
    if watch.group_checked_at is not None and watch.group_source == source:
        ttl = GROUP_TTL if watch.group_id is not None else GROUP_RETRY
        if now - watch.group_checked_at < ttl:
            return watch.group_id
    if watch.group_source != source:
        watch.group_id, watch.group_source = None, source
        watch.admins, watch.admins_at = set(), None
    watch.group_checked_at = now
    try:
        if config.comments_chat_id is not None:
            found: int | None = config.comments_chat_id
        else:
            channel = await bot.get_chat(chat_id=config.telegram_channel_id)
            found = channel.linked_chat_id
        if found is not None:
            group = await bot.get_chat(chat_id=found)
            watch.group_title = group.title or ""
            watch.group_username = group.username or ""
            watch.channel_id = getattr(group, "linked_chat_id", None)
    except AiogramError:
        logger.warning("Discussion group lookup failed", exc_info=True)
        return watch.group_id
    if found != watch.group_id:
        logger.info("Discussion group: %s", found)
        watch.admins, watch.admins_at = set(), None
    watch.group_id = found
    return found


async def admin_ids(bot: Bot, watch: Watch) -> set[int]:
    """Admins of the group, refreshed every ADMINS_TTL: their comments are never reviewed."""
    now = utcnow()
    if watch.admins_at is not None and now - watch.admins_at < ADMINS_TTL:
        return watch.admins
    group = watch.group_id
    try:
        members = await bot.get_chat_administrators(chat_id=group)
    except AiogramError:
        logger.warning("Group admin list fetch failed", exc_info=True)
        return watch.admins
    found = {m.user.id for m in members}
    # The answer belongs to the group it was asked for: one that came back after the
    # owner connected another channel answers its caller but never fills the new group's cache.
    if watch.group_id == group:
        watch.admins, watch.admins_at = found, now
    return found


async def _is_admin(bot: Bot, chat_id: int, user_id: int) -> bool | None:
    """Whether they are an admin right now, asked past the cache: what decides a
    deletion may not rest on a list that is half an hour old. None — Telegram did not say."""
    try:
        members = await bot.get_chat_administrators(chat_id=chat_id)
    except AiogramError:
        logger.warning("Group admin list fetch failed", exc_info=True)
        return None
    return user_id in {m.user.id for m in members}


# ── From a Telegram message to a sample ─────────────────────────────────────

def _author(message: Message) -> str:
    user = message.from_user
    name = user.full_name or str(user.id)
    return f"{name} (@{user.username})" if user.username else name


def _chat_name(chat) -> str:
    name = chat.title or str(chat.id)
    return f"📣 {name} (@{chat.username})" if chat.username else f"📣 {name}"


def _answers_to(message: Message) -> str:
    """What the comment replies to, for the model: the text alone, without who wrote it."""
    parent = message.reply_to_message
    if parent is None:
        return ""
    return drafts._masked(getattr(parent, "text", None) or getattr(parent, "caption", None) or "")


def extract(message: Message, channel_id: int | None = None) -> Comment | None:
    """The parts of a group message the review needs; None for a message that
    is not a comment to review: the channel's own posts and its owner speaking
    as the channel (channel_id — the group's linked channel), anonymous admins,
    other bots, service messages, voice notes and the like. A comment written
    under another channel's name — the usual face of a spam network — is a
    comment with that channel as its author (banned with ban_chat_sender_chat)."""
    if message.is_automatic_forward:
        return None
    sender = message.sender_chat
    if sender is not None:
        if sender.id == message.chat.id or (channel_id is not None and sender.id == channel_id):
            return None
        user_id, sender_chat_id, name = None, sender.id, _chat_name(sender)
    else:
        user = message.from_user
        if user is None or user.is_bot:
            return None
        user_id, sender_chat_id, name = user.id, None, _author(message)
    text = message.text or message.caption or ""
    media, file_id, sticker_set = "", None, ""
    if message.photo:
        media = "photo"
        # The largest size the API accepts; sizes come smallest first.
        fitting = [p for p in message.photo if (p.file_size or 0) <= classifier.IMAGE_MAX_BYTES]
        file_id = (fitting[-1] if fitting else message.photo[0]).file_id
    else:
        for kind in ATTACHMENTS:
            attachment = getattr(message, kind, None)
            if attachment is not None:
                media = kind
                thumbnail = getattr(attachment, "thumbnail", None)
                file_id = thumbnail.file_id if thumbnail is not None else None
                if kind == "sticker":
                    sticker_set = getattr(attachment, "set_name", None) or ""
                break
    if not text and not media:
        return None
    return Comment(
        chat_id=message.chat.id,
        message_id=message.message_id,
        user_id=user_id,
        user_name=name,
        text=text,
        media=media,
        forwarded=message.forward_origin is not None,
        image_file_id=file_id,
        edited_at=_edited_at(message),
        sender_chat_id=sender_chat_id,
        sticker_set=sticker_set,
        answers_to=_answers_to(message),
    )


async def fetch_image(bot: Bot, file_id: str) -> bytes | None:
    try:
        file = await bot.get_file(file_id)
        if file.file_size and file.file_size > classifier.IMAGE_MAX_BYTES:
            return None
        return (await bot.download_file(file.file_path)).read()
    except (AiogramError, aiohttp.ClientError, TimeoutError):      # the file itself comes past aiogram's own errors
        logger.warning("Comment attachment download failed", exc_info=True)
        return None


def message_link(chat_id: int, message_id: int, username: str = "") -> str:
    if username:
        return f"https://t.me/{username}/{message_id}"
    # A supergroup id is -100<internal id>; t.me/c/ links use the internal id.
    internal = str(chat_id)
    internal = internal[4:] if internal.startswith("-100") else internal.lstrip("-")
    return f"https://t.me/c/{internal}/{message_id}"


# ── The card ────────────────────────────────────────────────────────────────

def excerpt(text: str) -> str:
    text = " ".join(text.split())
    if len(text) > EXCERPT_LEN:
        text = text[: EXCERPT_LEN - 1] + "…"
    return defang(text)


def _buttons(review: dict) -> InlineKeyboardMarkup | None:
    rid = review["id"]
    if review["label"] == "false_positive":
        return None
    if review["action"] == "":
        return InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=t("🗑 Удалить"), callback_data=f"{CALLBACK}:del:{rid}"),
                InlineKeyboardButton(text=t("🔨 Удалить и забанить"), callback_data=f"{CALLBACK}:ban:{rid}"),
            ],
            [InlineKeyboardButton(text=t("✅ Всё в порядке"), callback_data=f"{CALLBACK}:ok:{rid}")],
        ])
    banned = review["action"] in ("banned", "banned_only")
    rows = []
    if review["action"] == "banned_only":
        rows.append([InlineKeyboardButton(text=t("🗑 Удалить"), callback_data=f"{CALLBACK}:del:{rid}")])
    elif not banned:   # deleted or unbanned: the author can still be banned
        rows.append([InlineKeyboardButton(text=t("🔨 Забанить автора"), callback_data=f"{CALLBACK}:ban:{rid}")])
    if review.get("auto") and not review["label"]:   # done by the bot itself: was the model right?
        rows.append([
            InlineKeyboardButton(text=t("✅ Верно"), callback_data=f"{CALLBACK}:yes:{rid}"),
            InlineKeyboardButton(text=t("↩️ Ошибка, разбанить"), callback_data=f"{CALLBACK}:unban:{rid}") if banned
            else InlineKeyboardButton(text=t("❌ Ошибка"), callback_data=f"{CALLBACK}:ok:{rid}"),
        ])
    elif banned:
        rows.append([InlineKeyboardButton(text=t("↩️ Разбанить"), callback_data=f"{CALLBACK}:unban:{rid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def card(
    review: dict, channel_title: str = "", first_message: bool = False, problem: str | None = None,
) -> tuple[str, InlineKeyboardMarkup | None]:
    """The owner's card for a flagged comment, plain text: headline, who and
    where, the text, why, what it means, the link; then its buttons. problem —
    the line about what kept the bot from removing the comment by itself."""
    category, confidence = review["category"], review["confidence"]
    uncertain = not review["action"] and problem is None and bool(
        review.get("auto") or review.get("unreported_since") or review.get("unsure_gone"))
    dangerous = category in classifier.DANGEROUS
    icon = CRITICAL if dangerous and confidence >= CRITICAL_CONFIDENCE else WARNING
    label = t(LABELS.get(category, category))
    if category == REFUSED or category in UNRATED:   # the number of an unsure ok says how harmless it is: misleading in a headline
        head = t("{icon} Комментарии: {label}").format(icon=icon, label=label)
    else:
        head = t("{icon} Комментарии: {label} — уверенность {confidence}%").format(
            icon=icon, label=label, confidence=confidence
        )
    who = [clean(channel_title), defang(review["user_name"])]   # a display name can be a link too
    if first_message:
        who.append(t("первое сообщение в группе"))
    if review.get("edited_at"):
        who.append(t("✏️ отредактирован после публикации"))
    if review["media"]:
        who.append(t(MEDIA_LABELS.get(review["media"], review["media"])))
    lines = [head, " · ".join(part for part in who if part)]
    if review["text"]:
        lines.append(f"«{excerpt(review['text'])}»")
    if review["reason"]:
        lines.append(t("Почему: {reason}").format(reason=defang(review["reason"])))
    if category == REFUSED:
        lines.append(t("Модель не стала оценивать это сообщение — обычно так бывает с самым тяжёлым контентом. Посмотри сам."))
    elif category == UNSURE:
        lines.append(t("Похоже на обычный комментарий, но уверенности мало. Удалить или забанить можно кнопкой."))
    elif category == PROMO_NAME:
        lines.append(t("Комментарий безобидный, но дежурный, а в имени автора реклама: так боты зовут в свой профиль. "
                       "Удалить или забанить можно кнопкой."))
    elif review.get("auto") and review["action"] == "banned_only":
        # Recorded by 1.42.0–1.43.0, which banned by themselves too.
        lines.append(t("Забанил автора сразу, без вопросов: так включено на экране 🛡 Проверка на опасные."))
    elif uncertain:
        lines.append(t(UNFINISHED))
    elif review.get("auto"):
        lines.append(t("Убрал сразу, без вопросов: так включено на экране 🛡 Проверка на опасные."))
        if review["action"] == "deleted" and review["label"] != "false_positive":   # the button is there
            lines.append(t("Автора сам не баню — это кнопкой ниже."))
    elif dangerous:
        lines.append(t("За такой контент Telegram блокирует всю группу. Я только сообщаю — удалить или забанить можно кнопкой."))
    else:
        lines.append(t("Группе это не грозит, но и не нужно. Удалить или забанить можно кнопкой."))
    if uncertain and (category == REFUSED or category in UNRATED):
        lines.append(t(UNFINISHED))
    if problem:
        lines.append(problem)
    if review["action"]:
        lines.append(t(ACTIONS[review["action"]]))
    if review["label"] == "false_positive":
        lines.append(t("✅ Отмечено: ложная тревога — учту в статистике"))
    if category == AUTO_CATEGORY and review["label"] != "false_positive":
        lines.append(t("Пожаловаться в Telegram бот не может. Напиши на {email}: id автора {author}, группа, ссылка на "
                       "сообщение.").format(email=ABUSE_EMAIL, author=review.get("sender_chat_id") or review.get("user_id")))
    if review["link"]:
        lines.append(review["link"])
    return "\n".join(lines), _buttons(review)


# ── The review ──────────────────────────────────────────────────────────────

async def _api_failed(bot: Bot, config: Config, db: Database, error: Exception) -> None:
    # One write, not read-then-write: two comments failing side by side are two
    # failures, and the alert below goes out at the third exactly once.
    fails = await db.bump_setting(API_FAIL_KEY)
    if fails == 1:
        await db.set_setting(API_FAIL_SINCE_KEY, utcnow().isoformat())
    if fails == API_FAIL_AFTER:
        await notifier.send(
            bot, config, db,
            humanize.alert(
                t("🟠 Комментарии: проверка не работает {n} раза подряд").format(n=fails), "comments_down",
                type(error).__name__, config.comments_model,
            ),
            Priority.NORMAL, actions=(callbacks.COMMENTS,), monitor=MONITOR_ID, opens="comments_api",
        )


async def _api_recovered(bot: Bot, config: Config, db: Database) -> None:
    """The check works again: after an alerted failure, one message with how
    long it did not, from the first failed check of the series."""
    fails = int(await db.get_setting(API_FAIL_KEY) or "0")
    if fails:
        await db.set_setting(API_FAIL_KEY, "0")
    if fails >= API_FAIL_AFTER:
        raw = await db.get_setting(API_FAIL_SINCE_KEY)
        try:
            since = parse_utc(raw) if raw else None
        except ValueError:
            since = None
        how_long = humanize.lasted(since, None, utcnow(), await notifier.owner_tz(db, config))
        await notifier.send(
            bot, config, db, humanize.recovery(t("✅ Комментарии: проверка снова работает"), how_long, "Не работала"),
            Priority.NORMAL, kind=MONITOR_ID, closes="comments_api",
        )


async def daily_limit(db: Database, config: Config) -> int:
    """Checks per UTC day: the buttons on 💬 Комментарии, else COMMENTS_DAILY_LIMIT; 0 — none."""
    raw = await db.get_setting(LIMIT_KEY)
    return int(raw) if raw and raw.isdigit() else config.comments_daily_limit


async def auto_threshold(db: Database) -> int:
    """The confidence from which a comment that endangers children is removed without asking; 0 — never."""
    raw = await db.get_setting(AUTO_KEY)
    return int(raw) if raw and raw.isdigit() and int(raw) in AUTO_CHOICES else 0


async def fraud_threshold(db: Database) -> int:
    """The same for fraud in an author's first message; 0 — never."""
    return FRAUD_FROM if await db.get_setting(FRAUD_KEY) == str(FRAUD_FROM) else 0


async def fraud_waits_until(db: Database, chat_id: int | None = None) -> datetime | None:
    """While the bot has noted who writes in the group for less than NEWCOMERS_AFTER
    without a break, a regular looks like a newcomer, and no fraud is deleted
    without asking: the moment that ends; None — it is over."""
    watched, now = _watched(await db.get_setting(WATCHED)), utcnow()
    if watched is None or now - watched[2] > WATCH_BREAK or chat_id not in (None, watched[0]):
        return now + NEWCOMERS_AFTER
    ready = watched[1] + NEWCOMERS_AFTER
    return ready if ready > now else None


def _kept(stored: str | None) -> dict:
    try:
        kept = json.loads(stored or "{}")
    except ValueError:
        return {}
    return kept if isinstance(kept, dict) else {}


def _watched(stored: str | None) -> tuple[int, datetime, datetime] | None:
    """The group, since when the bot has seen it and when it last did; None — not yet."""
    kept = _kept(stored)
    try:
        return kept["chat"], parse_utc(kept["since"]), parse_utc(kept["last"])
    except (ValueError, KeyError, TypeError):
        return None


async def note_watching(bot: Bot, config: Config, db: Database) -> None:
    """Once in WATCH_NOTED (the job runs twice a minute): does the bot see what is written in the group? Only
    an admin surely does: one that was removed, or lost its rights, hears nothing. What was before
    1.47.0 does not count: the authors of comments nobody checked were not kept."""
    stored, now = await db.get_setting(WATCHED), utcnow()
    kept = _kept(stored)
    try:
        if now - parse_utc(kept["asked"]) < WATCH_NOTED:
            return
    except (ValueError, KeyError, TypeError):
        pass
    kept["asked"] = utc_stamp(now)
    group = await group_id(bot, config, Watch())
    if group is not None and await _sees(bot, group):
        watched = _watched(stored)
        if watched is None or watched[0] != group or now - watched[2] > WATCH_BREAK:
            kept["since"] = utc_stamp(now)
        kept.update(chat=group, last=utc_stamp(now))
        await _note_admins(bot, db, group)
    await db.set_setting(WATCHED, json.dumps(kept))


async def _note_admins(bot: Bot, db: Database, chat_id: int) -> None:
    """An admin may write as the group itself, and nothing tells who it was: all of them are known by the list,
    so that one whose rights are taken away is no newcomer."""
    try:
        for member in await bot.get_chat_administrators(chat_id=chat_id):
            await db.note_author(chat_id, member.user.id, 0)
    except AiogramError as e:
        logger.warning("The admins of the group are not known: %s", type(e).__name__)


async def _sees(bot: Bot, chat_id: int) -> bool:
    try:
        return (await bot.get_chat_member(chat_id=chat_id, user_id=bot.id)).status == "administrator"
    except AiogramError as e:
        logger.warning("Not known whether the bot sees the group: %s", type(e).__name__)
        return False


async def _clear_danger(db: Database, comment: Comment, verdict: Verdict, first_message: bool) -> bool:
    """Is it what the owner lets the bot delete without asking? Fraud written
    under a channel's name never is: Telegram does not say who is behind it."""
    if verdict.category == AUTO_CATEGORY:
        threshold = await auto_threshold(db)
    elif verdict.category == FRAUD_CATEGORY and first_message and comment.user_id is not None:
        threshold = 0 if await fraud_waits_until(db, comment.chat_id) else await fraud_threshold(db)
    else:
        return False
    return bool(threshold) and verdict.confidence >= threshold


async def over_daily_limit(bot: Bot, config: Config, db: Database) -> bool:
    """daily_limit classifications per UTC day, so a spam wave cannot run up
    an unbounded API bill; the owner hears once a day when it is reached and
    the rest of the day's comments go unchecked — said in as many words."""
    limit = await daily_limit(db, config)
    if not limit:
        return False
    day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    if await db.count_reviews_since(day) < limit:
        return False
    today = day.date().isoformat()
    if await db.get_setting(LIMIT_NOTIFIED_KEY) != today:
        await db.set_setting(LIMIT_NOTIFIED_KEY, today)
        await notifier.send(
            bot, config, db,
            humanize.alert(
                t("🟠 Комментарии: дневной лимит проверок ({limit}) исчерпан").format(limit=limit), "comments_limit",
                f"limit={limit}",
            ),
            Priority.NORMAL, actions=(callbacks.COMMENTS,), monitor=MONITOR_ID,
        )
    return True


def _client(config: Config, watch: Watch) -> anthropic.AsyncAnthropic:
    """One client per key: a key sent in the chat (or removed there) takes effect with the next comment."""
    if watch.client is None or watch.client_key != config.anthropic_api_key:
        watch.client = classifier.make_client(config.anthropic_api_key)
        watch.client_key = config.anthropic_api_key
    return watch.client


async def review(
    bot: Bot, config: Config, db: Database, watch: Watch, message: Message, edited: bool = False,
) -> int | None:
    """Look at one group message (_review), its versions remembered until that is over."""
    key = (message.chat.id, message.message_id)
    watch.active[key] += 1
    try:
        return await _review(bot, config, db, watch, message, edited)
    finally:
        watch.active[key] -= 1
        if not watch.active[key]:
            del watch.active[key]


async def _note_author(db: Database, message: Message) -> bool:
    """Remember who wrote, whatever it is; True — their first message. Joining, leaving and the like are not writing."""
    author = message.sender_chat or message.from_user
    if author is None or not is_written(message):
        return False
    return await db.note_author(message.chat.id, author.id, message.message_id)


async def _review(bot: Bot, config: Config, db: Database, watch: Watch, message: Message, edited: bool) -> int | None:
    """Look at one group message; returns the review id when it was flagged.

    Skips what is not a comment (see extract), a group other than the channel's
    own, and the group's admins. Every classified comment is recorded; only a
    flagged one becomes a card, WAIT later (look_again). edited — Telegram's edited_message: a comment
    that was fine when posted and is a drug shop after an edit is looked at
    again; one the owner already deleted or banned is not."""
    version = arrived(watch, message)
    if not await monitors.is_on(db, config, MONITOR_ID):
        return None
    group = await group_id(bot, config, watch)
    if group is None or message.chat.id != group:
        return None
    # Noted before anything can end the look: an admin, the author of a voice note and of a comment
    # nobody checked are no newcomers later.
    first_message = await _note_author(db, message)
    comment = extract(message, watch.channel_id)
    if comment is None:
        return None
    comment = replace(comment, edited_at=version)
    if comment.user_id is not None and (
        comment.user_id == config.admin_chat_id or comment.user_id in await admin_ids(bot, watch)
    ):
        return None
    before = await db.get_review_by_message(comment.chat_id, comment.message_id)
    if before is not None:
        if not edited or before["action"] in GONE:
            return None   # Telegram re-delivered the update, or the comment is gone
        if comment.edited_at is not None and before["edited_at"] == version_stamp(comment.edited_at):
            return None   # this very edit was looked at already: Telegram re-delivered it
    if await over_daily_limit(bot, config, db):
        return None

    async with watch.semaphore:
        image = await fetch_image(bot, comment.image_file_id) if comment.image_file_id else None
        sample = Sample(
            text=comment.text, channel_title=watch.group_title, first_message=first_message,
            forwarded=comment.forwarded, media=comment.media, image=image,
            answers_to=comment.answers_to,
        )
        try:
            verdict = await classifier.classify(
                _client(config, watch), config.comments_model, sample, config.lang,
                on_usage=lambda usage: db.add_api_usage(usage.model, usage.input_tokens, usage.output_tokens),
            )
        except (anthropic.APIError, ValueError, KeyError, TypeError) as e:
            logger.warning("Comment classification failed: %s", e)
            await _api_failed(bot, config, db, e)
            return None
    await _api_recovered(bot, config, db)
    # An edit is left to the model: a card of this kind is about who writes, and that was looked at the first time.
    if verdict.category == "ok" and not edited and promo.is_promo(comment.user_name, comment.text):
        async with watch.promo_lock:
            if not await db.promo_settled(comment.chat_id, comment.user_id, comment.sender_chat_id):
                verdict = Verdict(PROMO_NAME, 0, "")
            return await record_and_report(
                bot, config, db, watch, comment, verdict, first_message, before, edited)
    return await record_and_report(bot, config, db, watch, comment, verdict, first_message, before, edited)


async def record_and_report(
    bot: Bot, config: Config, db: Database, watch: Watch, comment: Comment, verdict: Verdict, first_message: bool,
    before: dict | None = None, edited: bool = False,
) -> int | None:
    """Store the verdict of a comment; delete a clear danger, and note when to
    look at any other again: that is when a flagged one gets its card. before — the
    stored review of an edited comment: a flagged edit replaces it and gets a
    card of its own; an edit the model calls fine, surely or not, leaves a flagged card as it
    was (the owner still decides on what was posted). edited — the comment
    was edited, whether or not it was looked at when it was posted.

    The card is kept when Telegram does not take it (a flood limit in a spam
    wave, a chat the owner has blocked for a while: notifier.send): the update
    is not sent again, so a lost card would be lost for good. One that nobody
    could keep is tried again from its row (look_at). A removal cut off
    before its card went out stays unreported, and report_interrupted sends the card."""
    # Only a card needs the text and the name; a comment the model called fine
    # keeps its author's id alone.
    text = comment.text or (f"t.me/addstickers/{comment.sticker_set}" if comment.sticker_set else "")
    stored_text = " ".join(text.split())[:STORED_TEXT_LEN] if verdict.flagged else ""
    stored_name = comment.user_name if verdict.flagged else ""
    problem, remove = None, await _clear_danger(db, comment, verdict, first_message)
    if remove and comment.user_id is None:
        # Written under a channel's name: Telegram does not say who is behind it, and it can be an admin.
        remove, problem = False, _not_removed(
            t("Комментарий от имени канала — не могу проверить, не админ ли его написал."))
    look_at = utcnow() + WAIT
    link = message_link(comment.chat_id, comment.message_id, watch.group_username)
    # An edit waits for the removal of its comment: what comes of it decides whether the row may be replaced. The
    # lock is held from the row to the end of the removal, so no other version slips in between.
    async with _at_work(comment.chat_id, comment.message_id):
        review_id = await db.add_review(
            comment.chat_id, comment.message_id, comment.user_id, stored_name, stored_text, comment.media,
            link, verdict.category, verdict.confidence, verdict.reason, sender_chat_id=comment.sender_chat_id,
            auto=remove, first_message=first_message, look_at=None if remove or problem else look_at,
        )
        if review_id is not None:
            if edited:
                # Posted before the bot looked: the card still says it was edited.
                await db.touch_review(review_id, comment.edited_at)
            if not verdict.flagged:
                return None
        else:
            # The row as it is now, not `before`: versions of one comment are classified side by side,
            # and the answers come in any order.
            now = await db.get_review_by_message(comment.chat_id, comment.message_id)
            if now is None or now["action"] in GONE:
                return None
            review_id, edited_at = now["id"], comment.edited_at
            order = _version_order(now, comment, edited)
            if order == 0:
                return None   # Telegram re-delivered it
            if order < 0:
                # What stands there now was looked at already: an older text deletes nothing. It is still
                # told when it was worse, as it would be had the answers come in order.
                if now["action"] or now["label"] or not _worse(verdict.category, now["category"]):
                    return None
                edited_at = parse_utc(now["edited_at"])
                if remove:
                    remove, problem = False, _not_removed(t("Автор уже изменил этот текст. Открой ссылку и посмотри, что там сейчас."))
            if verdict.flagged:
                # What stood there and was being removed is told first: the edit replaces the row, so
                # from here its card lives in the queue.
                await _report_removal(bot, config, db, review_id, watch.group_title, replaced=True)
            # An unsure ok never replaces a card about something worse that still waits for the owner:
            # that would erase what was posted.
            if not verdict.flagged or not await db.rereview(
                review_id, stored_name, stored_text, comment.media, verdict.category, verdict.confidence,
                verdict.reason, edited_at, keep_waiting=verdict.category == UNSURE, auto=remove,
                look_at=None if remove or problem else look_at,
            ):
                await db.touch_review(review_id, edited_at)
                return None
        if remove:
            await _remove_and_tell(bot, config, db, review_id, watch.group_title, first_message,
                                   outdated=lambda: _outdated(watch, comment))
            return review_id
    if problem:   # it should have been deleted and was not: told without the wait
        if not await _send_card(bot, config, db, await db.get_review(review_id), watch.group_title, first_message, problem):
            await db.review_look_later(review_id, look_at)
    return review_id


async def _send_card(bot: Bot, config: Config, db: Database, review: dict, title: str, first_message: bool,
                     problem: str | None = None) -> bool:
    """False: there is no owner yet, or nothing could keep the card."""
    text, markup = card(review, title, first_message, problem)
    return bool(await notifier.send(bot, config, db, text, notifier.priority_for(text), reply_markup=markup,
                                    no_preview=True, keep=True, monitor=MONITOR_ID))


async def still_there(bot: Bot, chat_id: int, message_id: int) -> bool | None:
    """Whether a comment is still in the group; None when Telegram did not say.

    The Bot API has no question for that and sends no update about a deletion.
    Asked instead: change the buttons of somebody else's message, which a bot
    never can. What Telegram refuses it with is the answer, and the message
    stays as it was."""
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=None)
    except TelegramBadRequest as e:
        reason = str(e).lower()
        if "message to edit not found" in reason:
            return False
        return True if "message can't be edited" in reason else None
    except AiogramError:
        return None
    return True


async def _look(bot: Bot, config: Config, db: Database, review_id: int, title: str = "") -> bool:
    """The comment WAIT later: gone — noted, nothing to say; still there or
    not known — the card of a flagged one. True when a card went out."""
    review = await db.get_review(review_id)
    if review is None:
        return False
    async with _at_work(review["chat_id"], review["message_id"]):
        review = await db.get_review(review_id)
        if review is None or not review["look_at"]:
            return False    # an edit was deleted at once meanwhile, or told about
        settled = bool(review["action"] or review["label"])
        there = None if settled else await still_there(bot, review["chat_id"], review["message_id"])
        flagged = there is not False and not settled and review["category"] != "ok"
        if flagged and not await _send_card(bot, config, db, review, title, bool(review["first_message"])):
            await db.review_look_later(review_id, utcnow() + WAIT)      # behind the others that are due
            return False
        await db.review_looked_at(review_id, gone=there is False)
        return flagged


async def look_again(bot: Bot, config: Config, db: Database) -> int:
    """The scheduler's job: every comment whose WAIT is over (a restart in
    between loses none: the time is in the row). The fine ones are asked about
    too: how many somebody else deleted although the model called them ok is
    what tells whether the group still needs its other bot. Returns the cards sent."""
    if await monitors.is_on(db, config, MONITOR_ID):
        await note_watching(bot, config, db)
    due = await db.reviews_to_look_at(utcnow(), LOOKS_AT_ONCE)
    title, count, broken = "", 0, None
    if any(review["category"] != "ok" for review in due):
        try:
            title = (await bot.get_chat(chat_id=due[0]["chat_id"])).title or ""
        except AiogramError:
            logger.warning("The group's title is not known", exc_info=True)
    for review in due:
        try:
            count += await _look(bot, config, db, review["id"], title)
        except Exception as e:
            logger.exception("Comment %s could not be looked at again", review["id"])
            broken = e
    if broken:
        raise broken             # after the others had their turn: start.watch_jobs tells the owner
    return count


def _version_order(now: dict, comment: Comment, edited: bool) -> int:
    """This version of the comment against the one stored: 1 — newer, 0 — the same one again, -1 — older."""
    stored = now["edited_at"] or ""
    if not edited:
        return -1 if stored else 0
    if comment.edited_at is None:
        return 1   # Telegram did not say when: taken as just now
    this = version_stamp(comment.edited_at)
    return (this > stored) - (this < stored)


def _worse(category: str, than: str) -> bool:
    harmless = ("ok", UNSURE, PROMO_NAME)
    return (category not in harmless and than in harmless) or (category == AUTO_CATEGORY != than)


# One card per removal: the removal itself, the five-minute job and an edit can come to the same comment
# together. A lock for each comment: one that waited for the removal of another would not be stored yet, and a
# restart would lose it. A lock lives as long as somebody holds it or waits for it.
_LOCKS: WeakValueDictionary[tuple[int, int], asyncio.Lock] = WeakValueDictionary()


def _at_work(chat_id: int, message_id: int) -> asyncio.Lock:
    key = (chat_id, message_id)
    lock = _LOCKS.get(key)
    if lock is None:
        lock = _LOCKS[key] = asyncio.Lock()
    return lock


async def _remove_and_tell(bot: Bot, config: Config, db: Database, review_id: int, title: str,
                           first_message: bool, outdated: Callable[[], bool]) -> None:
    """Delete the comment of this row by itself. Done — no card: it is on «🧹 Удалил сам» and in the
    weekly summary; not done, or not known — the card. The caller holds the comment's lock."""
    problem = await _auto_remove(bot, db, await db.get_review(review_id), outdated)
    review = await db.get_review(review_id)
    if problem is None:
        await db.review_reported(review)
        return
    text, markup = card(review, title, first_message, problem)
    if await _deliver(bot, config, db, text, markup):
        await db.review_reported(review)


async def _deliver(bot: Bot, config: Config, db: Database, text: str, markup: InlineKeyboardMarkup | None) -> bool:
    """The card of a removal: it waits where nothing drops it. False — there is nobody to send it to."""
    return bool(await notifier.send(bot, config, db, text, notifier.priority_for(text), reply_markup=markup,
                                    no_preview=True, keep=True, kind=MONITOR_ID))


def _owed(review: dict | None, replaced: bool) -> bool:
    """Is there a removal to tell about that is not at work any more? replaced: an edit is about to take the
    row, and the comment's lock is held: a removal without its card was cut off, however fresh it is."""
    return bool(review and review["unreported_since"]) and not (
        not replaced and review["auto"] and parse_utc(review["unreported_since"]) >= utcnow() - INTERRUPTED_AFTER)


async def _report_removal(bot: Bot, config: Config, db: Database, review_id: int, title: str = "",
                          replaced: bool = False) -> bool:
    """The card of a removal the owner has not got, from the row; False when
    there was none to send. replaced: an edit is about to take the row (_owed).
    The caller holds the comment's lock."""
    review = await db.get_review(review_id)
    if not _owed(review, replaced):
        return False
    if review["action"] == "deleted" or review["gone_at"]:   # done, only the note about it was cut off
        await db.review_reported(review)
        return False
    if not review["action"]:
        # From here a later edit may replace it.
        # The time of the try when it was noted; one that was cut off left only the time of its row.
        tried = max(review["unsure_gone"], review["unreported_since"])
        await db.update_review(review_id, auto=False, unsure_gone=tried)
        review["auto"], review["unsure_gone"] = 0, tried
    text, markup = card(review, title)
    if not await _deliver(bot, config, db, text, markup):
        return False
    await db.review_reported(review)
    return True


async def report_interrupted(bot: Bot, config: Config, db: Database) -> int:
    """The cards of removals the owner has not got (a restart, a crash,
    Telegram did not take the card); how many went out. Nothing is deleted here: when it is not known
    whether the comment is gone, the card says so and the owner decides."""
    count = 0
    for review in await db.unreported_reviews(utcnow() - INTERRUPTED_AFTER):
        async with _at_work(review["chat_id"], review["message_id"]):
            count += await _report_removal(bot, config, db, review["id"])
    return count


# ── The buttons ─────────────────────────────────────────────────────────────

def _rights_note(error: AiogramError) -> str:
    reason = str(error).lower()
    # «message can't be deleted» is Telegram's answer to an admin without the right to delete.
    if any(s in reason for s in ("not enough rights", "have no rights", "message can't be deleted")) or isinstance(error, TelegramForbiddenError):
        return t("Нет прав: сделай бота админом группы с правом удалять сообщения и блокировать участников.")
    if "message to delete not found" in reason:
        return t("Сообщение уже удалено.")
    if "user is an administrator" in reason or "can't remove chat owner" in reason:
        return t("Автор — админ группы, его нельзя забанить.")
    if "participant_id_invalid" in reason or "user not found" in reason:
        return t("Telegram не нашёл этого пользователя.")
    return t("Telegram ответил ошибкой: {error}").format(error=type(error).__name__)


def _no_answer(error: AiogramError) -> bool:
    """A timeout, a broken connection or a gateway's page instead of an answer: Telegram may have done it all the same."""
    return isinstance(error, (TelegramNetworkError, TelegramServerError, ClientDecodeError))


async def _delete(bot: Bot, review: dict) -> tuple[str | None, bool]:
    """Delete the comment. The reason, None when it is gone (now or already);
    and whether that is known: without an answer the comment may be gone too."""
    problem, known, _ = await _try_delete(bot, review)
    return problem, known


async def _try_delete(bot: Bot, review: dict) -> tuple[str | None, bool, bool]:
    """_delete(), and whether somebody had deleted it before."""
    try:
        await bot.delete_message(chat_id=review["chat_id"], message_id=review["message_id"])
    except TelegramBadRequest as e:
        if "message to delete not found" in str(e).lower():
            return None, True, True
        return _rights_note(e), True, False
    except AiogramError as e:
        if _no_answer(e):
            return t("Telegram не ответил: не знаю, удалён ли комментарий. Открой ссылку или нажми 🗑."), False, False
        return _rights_note(e), True, False
    return None, True, False


async def _ban(bot: Bot, review: dict) -> str | None:
    """Ban the author; None when done, else the reason."""
    try:
        if review.get("sender_chat_id"):
            # Written under a channel's name: the channel is banned from the group.
            await bot.ban_chat_sender_chat(chat_id=review["chat_id"], sender_chat_id=review["sender_chat_id"])
        elif review["user_id"] is None:
            return t("Автор неизвестен")
        else:
            # Only the ban. revoke_messages (always True in a supergroup) is about what the banned
            # user still sees of the group, by the Bot API's text; it has no «delete all from this user».
            await bot.ban_chat_member(chat_id=review["chat_id"], user_id=review["user_id"])
    except AiogramError as e:
        return _rights_note(e)
    return None


def _not_removed(reason: str) -> str:
    return t("⚠️ Сам не удалил: {reason}").format(reason=reason)


async def _auto_remove(bot: Bot, db: Database, review: dict, outdated: Callable[[], bool]) -> str | None:
    """Delete the comment without asking; the card's line when it failed. The
    author is not banned: that stays the owner's tap. The label stays
    empty: whether the model was right is the owner's to say. The row is
    marked auto when stored, so that an edit classified meanwhile cannot
    replace it; the mark goes when nothing could be done, or somebody had
    deleted the comment first."""
    already = False
    # An admin's message is never touched. review() asked too, but its list may be old or missing.
    admin = await _is_admin(bot, review["chat_id"], review["user_id"])
    if admin is None:
        reason, known = t("Telegram не отдал список админов группы — вдруг автор один из них."), True
    elif admin:
        reason, known = t("Автор — админ группы, его комментарии я не трогаю."), True
    elif outdated():
        # Asked last, with nothing awaited before the deletion. Another text stands there now; its own check may
        # still fail (the daily limit, the API), so the card sends the owner to look.
        reason, known = t("Автор уже изменил этот текст. Открой ссылку и посмотри, что там сейчас."), True
    else:
        reason, known, already = await _try_delete(bot, review)
    if already:
        await db.review_looked_at(review["id"], gone=True)
    await db.update_review(review["id"], action="" if reason or already else "deleted", auto=not reason and not already,
                           unsure_gone=utc_stamp(utcnow()) if not known else None if reason else "")
    logger.info("Comment %s removed without asking: deleted=%s", review["id"], reason is None if known else "unknown")
    if reason is None:
        return None
    return _not_removed(reason) if known else f"⚠️ {reason}"


async def act(bot: Bot, db: Database, review_id: int, action: str) -> tuple[dict | None, str]:
    """A button press: del | ban | ok | unban | yes (the bot removed it by itself, rightly). Returns the review as it is now
    and a short note for the toast; the review is None when the id is unknown."""
    review = await db.get_review(review_id)
    if review is None:
        return None, t("Эта карточка устарела")
    if action == "ok":
        if review["category"] == PROMO_NAME:   # before the label: a comment that comes in between must find one or the other
            await db.set_promo_trusted(review["chat_id"], review["user_id"], review["sender_chat_id"], True)
        await db.update_review(review_id, label="false_positive")
        note = t("Отмечено как ложная тревога")
    elif action == "yes":
        await db.update_review(review_id, label="confirmed")
        note = t("Отмечено: верно")
    elif action == "del":
        problem, known = await _delete(bot, review)
        if problem:
            if not known:   # a refusal says nothing about how an earlier try ended
                await db.update_review(review_id, unsure_gone=utc_stamp(utcnow()))
            return await db.get_review(review_id), problem
        banned = review["action"] == "banned_only"
        await db.update_review(review_id, action="banned" if banned else "deleted", label="confirmed", unsure_gone="")
        note = t("Удалено")
    elif action == "ban":
        problem = await _ban(bot, review)
        if problem:
            return review, problem
        problem, known = (None, True) if review["action"] == "deleted" else await _delete(bot, review)
        await db.update_review(review_id, action="banned_only" if problem else "banned", label="confirmed",
                               unsure_gone=utc_stamp(utcnow()) if not known else None if problem else "")
        if problem:
            note = (t("Автор забанен, сообщение осталось. {reason}") if known
                    else t("Автор забанен. {reason}")).format(reason=problem)
        else:
            note = t("Удалено, автор забанен")
    elif action == "unban":
        try:
            if review.get("sender_chat_id"):
                await bot.unban_chat_sender_chat(chat_id=review["chat_id"], sender_chat_id=review["sender_chat_id"])
            else:
                await bot.unban_chat_member(chat_id=review["chat_id"], user_id=review["user_id"], only_if_banned=True)
        except AiogramError as e:
            return review, _rights_note(e)
        # Unbanning whom the bot banned by itself is the owner's word that the model was wrong.
        wrong = review.get("auto") and not review["label"]
        if review["action"] == "banned_only":   # the message is still there: back to a card nothing was done about
            await db.update_review(review_id, action="", label="false_positive" if wrong else None, auto=False)
        else:
            await db.update_review(review_id, action="unbanned", label="false_positive" if wrong else None)
        note = t("Бан снят")
    else:
        return review, t("Эта карточка устарела")
    if review["category"] == PROMO_NAME and action in ("del", "ban"):
        await db.set_promo_trusted(review["chat_id"], review["user_id"], review["sender_chat_id"], False)
    return await db.get_review(review_id), note
