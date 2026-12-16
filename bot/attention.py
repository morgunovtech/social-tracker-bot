"""What needs the owner now: the top of the home screen.

The home screen used to be the follower report with a few lines added under
it, while the bot came to watch far more: a security mail of the day sat on
🛡 Безопасность, a push the site refused in ⚙️ Настройки, a source of the
reputation report that did not answer in a message a week old. This module
gathers the problems the checks already keep, one line each, the most urgent
first (BOT_PRINCIPLES §1: 🔴 act now, 🟠 act later, ⚠️ could not check). It
decides nothing new: every level is the check's own.

Not here on purpose: a comment card waiting for a tap is its own message with
its buttons, and an alert that rang is in the chat — the home screen lists
states, not the messages about them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from bot import mailbox, monitors, platforms, reputation, security_log, tofs_status, watchdog
from bot.callbacks import CONNECTIONS, INSTAGRAM, LINKEDIN, MAIL, REPLIES, REPUTATION, SECURITY
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.monitors import CRITICAL, UNCHECKED, WARNING, hygiene, outgoing, replies
from bot.reporter import day_month

CRITICAL_LEVEL, WARNING_LEVEL, UNCHECKED_LEVEL = "critical", "warning", "unchecked"
ICONS = {CRITICAL_LEVEL: CRITICAL, WARNING_LEVEL: WARNING, UNCHECKED_LEVEL: UNCHECKED}
_ORDER = {CRITICAL_LEVEL: 0, WARNING_LEVEL: 1, UNCHECKED_LEVEL: 2}
# A security event stays on the home screen this long, or until 🛡 Безопасность
# is opened (SEEN_KEY): the bot has no other sign that the owner saw it.
EVENT_DAYS = 7
SEEN_KEY = "security_seen_at"
# How many lines the home screen shows; the rest are «…и ещё N».
SHOWN = 3
# A reputation source that failed on these needs the owner (a key, words);
# anything else (a timeout, a server error) is «could not check».
_REP_ACTIONABLE = frozenset({"key", "token", "yandex_rights", "no_sites", "no_words"})
# Which screen fixes a network's problem.
_NETWORK_SCREEN = {"instagram": INSTAGRAM, "linkedin": LINKEDIN}


@dataclass(frozen=True)
class Item:
    level: str    # CRITICAL_LEVEL, WARNING_LEVEL or UNCHECKED_LEVEL
    text: str     # one line in the chat language, without the icon
    screen: str   # the callback of the screen where it is fixed

    @property
    def line(self) -> str:
        return f"{ICONS[self.level]} {self.text}"


async def _networks(db: Database, config: Config) -> list[Item]:
    """The status TofsDevOps shows for each network: unreadable profile 🔴,
    token, cookie, a failed or stale collection, a drop 🟠."""
    errors = await tofs_status.last_errors(db)
    found = []
    for platform in platforms.enabled(config):
        status = await tofs_status.platform_status(db, config, platform, errors)
        if status["level"] in (CRITICAL_LEVEL, WARNING_LEVEL):
            found.append(Item(status["level"], f"{platform.label}: {status['text']}",
                              _NETWORK_SCREEN.get(platform.id, CONNECTIONS)))
    return found


async def _security_events(db: Database) -> list[Item]:
    """🔴/🟠 events of the security log from the last EVENT_DAYS days that came
    after 🛡 Безопасность was last opened. The same line twice (two sign-in
    mails from one network) is one line with «×2» and the newest day."""
    since = utcnow() - timedelta(days=EVENT_DAYS)
    seen = await db.get_setting(SEEN_KEY)
    if seen:
        try:
            since = max(since, parse_utc(seen))
        except ValueError:
            pass
    seen_lines: dict[tuple[str, str], list] = {}      # (level, line) → [count, newest day]
    for event in await db.recent_events(20):
        try:
            at = parse_utc(event["occurred_at"])
        except (ValueError, TypeError):
            continue
        if at <= since:
            continue
        text = security_log.line(event["detail"])
        for level in (CRITICAL_LEVEL, WARNING_LEVEL):
            if text.startswith(ICONS[level]):
                entry = seen_lines.setdefault((level, text[len(ICONS[level]):].strip()), [0, at])
                entry[0] += 1
                entry[1] = max(entry[1], at)
                break
    found = []
    for (level, what), (count, at) in seen_lines.items():
        if count > 1:
            what = t("{what} ×{n}").format(what=what, n=count)
        found.append(Item(level, t("{what} — {day}").format(what=what, day=day_month(at.date())), SECURITY))
    return found


async def _hygiene(db: Database, config: Config) -> list[Item]:
    """The worst known problem of the security checklist."""
    if not await monitors.is_on(db, config, "hygiene"):
        return []
    summary = await hygiene.overall(db, config)
    worst = hygiene.worst(summary) if summary else None
    return [Item(WARNING_LEVEL, worst, SECURITY)] if worst else []


async def _outgoing(db: Database, config: Config) -> list[Item]:
    """A delivery that has not landed for a day (the outgoing monitor's own bar),
    only for the targets set up now — as ⚙️ Настройки lists them."""
    if not await monitors.is_on(db, config, outgoing.MONITOR_ID):
        return []
    targets = []
    if config.site_ingest_url and config.site_ingest_token:
        targets.append(outgoing.SITE)
    address = await watchdog.url(db, config)
    if address:
        targets.append(outgoing.TOFS if tofs_status.is_tofs_url(address) else outgoing.WATCHDOG)
    found = []
    for target in targets:
        state = await outgoing.state(db, target, config)
        try:
            since = parse_utc(state["fail_since"]) if state.get("fail_since") else None
        except ValueError:
            since = None
        if since is None or utcnow() - since < outgoing.ALERT_AFTER:
            continue
        spec = outgoing.TARGETS[target]
        found.append(Item(WARNING_LEVEL, t("{what}: не доходят — {reason}").format(
            what=t(spec.what), reason=outgoing.reason(state.get("error") or "error")), spec.screen))
    return found


async def _mailbox(db: Database, config: Config) -> list[Item]:
    """The separate mailbox refuses its app password: no security mail is read."""
    if not await monitors.is_on(db, config, "mail"):
        return []
    if await db.get_setting(mailbox.ERROR_KEY) == mailbox.AUTH:
        return [Item(WARNING_LEVEL, t("Почта для писем безопасности не принимает пароль приложения"), MAIL)]
    return []


async def _reputation(db: Database, config: Config) -> list[Item]:
    """A source of the last reputation report that did not answer, while it is on."""
    data = await reputation.last(db)
    found = []
    for monitor_id, code in ((data or {}).get("failed") or {}).items():
        source = reputation.BY_MONITOR.get(monitor_id)
        if source is None or not await monitors.is_on(db, config, monitor_id):
            continue
        level = WARNING_LEVEL if code in _REP_ACTIONABLE else UNCHECKED_LEVEL
        found.append(Item(level, t("{source}: отчёт о репутации без данных — {reason}").format(
            source=t(source.label), reason=reputation.reason(code)), REPUTATION))
    return found


def waiting_line(late: list[dict]) -> str:
    """«25 комментариев ждут твоего ответа больше 8 ч: YouTube 20, Telegram 5»
    — whose and where, the most first; one network: «3 комментария в YouTube
    ждут…». Until 1.35.0 «Без ответа дольше 8 ч: 25 комментариев»."""
    by: dict[str, int] = {}
    for row in late:
        by[row["network"]] = by.get(row["network"], 0) + 1
    n = len(late)
    comments = plural(n, "комментарий", "комментария", "комментариев")
    wait = plural(n, "ждёт", "ждут", "ждут")
    if len(by) == 1:
        return t("{n} {comments} в {network} {wait} твоего ответа больше 8 ч").format(
            n=n, comments=comments, network=replies.LABELS[next(iter(by))], wait=wait)
    split = ", ".join(f"{replies.LABELS[net]} {k}" for net, k in sorted(by.items(), key=lambda kv: -kv[1]))
    return t("{n} {comments} {wait} твоего ответа больше 8 ч: {split}").format(
        n=n, comments=comments, wait=wait, split=split)


async def _replies(db: Database, config: Config) -> list[Item]:
    """Comments waiting longer than 8 hours for the owner's answer (🟠), and a
    network whose comments cannot be read for want of access (⚠️)."""
    if not await monitors.is_on(db, config, replies.MONITOR_ID):
        return []
    found = []
    if late := replies.overdue(await db.awaiting()):
        found.append(Item(WARNING_LEVEL, waiting_line(late), REPLIES))
    state = await replies.state(db)
    for network in monitors.reply_networks(config):
        if (state.get(network) or {}).get("error") in (replies.NO_ACCESS, replies.NO_TOKEN):
            found.append(Item(UNCHECKED_LEVEL, t("{network}: нет доступа к комментариям").format(
                network=replies.LABELS[network]), REPLIES))
    return found


async def items(db: Database, config: Config, events: bool = True) -> list[Item]:
    """Every open problem, 🔴 first, then 🟠, then ⚠️; within a level in the
    order above: the networks, the security mails, the checklist, the
    deliveries, the mailbox, the reputation report. events=False leaves the
    security mails and profile changes out: «🧾 Итоги недели» lists the
    week's in a section of their own."""
    found = [
        *await _networks(db, config),
        *(await _security_events(db) if events else []),
        *await _hygiene(db, config),
        *await _outgoing(db, config),
        *await _mailbox(db, config),
        *await _reputation(db, config),
        *await _replies(db, config),
    ]
    return sorted(found, key=lambda item: _ORDER[item.level])


async def mark_security_seen(db: Database) -> None:
    """🛡 Безопасность was opened: its events leave the home screen."""
    await db.set_setting(SEEN_KEY, utcnow().isoformat())
