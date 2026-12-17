"""Networks connected from the chat (⚙️ → 🔌 Подключения → «➕ …»).

What names a network — the Telegram channel, the YouTube channel and its API
key, the Instagram @username, the LinkedIn profile, the GitHub login — used
to live only in .env, which on a hosted install means a trip to the panel's
variables. Each
can now be sent to the bot as a message: it is checked (a live request where
one exists), kept in the database and laid over the config, so collection
starts without a restart. A value set in the chat wins over .env (chat beats
.env, BOT_PRINCIPLES §5); «-» removes it and the variable is in force again.

The YouTube key is a secret: its message is deleted, the Sunday backup is
made without it (db._SECRET_SETTINGS) and the log redactor reads it from the
config like the one from .env.
"""

from __future__ import annotations

import json
import re

from bot.config import Config
from bot.db import Database

# Config attribute → the settings key it is kept under.
KEYS = {
    "telegram_channel_id": "conn_telegram_channel_id",
    "youtube_channel_id": "conn_youtube_channel_id",
    "youtube_api_key": "conn_youtube_api_key",
    "instagram_username": "conn_instagram_username",
    "linkedin_profile_url": "conn_linkedin_profile_url",
    "github_username": "conn_github_username",
    # The Claude key of the comment check (💬 Комментарии): a secret, like the YouTube key.
    "anthropic_api_key": "conn_anthropic_api_key",
    # Security emails (✉️ Письма безопасности): a separate mailbox and its app
    # password (a secret), or one's own mail-worker and its token (a secret).
    "mailbox_address": "conn_mailbox_address",
    "mailbox_password": "conn_mailbox_password",
    "security_mail_url": "conn_security_mail_url",
    "security_mail_token": "conn_security_mail_token",
    # 📥 Входящие: the contact bot's token (a secret).
    "inbox_bot_token": "conn_inbox_bot_token",
}
REMOVE = "-"

_TG_NAME = re.compile(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{3,31})/?$|^@?([A-Za-z][A-Za-z0-9_]{3,31})$")
_TG_ID = re.compile(r"^-100\d{5,15}$")
_TG_INVITE = re.compile(r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)\S+$")
_YT_ID = re.compile(r"(UC[A-Za-z0-9_-]{22})")
_YT_KEY = re.compile(r"^[A-Za-z0-9_-]{30,60}$")
_IG_NAME = re.compile(r"^(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?(?:\?.*)?$|^@?([A-Za-z0-9._]{1,30})$")
_ANTHROPIC_KEY = re.compile(r"^sk-ant-[A-Za-z0-9_-]{20,200}$")
_GH_NAME = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/?(?:[?#].*)?$"
                      r"|^@?([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))$")
_LI_URL = re.compile(r"^(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/(in/[^/?#\s]{2,100})/?(?:[?#].*)?$", re.IGNORECASE)


def telegram_channel(raw: str) -> str | None:
    """@username (also from a t.me link) or the -100… id; None when neither."""
    value = raw.strip()
    if _TG_ID.match(value):
        return value
    m = _TG_NAME.match(value)
    return f"@{m.group(1) or m.group(2)}" if m else None


def invite_link(raw: str) -> bool:
    """A t.me/+… (or the older t.me/joinchat/…) link: it opens a channel but
    does not name it — the bot can't tell which channel it is."""
    return bool(_TG_INVITE.match(raw.strip()))


def youtube_channel(raw: str) -> str | None:
    """The UC… id, also out of a youtube.com/channel/UC… link."""
    value = raw.strip()
    m = _YT_ID.fullmatch(value) or re.search(r"youtube\.com/channel/" + _YT_ID.pattern, value)
    return m.group(1) if m else None


def youtube_key(raw: str) -> str | None:
    value = raw.strip()
    return value if _YT_KEY.match(value) else None


def instagram_username(raw: str) -> str | None:
    m = _IG_NAME.match(raw.strip())
    return (m.group(1) or m.group(2)).lower() if m else None


def github_username(raw: str) -> str | None:
    """The login, also out of a github.com/<login> link."""
    m = _GH_NAME.match(raw.strip())
    return m.group(1) or m.group(2) if m else None


def anthropic_key(raw: str) -> str | None:
    """A Claude API key as the Console shows it (sk-ant-…); spaces a copy brought along are dropped."""
    value = "".join(raw.split())
    return value if _ANTHROPIC_KEY.match(value) else None


_BOT_TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,50}$")


def bot_token(raw: str) -> str | None:
    """A token as @BotFather gives it (123456:AA…); spaces a copy brought along are dropped."""
    value = "".join(raw.split())
    return value if _BOT_TOKEN.match(value) else None


def worker_url(raw: str) -> str | None:
    """The mail-worker's https:// address, without a trailing slash."""
    value = raw.strip().rstrip("/")
    return value if re.match(r"^https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s?#]*)?$", value) else None


def linkedin_url(raw: str) -> str | None:
    m = _LI_URL.match(raw.strip())
    return f"https://www.linkedin.com/{m.group(1)}/" if m else None


def _env(config: Config) -> dict[str, str | None]:
    """What .env said, remembered on the config object itself the first time
    it is asked for: «-» in the chat brings these values back."""
    env = getattr(config, "_connections_env", None)
    if env is None:
        env = {attr: getattr(config, attr) for attr in KEYS}
        object.__setattr__(config, "_connections_env", env)
    return env


async def restore(config: Config, db: Database) -> None:
    """At startup: lay what the chat set over the config read from .env."""
    _env(config)
    for attr, key in KEYS.items():
        stored = (await db.get_setting(key) or "").strip()
        if stored:
            object.__setattr__(config, attr, stored)


async def save(config: Config, db: Database, **values: str) -> None:
    """Keep the values and put them to work at once."""
    _env(config)
    for attr, value in values.items():
        await db.set_setting(KEYS[attr], value)
        object.__setattr__(config, attr, value)


async def remove(config: Config, db: Database, *attrs: str) -> None:
    """Forget what the chat set: the value from .env (or nothing) is back."""
    env = _env(config)
    for attr in attrs:
        await db.set_setting(KEYS[attr], "")
        object.__setattr__(config, attr, env[attr])


async def from_chat(db: Database, attr: str) -> bool:
    return bool((await db.get_setting(KEYS[attr]) or "").strip())


# The channel's title, kept when it is connected from the chat: a private
# channel is known to the bot only by its -100… id, which says nothing.
TELEGRAM_TITLE = "telegram_channel_title"


async def remember_title(db: Database, channel: str, title: str) -> None:
    await db.set_setting(TELEGRAM_TITLE, json.dumps({"id": channel, "title": title}, ensure_ascii=False))


async def telegram_title(db: Database, config: Config) -> str:
    """The title kept for the connected channel; "" when another channel is
    connected now (.env, or an older version of the bot) or none was kept."""
    try:
        kept = json.loads(await db.get_setting(TELEGRAM_TITLE) or "{}")
    except ValueError:
        return ""
    if not isinstance(kept, dict) or kept.get("id") != config.telegram_channel_id:
        return ""
    return str(kept.get("title") or "")
