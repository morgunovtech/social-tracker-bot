"""The schema of the database, as numbered steps (botkit.schema): a step's
number is its place in STEPS and the value of PRAGMA user_version after it.
A released step never changes, and neither does a table's text here: a new
column or table is the next step. Tables and columns are only added, so the
previous version still works on a database a newer one has opened.

What has to be true at every start, whatever the version — closed comments
hold no text, retired settings are gone — is in Database.init(), not here.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import aiosqlite
from botkit import noise
from botkit.schema import add_columns

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS followers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    count INTEGER NOT NULL,
    source TEXT DEFAULT 'api',
    collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

CREATE_UNIQUE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_platform_date
ON followers (platform, DATE(collected_at));
"""

CREATE_SETTINGS = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Security log: profile changes and security emails. platform is a display
# name ("Google" for mail about a Google account); uid dedups re-deliveries
# and restores; detail is the line before translation, a JSON phrase
# (bot/humanize.py) — rows written by 1.5.0 and earlier hold finished
# text, which bot/security_log.py reads too.
CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS security_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    digest TEXT NOT NULL DEFAULT ''
);
"""

# Hijack signals (bot/hijack.py): one row per account-level sign an alert
# was sent for — a security mail, a profile check's changes, a change of the
# GitHub account read with the owner's token. account is the connector id
# (a Google mail is «youtube»), or the mail's network for an account without
# one; kind is the fact, the same for every source that reports it (a new
# key by mail and by the API is one «new_key»), so a fact told twice is not
# two signs. level is what the alert said: hijack (two signs within the
# window), ask (one strong sign: «это ты?») or warning (🟠). label is the
# owner's word from «✅ Это я» ('mine'), labeled_at when it was given;
# partners are the uids of the signs a hijack alert combined (a JSON list:
# uids, not ids, so a backup merged into another database keeps them right),
# labelled with it. shown — the alert carrying this row's «✅ Это я» went out:
# the false-alarm rate counts those. uid dedups a retried send.
CREATE_SIGNALS = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL UNIQUE,
    account TEXT NOT NULL,
    kind TEXT NOT NULL,
    strong INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT '',
    partners TEXT NOT NULL DEFAULT '[]',
    label TEXT NOT NULL DEFAULT '',
    shown INTEGER NOT NULL DEFAULT 0,
    labeled_at TIMESTAMP,
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# Notifications held back by quiet hours or a mute (bot/notifier.py), delivered
# as one digest of headlines when the silence ends. markup is the inline
# keyboard as JSON. shown_at is NULL while a row waits; once the digest with
# its headline went out, the full text stays for «ℹ️ N» under the digest
# until HELD_KEEP_DAYS have passed.
CREATE_PENDING = """
CREATE TABLE IF NOT EXISTS pending_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    markup TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    shown_at TIMESTAMP,
    keep INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT ''
);
"""

# What the bot wrote to the owner by itself until 1.48.0; the counter of both
# bots (botkit.noise) took it over in m02, prune() empties it.
CREATE_SENT = """
CREATE TABLE IF NOT EXISTS sent_messages (
    message_id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT '',
    sent_at TIMESTAMP NOT NULL,
    reacted_at TIMESTAMP
);
"""

# Comments as they came, for «✉️ Кто написал»: the quarter of an hour (every time zone's midnight
# falls on one) and the network of each, nothing that says which one it was — a closed comment keeps no time of its own (_CLEAR_REPLY).
CREATE_ARRIVALS = """
CREATE TABLE IF NOT EXISTS comment_arrivals (
    network TEXT NOT NULL,
    quarter TIMESTAMP NOT NULL,
    n INTEGER NOT NULL,
    PRIMARY KEY (network, quarter)
);
"""
# The same for 📥 Входящие: when each message of a conversation came. The conversation itself knows
# only when it began and when it last changed, whoever changed it.
CREATE_INBOX_ARRIVALS = """
CREATE TABLE IF NOT EXISTS inbox_arrivals (
    item_id INTEGER NOT NULL,
    at TIMESTAMP NOT NULL
);
"""

# Comments of the channel's discussion group that the classifier looked at
# (bot/monitors/comments.py): one row per message, the text excerpt kept only
# when the message was flagged. action is what the owner did from the card
# (deleted, banned, unbanned), label what they said about the verdict
# (confirmed, false_positive), auto that the bot removed it without asking — the numbers the accuracy table is made of.
# unreported_since: when the bot set out to remove it by itself, until the owner has got the card.
# A time of its own: reviewed_at moves with every edit.
# unsure_gone: when a deletion was given up of which nobody knows whether the comment is gone; empty — nothing of the kind.
CREATE_COMMENTS = """
CREATE TABLE IF NOT EXISTS comment_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    user_id INTEGER,
    sender_chat_id INTEGER,
    user_name TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    media TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    confidence INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    reviewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    acted_at TIMESTAMP,
    edited_at TIMESTAMP,
    auto INTEGER NOT NULL DEFAULT 0,
    unreported_since TIMESTAMP,
    unsure_gone TEXT NOT NULL DEFAULT '',
    first_message INTEGER NOT NULL DEFAULT 0,
    look_at TIMESTAMP,
    gone_at TIMESTAMP,
    arrived_at TIMESTAMP,
    UNIQUE (chat_id, message_id)
);
"""

# Life of the channel (bot/monitors/channel.py): every join and leave the
# Bot API reports to an admin bot, and every post with the reactions it
# gathered. One channel is tracked, so queries don't filter by chat_id; the
# column is kept so a changed TELEGRAM_CHANNEL_ID is still told apart.
CREATE_CHANNEL_EVENTS = """
CREATE TABLE IF NOT EXISTS channel_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    user_name TEXT NOT NULL DEFAULT '',
    via TEXT NOT NULL DEFAULT '',
    occurred_at TIMESTAMP NOT NULL,
    UNIQUE (chat_id, kind, user_id, occurred_at)
);
"""

# posted_at is NULL for a post from before the bot watched, known only by
# its reactions: it counts for reactions, not as a publication.
CREATE_CHANNEL_POSTS = """
CREATE TABLE IF NOT EXISTS channel_posts (
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    posted_at TIMESTAMP,
    reactions INTEGER NOT NULL DEFAULT 0,
    reactions_json TEXT NOT NULL DEFAULT '',
    reacted_at TIMESTAMP,
    PRIMARY KEY (chat_id, message_id)
);
"""

# What the comment check spent: per UTC day and model (a fallback may answer
# with another model), the calls and the tokens Anthropic bills for. No text,
# no author — the backup may carry it.
CREATE_API_USAGE = """
CREATE TABLE IF NOT EXISTS api_usage (
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    calls INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, model)
);
"""

# The whole text of a short 🟠 alert, behind its «ℹ️ Подробнее» (bot/notifier.py):
# the newest DETAILS_MAX rows.
CREATE_DETAILS = """
CREATE TABLE IF NOT EXISTS alert_details (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# Comments waiting for the owner's answer (bot/monitors/replies.py): one row
# per comment in every network. After closure only the identity, status and
# closure time remain, so a rescan cannot bring the comment back.
# Authors with an advertising name the owner called fine: ids only.
CREATE_PROMO_TRUSTED = """
CREATE TABLE IF NOT EXISTS promo_trusted (
    chat_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    PRIMARY KEY (chat_id, author_id)
);
"""

# Who has written in the discussion group: ids only, with the first message the bot saw and the day of the
# last one. The reviews cannot tell: the fine ones go after REVIEW_OK_KEEP_DAYS, and a comment nobody
# checked (the daily limit, a failed call) has none. Fraud is deleted without asking in a first message only.
CREATE_GROUP_AUTHORS = """
CREATE TABLE IF NOT EXISTS group_authors (
    chat_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    first_seen TIMESTAMP NOT NULL,
    last_seen TIMESTAMP NOT NULL,
    PRIMARY KEY (chat_id, author_id)
);
"""

CREATE_AWAITING = """
CREATE TABLE IF NOT EXISTS awaiting_replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    network TEXT NOT NULL,
    item_id TEXT NOT NULL,
    thread_id TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    context TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL,
    seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'waiting',
    resolved_at TIMESTAMP,
    reminded_at TIMESTAMP,
    UNIQUE(network, item_id)
);
"""

# 📥 Входящие (bot/inbox.py): one row per conversation a stranger opened with the
# contact bot, or per mail to the public address. The text is wiped once the
# item is closed and INBOX_KEEP_DAYS passed; the row goes after INBOX_DONE_KEEP_DAYS.
CREATE_INBOX = """
CREATE TABLE IF NOT EXISTS inbox_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    sender TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    urgent INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'waiting',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    asked_at TIMESTAMP NOT NULL,
    shown_at TIMESTAMP,
    reminded_at TIMESTAMP,
    resolved_at TIMESTAMP,
    card_id INTEGER,
    ref TEXT NOT NULL DEFAULT ''
);
"""

# Messages in the owner's chat that belong to an item: its card, a visitor's
# follow-up, the «✍️ Ответить» prompt, a draft. A reply to any of them goes to the visitor.
CREATE_INBOX_CARDS = """
CREATE TABLE IF NOT EXISTS inbox_cards (
    message_id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL
);
"""

# On a shared volume, 1.33.0 resumes only by changing the off marker to an
# empty JSON list. Honor that explicit action even if we upgrade again later.
# Deletion or any ordinary sample write must never lift the pause.
LEGACY_RESUME = """
CREATE TRIGGER IF NOT EXISTS reply_examples_legacy_resume
AFTER UPDATE OF value ON settings
WHEN OLD.key = 'replies_voice' AND OLD.value = 'off' AND NEW.value = '[]'
BEGIN
    DELETE FROM settings WHERE key = 'replies_voice_paused' AND value = 'off';
END
"""


_TABLES = (CREATE_TABLE, CREATE_UNIQUE_INDEX, CREATE_SETTINGS, CREATE_EVENTS,
           CREATE_SIGNALS, CREATE_PENDING, CREATE_SENT, CREATE_ARRIVALS,
           CREATE_COMMENTS, CREATE_CHANNEL_EVENTS, CREATE_CHANNEL_POSTS, CREATE_API_USAGE,
           CREATE_DETAILS, CREATE_PROMO_TRUSTED, CREATE_GROUP_AUTHORS, CREATE_AWAITING,
           CREATE_INBOX, CREATE_INBOX_ARRIVALS, CREATE_INBOX_CARDS)


async def m01_tables(db: aiosqlite.Connection) -> None:
    """Everything up to 1.47.0. Databases of those versions carry no number,
    so each statement is safe on any of them: what is there stays."""
    for table in _TABLES:
        await db.execute(table)
    await add_columns(db, "security_events", {"digest": "TEXT NOT NULL DEFAULT ''"})
    await add_columns(db, "pending_notifications", {
        "shown_at": "TIMESTAMP", "keep": "INTEGER NOT NULL DEFAULT 0", "kind": "TEXT NOT NULL DEFAULT ''"})
    new = await add_columns(db, "comment_reviews", {
        "edited_at": "TIMESTAMP", "sender_chat_id": "INTEGER", "auto": "INTEGER NOT NULL DEFAULT 0",
        "unsure_gone": "TEXT NOT NULL DEFAULT ''", "first_message": "INTEGER NOT NULL DEFAULT 0",
        "look_at": "TIMESTAMP", "gone_at": "TIMESTAMP", "arrived_at": "TIMESTAMP", "unreported_since": "TIMESTAMP"})
    if "unreported_since" in new:
        # A removal 1.42.0–1.43.0 began and never finished: no action recorded, no card sent.
        await db.execute("UPDATE comment_reviews SET unreported_since = reviewed_at WHERE auto = 1 AND action = ''")
    # Until 1.47.0 the reviews alone knew the authors; what they still hold is carried over.
    await db.execute(
        "INSERT OR IGNORE INTO group_authors (chat_id, author_id, message_id, first_seen, last_seen) "
        "SELECT chat_id, COALESCE(user_id, sender_chat_id), MIN(message_id), MIN(reviewed_at), MAX(reviewed_at) "
        "FROM comment_reviews WHERE COALESCE(user_id, sender_chat_id) IS NOT NULL "
        "GROUP BY chat_id, COALESCE(user_id, sender_chat_id)")
    await db.execute("INSERT INTO inbox_arrivals (item_id, at) SELECT id, created_at FROM inbox_items "
                     "WHERE id NOT IN (SELECT item_id FROM inbox_arrivals)")
    await db.execute(LEGACY_RESUME)


# Messages Telegram did not take (bot/letters.py), oldest first; markup is Letter.pack().
CREATE_OUTBOX = """
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    markup TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


async def _owner_days(db: aiosqlite.Connection) -> Callable[[str], str]:
    """A stored UTC time -> the owner's date, in the zone kept in the chat's settings. UTC without one
    (it is a variable of the server then) and for a time that cannot be read: a day off, in the noise count only."""
    row = await (await db.execute("SELECT value FROM settings WHERE key = 'report_tz'")).fetchone()
    try:
        tz = ZoneInfo(row[0]) if row and row[0] else UTC
    except (OSError, ValueError, KeyError):      # KeyError: ZoneInfoNotFoundError
        tz = UTC

    def day(stamp: str) -> str:
        try:
            at = datetime.fromisoformat(stamp)
        except ValueError:
            return stamp[:10]
        on: date = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(tz).date()
        return on.isoformat()
    return day


async def m02_outbox(db: aiosqlite.Connection) -> None:
    """The outbox; and what sent_messages counted so far, in the form both
    bots count in (botkit.noise): planned reports and 📥 cards are not counted
    any more, and of a digest it is not known what was in it."""
    await db.execute(CREATE_OUTBOX)
    since = await (await db.execute("SELECT value FROM settings WHERE key = 'counting_since'")).fetchone()
    if since is None:
        return
    day = await _owner_days(db)
    days: dict[str, list] = {}
    for message_id, kind, sent_at, reacted_at in await (await db.execute(
            "SELECT message_id, kind, sent_at, reacted_at FROM sent_messages "
            "WHERE kind NOT IN ('report', 'inbox') ORDER BY sent_at")).fetchall():
        kinds = [kind] if kind not in ("", "digest") else []
        days.setdefault(day(sent_at), []).append([message_id, kinds, 0, (kinds or [""]) if reacted_at else []])
    await db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                     (noise.KEY, json.dumps({"since": day(since[0]), "days": days})))


STEPS = (m01_tables, m02_outbox)
