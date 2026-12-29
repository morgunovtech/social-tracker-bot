from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass, field, replace
from zoneinfo import available_timezones

from dotenv import load_dotenv

from bot import backup_link, platforms
from bot.classifier import DEFAULT_MODEL as DEFAULT_COMMENTS_MODEL
from bot.i18n import LANGUAGES

load_dotenv()


DOW_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# Comment checks per day unless COMMENTS_DAILY_LIMIT says otherwise (0 = no limit):
# a spam wave must not turn into an unbounded API bill. The model itself is
# classifier.DEFAULT_MODEL, re-exported here as DEFAULT_COMMENTS_MODEL.
DEFAULT_COMMENTS_DAILY_LIMIT = 300
# The same for 📥 Входящие: messages sorted by Claude per day unless
# INBOX_DAILY_LIMIT says otherwise (0 = no limit). Anyone can write to the
# contact bot; past the limit a message comes unsorted, without a call.
DEFAULT_INBOX_DAILY_LIMIT = 100
# The zone of the schedule when neither the chat nor TIMEZONE set one: it
# follows the chat language (BOT_PRINCIPLES §5).
DEFAULT_DOW = "sat"
DEFAULT_TZ = {"ru": "Europe/Moscow", "en": "UTC"}


# What @BotFather gives: the bot's id, a colon and the secret. The value is
# never repeated in an error — it may be a real token with a typo in it.
_TOKEN_SHAPE = re.compile(r"^\d+:\S+$")


@dataclass(frozen=True)
class Wrong:
    """A variable the bot could not read and what it took instead. The value
    itself is never repeated: it may be a secret put into the wrong line."""

    name: str
    expected: str              # Russian, a key of bot/i18n.py
    used: str                  # "" — as if it were not set
    limits: dict = field(default_factory=dict)


# What a variable has to be, when it is not.
NUMBER = "целое число от {lo} до {hi}"
DAYS = "дни недели: sat, mon,thu, mon-fri или daily"
ZONE = "часовой пояс, например Europe/Moscow"
LANGUAGE = "язык: ru или en"
CHAT = "число, например -1001234567890"
SWITCH = "1 (да) или 0 (нет)"
LINK = "ссылка: начинается с https://"


def _bot_token() -> str:
    """BOT_TOKEN, or a stop with what to do: the placeholder copied from
    .env.example used to end in a python-telegram-bot traceback."""
    raw = (os.getenv("BOT_TOKEN") or "").strip()
    if not raw:
        raise RuntimeError("Missing required env variable: BOT_TOKEN — the token @BotFather gave you, «123456:ABC…»")
    if not _TOKEN_SHAPE.match(raw):
        raise RuntimeError(
            "BOT_TOKEN is not a bot token yet (still the placeholder from .env.example?): "
            "paste the one @BotFather gave you, «123456:ABC…», into .env or the Railway variables"
        )
    return raw


def normalize_dow(value: str) -> str:
    """Validate and normalize a day-of-week expression for APScheduler.

    Accepts: 'daily', '*', 'all', 'sat', 'mon,thu', 'mon-fri'.
    Returns canonical form. Raises ValueError on invalid input.
    """
    v = value.strip().lower()
    if v in ("daily", "*", "all"):
        return "*"

    # Range: mon-fri
    if "-" in v and "," not in v:
        a, _, b = v.partition("-")
        if a.strip() in DOW_ORDER and b.strip() in DOW_ORDER:
            return f"{a.strip()}-{b.strip()}"
        raise ValueError(f"Invalid day range: {value}")

    parts = [p.strip() for p in v.split(",") if p.strip()]
    if not parts or any(p not in DOW_ORDER for p in parts):
        raise ValueError(f"Invalid day-of-week: {value}")
    return ",".join(parts)


@functools.cache
def _zones() -> dict[str, str]:
    return {name.lower(): name for name in available_timezones()}


def normalize_tz(value: str) -> str:
    """The canonical IANA name of a time zone: 'europe/moscow' -> 'Europe/Moscow'.

    Raises ValueError for a name the tz database doesn't have.
    """
    name = _zones().get(value.strip().lower())
    if name is None:
        raise ValueError(f"Unknown time zone: {value}")
    return name


def _int(wrong: list[Wrong], name: str, default: int, lo: int, hi: int, *, legacy: str | None = None) -> int:
    """A whole number from lo to hi; an empty variable means the default
    (every optional variable in .env.example is left empty, this one too).
    legacy is an older name of the same variable, read when the current one
    is empty. A value that is no such number: the default, and a line in wrong."""
    raw = (os.getenv(name) or "").strip()
    if not raw and legacy:
        name, raw = legacy, (os.getenv(legacy) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = lo - 1
    if lo <= value <= hi:
        return value
    wrong.append(Wrong(name, NUMBER, str(default), {"lo": lo, "hi": hi}))
    return default


def _flag(wrong: list[Wrong], name: str, default: bool) -> bool:
    """1 or 0; empty — the default."""
    raw = (os.getenv(name) or "").strip()
    if raw in ("0", "1"):
        return raw == "1"
    if raw:
        wrong.append(Wrong(name, SWITCH, str(int(default))))
    return default


def first_url(text: str) -> str | None:
    """The first http(s) URL in a text. Tolerates a whole pasted line such as
    `&& curl -fsS https://…`, the way TofsDevOps shows a heartbeat."""
    match = re.search(r"https?://[^\s'\"]+", text or "")
    return match.group(0) if match else None


def _url(wrong: list[Wrong], name: str) -> str | None:
    raw = (os.getenv(name) or "").strip()
    url = first_url(raw)
    if raw and not url:
        wrong.append(Wrong(name, LINK, ""))
    return url


def _report_dow(wrong: list[Wrong]) -> str:
    raw = (os.getenv("REPORT_DOW") or "").strip() or DEFAULT_DOW
    try:
        return normalize_dow(raw)
    except ValueError:         # kept as it is, it would silently never match a report day
        wrong.append(Wrong("REPORT_DOW", DAYS, DEFAULT_DOW))
        return DEFAULT_DOW


def _report_tz(wrong: list[Wrong], lang: str) -> str:
    """TIMEZONE, or REPORT_TZ — its name before 1.5.0, read when TIMEZONE is
    empty; with neither, the zone of the chat language (DEFAULT_TZ)."""
    name = "TIMEZONE" if (os.getenv("TIMEZONE") or "").strip() else "REPORT_TZ"
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return DEFAULT_TZ[lang]
    try:
        return normalize_tz(raw)
    except ValueError:
        wrong.append(Wrong(name, ZONE, DEFAULT_TZ[lang]))
        return DEFAULT_TZ[lang]


def _lang(wrong: list[Wrong]) -> str:
    raw = (os.getenv("BOT_LANG") or "").strip().lower() or "ru"
    if raw in LANGUAGES:
        return raw
    wrong.append(Wrong("BOT_LANG", LANGUAGE, "ru"))
    return "ru"


def _repo_slug() -> str | None:
    slug = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not slug:
        owner = os.getenv("RAILWAY_GIT_REPO_OWNER", "").strip()
        name = os.getenv("RAILWAY_GIT_REPO_NAME", "").strip()
        slug = f"{owner}/{name}" if owner and name else ""
    return slug or None


def _chat_id(wrong: list[Wrong], name: str) -> int | None:
    """An optional numeric chat id; empty means «not set»."""
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        wrong.append(Wrong(name, CHAT, ""))
        return None


def _admin_chat_id() -> int | None:
    """ADMIN_CHAT_ID is optional: empty means «the first /start is the owner».
    One that is not a number stops the start: taken for empty, it would give
    the bot to the first stranger who writes to it."""
    raw = (os.getenv("ADMIN_CHAT_ID") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise RuntimeError("ADMIN_CHAT_ID is not a number: a Telegram user id is one, such as 123456789") from None


@dataclass(frozen=True)
class Config:
    # Telegram bot (required) and the channel to track (optional)
    bot_token: str
    # The owner. None until the first /start claims the bot (then it is kept in
    # the DB); ADMIN_CHAT_ID in the environment pins the owner and wins over
    # the DB. The one field that changes after start — see set_owner().
    admin_chat_id: int | None
    telegram_channel_id: str | None

    # YouTube (optional: both values or the platform is off)
    youtube_api_key: str | None
    youtube_channel_id: str | None

    # Instagram (optional: off without a username). The access token comes
    # from the chat — «🔑 Прислать токен» on the 📸 Instagram screen (stored in
    # the DB) — or from env.
    instagram_username: str | None
    instagram_access_token: str | None

    # LinkedIn (optional: off without a profile URL)
    linkedin_profile_url: str | None
    linkedin_li_at: str | None  # 'li_at' cookie from logged-in browser session
    linkedin_stale_days: int  # mark manual entry as stale after N days

    # Schedule: the time and the day(s) are in report_tz
    report_hour: int
    report_minute: int
    report_dow: str  # APScheduler day_of_week expression: 'sat', 'mon,thu', '*', etc.
    report_tz: str  # IANA name: 'UTC', 'Europe/Moscow'; TIMEZONE (REPORT_TZ), else by the language
    quiet_if_no_change: bool

    # Chat language: ru (default) or en. Reports, screens, alerts and the bottom buttons.
    # BOT_LANG is the starting value: the language chosen in the chat — or taken
    # from the owner's Telegram at the first /start when BOT_LANG is empty —
    # is kept in the database and wins (handlers.restore_language).
    lang: str

    # Database
    db_path: str

    # Optional push of finalized counts to your own site (POST JSON, Bearer token).
    site_ingest_url: str | None
    site_ingest_token: str | None

    # Dead man's switch: pinged after each successful daily collect
    # (e.g. https://hc-ping.com/<uuid> from healthchecks.io). The fallback:
    # an address set in the chat wins (bot/watchdog.py).
    healthcheck_url: str | None

    # Update awareness (bot/updates.py). Railway provides the commit and the
    # repository by itself; elsewhere pass APP_COMMIT and GITHUB_REPOSITORY.
    app_commit: str
    repo_slug: str | None  # owner/name on GitHub
    github_token: str | None  # optional: only lifts GitHub's rate limit
    update_watch: bool
    # Security emails: the mail-worker that receives forwarded security
    # notifications (see mail-worker/README.md) and its bearer token.
    security_mail_url: str | None
    security_mail_token: str | None
    # Comments of the channel (bot/monitors/comments.py): the Claude API key
    # that classifies them and the model; off without the key. The discussion
    # group is found through the channel (linked_chat_id) unless COMMENTS_CHAT_ID
    # names one.
    anthropic_api_key: str | None
    comments_model: str
    comments_chat_id: int | None
    comments_daily_limit: int  # checks per UTC day, 0 = no limit
    # Security emails from a separate mailbox over IMAP (bot/mailbox.py): set
    # in the chat only (🛡 Безопасность → ✉️ Письма безопасности) and laid
    # over the config by bot/connections.py; the password is an app password.
    mailbox_address: str | None = None
    mailbox_password: str | None = None
    # GitHub (optional: off without a username). Public data: GITHUB_TOKEN
    # above only lifts the rate limit.
    github_username: str | None = None
    # 📥 Входящие (bot/inbox.py): the public contact bot the websites link to,
    # a second bot run in the same process (bot/inbox_bot.py); off without it.
    inbox_bot_token: str | None = None
    inbox_daily_limit: int = DEFAULT_INBOX_DAILY_LIMIT  # messages sorted by Claude per UTC day, 0 = no limit
    # Variables that could not be read: the bot runs on their defaults and says so (bot/start.py).
    # Only BOT_TOKEN and ADMIN_CHAT_ID stop the start.
    wrong: tuple[Wrong, ...] = ()

    @classmethod
    def from_env(cls) -> Config:
        wrong: list[Wrong] = []
        lang = _lang(wrong)
        config = cls(
            bot_token=_bot_token(),
            admin_chat_id=_admin_chat_id(),
            telegram_channel_id=os.getenv("TELEGRAM_CHANNEL_ID") or None,
            youtube_api_key=os.getenv("YOUTUBE_API_KEY") or None,
            youtube_channel_id=os.getenv("YOUTUBE_CHANNEL_ID") or None,
            instagram_username=(os.getenv("INSTAGRAM_USERNAME") or "").strip().lstrip("@") or None,
            instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN") or None,
            linkedin_profile_url=os.getenv("LINKEDIN_PROFILE_URL") or None,
            linkedin_li_at=(os.getenv("LINKEDIN_LI_AT") or "").strip() or None,
            linkedin_stale_days=_int(wrong, "LINKEDIN_STALE_DAYS", 7, 1, 3650),
            # REPORT_HOUR_UTC is its name from before the zone setting.
            report_hour=_int(wrong, "REPORT_HOUR", 8, 0, 23, legacy="REPORT_HOUR_UTC"),
            report_minute=_int(wrong, "REPORT_MINUTE", 0, 0, 59),
            report_dow=_report_dow(wrong),
            report_tz=_report_tz(wrong, lang),
            quiet_if_no_change=_flag(wrong, "QUIET_IF_NO_CHANGE", False),
            lang=lang,
            db_path=os.getenv("DB_PATH", "data/followers.db"),
            site_ingest_url=os.getenv("SITE_INGEST_URL") or None,
            site_ingest_token=(os.getenv("SOCIALBOT_INGEST_TOKEN") or "").strip() or None,
            healthcheck_url=_url(wrong, "HEALTHCHECK_URL"),
            app_commit=(os.getenv("APP_COMMIT") or os.getenv("RAILWAY_GIT_COMMIT_SHA") or "").strip()[:12],
            repo_slug=_repo_slug(),
            github_token=os.getenv("GITHUB_TOKEN") or None,
            update_watch=_flag(wrong, "UPDATE_WATCH", True),
            security_mail_url=(os.getenv("SECURITY_MAIL_URL") or "").rstrip("/") or None,
            security_mail_token=os.getenv("SECURITY_MAIL_TOKEN") or None,
            anthropic_api_key=(os.getenv("ANTHROPIC_API_KEY") or "").strip() or None,
            comments_model=(os.getenv("COMMENTS_MODEL") or "").strip() or DEFAULT_COMMENTS_MODEL,
            comments_chat_id=_chat_id(wrong, "COMMENTS_CHAT_ID"),
            comments_daily_limit=_int(wrong, "COMMENTS_DAILY_LIMIT", DEFAULT_COMMENTS_DAILY_LIMIT, 0, 100_000),
            github_username=(os.getenv("GITHUB_USERNAME") or "").strip().lstrip("@") or None,
            inbox_bot_token=(os.getenv("INBOX_BOT_TOKEN") or "").strip() or None,
            inbox_daily_limit=_int(wrong, "INBOX_DAILY_LIMIT", DEFAULT_INBOX_DAILY_LIMIT, 0, 100_000),
        )
        return replace(config, wrong=tuple(wrong))

    def secrets(self) -> list[str]:
        """The values from .env that must never leave the bot in a text: a log
        line (bot/main.py) or the body of a watchdog's /fail (bot/scheduler.py)."""
        return [self.bot_token, backup_link.token(self.bot_token), self.youtube_api_key or "", self.instagram_access_token or "",
                self.linkedin_li_at or "", self.site_ingest_url or "", self.site_ingest_token or "",
                self.healthcheck_url or "", self.github_token or "", self.security_mail_url or "",
                self.security_mail_token or "", self.anthropic_api_key or "", self.mailbox_password or "",
                self.inbox_bot_token or ""]

    def set_lang(self, lang: str) -> None:
        """The chat language chosen at runtime (the second exception to the
        frozen dataclass, next to set_owner)."""
        object.__setattr__(self, "lang", lang)

    def set_owner(self, user_id: int) -> None:
        """The owner learnt at runtime: the first /start, or the DB at startup.
        The dataclass is frozen so nothing changes under the bot's feet; this
        one field is the exception, and it only ever goes from None to an id."""
        object.__setattr__(self, "admin_chat_id", user_id)

    @property
    def enabled_platforms(self) -> list[str]:
        """Ids of the platforms configured well enough to collect, in report order."""
        return [p.id for p in platforms.enabled(self)]
