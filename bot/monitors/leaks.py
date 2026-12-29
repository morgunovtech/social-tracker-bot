"""Breaches of the owner's email addresses — Have I Been Pwned (haveibeenpwned.com).

Both ways in, as the owner chose (2026-12-01):

• HIBP's own free notification mails («Notify me» on the site), forwarded to
  the bot like any security mail: bot/monitors/mail.py knows the sender and
  says «почта в утечке». New breaches only, from the day of the subscription.
• With a key of HIBP's paid API (the Core 1 plan, from $4.39 a month, sent in
  the chat), once a week the addresses the owner gives are looked up: the old
  breaches too, on the 🔓 Утечки screen; a new one is an alert.

Only the addresses leave the server, to haveibeenpwned.com. Passwords never:
the bot does not take them (BOT_PRINCIPLES), and checking a password against
breaches is the password manager's job — Google's Password Checkup, 1Password's
Watchtower. The screen says so.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from urllib.parse import quote

import aiohttp
from telegram import Bot

from bot import callbacks, humanize, monitors, notifier
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import t
from bot.notifier import Priority

logger = logging.getLogger(__name__)

MONITOR_ID = "leaks"
KEY = "hibp_api_key"            # the key; a secret: out of backups and logs (bot/db.py)
EMAILS_KEY = "hibp_emails"      # the addresses to look up, comma-separated
STATE_KEY = "hibp_state"        # what the last check found, JSON (state())
EVERY = timedelta(days=7)
DUE_SLACK = timedelta(hours=1)  # the daily job runs at about the same time: a week is not missed by minutes
LATE = timedelta(days=8)        # 🩺: a weekly check older than this did not run on time
MAX_EMAILS = 10
API = "https://haveibeenpwned.com/api/v3/breachedaccount/{account}?truncateResponse=false"
# HIBP's own test address: any valid key gets an answer there, an invalid one 401.
TEST_ACCOUNT = "account-exists@hibp-integration-tests.com"
USER_AGENT = "SocialTracker (https://github.com/morgunovtech/social-tracker-bot)"
PAUSE = 6.5                     # Core 1 takes 10 requests a minute
RETRY_LIMIT = 60.0              # the longest «Retry-After» waited for once
TIMEOUT = aiohttp.ClientTimeout(total=20)
_EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]{2,}")


class Failure(Exception):
    """A check that did not get an answer: code is one of REASONS."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


REASONS = {
    "key": "ключ не подходит — HIBP ответил 401",
    "forbidden": "HIBP отказал в доступе (403)",
    "limit": "слишком частые запросы — HIBP просит подождать",
    "connect": "haveibeenpwned.com не отвечает",
    "http": "HIBP ответил ошибкой",
}


OWNERS = frozenset({"key", "forbidden"})   # failures only the owner mends: the key, the plan


def reason(code: str | None) -> str:
    return t(REASONS.get((code or "http").split(":")[0], REASONS["http"]))


def parse_emails(text: str) -> list[str]:
    """«a@b.c, D@e.f d@e.f» → the addresses, lower case, no repeats, at most MAX_EMAILS."""
    seen: dict[str, None] = {}
    for match in _EMAIL.finditer((text or "").lower()):
        seen.setdefault(match.group(0).strip(".<>()\"'"), None)
    return list(seen)[:MAX_EMAILS]


async def emails(db: Database) -> list[str]:
    return parse_emails(await db.get_setting(EMAILS_KEY) or "")


async def lookup(session: aiohttp.ClientSession, key: str, email: str) -> list[dict]:
    """The breaches HIBP knows for one address; [] for none (HIBP answers 404).
    One wait on «429 Too Many Requests», then a Failure."""
    url = API.format(account=quote(email, safe="@"))
    headers = {"hibp-api-key": key, "user-agent": USER_AGENT}
    for attempt in range(2):
        try:
            async with session.get(url, headers=headers, timeout=TIMEOUT) as resp:
                if resp.status == 404:
                    return []
                if resp.status == 200:
                    found = await resp.json(content_type=None)
                    return found if isinstance(found, list) else []
                if resp.status == 401:
                    raise Failure("key")
                if resp.status == 403:
                    raise Failure("forbidden")
                if resp.status == 429 and attempt == 0:
                    try:
                        wait = float(resp.headers.get("retry-after") or PAUSE)
                    except ValueError:
                        wait = PAUSE
                    await asyncio.sleep(min(max(wait, 1.0), RETRY_LIMIT))
                    continue
                raise Failure("limit" if resp.status == 429 else f"http:{resp.status}")
        except (aiohttp.ClientError, TimeoutError) as e:
            raise Failure("connect") from e
    raise Failure("limit")


async def check_key(session: aiohttp.ClientSession, key: str) -> str | None:
    """None when HIBP takes the key (a request on its test address), else the failure's code."""
    try:
        await lookup(session, key.strip(), TEST_ACCOUNT)
    except Failure as e:
        return e.code
    return None


def _load(raw: str | None) -> dict:
    try:
        state = json.loads(raw or "{}")
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


async def state(db: Database) -> dict:
    """{"checked_at": ISO, "breaches": {address: [breach name, …]},
    "info": {name: {"title", "domain", "date", "passwords"}}, "error": code or None}."""
    return _load(await db.get_setting(STATE_KEY))


def _when(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except ValueError:
        return None


async def due(db: Database, now: datetime | None = None) -> bool:
    last = _when((await state(db)).get("checked_at"))
    return last is None or (now or utcnow()) - last >= EVERY - DUE_SLACK


def _info(row: dict) -> dict:
    return {
        "title": str(row.get("Title") or row.get("Name") or "?"),
        "domain": str(row.get("Domain") or ""),
        "date": str(row.get("BreachDate") or ""),
        "passwords": "Passwords" in (row.get("DataClasses") or []),
    }


def breach_line(email: str, info: dict) -> str:
    """«• me@x.com — LinkedIn (2012), с паролями»."""
    year = info.get("date", "")[:4]
    title = info.get("title") or "?"
    head = f"{title} ({year})" if year else title
    tail = t(", с паролями") if info.get("passwords") else ""
    return f"• {email} — {head}{tail}"


def _new_message(new: list[tuple[str, str]], info: dict[str, dict]) -> str:
    """An alert for breaches the last check did not have."""
    if len(new) == 1:
        email, name = new[0]
        head = t("🟠 Почта в утечке: {email} — {title}").format(email=email, title=info[name]["title"])
    else:
        head = t("🟠 Почта в новых утечках: {n}").format(n=len(new))
    lines = [head, *(breach_line(email, info[name]) for email, name in new)]
    return humanize.alert(lines, "breach", t("Have I Been Pwned, проверка раз в неделю"))


def _first_message(found: dict[str, list[str]], info: dict[str, dict]) -> str:
    """The first check: what is known already, once, not an alert a breach."""
    rows = [(email, name) for email, names in found.items() for name in names]
    if not rows:
        return t("✅ Утечки почты: ни одного из адресов ({n}) нет в известных утечках. Проверяю раз в неделю.").format(
            n=len(found))
    lines = [t("🔓 Утечки почты — первая проверка: {n}").format(n=len(rows))]
    lines += [breach_line(email, info[name]) for email, name in rows]
    lines += ["", t("Это утечки чужих сайтов, где ты заводил аккаунт на эту почту. Где утекли пароли — смени пароль "
                    "там и везде, где он повторялся. О новых утечках скажу сразу.")]
    return "\n".join(lines)


async def check(bot: Bot, config: Config, db: Database, session: aiohttp.ClientSession) -> int:
    """Look every address up; say what is new. Returns the messages sent.
    A failure keeps what was known and is said once (a key HIBP refuses)."""
    key = await db.get_setting(KEY)
    addresses = await emails(db)
    if not key or not addresses:
        return 0
    before = await state(db)
    known: dict[str, list[str]] = before.get("breaches") or {}
    info: dict[str, dict] = dict(before.get("info") or {})
    found: dict[str, list[str]] = {}
    now = utcnow()
    for i, address in enumerate(addresses):
        if i:
            await asyncio.sleep(PAUSE)
        try:
            rows = await lookup(session, key, address)
        except Failure as e:
            logger.warning("HIBP check failed: %s", e.code)
            told = before.get("error") == e.code
            before.update({"error": e.code, "failed_at": now.isoformat()})
            await db.set_setting(STATE_KEY, json.dumps(before, ensure_ascii=False))
            if e.code == "key" and not told:
                await notifier.send(bot, config, db, humanize.alert(
                    t("🟠 Утечки почты: HIBP не принимает ключ"), "breach_key", "401"),
                    Priority.NORMAL, actions=(callbacks.LEAKS,), monitor=MONITOR_ID)
                return 1
            return 0
        names = []
        for row in rows:
            if row.get("Name"):
                names.append(str(row["Name"]))
                info[str(row["Name"])] = _info(row)
        found[address] = names
    first = "checked_at" not in before
    # An address added after the first check is looked up for the first time:
    # its old breaches are what is known already, said quietly like the first
    # check — not an alert about «new» breaches of years ago (until 1.25.5).
    added = {} if first else {address: names for address, names in found.items() if address not in known}
    new = [(address, name) for address, names in found.items() if address in known
           for name in names if name not in known[address]]
    sent = 0
    if first or added:
        if not await notifier.send(bot, config, db, _first_message(found if first else added, info), Priority.DIGEST,
                                   no_preview=True, actions=(callbacks.LEAKS,), monitor=MONITOR_ID):
            return 0
        sent += 1
    if new and not first:
        if not await notifier.send(bot, config, db, _new_message(new, info), Priority.NORMAL, no_preview=True,
                                   actions=(callbacks.LEAKS,), monitor=MONITOR_ID):
            return sent
        sent += 1
    kept = {name for names in found.values() for name in names}
    await db.set_setting(STATE_KEY, json.dumps({
        "checked_at": now.isoformat(), "breaches": found,
        "info": {name: info[name] for name in kept}, "error": None,
    }, ensure_ascii=False))
    return sent


async def run(bot: Bot, config: Config, db: Database, force: bool = False) -> int:
    """The weekly check, from the daily job (force: the screen's button)."""
    if not await monitors.is_on(db, config, MONITOR_ID):
        return 0
    if not force and not await due(db):
        return 0
    async with aiohttp.ClientSession() as session:
        return await check(bot, config, db, session)


async def forget_removed(db: Database, keep: list[str]) -> None:
    """The list changed: what was found for an address no longer in it goes
    from the state at once — the 🔓 screen and 🩺 must not show it for a week."""
    current = await state(db)
    breaches = current.get("breaches") or {}
    left = {address: names for address, names in breaches.items() if address in keep}
    if left != breaches:
        names = {name for found in left.values() for name in found}
        current["breaches"] = left
        current["info"] = {name: row for name, row in (current.get("info") or {}).items() if name in names}
        await db.set_setting(STATE_KEY, json.dumps(current, ensure_ascii=False))


async def forget_failure(db: Database) -> None:
    """A new key: the old one's failure is not this one's."""
    current = await state(db)
    if current.get("error"):
        current["error"] = None
        await db.set_setting(STATE_KEY, json.dumps(current, ensure_ascii=False))
