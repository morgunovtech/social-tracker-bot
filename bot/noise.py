"""🔕 How much the bot writes, and how much of it the owner needed.

An audit of two weeks (December 2026) found 76 messages, half of them about
the bot itself. So the bot counts its own noise: every message it sends by
itself (bot/notifier.py) is written down — which one, of which check, on which
day of the owner; not its words. The counting is the same for both of the
owner's bots (botkit.noise): a digest is one message, about every check that
has a line in it; a planned report, an answer to a press and a 📥 card, which
is somebody's words and not the bot's, are not counted. Neither is a note of
the digest class (a new platform for links, Sunday's list for the developer)
that did not go out at once: a mute held it, or Telegram was away. The weekly summary says «Писал
тебе 6 раз, ты отреагировал на 4», and a check that got no reaction for a month
is offered for switching off, once.

A reaction is a press of a button under the message or a reply to it, and for
the daily reminder also an answer to a comment it named. Not a reaction:
«🏠 Главная» (the way to the menu), «🔕 Помолчать» and «⚙️ Не присылать
такие» (they say the message was not needed). Telegram does not tell a bot
that a message was read or that a button with a link was pressed.

Never offered: the checks that guard the accounts, the group and the way
people reach the owner (GUARDS) — silence there is the good news.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date, datetime, timedelta

from botkit.delivery import Letter, StoreRefused
from botkit.noise import KEY as KEY  # re-exported
from botkit.noise import Noise

from bot import monitors
from bot.callbacks import DIGEST, HOME_BELOW, MONITORS, MUTE
from bot.config import Config
from bot.db import Database, parse_utc, utc_stamp, utcnow
from bot.i18n import plural, t
from bot.letters import Letters

logger = logging.getLogger(__name__)

REPLIES = "replies"
NO_CHECK = "-"        # a line of no check was pressed: a reaction to the message, to none of its checks
GUARDS = frozenset({"profile", "mail", "leaks", "comments", "contact_bot"})
MONTH = 30            # days
AT_LEAST = 3          # one unanswered message says nothing about a check
OFFERED_KEY = "noise_offered"
OFFERED_AT_KEY = "noise_offered_at"
OFFER_EVERY = timedelta(days=7) - timedelta(hours=1)   # the report of the same hour a week later is not «too early»


class Counter(Noise):
    """botkit's counter over this bot's database; the day is the owner's."""

    def __init__(self, db: Database) -> None:
        super().__init__(Letters(db), self._day)
        self.config: Config | None = None

    async def _day(self, at: datetime | None = None) -> date:
        at = at or utcnow()
        if self.config is None:
            return at.date()
        from bot.scheduler import get_report_tz  # the scheduler imports this module
        try:
            return at.astimezone(await get_report_tz(self._store.db, self.config)).date()
        except sqlite3.Error as e:
            raise StoreRefused(str(e)) from e

    async def first(self, kind: str, since: datetime) -> int | None:
        """The first message about this check on the owner's day of `since` or later."""
        day = (await self._day(since)).isoformat()
        return next((row[0] for on, rows in sorted((await self._read())["days"].items()) if on >= day
                     for row in rows if kind in row[1]), None)

    async def between(self, first: date, last: date) -> tuple[int, int] | None:
        """(messages, of them answered) on these days of the owner's; None when the count began on the first or later."""
        data = await self._read()
        if data["since"] and data["since"] >= first.isoformat():
            return None
        rows = [row for on, rows in data["days"].items() if first.isoformat() <= on <= last.isoformat() for row in rows]
        return len(rows), sum(bool(row[3]) for row in rows)


def counter(db: Database, config: Config | None = None) -> Counter:
    """One per database: its lock keeps two messages sent at once from losing a count."""
    found = db.helpers.get("counter")
    if found is None:
        found = db.helpers["counter"] = Counter(db)
    found.config = config or found.config
    return found


async def said(db: Database, message_id: int | None, letter: Letter) -> None:
    """A message went out. The count is never worth a message: what fails here is only logged."""
    try:
        await counter(db).said(message_id, letter.kinds, letter.asking)
    except StoreRefused:
        logger.warning("A sent message was not counted", exc_info=True)


def is_reaction(button: str) -> bool:
    return button != HOME_BELOW and button.split(":")[0] != MUTE and not (
        button.startswith(f"{MONITORS}:") and button.endswith(":off"))


async def pressed(db: Database, message_id: int, button: str = "") -> None:
    """The owner pressed this button under a message, or replied to it. «ℹ️ N»
    is about its own line of the digest, not about the others."""
    if button and not is_reaction(button):
        return
    action, _, row_id = button.partition(":")
    try:
        kind = None
        if action == DIGEST and row_id.isdigit():
            letter = await Letters(db).shelved(int(row_id))
            kind = letter.kinds[0] if letter and letter.kinds else NO_CHECK
        await counter(db).reacted(message_id, kind)
    except StoreRefused:
        logger.warning("A reaction was not counted", exc_info=True)


async def answered(db: Database, row: dict | None) -> None:
    """The owner answered a comment: the reminder that named it was of use. There is one a day, and one held
    for the morning goes out after reminded_at is written. A comment the scan of the past found was in no
    reminder: its reminded_at is before the bot saw it (db.add_awaiting).
    Not told apart: a reminder prepared late in the evening and held for the morning, from the one that came
    earlier that same day — the count knows days, not hours. The check gets its reaction either way."""
    if not row or not row["reminded_at"]:
        return
    at = parse_utc(row["reminded_at"])
    if row["seen_at"] and at < parse_utc(row["seen_at"]):
        return
    try:
        message_id = await counter(db).first(REPLIES, at)
        if message_id is not None:
            await counter(db).reacted(message_id, REPLIES)
    except StoreRefused:
        logger.warning("A reaction was not counted", exc_info=True)


async def week_line(db: Database, config: Config, week: tuple[date, date]) -> str:
    """The report's week, by its first and last day. '' for a week with no
    message, and for one the count does not cover whole."""
    n, seen = await counter(db, config).between(*week) or (0, 0)
    if not n:
        return ""
    return t("🔕 Писал тебе {n} {times}, ты отреагировал на {seen}").format(
        n=n, times=plural(n, "раз", "раза", "раз"), seen=seen)


async def _offered(db: Database) -> list[str]:
    try:
        return list(json.loads(await db.get_setting(OFFERED_KEY) or "[]"))
    except ValueError:
        return []


async def useless(db: Database, config: Config, now: datetime | None = None) -> list[tuple[str, int]]:
    """The checks to offer for switching off: (id, messages in the month), the noisiest first."""
    now = now or utcnow()
    count = counter(db, config)
    if (await count.lately(MONTH)).since:
        return []
    last = await db.get_setting(OFFERED_AT_KEY)
    if last and now - parse_utc(last) < OFFER_EVERY:
        return []
    skip = GUARDS | set(await _offered(db))
    found = []
    for kind, (n, seen) in (await count.by_kind(MONTH)).items():
        if kind in monitors.BY_ID and kind not in skip and n >= AT_LEAST and not seen \
                and await monitors.is_on(db, config, kind):
            found.append((kind, n))
    return sorted(found, key=lambda kv: (-kv[1], kv[0]))


def offer_line(found: list[tuple[str, int]]) -> str:
    """One check a week is enough; the next one waits for its turn."""
    if not found:
        return ""
    kind, n = found[0]
    return t("💡 «{check}»: {n} {messages} за месяц без твоей реакции. Выключить — 🩺 Проверки").format(
        check=t(monitors.BY_ID[kind].label), n=n, messages=plural(n, "сообщение", "сообщения", "сообщений"))


async def mark_offered(db: Database, found: list[tuple[str, int]]) -> None:
    if found:
        await db.set_setting(OFFERED_KEY, json.dumps([*await _offered(db), found[0][0]]))
        await db.set_setting(OFFERED_AT_KEY, utc_stamp(utcnow()))
