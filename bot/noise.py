"""🔕 How much the bot writes, and how much of it the owner needed.

An audit of two weeks (December 2026) found 76 messages, half of them about
the bot itself. So the bot counts its own noise: every message it sends by
itself (bot/notifier.py, the 📥 cards) is written down — which one, of which
check, when; not its words. The weekly summary says «Писал тебе 6 раз, ты
отреагировал на 4», and a check that got no reaction for a month is offered
for switching off, once.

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
from datetime import datetime, timedelta

from bot import monitors
from bot.callbacks import HOME_BELOW, MONITORS, MUTE
from bot.config import Config
from bot.db import Database, parse_utc, utc_stamp, utcnow
from bot.i18n import plural, t

logger = logging.getLogger(__name__)

# The kinds that are not a check of bot/monitors.
DIGEST, INBOX, REPORT = "digest", "inbox", "report"
GUARDS = frozenset({"profile", "mail", "leaks", "comments", "contact_bot"})
MONTH = timedelta(days=30)
AT_LEAST = 3          # one unanswered message says nothing about a check
OFFERED_KEY = "noise_offered"
OFFERED_AT_KEY = "noise_offered_at"
OFFER_EVERY = timedelta(days=7) - timedelta(hours=1)   # the report of the same hour a week later is not «too early»


async def sent(db: Database, message: object, kind: str | None) -> None:
    """A message went out. The count is never worth a message: what fails here is only logged."""
    try:
        await db.add_sent(message.message_id, kind or "")
    except (sqlite3.Error, AttributeError):
        logger.warning("A sent message was not counted", exc_info=True)


def is_reaction(button: str) -> bool:
    return button != HOME_BELOW and button.split(":")[0] != MUTE and not (
        button.startswith(f"{MONITORS}:") and button.endswith(":off"))


async def reacted(db: Database, message_id: int) -> None:
    try:
        await db.mark_reacted(message_id)
    except sqlite3.Error:
        logger.warning("A reaction was not counted", exc_info=True)


async def answered(db: Database, row: dict | None) -> None:
    """The owner answered a comment: the message that named it was of use. A reminder sent at once goes out a
    moment before reminded_at is written; one held for the morning, after it and inside the digest. A comment the
    scan of the past found was in no reminder: its reminded_at is before the bot saw it (db.add_awaiting)."""
    if row and row["reminded_at"]:
        try:
            at = parse_utc(row["reminded_at"])
            if row["seen_at"] and at < parse_utc(row["seen_at"]):
                return
            minute = timedelta(minutes=1)
            if not await db.mark_first_reacted("replies", at - 10 * minute, at + minute):
                await db.mark_first_reacted(DIGEST, at, utcnow() + minute)
        except sqlite3.Error:
            logger.warning("A reaction was not counted", exc_info=True)


async def week_line(db: Database, since: datetime, until: datetime) -> str:
    """'' for a week with no message, and for one the count does not cover whole."""
    if not await db.counted_from(since):
        return ""
    counts = (await db.sent_counts(since, until)).values()
    n, seen = sum(c[0] for c in counts), sum(c[1] for c in counts)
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
    if not await db.counted_from(now - MONTH):
        return []
    last = await db.get_setting(OFFERED_AT_KEY)
    if last and now - parse_utc(last) < OFFER_EVERY:
        return []
    skip = GUARDS | set(await _offered(db))
    found = []
    for kind, (n, seen) in (await db.sent_counts(now - MONTH, now + timedelta(minutes=1))).items():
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
