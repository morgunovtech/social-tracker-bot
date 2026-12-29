"""The one door every notification to the owner goes through.

Three priorities decide what happens with quiet hours and a mute («🔕 Помолчать…»); nothing
else in the codebase reasons about them:

    CRITICAL  rings; bypasses quiet hours and mute
    NORMAL    silent delivery (disable_notification); deferred to the queue
              during quiet hours or while muted, flushed later as one digest
    DIGEST    silent; deferred only by an explicit mute (the weekly report IS
              the digest, so it goes through quiet hours)

The icon in the first character of a line and the way the message arrives
agree (priority_for): 🔴 rings, everything else is silent — the one icon
dictionary is bot/monitors/__init__.py (LEVEL_ICONS). Which message gets
which priority:

    CRITICAL  🛡 profile alerts with a 🔴 line — «похоже на взлом»: a new
              admin or owner, a link in the description; a drop in videos
              or posts («это ты?»); or the profile stopped being
              readable (deleted, hidden, the bot lost its rights); security
              emails of a critical kind («похоже на взлом»: a changed or reset
              password, a changed email, phone or 2FA, a new token, key or app,
              a new owner of the site in Search Console — a new sign-in is 🟠,
              it is the owner nearly always); the mail worker silent for ~30 min; a
              comment the group is blocked for, at ≥ 70 % confidence; and the
              ✅ after a 🔴 outage — the profile readable again, the mail
              worker back (BOT_PRINCIPLES §1: a recovery after a real fall rings).
    NORMAL    🛡 profile alerts with only 🟠 lines (a new title, description
              or avatar, an admin removed); ✅ after a 🟠 one; 🟠 security
              emails (a login code, a generic alert), ℹ️ unrecognised mail
              and Gmail's forwarding confirmation; collection alerts —
              🟠 follower drop, 🟠 bot inflow, 🎯 milestone, 🟠 expired cookie,
              rejected or missing token, an Instagram token that expires
              within a week, 🟠 failure streak and its end;
              🟠 a deploy that failed; 🟠 a profile link that does not open
              and its ✅; 🟠 a day of outgoing deliveries that
              did not land (the site, TofsDevOps, the watchdog) and its ✅.
    DIGEST    the weekly report, the «без изменений» one-liner,
              ℹ️ profile links that go through a redirect or a technical host,
              the weekly OSV / Dependabot notice.

Replies to the owner's own actions (a tap, a command, the error notice after
one) are not notifications: they answer right away, whatever the hour.

Every message that goes out is counted, with whether the owner reacted to it
(bot/noise.py): kind — the check it came from.

How a message travels is the same for both of the owner's bots and lives in
botkit.delivery (Courier): nothing is lost when Telegram is away — it waits
in the outbox and comes with «⏳ Задержалось с …»; what the silence held comes
as one numbered digest of headlines, 🔴 then 🟠 then the rest, with «ℹ️ N» for
item N whole; the end of a trouble that did not ring is written into the
message about it (opens, closes). Here is what is this bot's own: when to be
silent, what its buttons are (_Desk), and Telegram's side of it (botkit.tg).

send() never raises: its Outcome is true when the message is taken care of —
delivered, waiting here, or impossible to deliver and said so — and false when
there is nobody to write to; a caller marks «told» only on a true one.
flush_queue() and flush_outbox() run every minute from the scheduler, the
first also right after «🔔 Снова писать».

The card of a comment comes after the digest, whole, with its time above: its
buttons act on the text over them. Any other message with buttons is a line,
and «ℹ️ N» brings it whole with them. The backup and the note that takes the
old reply keyboard away are sent silently and never deferred: a digest cannot
hold them. A report held by a mute waits as text, without the chart; the
«🖼 График» button has it any time.

Action rows (`actions`, `monitor`): the screens an alert leads to, «🔕 Тихо
8 ч» under what may wait, «⚙️ Не присылать такие» under a 🟠 one, «🏠 Главная» last. They are
built by bot/callbacks.py; the digest gets one row for all its items, and «ℹ️ N»
brings back the item's own row, switch-off included.
"""

from __future__ import annotations

import html as html_lib
import logging
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import AiogramError
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, ReplyKeyboardRemove
from botkit.delivery import Answer, Brief, Courier, Desk, Got, Letter, Outcome, State
from botkit.delivery import details_tag as details_tag  # re-exported for «ℹ️ Подробнее» (bot/handlers.py)
from botkit.notify import Priority, held, in_hours
from botkit.notify import parse_duration as parse_duration  # re-exported for /mute and its tests
from botkit.notify import parse_hour_range as parse_quiet_hours
from botkit.text import TG_CAPTION_LIMIT as CAPTION_LIMIT
from botkit.text import TG_MESSAGE_LIMIT as TELEGRAM_LIMIT  # noqa: F401 — re-exported (bot/handlers.py)
from botkit.tg import AiogramTransport, keyboard

from bot import noise
from bot.callbacks import HOME_BELOW, actions_markup, as_json, more_button
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import t
from bot.letters import Letters
from bot.monitors import CRITICAL
from bot.reporter import stamp

logger = logging.getLogger(__name__)

QUIET_HOURS_KEY = "quiet_hours"      # "23-8" or absent = off
MUTE_UNTIL_KEY = "mute_until"        # ISO UTC deadline
CARDS = "comments"                   # the monitor whose cards come after the digest, whole
# What the screen offers is what a button may set.
QUIET_PRESETS = ("23-8", "0-9")
# A screen built of whole lines stops here: some room is left for what Telegram counts differently.
SAFE_LIMIT = TELEGRAM_LIMIT - 100


def priority_for(lines: list[str] | str) -> Priority:
    """The delivery class of an alert by its icons: a 🔴 line rings."""
    text = "\n".join(lines) if isinstance(lines, list) else lines
    for line in text.splitlines():
        if line.startswith(CRITICAL):
            return Priority.CRITICAL
    return Priority.NORMAL


# ── Quiet hours ───────────────────────────────────────────────────────────────

def quiet_hours_pretty(hours: tuple[int, int]) -> str:
    return f"{hours[0]:02d}:00–{hours[1]:02d}:00"


async def quiet_hours(db: Database) -> tuple[int, int] | None:
    return parse_quiet_hours(await db.get_setting(QUIET_HOURS_KEY))


async def set_quiet_hours(db: Database, raw: str | None) -> None:
    """raw: a preset such as '23-8', or None to switch quiet hours off."""
    await db.set_setting(QUIET_HOURS_KEY, raw if raw else "off")


async def owner_tz(db: Database, config: Config) -> ZoneInfo:
    """The owner's zone, for the times an alert names. The scheduler imports
    this module for sending, so the zone is read at call time."""
    from bot.scheduler import get_report_tz

    return await get_report_tz(db, config)


async def in_quiet_hours(db: Database, config: Config, now: datetime | None = None) -> bool:
    """True inside the configured quiet hours, told in the owner's zone."""
    hours = await quiet_hours(db)
    if hours is None:
        return False
    local = (now or utcnow()).astimezone(await owner_tz(db, config))
    return in_hours(hours, local.hour)


# ── Mute ──────────────────────────────────────────────────────────────────────

async def mute_until(db: Database) -> datetime | None:
    """Aware UTC deadline while muted, else None."""
    raw = await db.get_setting(MUTE_UNTIL_KEY)
    if not raw:
        return None
    try:
        deadline = parse_utc(raw)
    except ValueError:
        return None
    return deadline if deadline > utcnow() else None


async def set_mute(db: Database, duration: timedelta | None) -> datetime | None:
    """Mute for `duration` (None = unmute). Returns the deadline."""
    if duration is None:
        await db.set_setting(MUTE_UNTIL_KEY, "")
        return None
    deadline = utcnow() + duration
    await db.set_setting(MUTE_UNTIL_KEY, deadline.isoformat())
    return deadline


async def mute_until_local(db: Database, config: Config) -> str | None:
    """The mute deadline as the owner reads it: '08:00', or '25 ноя 08:00' when it is far."""
    deadline = await mute_until(db)
    if deadline is None:
        return None
    local = deadline.astimezone(await owner_tz(db, config))
    return stamp(local, local.date() if deadline - utcnow() < timedelta(hours=20) else None)


async def silence_status(db: Database, config: Config) -> str | None:
    """The line the home and settings screens show while something is held
    back: «🔕 Молчу до 08:00» for a mute, «🌙 Тихие часы до 08:00» otherwise."""
    until = await mute_until_local(db, config)
    if until:
        return t("🔕 Молчу до {until}").format(until=until)
    if await in_quiet_hours(db, config):
        hours = await quiet_hours(db)
        return t("🌙 Тихие часы до {end:02d}:00").format(end=hours[1])
    return None


def what_rings_through() -> str:
    """What passes quiet hours and a mute — exactly what send() lets through."""
    return t(
        "🔴 — похоже на взлом, смена пароля или почты, пропавший профиль, проверка писем молчит, "
        "опасный комментарий — придёт сразу, со звуком. Остальное, и новый вход в аккаунт тоже, подождёт "
        "и придёт одной сводкой."
    )


# ── Sending ───────────────────────────────────────────────────────────────────

async def deferred(db: Database, config: Config, priority: Priority) -> bool:
    """Would a message of this priority wait right now?"""
    if priority is Priority.CRITICAL:
        return False
    return held(priority, await mute_until(db) is not None, await in_quiet_hours(db, config))


class _Desk(Desk):
    """This bot's side of the delivery. bot and config: those of the last call."""

    bot: Bot
    config: Config

    def __init__(self, db: Database) -> None:
        self.db = db
        self.broke: Exception | None = None      # what the database refused last (flush_job)

    def ready(self) -> bool:
        return self.config.admin_chat_id is not None

    async def holds(self, priority: Priority) -> bool:
        try:
            return await deferred(self.db, self.config, priority)
        except sqlite3.Error as e:      # not known whether it is quiet now: a message at night is better than none
            self.store_failed(e)
            return False

    async def dress(self, letter: Letter) -> str:
        """A card's own buttons, or the action row (module docstring); «ℹ️
        Подробнее» after what to do and above «🏠 Главная»."""
        markup = keyboard(letter.buttons) or _action_row(letter.extra)
        if letter.more:
            rows = [list(row) for row in markup.inline_keyboard]
            home = [row for row in rows if row[0].callback_data == HOME_BELOW]
            rows = [row for row in rows if row not in home]
            markup = InlineKeyboardMarkup(inline_keyboard=[*rows, [more_button(letter.more)], *home])
        return as_json(markup)

    async def stamp(self, at: datetime) -> str:
        try:
            tz = await owner_tz(self.db, self.config)
        except sqlite3.Error as e:
            self.store_failed(e)
            return f"{stamp(at.astimezone(UTC), utcnow().date())} UTC"
        return stamp(at.astimezone(tz), utcnow().astimezone(tz).date())

    async def under_digest(self, letters: list[Letter]) -> str:
        """Every screen the lines lead to, «🔕» if any of them may wait; no
        switch-off, which belongs to a single message."""
        screens = dict.fromkeys(screen for x in letters for screen in x.extra.get("actions") or [])
        return as_json(actions_markup(screens, mute=any(x.extra.get("mute") for x in letters)))

    def apart(self, letter: Letter) -> bool:
        """Only the card of a comment: its buttons act on the text above them."""
        return bool(letter.buttons) and CARDS in letter.kinds

    def more_behind(self, letter: Letter) -> bool:
        return bool(letter.extra.get("monitor"))      # «⚙️ Не присылать такие», which the shared row leaves out

    def logged(self, letter: Letter) -> str:
        """Its check, not its words: a headline may carry an address or a stranger's name."""
        return ", ".join(letter.kinds) or "a message"

    def store_failed(self, error: Exception) -> None:
        logger.error("The database refused the delivery: %s", error)
        self.broke = error

    def take_broke(self) -> Exception | None:
        broke, self.broke = self.broke, None
        return broke


def _action_row(spec: dict) -> InlineKeyboardMarkup:
    return actions_markup(spec.get("actions") or (), mute=bool(spec.get("mute")), monitor=spec.get("monitor"),
                          mine=spec.get("mine"))


class _Chat(AiogramTransport):
    """A closed chat — the owner blocked the bot, or has not opened it yet — is taken for Telegram being
    away: the message waits in the outbox. Many are told once and marked at once (an expired token, a drop in
    followers, the card of a comment): no check would tell them again."""

    async def text(self, *args, **kwargs) -> Answer:
        answer = await super().text(*args, **kwargs)
        return replace(answer, got=Got.LATER) if answer.got is Got.GONE else answer


def _courier(bot: Bot, config: Config, db: Database) -> Courier:
    """One per database: it remembers what the database could not take."""
    courier = db.helpers.get("courier")
    if courier is None:
        desk = _Desk(db)
        courier = db.helpers["courier"] = Courier(
            _Chat(lambda: desk.bot, lambda: desk.config.admin_chat_id), Letters(db), desk,
            noise.counter(db, config), now=lambda: utcnow())
    courier.desk.bot, courier.desk.config = bot, config
    noise.counter(db, config)
    return courier


async def send(
    bot: Bot,
    config: Config,
    db: Database,
    text: str,
    priority: Priority = Priority.NORMAL,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    no_preview: bool = False,
    actions: Iterable[str] = (),
    monitor: str | None = None,
    keep: bool = False,
    asked: bool = False,
    html: bool = False,
    mine: int | None = None,
    kind: str | None = None,
    counts: bool = True,
    photo: bytes | None = None,
    opens: str | None = None,
    closes: str | None = None,
) -> Outcome:
    """Deliver now, silently unless CRITICAL, or keep it here until it can be
    delivered (module docstring). Before the first /start there is nobody to
    write to: a false Outcome, and nothing is queued.

    asked: the owner's own press asked for it («🧾 Итоги недели») — an answer,
    not a notification, so it never waits for quiet hours or /mute. html:
    the text is Telegram HTML (the weekly report); everything else is plain.
    keep: while it waits, it is never dropped to make room for newer ones.
    kind: what the message is counted as (bot/noise.py), its monitor unless said
    otherwise; counts=False — a planned report. photo: the text is its caption.
    opens: the key of the trouble this message is about; closes: of the one it ends.

    reply_markup is a keyboard of the message's own (a card); actions and
    monitor describe the action row and are ignored when a reply_markup is
    given: «🔕» under anything but the digest, «⚙️ Не присылать такие» under a
    🟠 one only; mine — the security sign «✅ Это я» labels (bot/hijack.py).

    A Brief that does not ring goes out short (BOT_PRINCIPLES §3): its
    headline and «Что делать», the whole behind «ℹ️ Подробнее»."""
    spec = {"actions": list(actions), "mute": priority is not Priority.DIGEST,
            "monitor": monitor if priority is Priority.NORMAL else None}
    if mine is not None:
        spec["mine"] = mine
    kind = kind or monitor
    letter = Letter(
        str(text), priority, buttons=as_json(reply_markup) if reply_markup else None, html=html,
        preview=not no_preview, short=text.short if isinstance(text, Brief) else None,
        kinds=(kind,) if kind else (), counts=counts, keep=keep, opens=opens, extra={} if reply_markup else spec)
    outcome = await _courier(bot, config, db).send(letter, photo=photo, closes=closes, asked=asked)
    if outcome.state is State.SENT and priority is Priority.DIGEST and counts and not asked:
        # botkit takes this class for planned reports, which here say so themselves (counts=False).
        await noise.said(db, outcome.message_id, letter)
    return outcome


async def flush_queue(bot: Bot, config: Config, db: Database) -> int:
    """What the silence held, once it is over; how many messages were delivered."""
    return await _courier(bot, config, db).flush_queue()


async def flush_outbox(bot: Bot, config: Config, db: Database) -> None:
    """What Telegram did not take, once it is back."""
    await _courier(bot, config, db).flush_outbox()


async def flush_job(flush: Callable, bot: Bot, config: Config, db: Database) -> None:
    """One of the two above, every minute. A database that refuses stops the queue behind the letter it
    refused, and nothing else shows it: raised here, for start.watch_jobs."""
    desk = _courier(bot, config, db).desk
    desk.take_broke()
    await flush(bot, config, db)
    broke = desk.take_broke()
    if broke is not None:
        raise broke


async def open_line(bot: Bot, config: Config, db: Database, row_id: int) -> bool | None:
    """«ℹ️ N» under a digest: the held message whole, below it, with its time
    and the buttons it would have had. None once its full text is gone
    (HELD_KEEP_DAYS after the digest); False — Telegram did not take it."""
    letter = await Letters(db).shelved(row_id)
    return await _courier(bot, config, db).open(letter) if letter else None


def fits_caption(html: str) -> bool:
    plain = html_lib.unescape(re.sub(r"<[^>]+>", "", html))
    return len(plain.encode("utf-16-le")) // 2 <= CAPTION_LIMIT


async def remove_keyboard(bot: Bot, config: Config, text: str) -> None:
    """A message that takes the old row of buttons from under the input field
    away (only a message can): silent, never deferred, and gone from the chat
    right after — the row does not come back with it. One Telegram did not
    delete stays as a note."""
    if config.admin_chat_id is None:
        return
    sent = await bot.send_message(chat_id=config.admin_chat_id, text=text, reply_markup=ReplyKeyboardRemove(),
                                  disable_notification=True)
    try:
        await bot.delete_message(chat_id=config.admin_chat_id, message_id=sent.message_id)
    except AiogramError:
        logger.info("The note that took the old keyboard away stays in the chat")


async def send_document(
    bot: Bot, config: Config, db: Database, document: bytes, filename: str, caption: str,
    priority: Priority = Priority.DIGEST,
) -> None:
    """A file: silent unless CRITICAL, never deferred."""
    if config.admin_chat_id is None:
        return
    await bot.send_document(
        chat_id=config.admin_chat_id, document=BufferedInputFile(document, filename), caption=caption,
        reply_markup=actions_markup(()),
        disable_notification=priority is not Priority.CRITICAL,
    )
