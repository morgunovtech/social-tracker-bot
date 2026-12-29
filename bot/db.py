from __future__ import annotations

import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

import aiosqlite

from bot.i18n import t

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(UTC)


def utc_stamp(dt: datetime) -> str:
    """A moment as the tables keep it: 'YYYY-MM-DD HH:MM:SS' in UTC, the
    format of CURRENT_TIMESTAMP, so stored and computed stamps compare."""
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def version_stamp(edited_at: datetime | None) -> str:
    """When a version of a comment was written (now when unknown), with milliseconds only when they tell it
    from another text of the same second: «…:05» sorts before «…:05.001», and old rows compare as they are."""
    if edited_at is None:
        return utc_stamp(utcnow())
    ms = edited_at.microsecond // 1000
    return utc_stamp(edited_at) + (f".{ms:03d}" if ms else "")


def parse_utc(ts: str) -> datetime:
    """Parse an ISO/SQLite timestamp; naive values are assumed to be UTC."""
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS followers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    count INTEGER NOT NULL,
    source TEXT DEFAULT 'api',
    collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

_CREATE_UNIQUE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_platform_date
ON followers (platform, DATE(collected_at));
"""

_CREATE_SETTINGS = """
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
_CREATE_EVENTS = """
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
_CREATE_SIGNALS = """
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
_CREATE_PENDING = """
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
# What the bot wrote to the owner by itself and whether the owner did anything about it
# (bot/noise.py). Which message and of which check, never its words.
# Since when both this and comment_arrivals are kept: a week before it cannot be counted.
COUNTING_SINCE = "counting_since"
_CREATE_SENT = """
CREATE TABLE IF NOT EXISTS sent_messages (
    message_id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT '',
    sent_at TIMESTAMP NOT NULL,
    reacted_at TIMESTAMP
);
"""
# Comments as they came, for «✉️ Кто написал»: the quarter of an hour (every time zone's midnight
# falls on one) and the network of each, nothing
# that says which one it was — a closed comment keeps no time of its own (_CLEAR_REPLY).
_CREATE_ARRIVALS = """
CREATE TABLE IF NOT EXISTS comment_arrivals (
    network TEXT NOT NULL,
    quarter TIMESTAMP NOT NULL,
    n INTEGER NOT NULL,
    PRIMARY KEY (network, quarter)
);
"""
# The same for 📥 Входящие: when each message of a conversation came. The conversation itself knows
# only when it began and when it last changed, whoever changed it.
_CREATE_INBOX_ARRIVALS = """
CREATE TABLE IF NOT EXISTS inbox_arrivals (
    item_id INTEGER NOT NULL,
    at TIMESTAMP NOT NULL
);
"""
# The queue keeps the newest this many waiting rows: a long silence must not
# turn into a hundred-message morning. A row with keep (the card of a comment
# the bot removed by itself) is never dropped and does not count.
PENDING_MAX = 100

# An edit made after a deletion of unknown end proves that the comment was still there. Whole seconds only: the
# milliseconds of version_stamp tell versions apart, they are no time, and within one second nothing is proved.
_SETTLE = "unsure_gone = CASE WHEN unsure_gone < substr(?, 1, 19) THEN '' ELSE unsure_gone END"

# Comments of the channel's discussion group that the classifier looked at
# (bot/monitors/comments.py): one row per message, the text excerpt kept only
# when the message was flagged. action is what the owner did from the card
# (deleted, banned, unbanned), label what they said about the verdict
# (confirmed, false_positive), auto that the bot removed it without asking — the numbers the accuracy table is made of.
# unreported_since: when the bot set out to remove it by itself, until the owner has got the card.
# A time of its own: reviewed_at moves with every edit.
# unsure_gone: when a deletion was given up of which nobody knows whether the comment is gone; empty — nothing of the kind.
_CREATE_COMMENTS = """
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
_CREATE_CHANNEL_EVENTS = """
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
_CREATE_CHANNEL_POSTS = """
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
_CREATE_API_USAGE = """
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
_CREATE_DETAILS = """
CREATE TABLE IF NOT EXISTS alert_details (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""
DETAILS_MAX = 500

# Comments waiting for the owner's answer (bot/monitors/replies.py): one row
# per comment in every network. After closure only the identity, status and
# closure time remain, so a rescan cannot bring the comment back.
# Authors with an advertising name the owner called fine: ids only.
_CREATE_PROMO_TRUSTED = """
CREATE TABLE IF NOT EXISTS promo_trusted (
    chat_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    PRIMARY KEY (chat_id, author_id)
);
"""

# Who has written in the discussion group: ids only, with the first message the bot saw and the day of the
# last one. The reviews cannot tell: the fine ones go after REVIEW_OK_KEEP_DAYS, and a comment nobody
# checked (the daily limit, a failed call) has none. Fraud is deleted without asking in a first message only.
_CREATE_GROUP_AUTHORS = """
CREATE TABLE IF NOT EXISTS group_authors (
    chat_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    first_seen TIMESTAMP NOT NULL,
    last_seen TIMESTAMP NOT NULL,
    PRIMARY KEY (chat_id, author_id)
);
"""

# A Telegram comment nobody answers: removed (or its author banned), or flagged as
# dangerous or as an advertisement. Asked at every read, so the order in which the check and
# the waiting list hear of a comment does not matter, and «❌ Ложная тревога» brings it back.
NOT_ANSWERED = ("drugs", "sexual", "csam", "extremism", "fraud", "spam", "promo_name")
_NOT_FOR_AN_ANSWER = f"""NOT EXISTS (
    SELECT 1 FROM comment_reviews AS r
    WHERE a.network = 'telegram' AND a.item_id = r.chat_id || ':' || r.message_id
      AND (r.action != '' OR r.gone_at IS NOT NULL OR (r.label != 'false_positive' AND r.category IN ({", ".join(f"'{c}'" for c in NOT_ANSWERED)})))
)"""

_CREATE_AWAITING = """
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
_CREATE_INBOX = """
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
_CREATE_INBOX_CARDS = """
CREATE TABLE IF NOT EXISTS inbox_cards (
    message_id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL
);
"""
_INBOX_CLEAR = "username = '', name = '', subject = '', text = ''"

# created_at is NOT NULL in existing databases. Reuse the closure timestamp,
# never the original comment time. seen_at has a default, so clear it explicitly.
_CLEAR_REPLY = "thread_id = '', author = '', text = '', context = '', link = '', seen_at = NULL, reminded_at = NULL"
REPLY_VOICE = "replies_voice"
REPLY_PAUSE = "replies_voice_paused"
VOICE_OFF = "off"

# Store the owner decision separately. Retain the old off marker in place
# of the samples so 1.33.0 can also read the pause in a chat backup.
_PAUSE_EXAMPLES = """
    INSERT INTO settings (key, value) VALUES (?, ?), (?, ?)
    ON CONFLICT(key) DO UPDATE SET value = excluded.value
"""
_PAUSE_VALUES = (REPLY_PAUSE, VOICE_OFF, REPLY_VOICE, VOICE_OFF)

# On a shared volume, 1.33.0 resumes only by changing the off marker to an
# empty JSON list. Honor that explicit action even if we upgrade again later.
# Deletion or any ordinary sample write must never lift the pause.
_LEGACY_RESUME = """
CREATE TRIGGER IF NOT EXISTS reply_examples_legacy_resume
AFTER UPDATE OF value ON settings
WHEN OLD.key = 'replies_voice' AND OLD.value = 'off' AND NEW.value = '[]'
BEGIN
    DELETE FROM settings WHERE key = 'replies_voice_paused' AND value = 'off';
END
"""


async def _honor_reply_pause(db: aiosqlite.Connection, *, restoring: bool = False) -> None:
    """A pause on either side of the merge takes priority over collected examples."""
    sql = "SELECT COUNT(*) FROM settings WHERE key IN (?, ?) AND value = ?"
    keys = (REPLY_PAUSE, REPLY_VOICE, VOICE_OFF)
    paused = await _scalar(db, sql, keys)
    if restoring and not paused:
        paused = await _scalar(db, "SELECT COUNT(*) FROM backup.settings WHERE key IN (?, ?) AND value = ?", keys)
    if paused:
        await db.execute(_PAUSE_EXAMPLES, _PAUSE_VALUES)


async def _scrub_closed(db: aiosqlite.Connection) -> None:
    """Also cover rows written by earlier versions and imported backups."""
    await db.execute(
        f"UPDATE awaiting_replies SET {_CLEAR_REPLY}, created_at = COALESCE(resolved_at, CURRENT_TIMESTAMP), "
        "resolved_at = COALESCE(resolved_at, CURRENT_TIMESTAMP) WHERE status != 'waiting' "
        "AND (thread_id != '' OR author != '' OR text != '' OR context != '' OR link != '' "
        "OR seen_at IS NOT NULL OR reminded_at IS NOT NULL OR created_at IS NOT resolved_at)"
    )


# The security checklist's marks and its switch (bot/monitors/hygiene.py, until
# 1.35.0): nothing reads them, so they leave the DB at start and a restore
# skips them.
_RETIRED_SETTINGS = "key LIKE 'hygiene\\_%' ESCAPE '\\' OR key = 'monitor_hygiene'"


async def _scrub_retired(db: aiosqlite.Connection) -> None:
    await db.execute(f"DELETE FROM settings WHERE {_RETIRED_SETTINGS}")


# Settings that must never leave the server (wiped from off-site backups):
# the cookie, the token and the watchdog address — whoever has it can ping
# in the bot's name.
_SECRET_SETTINGS = ("linkedin_li_at", "instagram_token", "watchdog_url",
                    # the reputation report's read-only keys (bot/reputation/)
                    "rep_google_key", "rep_yandex_token", "rep_cloudflare_token",
                    # keys connected from the chat (bot/connections.py)
                    "conn_youtube_api_key", "conn_anthropic_api_key", "conn_mailbox_password",
                    "conn_security_mail_token", "conn_inbox_bot_token",
                    # Have I Been Pwned's paid key (bot/monitors/leaks.py)
                    "hibp_api_key",
                    # the link checker's databases (bot/linkcheck/)
                    "lc_google_key", "lc_yandex_key", "lc_urlhaus_key", "lc_virustotal_key")
# Each secret with the settings that describe it (when it was set, when it dies).
_SECRET_KEYS: dict[str, tuple[str, ...]] = {
    "linkedin_li_at": ("linkedin_li_at", "linkedin_li_at_set_at"),
    "instagram_token": ("instagram_token", "instagram_token_set_at", "instagram_user_id", "instagram_username",
                        "instagram_token_expires_at"),
    "watchdog_url": ("watchdog_url", "watchdog_last"),
    "rep_google_key": ("rep_google_key",),
    "rep_yandex_token": ("rep_yandex_token",),
    "rep_cloudflare_token": ("rep_cloudflare_token",),
    "conn_youtube_api_key": ("conn_youtube_api_key",),
    "conn_anthropic_api_key": ("conn_anthropic_api_key",),
    "conn_mailbox_password": ("conn_mailbox_password",),
    "conn_security_mail_token": ("conn_security_mail_token",),
    "hibp_api_key": ("hibp_api_key",),
    "lc_google_key": ("lc_google_key",),
    "lc_yandex_key": ("lc_yandex_key",),
    "lc_urlhaus_key": ("lc_urlhaus_key",),
    "lc_virustotal_key": ("lc_virustotal_key",),
}

# Every secret value the bot has stored, read or loaded at start, for the log
# redactor (bot/main.py): a key sent in the chat is masked by its value, like
# one from .env, not only by the patterns. A removed value stays on the list —
# masking it costs nothing.
_known_secrets: set[str] = set()


def known_secrets() -> list[str]:
    return list(_known_secrets)


def _remember_secret(key: str, value: str | None) -> None:
    if key not in _SECRET_SETTINGS or not value:
        return
    _known_secrets.add(value)
    if key == "rep_google_key":
        # The service-account JSON: its private key can turn up on its own, with
        # real or escaped line breaks, so each line of it is masked by itself.
        try:
            info = json.loads(value)
        except ValueError:
            return
        if not isinstance(info, dict):
            return
        for field in ("private_key", "private_key_id"):
            part = info.get(field)
            if isinstance(part, str) and part:
                _known_secrets.add(part)
                _known_secrets.update(line.strip() for line in part.splitlines() if "-----" not in line)

# Retention, applied once a day by the scheduler (prune). A join and a flagged
# comment name a person, and the weekly backup carries every row to the chat,
# so nothing stays longer than a screen reads it: 📣 Канал and 💬 Комментарии look
# 30 days back, the report 7.
AUTHORS_KEEP_DAYS = 365           # who wrote in the group: silent for a year — a newcomer again
REVIEW_OK_KEEP_DAYS = 30          # comments the model called fine: only a count on 💬 Комментарии
REVIEW_FLAGGED_KEEP_DAYS = 180    # cards: their buttons keep working for a while
CHANNEL_EVENTS_KEEP_DAYS = 90     # joins and leaves, with names
HELD_KEEP_DAYS = 7                # full texts behind a digest's «ℹ️ N»: a week, the longest /mute before 1.26.0
API_USAGE_KEEP_DAYS = 90          # what the comment check spent: 💬 Комментарии reads 7 days
AWAITING_KEEP_DAYS = 90           # a comment nobody answered for this long stops being asked about
AWAITING_DONE_KEEP_DAYS = 365     # an answered one, text wiped: only so a rescan does not bring it back
SENT_KEEP_DAYS = 60               # which messages got a reaction, how many comments came: the report reads a month
INBOX_KEEP_DAYS = 90              # 📥: a closed item's text and the sender's name; a waiting one is given up on
INBOX_DONE_KEEP_DAYS = 365        # 📥: the row itself — a blocked sender stays blocked this long


def _check_backup(path: str) -> None:
    """Raise ValueError unless path is an intact SQLite file with this bot's tables."""
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError(t("файл повреждён"))
            columns = {row[1] for row in conn.execute("PRAGMA table_info(followers)")}
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError as e:
        raise ValueError(t("это не файл базы SQLite")) from e
    if not {"platform", "count", "source", "collected_at"} <= columns or "settings" not in tables:
        raise ValueError(t("в файле нет таблиц бота"))


async def _scalar(db: aiosqlite.Connection, sql: str, params: tuple = ()):
    row = await (await db.execute(sql, params)).fetchone()
    return row[0]


# A counter kept in settings that only moves up (the profile sign generation).
_RAISE_SETTING = (
    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
    "value = CAST(MAX(CAST(settings.value AS INTEGER), CAST(excluded.value AS INTEGER)) AS TEXT)"
)


def _counter(raw: str | None, day: str = "") -> int:
    """A settings counter as a number: «7», or «2026-12-19:7» of that day (0 on another)."""
    raw = raw or ""
    if day:
        kept, _, raw = raw.rpartition(":")
        if kept != day:
            return 0
    return int(raw) if raw.isdigit() else 0


class Database:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def _rows(self, sql: str, params: tuple | list = ()) -> list[dict]:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await db.execute(sql, params)).fetchall()]

    async def _row(self, sql: str, params: tuple | list = ()) -> dict | None:
        rows = await self._rows(sql, params)
        return rows[0] if rows else None

    async def _value(self, sql: str, params: tuple | list = ()):
        async with aiosqlite.connect(self._db_path) as db:
            return await _scalar(db, sql, params)

    async def _run(self, sql: str, params: tuple | list = ()) -> aiosqlite.Cursor:
        """One statement, committed; the cursor tells rowcount and lastrowid."""
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute(sql, params)
            await db.commit()
            return cursor

    async def init(self) -> None:
        db_dir = os.path.dirname(self._db_path) or "."
        os.makedirs(db_dir, exist_ok=True)
        if not os.access(db_dir, os.W_OK):
            # Typical cause: Docker created the ./data bind mount as root on a Linux host.
            raise RuntimeError(
                f"Database directory {db_dir!r} is not writable by uid {os.getuid()}. "
                f"On the host run: sudo chown -R {os.getuid()} ./data"
            )
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(_CREATE_TABLE)
            await db.execute(_CREATE_UNIQUE_INDEX)
            await db.execute(_CREATE_SETTINGS)
            await db.execute(_CREATE_EVENTS)
            if "digest" not in {row[1] for row in await (await db.execute("PRAGMA table_info(security_events)")).fetchall()}:
                await db.execute("ALTER TABLE security_events ADD COLUMN digest TEXT NOT NULL DEFAULT ''")
            await db.execute(_CREATE_SIGNALS)
            await db.execute(_CREATE_PENDING)
            # Added with the headline digest: an older DB gets the column, its waiting rows stay waiting.
            pending = {row[1] for row in await (await db.execute("PRAGMA table_info(pending_notifications)")).fetchall()}
            if "shown_at" not in pending:
                await db.execute("ALTER TABLE pending_notifications ADD COLUMN shown_at TIMESTAMP")
            if "keep" not in pending:
                await db.execute("ALTER TABLE pending_notifications ADD COLUMN keep INTEGER NOT NULL DEFAULT 0")
            if "kind" not in pending:
                await db.execute("ALTER TABLE pending_notifications ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
            await db.execute(_CREATE_SENT)
            await db.execute(_CREATE_ARRIVALS)
            await db.execute(_CREATE_COMMENTS)
            reviews = {row[1] for row in await (await db.execute("PRAGMA table_info(comment_reviews)")).fetchall()}
            if "edited_at" not in reviews:
                await db.execute("ALTER TABLE comment_reviews ADD COLUMN edited_at TIMESTAMP")
            if "sender_chat_id" not in reviews:
                await db.execute("ALTER TABLE comment_reviews ADD COLUMN sender_chat_id INTEGER")
            if "auto" not in reviews:
                await db.execute("ALTER TABLE comment_reviews ADD COLUMN auto INTEGER NOT NULL DEFAULT 0")
            if "unsure_gone" not in reviews:
                await db.execute("ALTER TABLE comment_reviews ADD COLUMN unsure_gone TEXT NOT NULL DEFAULT ''")
            for column, kind in (("first_message", "INTEGER NOT NULL DEFAULT 0"), ("look_at", "TIMESTAMP"),
                                 ("gone_at", "TIMESTAMP"), ("arrived_at", "TIMESTAMP")):
                if column not in reviews:
                    await db.execute(f"ALTER TABLE comment_reviews ADD COLUMN {column} {kind}")
            if "unreported_since" not in reviews:
                # Both or neither: with the column alone the next start would not look for them again.
                await db.execute("BEGIN")
                await db.execute("ALTER TABLE comment_reviews ADD COLUMN unreported_since TIMESTAMP")
                # A removal 1.42.0–1.43.0 began and never finished: no action recorded, no card sent.
                await db.execute("UPDATE comment_reviews SET unreported_since = reviewed_at WHERE auto = 1 AND action = ''")
                await db.commit()
            await db.execute(_CREATE_CHANNEL_EVENTS)
            await db.execute(_CREATE_CHANNEL_POSTS)
            await db.execute(_CREATE_API_USAGE)
            await db.execute(_CREATE_PROMO_TRUSTED)
            await db.execute(_CREATE_GROUP_AUTHORS)
            # Until 1.47.0 the reviews alone knew the authors; what they still hold is carried over (once: later
            # starts find every author there already).
            await db.execute(
                "INSERT OR IGNORE INTO group_authors (chat_id, author_id, message_id, first_seen, last_seen) "
                "SELECT chat_id, COALESCE(user_id, sender_chat_id), MIN(message_id), MIN(reviewed_at), MAX(reviewed_at) "
                "FROM comment_reviews WHERE COALESCE(user_id, sender_chat_id) IS NOT NULL "
                "GROUP BY chat_id, COALESCE(user_id, sender_chat_id)")
            await db.execute(_CREATE_AWAITING)
            await db.execute(_CREATE_DETAILS)
            await db.execute(_CREATE_INBOX)
            await db.execute(_CREATE_INBOX_ARRIVALS)
            await db.execute("INSERT INTO inbox_arrivals (item_id, at) SELECT id, created_at FROM inbox_items "
                             "WHERE id NOT IN (SELECT item_id FROM inbox_arrivals)")
            await db.execute(_CREATE_INBOX_CARDS)
            await db.execute(_LEGACY_RESUME)
            await db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                             (COUNTING_SINCE, utc_stamp(utcnow())))
            await _honor_reply_pause(db)
            await _scrub_closed(db)
            await _scrub_retired(db)
            await db.commit()
            placeholders = ",".join("?" * len(_SECRET_SETTINGS))
            for key, value in await (await db.execute(
                f"SELECT key, value FROM settings WHERE key IN ({placeholders})", _SECRET_SETTINGS
            )).fetchall():
                _remember_secret(key, value)
        logger.info("Database initialized at %s", self._db_path)

    async def snapshot_without_secrets(self, dest_path: str) -> None:
        """Write a consistent copy of the DB to dest_path with secret settings wiped."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("VACUUM INTO ?", (dest_path,))
        async with aiosqlite.connect(dest_path) as db:
            placeholders = ",".join("?" * len(_SECRET_SETTINGS))
            await db.execute(f"DELETE FROM settings WHERE key IN ({placeholders})", _SECRET_SETTINGS)
            # Held-back alerts and the full texts behind a digest's «ℹ️ N» are live state, not history.
            await db.execute("DELETE FROM pending_notifications")
            await db.execute("DELETE FROM alert_details")      # the whole of short alerts, the same
            await db.execute("DELETE FROM sent_messages")      # and which messages the owner reacted to
            await db.execute("DELETE FROM comment_arrivals")
            await db.execute("DELETE FROM settings WHERE key = ?", (COUNTING_SINCE,))
            # Strangers' messages to 📥 Входящие are not the owner's history: no copy of them leaves the bot.
            await db.execute("DELETE FROM inbox_items")
            await db.execute("DELETE FROM inbox_arrivals")
            await db.execute("DELETE FROM inbox_cards")
            # The receiver digest and delivery history belong to this installation.
            await db.execute("DELETE FROM settings WHERE key = 'outgoing_site'")
            await _honor_reply_pause(db)
            await db.execute("DELETE FROM settings WHERE key IN (?, ?) AND value != ?",
                             (REPLY_VOICE, REPLY_PAUSE, VOICE_OFF))
            await _scrub_closed(db)
            await _scrub_retired(db)
            await db.commit()
            # Rebuild the file so deleted values don't linger in free pages.
            await db.execute("VACUUM")

    async def restore_from(self, backup_path: str) -> dict:
        """Merge a backup file into the live DB; the live DB wins every conflict.

        Follower rows are added only for (platform, day) pairs the live DB lacks,
        so data collected since the backup is kept. Settings are added only when
        missing, except that a saved pause on reply examples always wins; the cookie and its timestamp travel as a pair, so a live cookie
        is never replaced by an older one; profile baselines and failure
        streaks are live state and never restored. Security events are merged
        by uid. Raises ValueError for a file that is not an intact backup of
        this bot.
        """
        _check_backup(backup_path)
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("ATTACH DATABASE ? AS backup", (backup_path,))
            try:
                before = await _scalar(db, "SELECT COUNT(*) FROM followers")
                await db.execute(
                    """
                    INSERT OR IGNORE INTO followers (platform, count, source, collected_at)
                    SELECT platform, count, source, collected_at FROM backup.followers
                    """
                )
                # A secret and its dates travel together. A live secret keeps its
                # own; a backup without the secret (every backup: the
                # secrets are wiped from it) brings no dates either, or the
                # LinkedIn screen would age a cookie the bot does not have.
                skip: tuple[str, ...] = ()
                for secret, keys in _SECRET_KEYS.items():
                    live = await _scalar(db, "SELECT COUNT(*) FROM settings WHERE key = ? AND value != ''", (secret,))
                    saved = await _scalar(
                        db, "SELECT COUNT(*) FROM backup.settings WHERE key = ? AND value != ''", (secret,)
                    )
                    if live or not saved:
                        skip += keys
                await db.execute(
                    f"""
                    INSERT OR IGNORE INTO settings (key, value)
                    SELECT key, value FROM backup.settings
                    WHERE key NOT IN ({",".join("?" * len(skip)) or "''"})
                      -- Live state, not history: an old profile baseline would alert on
                      -- every change made since the backup, an old failure streak on
                      -- a recovery that never happened.
                      AND key NOT LIKE 'profile\\_%' ESCAPE '\\'
                      AND key NOT LIKE '%fail%'
                      AND key NOT IN (?, ?, 'outgoing_site')
                      -- How each network was read last and Instagram's comment counts.
                      AND key NOT IN ('replies_state', 'replies_ig_counts', 'replies_ig_failed', 'replies_ig_cursors', 'replies_gh_checked')
                    """,
                    [*skip, REPLY_VOICE, REPLY_PAUSE],
                )
                await _honor_reply_pause(db, restoring=True)
                await _scrub_retired(db)
                # Backups made before the security log existed have no such table.
                if await _scalar(
                    db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'security_events'"
                ):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO security_events (uid, platform, kind, detail, occurred_at)
                        SELECT uid, platform, kind, detail, occurred_at FROM backup.security_events
                        """
                    )
                    # Since 1.47.0: which event it was, so that its second mail is not an alert again.
                    if "digest" in {row[1] for row in await (await db.execute(
                            "PRAGMA backup.table_info(security_events)")).fetchall()}:
                        await db.execute(
                            "UPDATE security_events SET digest = COALESCE((SELECT b.digest FROM backup.security_events AS b "
                            "WHERE b.uid = security_events.uid), '') WHERE digest = ''")
                # The hijack signs and the owner's «✅ Это я»: the false-alarm rate is made of them.
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'signals'"):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO signals
                            (uid, account, kind, strong, title, level, partners, label, labeled_at, shown,
                             occurred_at)
                        SELECT uid, account, kind, strong, title, level, partners, label, labeled_at, shown,
                               occurred_at
                        FROM backup.signals
                        """
                    )
                    # A profile sign's uid carries its generation (monitors/profile.signals): move
                    # each platform's counter past the imported ones, so a new change gets a new uid.
                    async with db.execute("SELECT uid FROM signals WHERE uid LIKE 'profile:%'") as cur:
                        generations: dict[str, int] = {}
                        for (uid,) in await cur.fetchall():
                            parts = uid.split(":")
                            if len(parts) > 2 and parts[2].isdigit():
                                generations[parts[1]] = max(generations.get(parts[1], 0), int(parts[2]) + 1)
                    for platform_id, generation in generations.items():
                        await db.execute(_RAISE_SETTING, (f"profile_signal_gen_{platform_id}", str(generation)))
                # The channel's events and posts: history too, merged the same way.
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'channel_events'"):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO channel_events (chat_id, kind, user_id, user_name, via, occurred_at)
                        SELECT chat_id, kind, user_id, user_name, via, occurred_at FROM backup.channel_events
                        """
                    )
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'channel_posts'"):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO channel_posts
                            (chat_id, message_id, kind, posted_at, reactions, reactions_json, reacted_at)
                        SELECT chat_id, message_id, kind, posted_at, reactions, reactions_json, reacted_at
                        FROM backup.channel_posts
                        """
                    )
                # What the comment check spent: the live days win, older days come back.
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'api_usage'"):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO api_usage (day, model, calls, input_tokens, output_tokens)
                        SELECT day, model, calls, input_tokens, output_tokens FROM backup.api_usage
                        """
                    )
                # Comments waiting for the owner and the marks of those answered: the live rows win.
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'awaiting_replies'"):
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO awaiting_replies
                            (network, item_id, thread_id, author, text, context, link, created_at, seen_at,
                             status, resolved_at, reminded_at)
                        SELECT network, item_id, thread_id, author, text, context, link, created_at, seen_at,
                               status, resolved_at, reminded_at
                        FROM backup.awaiting_replies
                        """
                    )
                    await _scrub_closed(db)
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'group_authors'"):
                    await db.execute(
                        "INSERT INTO group_authors (chat_id, author_id, message_id, first_seen, last_seen) "
                        "SELECT chat_id, author_id, message_id, first_seen, last_seen FROM backup.group_authors WHERE true "
                        "ON CONFLICT (chat_id, author_id) DO UPDATE SET "
                        "message_id = MIN(message_id, excluded.message_id), "
                        "first_seen = MIN(first_seen, excluded.first_seen), last_seen = MAX(last_seen, excluded.last_seen)"
                    )
                if await _scalar(db, "SELECT COUNT(*) FROM backup.sqlite_master WHERE name = 'promo_trusted'"):
                    await db.execute(
                        "INSERT OR IGNORE INTO promo_trusted (chat_id, author_id) "
                        "SELECT chat_id, author_id FROM backup.promo_trusted"
                    )
                await db.commit()
                after = await _scalar(db, "SELECT COUNT(*) FROM followers")
                first, last = await (
                    await db.execute("SELECT MIN(DATE(collected_at)), MAX(DATE(collected_at)) FROM followers")
                ).fetchone()
            finally:
                await db.rollback()  # no-op after commit; DETACH fails inside a transaction
                await db.execute("DETACH DATABASE backup")
        return {"added": after - before, "total": after, "first": first, "last": last}

    async def get_setting(self, key: str, default: str | None = None) -> str | None:
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = await cursor.fetchone()
        if row is None:
            return default
        _remember_secret(key, row[0])
        return row[0]

    async def bump_setting(self, key: str, day: str = "") -> int:
        """Add one to a counter kept in settings and return what it is now — one
        write transaction, so two checks failing side by side count as two.
        day: a counter of one day, kept as «<day>:<n>» — another day starts it from one."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = await cursor.fetchone()
            count = _counter(row[0] if row else None, day) + 1
            await db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, f"{day}:{count}" if day else str(count)),
            )
            await db.commit()
        return count

    async def counter(self, key: str, day: str = "") -> int:
        """What bump_setting counted so far (of this day, when the counter is a day's)."""
        return _counter(await self.get_setting(key), day)

    async def raise_setting(self, key: str, value: int) -> None:
        """A counter that only moves up, in one statement: a check and a restore can't undo each other."""
        await self._run(_RAISE_SETTING, (key, str(value)))

    async def set_setting(self, key: str, value: str) -> None:
        _remember_secret(key, value)
        await self._run(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    async def set_reply_saving(self, enabled: bool) -> None:
        """Only the owner's explicit resume clears the pause. Never resurrect examples."""
        if enabled:
            await self._run("DELETE FROM settings WHERE key IN (?, ?) AND value = ?",
                            (REPLY_PAUSE, REPLY_VOICE, VOICE_OFF))
        else:
            await self._run(_PAUSE_EXAMPLES, _PAUSE_VALUES)

    async def save_reply_examples(self, examples: str) -> None:
        """A restore can install a pause after a poll reads the setting."""
        await self._run(
            """
            INSERT INTO settings (key, value)
            SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM settings WHERE key = ? AND value = ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            WHERE settings.value != ?
            """,
            (REPLY_VOICE, examples, REPLY_PAUSE, VOICE_OFF, VOICE_OFF),
        )

    async def upsert(self, platform: str, count: int, source: str = "api") -> None:
        await self._run(
            """
            INSERT INTO followers (platform, count, source, collected_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (platform, DATE(collected_at))
            DO UPDATE SET count = excluded.count,
                          source = excluded.source,
                          collected_at = excluded.collected_at
            """,
            (platform, count, source),
        )

    async def get_latest(self, platform: str) -> dict | None:
        return await self._row(
            "SELECT * FROM followers WHERE platform = ? ORDER BY collected_at DESC LIMIT 1",
            (platform,),
        )

    async def first_collected_at(self, platform: str | None = None) -> datetime | None:
        """When the oldest follower row was collected — of any network, or of
        one: how long the bot has been at work. None before the first collection."""
        async with aiosqlite.connect(self._db_path) as db:
            if platform is None:
                first = await _scalar(db, "SELECT MIN(collected_at) FROM followers")
            else:
                first = await _scalar(db, "SELECT MIN(collected_at) FROM followers WHERE platform = ?", (platform,))
        return parse_utc(first) if first else None

    async def get_by_date(self, platform: str, target_date: date) -> dict | None:
        return await self._row(
            "SELECT * FROM followers WHERE platform = ? AND DATE(collected_at) = ? ORDER BY collected_at DESC LIMIT 1",
            (platform, target_date.isoformat()),
        )

    async def get_on_or_before(self, platform: str, target_date: date, max_back_days: int) -> dict | None:
        """The newest row dated target_date or up to max_back_days earlier:
        a baseline that a single missed collection does not erase."""
        earliest = target_date - timedelta(days=max_back_days)
        return await self._row(
            """
            SELECT * FROM followers
            WHERE platform = ? AND DATE(collected_at) <= ? AND DATE(collected_at) >= ?
            ORDER BY collected_at DESC LIMIT 1
            """,
            (platform, target_date.isoformat(), earliest.isoformat()),
        )

    async def get_history(self, platform: str, days: int) -> list[dict]:
        """The rows of the last `days` UTC days, today included: 7 is a week, not eight days."""
        since = (utcnow() - timedelta(days=max(days, 1) - 1)).date()
        return await self._rows(
            """
            SELECT * FROM followers
            WHERE platform = ? AND DATE(collected_at) >= ?
            ORDER BY collected_at ASC
            """,
            (platform, since.isoformat()),
        )

    async def add_event(self, uid: str, platform: str, kind: str, detail: str, digest: str = "") -> bool:
        """Log a security event; False when this uid is already logged. digest — of the
        event the owner was told about, for event_twin."""
        return (await self._run(
            "INSERT OR IGNORE INTO security_events (uid, platform, kind, detail, digest) VALUES (?, ?, ?, ?, ?)",
            (uid, platform, kind, detail, digest),
        )).rowcount == 1

    async def has_event(self, uid: str) -> bool:
        return await self._row("SELECT 1 FROM security_events WHERE uid = ?", (uid,)) is not None

    async def event_twin(self, digest: str) -> bool:
        """The owner was told about another mail on this very event."""
        return await self._row("SELECT 1 FROM security_events WHERE digest = ?", (digest,)) is not None

    async def recent_events(self, limit: int = 5) -> list[dict]:
        return await self._rows(
            "SELECT * FROM security_events WHERE kind != 'info' ORDER BY occurred_at DESC, id DESC LIMIT ?",
            (limit,),
        )

    async def last_mail_by_sender(self) -> dict[str, str]:
        """{sender's network: when its last security mail was handled}, every
        mail counted (the plain ones too): shows whose mails reach the bot."""
        async with aiosqlite.connect(self._db_path) as db:
            rows = await (await db.execute(
                "SELECT platform, MAX(occurred_at) FROM security_events WHERE uid LIKE 'mail:%' GROUP BY platform"
            )).fetchall()
        return {platform: at for platform, at in rows}

    async def last_worker_mail(self) -> str | None:
        """When the mail-worker's last mail was handled (the separate
        mailbox's are «mail:imap:…»), or None before the first."""
        row = await self._row(
            "SELECT MAX(occurred_at) AS at FROM security_events WHERE uid LIKE 'mail:%' AND uid NOT LIKE 'mail:imap:%'"
        )
        return row["at"] if row else None

    async def events_since(self, since: datetime, until: datetime | None = None) -> list[dict]:
        """The security log of [since, until) — until now by default —, the
        newest first; a mail without signs of alarm ('info') is not an event."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        end = (until or utcnow() + timedelta(days=1)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._rows(
            "SELECT * FROM security_events WHERE kind != 'info' AND occurred_at >= ? AND occurred_at < ? "
            "ORDER BY occurred_at DESC, id DESC",
            (stamp, end),
        )

    # --- hijack signals (bot/hijack.py) -----------------------------------

    async def add_signal(self, uid: str, account: str, kind: str, strong: bool, title: str, level: str,
                         partners: list[str], at: datetime | None = None) -> dict:
        """Keep a sign. A uid kept before (a send retried after a failure)
        keeps its time and the owner's label and takes the verdict of this
        attempt, so the «✅ Это я» it carries labels what the alert says."""
        stamp = (at or utcnow()).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        await self._run(
            "INSERT INTO signals (uid, account, kind, strong, title, level, partners, occurred_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(uid) DO UPDATE SET level = excluded.level, partners = excluded.partners "
            "WHERE signals.label = ''",
            (uid, account, kind, int(strong), title, level, json.dumps(partners), stamp),
        )
        return await self._row("SELECT * FROM signals WHERE uid = ?", (uid,))

    async def signal_ids(self, uids: list[str]) -> list[int]:
        if not uids:
            return []
        rows = await self._rows(f"SELECT id FROM signals WHERE uid IN ({','.join('?' * len(uids))})", tuple(uids))
        return [r["id"] for r in rows]

    async def mark_signal_shown(self, signal_id: int) -> None:
        await self._run("UPDATE signals SET shown = 1 WHERE id = ?", (signal_id,))

    async def mine_since(self, account: str, since: datetime) -> list[dict]:
        """The account's signs the owner marked «✅ Это я» from since on, the latest mark last."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._rows(
            "SELECT * FROM signals WHERE account = ? AND label = 'mine' AND labeled_at >= ? "
            "ORDER BY labeled_at ASC, id ASC",
            (account, stamp),
        )

    async def signal(self, signal_id: int) -> dict | None:
        return await self._row("SELECT * FROM signals WHERE id = ?", (signal_id,))

    async def drop_signal(self, uid: str) -> None:
        await self._run("DELETE FROM signals WHERE uid = ?", (uid,))

    async def signal_by_uid(self, uid: str) -> dict | None:
        return await self._row("SELECT * FROM signals WHERE uid = ?", (uid,))

    async def set_signal_partners(self, signal_id: int, partners: list[str]) -> None:
        await self._run("UPDATE signals SET partners = ? WHERE id = ?", (json.dumps(partners), signal_id))

    async def signals_since(self, account: str, since: datetime) -> list[dict]:
        """The account's signs from since on, the oldest first."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._rows(
            "SELECT * FROM signals WHERE account = ? AND occurred_at >= ? ORDER BY occurred_at ASC, id ASC",
            (account, stamp),
        )

    async def label_signals(self, ids: list[int], label: str, at: datetime | None = None) -> None:
        if not ids:
            return
        stamp = (at or utcnow()).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        await self._run(
            f"UPDATE signals SET label = ?, labeled_at = ? WHERE id IN ({','.join('?' * len(ids))})",
            (label, stamp, *ids),
        )

    async def alarm_counts(self, since: datetime) -> tuple[int, int]:
        """(🔴 hijack and «это ты?» alerts sent from since on — one row per
        alert, the one its «✅ Это я» carries —, how many the owner marked)."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        row = await self._row(
            "SELECT COUNT(*) AS n, SUM(label = 'mine') AS mine FROM signals "
            "WHERE shown = 1 AND level IN ('hijack', 'ask') AND occurred_at >= ?",
            (stamp,),
        )
        return (row["n"] or 0, row["mine"] or 0) if row else (0, 0)

    # --- the quiet queue (bot/notifier.py) ---------------------------------

    async def queue_notification(
        self, text: str, markup: str | None = None, created_at: str | None = None, keep: bool = False,
        kind: str = "",
    ) -> None:
        """Hold a message for the digest, stamped with when it happened; the
        oldest waiting rows beyond PENDING_MAX are dropped, but never one with keep."""
        created_at = created_at or utcnow().strftime("%Y-%m-%d %H:%M:%S")
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "INSERT INTO pending_notifications (text, markup, created_at, keep, kind) VALUES (?, ?, ?, ?, ?)",
                (text, markup, created_at, int(keep), kind),
            )
            await db.execute(
                """
                DELETE FROM pending_notifications WHERE shown_at IS NULL AND keep = 0 AND id NOT IN (
                    SELECT id FROM pending_notifications WHERE shown_at IS NULL AND keep = 0 ORDER BY id DESC LIMIT ?
                )
                """,
                (PENDING_MAX,),
            )
            await db.commit()

    # --- what the owner reacts to (bot/noise.py) ---------------------------

    async def add_sent(self, message_id: int, kind: str) -> None:
        await self._run("INSERT OR REPLACE INTO sent_messages (message_id, kind, sent_at) VALUES (?, ?, ?)",
                        (message_id, kind, utc_stamp(utcnow())))

    async def mark_reacted(self, message_id: int) -> None:
        await self._run("UPDATE sent_messages SET reacted_at = ? WHERE message_id = ? AND reacted_at IS NULL",
                        (utc_stamp(utcnow()), message_id))

    async def mark_first_reacted(self, kind: str, since: datetime, until: datetime) -> bool:
        """The first message of this kind sent in [since, until): the owner acted on it without
        touching it. False when there is none."""
        cursor = await self._run(
            "UPDATE sent_messages SET reacted_at = COALESCE(reacted_at, ?) WHERE message_id = "
            "(SELECT message_id FROM sent_messages WHERE kind = ? AND sent_at >= ? AND sent_at < ? "
            "ORDER BY sent_at, message_id LIMIT 1)",
            (utc_stamp(utcnow()), kind, utc_stamp(since), utc_stamp(until)))
        return cursor.rowcount > 0

    async def counted_from(self, moment: datetime) -> bool:
        """Were the sent messages and the comments already counted at this moment?"""
        since = await self.get_setting(COUNTING_SINCE)
        return bool(since) and since <= utc_stamp(moment)

    async def sent_counts(self, since: datetime, until: datetime) -> dict[str, tuple[int, int]]:
        """By kind: how many messages went out in [since, until), and how many got a reaction."""
        rows = await self._rows(
            "SELECT kind, COUNT(*) AS n, COUNT(reacted_at) AS reacted FROM sent_messages "
            "WHERE sent_at >= ? AND sent_at < ? GROUP BY kind", (utc_stamp(since), utc_stamp(until)))
        return {row["kind"]: (row["n"], row["reacted"]) for row in rows}

    async def save_alert_details(self, text: str) -> int:
        """Keep the whole text of a short alert; the newest DETAILS_MAX stay."""
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute("INSERT INTO alert_details (text) VALUES (?)", (text,))
            row_id = cursor.lastrowid
            await db.execute(
                "DELETE FROM alert_details WHERE id NOT IN (SELECT id FROM alert_details ORDER BY id DESC LIMIT ?)",
                (DETAILS_MAX,),
            )
            await db.commit()
        return int(row_id)

    async def alert_details(self, row_id: int) -> str | None:
        row = await self._row("SELECT text FROM alert_details WHERE id = ?", (row_id,))
        return row["text"] if row else None

    async def peek_notifications(self) -> list[dict]:
        """The rows still waiting for a digest, oldest first."""
        return await self._rows("SELECT * FROM pending_notifications WHERE shown_at IS NULL ORDER BY id ASC")

    async def mark_shown(self, ids: list[int], at: datetime | None = None) -> None:
        """The digest with these rows' headlines went out: they stop waiting
        and their full texts stay for «ℹ️ N» (held)."""
        if not ids:
            return
        stamp = (at or utcnow()).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        await self._run(
            f"UPDATE pending_notifications SET shown_at = ? WHERE id IN ({','.join('?' * len(ids))})",
            (stamp, *ids),
        )

    async def held(self, row_id: int, now: datetime | None = None) -> dict | None:
        """A row a digest showed as a headline, while its full text is kept."""
        since = ((now or utcnow()) - timedelta(days=HELD_KEEP_DAYS)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._row(
            "SELECT * FROM pending_notifications WHERE id = ? AND shown_at >= ?", (row_id, since)
        )

    async def delete_notifications(self, ids: list[int]) -> None:
        if not ids:
            return
        await self._run(
            f"DELETE FROM pending_notifications WHERE id IN ({','.join('?' * len(ids))})", ids
        )

    # --- comments of the discussion group (bot/monitors/comments.py) --------

    async def add_review(
        self, chat_id: int, message_id: int, user_id: int | None, user_name: str, text: str, media: str,
        link: str, category: str, confidence: int, reason: str, sender_chat_id: int | None = None, auto: bool = False,
        first_message: bool = False, look_at: datetime | None = None,
    ) -> int | None:
        """Record a classified comment; None when this message is already recorded
        (Telegram re-delivered the update). sender_chat_id: the channel the
        comment was written as, instead of a user_id. auto: the bot is about to
        remove it by itself, and owes the owner a word if that fails (unreported_since).
        look_at: when to see whether the comment is still there — a flagged one gets its card then."""
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute(
                """
                INSERT OR IGNORE INTO comment_reviews
                    (chat_id, message_id, user_id, sender_chat_id, user_name, text, media, link, category,
                     confidence, reason, auto, first_message, look_at, unreported_since, arrived_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? THEN strftime('%Y-%m-%d %H:%M:%f') END,
                        CURRENT_TIMESTAMP)
                """,
                (chat_id, message_id, user_id, sender_chat_id, user_name, text, media, link, category,
                 confidence, reason, int(auto), int(first_message), utc_stamp(look_at) if look_at else None, int(auto)),
            )
            await db.commit()
            return cursor.lastrowid if cursor.rowcount == 1 else None

    async def get_review(self, review_id: int) -> dict | None:
        return await self._row("SELECT * FROM comment_reviews WHERE id = ?", (review_id,))

    async def get_review_by_message(self, chat_id: int, message_id: int) -> dict | None:
        return await self._row(
            "SELECT * FROM comment_reviews WHERE chat_id = ? AND message_id = ?", (chat_id, message_id)
        )

    async def rereview(
        self, review_id: int, user_name: str, text: str, media: str, category: str, confidence: int, reason: str,
        edited_at: datetime | None = None, keep_waiting: bool = False, auto: bool = False,
        look_at: datetime | None = None,
    ) -> bool:
        """An edited comment classified again: the new verdict replaces the
        old one, and the owner's action and label on the old text go with it —
        the card is about what the comment says now. reviewed_at moves, so the
        edit counts toward the daily limit. edited_at is Telegram's time of the
        edit (now when unknown): the same edit delivered again is told by it.
        keep_waiting: a card about something worse the owner has not decided on
        stays as it is, and the answer is False; so does one the bot has removed by itself.
        look_at: when the new text gets its card, unless a look was due sooner; None — not to be looked at."""
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute(
                f"""
                UPDATE comment_reviews SET user_name = ?, text = ?, media = ?, category = ?, confidence = ?,
                    reason = ?, action = '', label = '', auto = ?, gone_at = NULL,
                    look_at = CASE WHEN ? THEN COALESCE(look_at, ?) END,
                    {_SETTLE},
                    unreported_since = CASE WHEN ? THEN strftime('%Y-%m-%d %H:%M:%f') END, acted_at = NULL,
                    reviewed_at = CURRENT_TIMESTAMP, edited_at = ?
                WHERE id = ? AND auto = 0 AND (NOT ? OR category IN ('ok', 'unsure', 'promo_name') OR action != '' OR label != '')
                """,
                (user_name, text, media, category, confidence, reason, int(auto), look_at is not None,
                 utc_stamp(look_at) if look_at else None, version_stamp(edited_at), int(auto),
                 version_stamp(edited_at), review_id, keep_waiting),
            )
            await db.commit()
            return cursor.rowcount == 1

    async def touch_review(self, review_id: int, edited_at: datetime | None = None) -> None:
        """An edit the model called fine still counts toward the daily limit,
        and is remembered by its time like a flagged one (see rereview)."""
        stamp = version_stamp(edited_at)
        await self._run(
            f"UPDATE comment_reviews SET reviewed_at = CURRENT_TIMESTAMP, {_SETTLE}, edited_at = MAX(COALESCE(edited_at, ''), ?) "
            "WHERE id = ?",
            (stamp, stamp, review_id),
        )

    async def update_review(
        self, review_id: int, *, action: str | None = None, label: str | None = None, auto: bool | None = None,
        unsure_gone: str | None = None,
    ) -> None:
        """What the owner did with a card: the action, the label, or both. auto: whether the bot did it by itself.
        unsure_gone: when a deletion of unknown end was given up; empty: the comment is gone."""
        sets, params = [], []
        if action is not None:
            sets += ["action = ?", "acted_at = CURRENT_TIMESTAMP"]
            params.append(action)
        if label is not None:
            sets.append("label = ?")
            params.append(label)
        if auto is not None:
            sets.append("auto = ?")
            params.append(int(auto))
        if unsure_gone is not None:
            sets.append("unsure_gone = ?")
            params.append(unsure_gone)
        if not sets:
            return
        await self._run(f"UPDATE comment_reviews SET {', '.join(sets)} WHERE id = ?", (*params, review_id))

    async def review_reported(self, review: dict) -> None:
        """The owner has the card about the removal this row, as read, stands
        for; one begun since then (an edit) still owes its own: the time, to the
        millisecond, tells them apart."""
        await self._run("UPDATE comment_reviews SET unreported_since = NULL WHERE id = ? AND unreported_since = ?",
                        (review["id"], review["unreported_since"]))

    async def reviews_to_look_at(self, now: datetime, limit: int) -> list[dict]:
        """Comments whose time has come to see whether they are still there: the flagged ones first."""
        return await self._rows(
            "SELECT * FROM comment_reviews WHERE look_at <= ? ORDER BY category = 'ok', id LIMIT ?", (utc_stamp(now), limit))

    async def review_looked_at(self, review_id: int, gone: bool = False) -> None:
        await self._run("UPDATE comment_reviews SET look_at = NULL, gone_at = ? WHERE id = ?",
                        (utc_stamp(utcnow()) if gone else None, review_id))

    async def removed_reviews(self, days: int = 30) -> list[dict]:
        """What the bot deleted without asking, the newest first (🧹 Удалил сам)."""
        return await self._rows(
            "SELECT * FROM comment_reviews WHERE auto = 1 AND action IN ('deleted', 'banned', 'unbanned') "
            "AND reviewed_at >= ? ORDER BY id DESC", (utc_stamp(utcnow() - timedelta(days=days)),))

    async def unreported_reviews(self, before: datetime) -> list[dict]:
        """Removals the bot began by itself before the moment and sent no card about."""
        stamp = before.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._rows(
            "SELECT * FROM comment_reviews WHERE unreported_since < ? ORDER BY id", (stamp,))

    async def count_reviews_since(self, since: datetime) -> int:
        """How many comments were classified since the moment (the daily limit)."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return await self._value("SELECT COUNT(*) FROM comment_reviews WHERE reviewed_at >= ?", (stamp,))

    # --- comments waiting for an answer (bot/monitors/replies.py) ----------

    async def add_awaiting(
        self, network: str, item_id: str, created_at: datetime, *, thread_id: str = "", author: str = "",
        text: str = "", context: str = "", link: str = "", reminded: bool = False,
    ) -> bool:
        """Record a comment that waits for the owner; False when it is known
        already (waiting, answered or given up on). reminded: found by the
        scan of the past and shown at once, so the daily reminder skips it."""
        cursor = await self._run(
            """
            INSERT OR IGNORE INTO awaiting_replies
                (network, item_id, thread_id, author, text, context, link, created_at, reminded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (network, item_id, thread_id, author, text, context, link, utc_stamp(created_at),
             utc_stamp(utcnow() - timedelta(minutes=1)) if reminded else None),    # before seen_at: no reminder named it
        )
        if cursor.rowcount == 1 and not reminded:
            now = utcnow()
            await self._run("INSERT INTO comment_arrivals (network, quarter, n) VALUES (?, ?, 1) "
                            "ON CONFLICT(network, quarter) DO UPDATE SET n = n + 1",
                            (network, utc_stamp(now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0))))
        return cursor.rowcount == 1

    async def comments_arrived(self, since: datetime, until: datetime) -> int:
        """The comments of living people in [since, until): all that came, without the Telegram ones
        that were removed or flagged — those are in the list too, and _NOT_FOR_AN_ANSWER knows them."""
        window = (utc_stamp(since), utc_stamp(until))
        came = await self._value(
            "SELECT COALESCE(SUM(n), 0) FROM comment_arrivals WHERE quarter >= ? AND quarter < ?", window)
        flagged = await self._value(
            "SELECT COUNT(*) FROM awaiting_replies AS a JOIN comment_reviews AS w "
            "ON a.item_id = w.chat_id || ':' || w.message_id "
            "WHERE a.network = 'telegram' AND COALESCE(w.arrived_at, w.reviewed_at) >= ? "
            f"AND COALESCE(w.arrived_at, w.reviewed_at) < ? AND NOT {_NOT_FOR_AN_ANSWER}",
            window)
        return max(0, came - flagged)

    async def resolve_awaiting(
        self, network: str, item_id: str, status: str = "answered", *, mark_unseen: bool = False,
    ) -> dict | None:
        """The owner answered (or the comment is gone): the row stops waiting
        and loses its text. Returns the row as it was, None when it was not waiting.
        mark_unseen: a comment not recorded yet (Telegram handles updates side by
        side, so the owner's reaction may come before the comment is written)
        gets a mark in this status, and add_awaiting will not record it later."""
        now = utc_stamp(utcnow())
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            # One write transaction: a comment written down between the look and the mark
            # waits for it, and then finds the mark (add_awaiting ignores a known one).
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                "SELECT * FROM awaiting_replies WHERE network = ? AND item_id = ? AND status = 'waiting'",
                (network, item_id),
            )
            found = await cursor.fetchone()
            row = dict(found) if found is not None else None
            if row is not None:
                await db.execute(
                    f"UPDATE awaiting_replies SET status = ?, {_CLEAR_REPLY}, created_at = ?, resolved_at = ? WHERE id = ?",
                    (status, now, now, row["id"]),
                )
            elif mark_unseen:
                await db.execute(
                    "INSERT OR IGNORE INTO awaiting_replies (network, item_id, created_at, status, resolved_at, seen_at) "
                    "VALUES (?, ?, ?, ?, ?, NULL)",
                    (network, item_id, now, status, now),
                )
            await db.commit()
        return row

    async def awaiting(self, network: str | None = None) -> list[dict]:
        """The comments still waiting, oldest first; of one network when given.
        Not the ones _NOT_FOR_AN_ANSWER leaves out."""
        rows = await self._rows(
            f"SELECT * FROM awaiting_replies AS a WHERE status = 'waiting' AND {_NOT_FOR_AN_ANSWER} "
            "ORDER BY created_at, id")
        return rows if network is None else [row for row in rows if row["network"] == network]

    async def awaiting_known(self, network: str, item_ids: list[str]) -> set[str]:
        """Which of these comments the table has already, in any status."""
        known: set[str] = set()
        for start in range(0, len(item_ids), 500):
            chunk = item_ids[start:start + 500]
            rows = await self._rows(
                f"SELECT item_id FROM awaiting_replies WHERE network = ? AND item_id IN ({','.join('?' * len(chunk))})",
                (network, *chunk),
            )
            known |= {row["item_id"] for row in rows}
        return known

    async def mark_reminded(self, ids: list[int]) -> None:
        if ids:
            await self._run(
                # A comment closed while the reminder was being sent stays scrubbed.
                f"UPDATE awaiting_replies SET reminded_at = ? WHERE status = 'waiting' "
                f"AND id IN ({','.join('?' * len(ids))})",
                (utc_stamp(utcnow()), *ids),
            )

    async def dismiss_reminded(self, before: datetime) -> int:
        """The comments named in a reminder before this moment and still not answered stop waiting. Not what
        «🔎 Собрать прошлые» found: no reminder named it, its reminded_at was written as the bot saw it."""
        now = utc_stamp(utcnow())
        cursor = await self._run(
            f"UPDATE awaiting_replies SET status = 'dismissed', {_CLEAR_REPLY}, created_at = ?, resolved_at = ? "
            "WHERE status = 'waiting' AND reminded_at < ? AND reminded_at > datetime(seen_at, '+1 minute')", (now, now, utc_stamp(before)))
        return cursor.rowcount

    async def resolve_all_awaiting(self, upto: int, status: str = "dismissed") -> int:
        """«✅ Все отвечены»: every comment waiting with an id up to upto — the
        ones the confirmation counted; one recorded since keeps waiting."""
        now = utc_stamp(utcnow())
        cursor = await self._run(
            f"UPDATE awaiting_replies SET status = ?, {_CLEAR_REPLY}, created_at = ?, resolved_at = ? "
            "WHERE status = 'waiting' AND id <= ?",
            (status, now, now, upto),
        )
        return cursor.rowcount


    # ── 📥 Входящие (bot/inbox.py) ──────────────────────────────────────────

    _INBOX_FIELDS = frozenset({"username", "name", "lang", "label", "subject", "text", "category", "project",
                               "urgent", "status", "shown_at", "reminded_at", "resolved_at", "card_id", "updated_at",
                               "asked_at"})

    async def add_inbox(self, source: str, sender: str, text: str, *, username: str = "", name: str = "",
                        lang: str = "", label: str = "", subject: str = "", ref: str = "",
                        now: datetime | None = None) -> int:
        stamp = utc_stamp(now or utcnow())
        cursor = await self._run(
            "INSERT INTO inbox_items (source, sender, username, name, lang, label, subject, text, created_at, updated_at, "
            "asked_at, ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (source, sender, username, name, lang, label, subject, text, stamp, stamp, stamp, ref),
        )
        await self.note_inbox_arrival(int(cursor.lastrowid), stamp)
        return int(cursor.lastrowid)

    async def note_inbox_arrival(self, item_id: int, stamp: str) -> None:
        await self._run("INSERT INTO inbox_arrivals (item_id, at) VALUES (?, ?)", (item_id, stamp))

    async def inbox_by_ref(self, ref: str) -> dict | None:
        """The item a mail-worker event became (its ack may have failed): taken once only."""
        return await self._row("SELECT * FROM inbox_items WHERE ref = ?", (ref,)) if ref else None

    async def inbox_item(self, item_id: int) -> dict | None:
        return await self._row("SELECT * FROM inbox_items WHERE id = ?", (item_id,))

    async def inbox_open(self, source: str, sender: str, answered_since: datetime) -> dict | None:
        """The sender's item a new message belongs to: one still waiting, or one
        answered after answered_since (the visitor goes on with the conversation)."""
        return await self._row(
            "SELECT * FROM inbox_items WHERE source = ? AND sender = ? "
            "AND (status = 'waiting' OR (status = 'answered' AND updated_at >= ?)) ORDER BY id DESC LIMIT 1",
            (source, sender, utc_stamp(answered_since)))

    async def inbox_recent(self, source: str, sender: str, limit: int) -> list[dict]:
        """The sender's newest items, in any status, the latest first."""
        return await self._rows("SELECT * FROM inbox_items WHERE source = ? AND sender = ? ORDER BY id DESC LIMIT ?",
                                (source, sender, limit))

    async def inbox_blocked(self, source: str, sender: str) -> bool:
        return bool(await self._value("SELECT COUNT(*) FROM inbox_items WHERE source = ? AND sender = ? "
                                      "AND status = 'blocked'", (source, sender)))

    async def update_inbox(self, item_id: int, **fields: object) -> None:
        unknown = set(fields) - self._INBOX_FIELDS
        if unknown:
            raise ValueError(f"inbox_items has no {sorted(unknown)}")
        if not fields:
            return
        sets = ", ".join(f"{name} = ?" for name in fields)
        await self._run(f"UPDATE inbox_items SET {sets} WHERE id = ?", (*fields.values(), item_id))

    async def inbox(self, statuses: tuple[str, ...] = ("waiting",), since: datetime | None = None) -> list[dict]:
        """Items in these statuses, urgent first, then oldest first; since — updated after."""
        marks = ",".join("?" * len(statuses))
        sql = f"SELECT * FROM inbox_items WHERE status IN ({marks})"
        params: list = list(statuses)
        if since is not None:
            sql += " AND updated_at >= ?"
            params.append(utc_stamp(since))
        return await self._rows(sql + " ORDER BY urgent DESC, created_at, id", params)

    async def inbox_any(self) -> bool:
        return bool(await self._value("SELECT EXISTS (SELECT 1 FROM inbox_items)"))

    async def inbox_arrived(self, since: datetime, until: datetime) -> list[str]:
        """Who wrote in [since, until), in a new conversation or an old one, without spam and service mail."""
        rows = await self._rows(
            "SELECT DISTINCT i.sender FROM inbox_arrivals AS w JOIN inbox_items AS i ON i.id = w.item_id "
            "WHERE w.at >= ? AND w.at < ? AND i.status NOT IN ('spam', 'service', 'blocked')", (utc_stamp(since), utc_stamp(until)))
        return [row["sender"] for row in rows]

    async def link_inbox_message(self, message_id: int, item_id: int) -> None:
        await self._run("INSERT OR REPLACE INTO inbox_cards (message_id, item_id) VALUES (?, ?)", (message_id, item_id))

    async def inbox_by_message(self, message_id: int) -> dict | None:
        return await self._row("SELECT i.* FROM inbox_cards c JOIN inbox_items i ON i.id = c.item_id "
                               "WHERE c.message_id = ?", (message_id,))

    async def prune(self, now: datetime | None = None) -> dict[str, int]:
        """Drop what no screen reads any more; returns the rows removed per table."""
        now = now or utcnow()

        def before(days: int) -> str:
            return (now - timedelta(days=days)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")

        async with aiosqlite.connect(self._db_path) as db:
            ok = await db.execute(
                "DELETE FROM comment_reviews WHERE category = 'ok' AND reviewed_at < ?", (before(REVIEW_OK_KEEP_DAYS),)
            )
            flagged = await db.execute(
                "DELETE FROM comment_reviews WHERE category != 'ok' AND reviewed_at < ?",
                (before(REVIEW_FLAGGED_KEEP_DAYS),),
            )
            events = await db.execute(
                "DELETE FROM channel_events WHERE occurred_at < ?", (before(CHANNEL_EVENTS_KEEP_DAYS),)
            )
            held = await db.execute(
                "DELETE FROM pending_notifications WHERE shown_at < ?", (before(HELD_KEEP_DAYS),)
            )
            usage = await db.execute(
                "DELETE FROM api_usage WHERE day < ?", (before(API_USAGE_KEEP_DAYS)[:10],)
            )
            # A comment left waiting this long is given up on, and its text goes.
            expired = await db.execute(
                f"UPDATE awaiting_replies SET status = 'expired', {_CLEAR_REPLY}, created_at = ?, resolved_at = ? "
                "WHERE status = 'waiting' AND seen_at < ?", (utc_stamp(now), utc_stamp(now), before(AWAITING_KEEP_DAYS)),
            )
            done = await db.execute(
                "DELETE FROM awaiting_replies WHERE status != 'waiting' AND resolved_at < ?",
                (before(AWAITING_DONE_KEEP_DAYS),),
            )
            # 📥: a year-old row goes; one quiet for INBOX_KEEP_DAYS keeps only who and what, not the words.
            inbox_done = await db.execute(
                "DELETE FROM inbox_items WHERE updated_at < ?", (before(INBOX_DONE_KEEP_DAYS),)
            )
            inbox_gone = await db.execute(
                f"UPDATE inbox_items SET status = CASE status WHEN 'waiting' THEN 'expired' ELSE status END, "
                f"{_INBOX_CLEAR}, resolved_at = COALESCE(resolved_at, ?) "
                "WHERE updated_at < ? AND (text != '' OR subject != '' OR name != '' OR username != '' "
                "OR status = 'waiting')",
                (utc_stamp(now), before(INBOX_KEEP_DAYS)),
            )
            await db.execute("DELETE FROM inbox_cards WHERE item_id NOT IN (SELECT id FROM inbox_items)")
            await db.execute("DELETE FROM sent_messages WHERE sent_at < ?", (before(SENT_KEEP_DAYS),))
            await db.execute("DELETE FROM comment_arrivals WHERE quarter < ?", (before(SENT_KEEP_DAYS),))
            # The first line of a conversation that is still here stays: init would write it anew.
            await db.execute("DELETE FROM inbox_arrivals WHERE item_id NOT IN (SELECT id FROM inbox_items)")
            await db.execute("DELETE FROM group_authors WHERE last_seen < ?", (before(AUTHORS_KEEP_DAYS),))
            await db.commit()
        return {
            "inbox_items": inbox_gone.rowcount + inbox_done.rowcount,
            "comment_reviews": ok.rowcount + flagged.rowcount,
            "channel_events": events.rowcount,
            "pending_notifications": held.rowcount,
            "api_usage": usage.rowcount,
            "awaiting_replies": expired.rowcount + done.rowcount,
        }

    async def add_api_usage(self, model: str, input_tokens: int, output_tokens: int, day: date | None = None) -> None:
        """One billed call of the comment check, added to its day and model."""
        key = (day or utcnow().date()).isoformat()
        await self._run(
            """
            INSERT INTO api_usage (day, model, calls, input_tokens, output_tokens) VALUES (?, ?, 1, ?, ?)
            ON CONFLICT (day, model) DO UPDATE SET calls = calls + 1,
                input_tokens = input_tokens + excluded.input_tokens,
                output_tokens = output_tokens + excluded.output_tokens
            """,
            (key, model, max(0, input_tokens), max(0, output_tokens)),
        )

    async def api_usage(self, days: int, today: date | None = None) -> list[dict]:
        """Per model, the calls and tokens of the `days` UTC days up to `today`
        (included; the current day by default) — a past week for the report."""
        last = today or utcnow().date()
        since = (last - timedelta(days=days - 1)).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            rows = await (await db.execute(
                """
                SELECT model, SUM(calls) AS calls, SUM(input_tokens) AS input_tokens,
                       SUM(output_tokens) AS output_tokens
                FROM api_usage WHERE day >= ? AND day <= ? GROUP BY model ORDER BY SUM(calls) DESC, model
                """,
                (since, last.isoformat()),
            )).fetchall()
        return [dict(row) for row in rows]

    async def note_author(self, chat_id: int, author_id: int, message_id: int) -> bool:
        """Remember who wrote in the group; True when this is the first message of
        theirs the bot has seen (an edit of that message still is)."""
        now = utc_stamp(utcnow())
        await self._run(
            "INSERT INTO group_authors (chat_id, author_id, message_id, first_seen, last_seen) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (chat_id, author_id) DO UPDATE SET last_seen = excluded.last_seen",
            (chat_id, author_id, message_id, now, now))
        return bool(await self._value(
            "SELECT message_id = ? FROM group_authors WHERE chat_id = ? AND author_id = ?",
            (message_id, chat_id, author_id)))

    async def promo_settled(self, chat_id: int, user_id: int | None, sender_chat_id: int | None) -> bool:
        """Whether an advertising-name card about this author still waits for
        the owner, or he has said the author is fine: either way, not another one."""
        column, author = ("sender_chat_id", sender_chat_id) if user_id is None else ("user_id", user_id)
        return bool(await self._value(
            f"SELECT EXISTS (SELECT 1 FROM comment_reviews WHERE chat_id = ? AND {column} = ? "
            "AND category = 'promo_name' AND label = '') "
            "OR EXISTS (SELECT 1 FROM promo_trusted WHERE chat_id = ? AND author_id = ?)",
            (chat_id, author, chat_id, author),
        ))

    async def set_promo_trusted(
        self, chat_id: int, user_id: int | None, sender_chat_id: int | None, trusted: bool,
    ) -> None:
        """The owner's word about an author with an advertising name. Kept apart
        from the review: an edit rewrites that row, and prune() drops it."""
        author = sender_chat_id if user_id is None else user_id
        await self._run(
            "INSERT OR IGNORE INTO promo_trusted (chat_id, author_id) VALUES (?, ?)" if trusted
            else "DELETE FROM promo_trusted WHERE chat_id = ? AND author_id = ?", (chat_id, author),
        )

    # --- life of the channel (bot/monitors/channel.py) ----------------------

    async def add_channel_event(
        self, chat_id: int, kind: str, user_id: int, user_name: str, via: str, occurred_at: datetime
    ) -> bool:
        """A join or a leave; False when this very event is already stored
        (Telegram re-delivered the update)."""
        stamp = occurred_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return (await self._run(
            """
            INSERT OR IGNORE INTO channel_events (chat_id, kind, user_id, user_name, via, occurred_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (chat_id, kind, user_id, user_name, via, stamp),
        )).rowcount == 1

    async def add_channel_post(self, chat_id: int, message_id: int, kind: str, posted_at: datetime) -> bool:
        """A new post; False when it is already stored. A row made earlier by
        the post's reactions gets its kind and date."""
        stamp = posted_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        return (await self._run(
            """
            INSERT INTO channel_posts (chat_id, message_id, kind, posted_at) VALUES (?, ?, ?, ?)
            ON CONFLICT (chat_id, message_id) DO UPDATE
                SET kind = excluded.kind, posted_at = excluded.posted_at
                WHERE channel_posts.posted_at IS NULL
            """,
            (chat_id, message_id, kind, stamp),
        )).rowcount == 1

    async def set_post_reactions(
        self, chat_id: int, message_id: int, total: int, reactions_json: str, at: datetime
    ) -> None:
        """The current reactions of a post (a snapshot, not a delta); a post
        the bot never saw posted gets a row without a date."""
        stamp = at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        await self._run(
            """
            INSERT INTO channel_posts (chat_id, message_id, reactions, reactions_json, reacted_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (chat_id, message_id) DO UPDATE
                SET reactions = excluded.reactions, reactions_json = excluded.reactions_json,
                    reacted_at = excluded.reacted_at
            """,
            (chat_id, message_id, total, reactions_json, stamp),
        )

    async def channel_has_data(self) -> bool:
        async with aiosqlite.connect(self._db_path) as db:
            events = await _scalar(db, "SELECT COUNT(*) FROM channel_events")
            posts = await _scalar(db, "SELECT COUNT(*) FROM channel_posts")
            return bool(events or posts)

    async def channel_counts(self, since: datetime, until: datetime | None = None) -> dict[str, int]:
        """Joins, leaves and posts in [since, until) — until now by default —
        and the reactions the posts of that period have gathered. The weekly
        report counts the joins between the two follower counts it compares.
        An album is one post: Telegram sends each of its photos as a message
        of its own, all with the album's second — so posts are counted by
        their second (until 1.23.0 a 10-photo album read «12 постов»)."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        end = (until or utcnow() + timedelta(days=1)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        async with aiosqlite.connect(self._db_path) as db:
            joins = await _scalar(
                db, "SELECT COUNT(*) FROM channel_events WHERE kind = 'join' AND occurred_at >= ? AND occurred_at < ?",
                (stamp, end),
            )
            leaves = await _scalar(
                db, "SELECT COUNT(*) FROM channel_events WHERE kind = 'leave' AND occurred_at >= ? AND occurred_at < ?",
                (stamp, end),
            )
            posts, reactions = await (
                await db.execute(
                    "SELECT COUNT(DISTINCT posted_at), COALESCE(SUM(reactions), 0) FROM channel_posts "
                    "WHERE posted_at >= ? AND posted_at < ?",
                    (stamp, end),
                )
            ).fetchone()
        return {"joins": joins, "leaves": leaves, "posts": posts, "reactions": reactions}

    async def channel_sources(self, since: datetime) -> list[tuple[str, int]]:
        """Where the joins since then came from: (via, count), most first."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        async with aiosqlite.connect(self._db_path) as db:
            rows = await (
                await db.execute(
                    """
                    SELECT via, COUNT(*) AS n FROM channel_events
                    WHERE kind = 'join' AND occurred_at >= ?
                    GROUP BY via ORDER BY n DESC, via ASC
                    """,
                    (stamp,),
                )
            ).fetchall()
        return [(row[0], row[1]) for row in rows]

    async def channel_top_posts(self, since: datetime, limit: int) -> list[dict]:
        """The posts since then with the most reactions."""
        stamp = since.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            rows = await (
                await db.execute(
                    """
                    SELECT * FROM channel_posts
                    WHERE reactions > 0
                      AND (posted_at >= ? OR (posted_at IS NULL AND reacted_at >= ?))
                    ORDER BY reactions DESC, message_id DESC LIMIT ?
                    """,
                    (stamp, stamp, limit),
                )
            ).fetchall()
        return [dict(r) for r in rows]

    async def channel_last_activity(self) -> str | None:
        """When the channel last showed a sign of life — a join or a leave, a
        post, a reaction — as stored; None before the first."""
        return await self._value("""
            SELECT MAX(at) FROM (
                SELECT MAX(occurred_at) AS at FROM channel_events
                UNION ALL SELECT MAX(posted_at) FROM channel_posts
                UNION ALL SELECT MAX(reacted_at) FROM channel_posts
            )""")

    async def channel_recent_events(self, limit: int) -> list[dict]:
        return await self._rows("SELECT * FROM channel_events ORDER BY occurred_at DESC, id DESC LIMIT ?", (limit,))

    async def review_stats(self, days: int = 30, since: datetime | None = None, until: datetime | None = None) -> dict:
        """The accuracy table: how many comments were checked, and per category
        how many were flagged, acted on, confirmed and marked false — over the
        last `days`, or over [since, until) (the weekly report's dates).
        removed: deleted by the bot itself; gone: a flagged comment that was
        gone before the bot or the owner did anything; gone_ok: one the model called fine."""
        start = (since or utcnow() - timedelta(days=days)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        end = (until or utcnow() + timedelta(days=1)).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            total = await _scalar(
                db, "SELECT COUNT(*) FROM comment_reviews WHERE reviewed_at >= ? AND reviewed_at < ?", (start, end)
            )
            rows = await (
                await db.execute(
                    """
                    SELECT category,
                           COUNT(*) AS flagged,
                           SUM(action IN ('deleted', 'banned')) AS acted,
                           SUM(label = 'confirmed') AS confirmed,
                           SUM(label = 'false_positive') AS false_positive
                    FROM comment_reviews
                    WHERE reviewed_at >= ? AND reviewed_at < ? AND category != 'ok'
                    GROUP BY category
                    """,
                    (start, end),
                )
            ).fetchall()
            fate = await (await db.execute(
                """
                SELECT COALESCE(SUM(auto = 1 AND action IN ('deleted', 'banned', 'unbanned')), 0) AS removed,
                       COALESCE(SUM(gone_at IS NOT NULL AND category != 'ok'), 0) AS gone,
                       COALESCE(SUM(gone_at IS NOT NULL AND category = 'ok'), 0) AS gone_ok
                FROM comment_reviews WHERE reviewed_at >= ? AND reviewed_at < ?
                """, (start, end))).fetchone()
        return {"checked": total, "categories": {r["category"]: dict(r) for r in rows}, **dict(fate)}
