"""«🩺 Проверки»: every network, check and delivery, the green ones too.

The home screen and the weekly report say what is wrong and keep quiet about
what is fine: the right default, and the wrong one on the day the owner wants
to see for themselves that everything works. From outside, a quiet check and
a dead one look the same. This screen tells them apart: one line each, with
when it last ran and what it saw.

Green means it ran on time and found nothing — never only «switched on». A
check that is on and has not run for longer than its interval is ⚠️ with the
time it last did (LATE); one that has not run yet is ⏳; off is ⬜, not
connected ➖. The first line counts them, so the answer is there before the
list. Nothing is fetched: the lines read what the checks keep, so the screen
opens at once and says how fresh each answer is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from bot import callbacks as cb
from bot import mailbox, monitors, notifier, platforms, reputation, summary, tofs_status, watchdog
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.monitors import (
    CRITICAL,
    INFO,
    NOT_CONNECTED,
    OFF,
    OK,
    PENDING,
    UNCHECKED,
    UNMARKED,
    WARNING,
    comments,
    hygiene,
    leaks,
    links,
    mail,
    outgoing,
    profile,
    replies,
)
from bot.monitors import github as github_news
from bot.platforms import instagram as ig
from bot.platforms.linkedin import get_active_cookie, get_cookie_age_days
from bot.reporter import _fmt, day_month

# How late a check may be before its line turns ⚠️: a few of its intervals,
# so one slow run is not a false alarm.
PROFILE_LATE = profile.CHECK_INTERVAL * 3
MAIL_LATE = mail.POLL_INTERVAL * mail.UNREACHABLE_AFTER
DAILY_LATE = timedelta(hours=26)
REPLIES_LATE = replies.POLL_INTERVAL * 3
WEEKLY_LATE = timedelta(days=8)

_LEVEL_ICONS = {"critical": CRITICAL, "warning": WARNING, "unknown": PENDING, "ok": OK}


@dataclass(frozen=True)
class Row:
    icon: str
    text: str
    fix: str = ""  # the screen where it is looked into (a callback), "" — none: a line that is not green gets its button


    @property
    def line(self) -> str:
        return f"{self.icon} {self.text}"


def _at(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except (ValueError, TypeError):
        return None


async def _local(db: Database, config: Config, at: datetime) -> str:
    """«08:45» today, «28 ноя» before, in the owner's zone, as «🧾 Итоги
    недели» writes dates: a phone shows about 35 characters of a line, and
    the date of an hour-old check says nothing."""
    tz = await notifier.owner_tz(db, config)
    local = at.astimezone(tz)
    return local.strftime("%H:%M") if local.date() == utcnow().astimezone(tz).date() else day_month(local.date())


def _late(at: datetime | None, every: timedelta, now: datetime) -> bool:
    return at is not None and now - at > every


# ── Networks ────────────────────────────────────────────────────────────────

async def _network(db: Database, config: Config, platform, errors: dict) -> Row:
    """Its state as TofsDevOps shows it and what expires: the Instagram token,
    the LinkedIn cookie. When it was collected is the «Подписчики» line's."""
    status = await tofs_status.platform_status(db, config, platform, errors)
    latest = await db.get_latest(platform.id)
    # A fine network is its number; a problem keeps its words.
    parts = [_fmt(latest["count"]) if status["level"] == "ok" and latest else status["text"]]
    if latest is not None and latest["source"] == "manual" and (at := _at(latest["collected_at"])):
        parts.append(t("вручную {when}").format(when=await _local(db, config, at)))
    if platform.id == "instagram":
        expiry = await ig.get_expiry(db)
        if isinstance(expiry, datetime):
            parts.append(t("токен до {date}").format(
                date=day_month(expiry.astimezone(await notifier.owner_tz(db, config)).date())))
        elif expiry == ig.NEVER:
            parts.append(t("токен бессрочный"))
    if platform.id == "linkedin" and await get_active_cookie(db, config):
        age = await get_cookie_age_days(db)
        if age is not None:
            parts.append(t("cookie {age} дн.").format(age=age))
    fix = {"instagram": cb.INSTAGRAM, "linkedin": cb.LINKEDIN}.get(platform.id, cb.CONNECTIONS)
    return Row(_LEVEL_ICONS.get(status["level"], PENDING), f"{platform.label} — " + " · ".join(parts), fix)


# ── Checks, one per monitor ─────────────────────────────────────────────────

async def _newest_collection(db: Database, config: Config) -> datetime | None:
    found = [_at(row["collected_at"]) for p in platforms.enabled(config) if (row := await db.get_latest(p.id))]
    found = [at for at in found if at]
    return max(found) if found else None


async def _followers(db: Database, config: Config, now: datetime) -> Row:
    newest = await _newest_collection(db, config)
    if newest is None:
        return Row(PENDING, t("сбора ещё не было"))
    when = await _local(db, config, newest)
    if _late(newest, DAILY_LATE, now):
        return Row(UNCHECKED, t("последний сбор {when}").format(when=when))
    return Row(OK, t("сбор {when}").format(when=when))


async def _collection(db: Database, config: Config, now: datetime) -> Row:
    gaps = await summary.collection_gaps(db, config)
    if gaps is None:
        return Row(PENDING, t("сбора ещё не было"))
    if gaps:
        missed = ", ".join(f"{label} {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps)
        return Row(UNCHECKED, t("пропуски: {missed}").format(missed=missed))
    return Row(OK, t("без пропусков"))


async def _github(db: Database, config: Config, now: datetime) -> Row:
    stars = await db.get_latest(github_news.stars_key(config.github_username))
    at = _at(stars["collected_at"]) if stars else None
    if at is None:
        return Row(PENDING, t("проверю при ежедневном сборе"))
    when = await _local(db, config, at)
    return Row(UNCHECKED if _late(at, DAILY_LATE, now) else OK,
               t("⭐ {n}, сверены {when}").format(n=_fmt(stars["count"]), when=when))


async def _profile(db: Database, config: Config, now: datetime) -> Row:
    watched = [p for p in platforms.enabled(config) if p.profile_fields]
    read = {p.label: _at(await db.get_setting(profile.checked_key(p.id))) for p in watched}
    if not any(read.values()):
        return Row(PENDING, t("сверю за 30 мин"))
    changes = [e for e in await db.events_since(now - timedelta(days=summary.DAYS)) if e["kind"] == "profile"]
    tail = t(", правок: {n}").format(n=len(changes)) if changes else ""
    late = [label for label, at in read.items() if at is None or _late(at, PROFILE_LATE, now)]
    if late:
        when = await _local(db, config, min(at for at in read.values() if at))
        return Row(UNCHECKED, t("{labels}: не сверялся с {when}").format(labels=", ".join(late), when=when))
    return Row(OK, t("сверен {when}").format(when=await _local(db, config, max(at for at in read.values() if at)))
               + tail)


async def _links(db: Database, config: Config, now: datetime) -> Row:
    counts, checked = await links.last_check(db)
    if checked is None:
        return Row(PENDING, t("проверю при ежедневном сборе"))
    total = sum(counts.values())
    broken = counts.get(links.BROKEN, 0)
    found = t("{broken} из {n} не открываются").format(broken=broken, n=total) if broken else \
        t("все {n} открываются").format(n=total) if total else t("ссылок нет")
    if _late(checked, links.EVERY + timedelta(days=1), now):
        return Row(UNCHECKED, t("проверка {when}").format(when=await _local(db, config, checked)))
    return Row(WARNING if broken else OK, found)


async def _hygiene(db: Database, config: Config, now: datetime) -> Row:
    s = await hygiene.overall(db, config)
    if s is None:
        return Row(PENDING, t("нет подключённых аккаунтов"))
    line = t("{known} из {total}").format(known=s.known, total=s.total)
    if s.problems:
        n = len(s.problems)
        return Row(WARNING, f"{line}, {n} {plural(n, 'проблема', 'проблемы', 'проблем')}")
    return Row(OK if s.known == s.total else UNMARKED, line)


async def _mail(db: Database, config: Config, now: datetime) -> list[Row]:
    rows = []
    week = [e for e in await db.events_since(now - timedelta(days=summary.DAYS)) if e["kind"] != "profile"]
    tail = t(", тревог за неделю: {n}").format(n=len(week)) if week else ""
    if mailbox.connected(config):
        checked = _at(await db.get_setting(mailbox.CHECKED_KEY))
        error = await db.get_setting(mailbox.ERROR_KEY)
        if error == mailbox.AUTH:
            rows.append(Row(WARNING, t("ящик не принимает пароль")))
        elif checked is None:
            rows.append(Row(PENDING, t("ящик проверю за 5 мин")))
        else:
            when = await _local(db, config, checked)
            icon = UNCHECKED if error or _late(checked, MAIL_LATE, now) else OK
            rows.append(Row(icon, t("ящик {when}").format(when=when) + tail))
    if config.security_mail_url and config.security_mail_token:
        polled = _at(await db.get_setting(mail.POLLED_KEY))
        fails = int(await db.get_setting("mail_fail_streak") or "0")
        if fails >= mail.UNREACHABLE_AFTER:
            rows.append(Row(CRITICAL, t("воркер молчит {n} опросов").format(n=fails)))
        elif polled is None:
            rows.append(Row(PENDING, t("воркер опрошу за 5 мин")))
        else:
            icon = UNCHECKED if fails or _late(polled, MAIL_LATE, now) else OK
            rows.append(Row(icon, t("воркер {when}").format(when=await _local(db, config, polled)) + tail))
    return rows


async def _reputation(db: Database, config: Config, monitor_id: str, now: datetime) -> Row:
    data = await reputation.last(db) or {}
    sent = _at(await db.get_setting(reputation.SENT_KEY))
    code = (data.get("failed") or {}).get(monitor_id)
    if code:
        return Row(WARNING, t("без данных: {reason}").format(reason=reputation.reason(code)))
    if sent is None or monitor_id not in (data.get("totals") or {}):
        return Row(PENDING, t("проверю при ежедневном сборе"))
    day = day_month(sent.astimezone(await notifier.owner_tz(db, config)).date())
    text = t("{n}, обновлено {day}").format(n=_fmt(data["totals"][monitor_id]), day=day)
    return Row(UNCHECKED if _late(sent, WEEKLY_LATE, now) else OK, text)


async def _channel(db: Database, config: Config, now: datetime) -> Row:
    last = _at(await db.channel_last_activity())
    if last is None:
        return Row(PENDING, t("событий ещё не было"))
    return Row(OK, t("событие {when}").format(when=await _local(db, config, last)))


async def _leaks(db: Database, config: Config, now: datetime) -> Row:
    """Have I Been Pwned, weekly: the old breaches are facts already told — ℹ️, not 🟠.
    🟠 what only the owner can mend (no addresses, a key HIBP refuses), ⚠️ what
    the next check may mend by itself (HIBP did not answer)."""
    if not await leaks.emails(db):
        return Row(WARNING, t("нет адресов — 🔓 Утечки почты → «📧 Почты»"))
    found = await leaks.state(db)
    if found.get("error"):
        icon = WARNING if found["error"] in leaks.OWNERS else UNCHECKED
        return Row(icon, t("без данных: {reason}").format(reason=leaks.reason(found["error"])))
    checked = _at(found.get("checked_at"))
    if checked is None:
        return Row(PENDING, t("проверю при ежедневном сборе"))
    when = await _local(db, config, checked)
    if now - checked > leaks.LATE:
        return Row(UNCHECKED, t("проверка {when}").format(when=when))
    n = len({name for names in (found.get("breaches") or {}).values() for name in names})
    if n:
        return Row(INFO, t("в утечках: {n}, проверено {when}").format(n=n, when=when))
    return Row(OK, t("утечек нет, проверено {when}").format(when=when))


async def _comments(db: Database, config: Config, now: datetime) -> Row:
    fails = int(await db.get_setting(comments.API_FAIL_KEY) or "0")
    if fails >= comments.API_FAIL_AFTER:
        since = _at(await db.get_setting(comments.API_FAIL_SINCE_KEY))
        when = await _local(db, config, since) if since else "?"
        return Row(WARNING, t("Claude не отвечает с {when}").format(when=when))
    checked = (await db.review_stats(summary.DAYS))["checked"]
    return Row(OK, t("{n} за неделю").format(n=checked))


async def _replies(db: Database, config: Config, now: datetime) -> Row:
    waiting = await db.awaiting()
    late = replies.overdue(waiting, now)
    state = await replies.state(db)
    # Telegram's comments come by themselves; the others are read once an hour.
    polled = [n for n in monitors.reply_networks(config) if n in replies.SOURCES]
    broken = [replies.LABELS[n] for n in polled if (state.get(n) or {}).get("error")]
    if broken:
        return Row(UNCHECKED, t("не читаются комментарии: {networks}").format(networks=", ".join(broken)))
    read = {n: _at((state.get(n) or {}).get("at")) for n in polled}
    stale = [n for n, at in read.items() if at is not None and _late(at, REPLIES_LATE, now)]
    if stale:
        when = await _local(db, config, min(read[n] for n in stale))
        return Row(UNCHECKED, t("{networks}: не читал с {when}").format(
            networks=", ".join(replies.LABELS[n] for n in stale), when=when))
    if not late and any(at is None for at in read.values()):
        return Row(PENDING, t("прочитаю за час"))
    if late:
        return Row(WARNING, t("без ответа дольше 8 ч: {n}").format(n=len(late)))
    if waiting:
        return Row(OK, t("ждут ответа: {n}, все моложе 8 ч").format(n=len(waiting)))
    # Telegram's comments come by themselves: an empty list says nothing until the group was heard from.
    if replies.TELEGRAM in monitors.reply_networks(config) and not replies.telegram_heard(state, config):
        return Row(PENDING, t("Telegram: жду первое сообщение"))
    return Row(OK, t("всё отвечено"))


async def _state(db: Database, config: Config, monitor: monitors.Monitor) -> str:
    """'on', 'off' (the owner's switch) or 'absent' (not configured, no key)."""
    if not monitor.requires(config) or not await monitors.is_connected(db, monitor.id):
        return "absent"
    return "on" if await monitors.is_switched_on(db, monitor.id) else "off"


async def _check(db: Database, config: Config, monitor: monitors.Monitor, now: datetime) -> list[Row]:
    """The line(s) of a monitor that is on: what it saw and when."""
    label = t(monitor.label)
    if monitor.id == "outgoing":
        return await _deliveries(db, config, now)      # a line per target, under its own name
    if monitor.id == "mail":
        rows = await _mail(db, config, now)
    elif monitor.id.startswith("rep_"):
        rows = [await _reputation(db, config, monitor.id, now)]
    elif builder := _BUILDERS.get(monitor.id):
        rows = [await builder(db, config, now)]
    else:
        rows = [Row(INFO, t("включено — пишет только о проблеме"))]
    fix = cb.REPUTATION if monitor.id.startswith("rep_") else _FIX.get(monitor.id, "")
    return [Row(row.icon, f"{label} — {row.text}", fix) for row in rows]


async def _deliveries(db: Database, config: Config, now: datetime) -> list[Row]:
    """What the bot sends out by itself, each target with its last delivery."""
    targets = []
    if config.site_ingest_url and config.site_ingest_token:
        targets.append((outgoing.SITE, t("Число подписчиков на сайте")))
    address = await watchdog.url(db, config)
    if address:
        if tofs_status.is_tofs_url(address):
            targets.append((outgoing.TOFS, t("Строки в TofsDevOps")))
        else:
            targets.append((outgoing.WATCHDOG, t("Сторож {who}").format(who=watchdog.name(address))))
    rows = []
    for target, what in targets:
        state = await outgoing.state(db, target, config)
        failed, landed = _at(state.get("fail_since")), _at(state.get("ok_at"))
        if failed:
            icon = WARNING if now - failed >= outgoing.ALERT_AFTER else UNCHECKED
            rows.append(Row(icon, t("{what} — сбой с {when}").format(
                what=what, when=await _local(db, config, failed)), _DELIVERY_FIX[target]))
        elif target == outgoing.SITE and (note := outgoing.site_note(state, now)):
            rows.append(Row(UNCHECKED, f"{what} — {note}", _DELIVERY_FIX[target]))
        elif landed:
            icon = UNCHECKED if _late(landed, DAILY_LATE, now) else OK
            rows.append(Row(icon, f"{what} — {await _local(db, config, landed)}", _DELIVERY_FIX[target]))
        else:
            rows.append(Row(PENDING, t("{what} — ещё не было").format(what=what)))
    return rows


# Where a line that is not green is looked into. The site's address and token
# are the hosting's settings: ⚙️ Настройки shows the deliveries.
_FIX = {"followers": cb.DYNAMICS, "github": cb.DYNAMICS, "collection": cb.CONNECTIONS, "hygiene": cb.SECURITY, "mail": cb.MAIL,
        "channel": cb.CHANNEL, "comments": cb.COMMENTS, "leaks": cb.LEAKS, "replies": cb.REPLIES}
_DELIVERY_FIX = {outgoing.SITE: cb.SETTINGS, outgoing.TOFS: cb.WATCHDOG, outgoing.WATCHDOG: cb.WATCHDOG}
# The lines that ask for a look: the problems, and what could not be checked or is not checked yet.
NEEDS_A_LOOK = frozenset({CRITICAL, WARNING, UNCHECKED, UNMARKED})


def fixes(found: dict[str, list[Row]]) -> list[str]:
    """The screens of the lines that are not green, each once, in the order of the lines."""
    seen: list[str] = []
    for rows in found.values():
        for row in rows:
            if row.icon in NEEDS_A_LOOK and row.fix and row.fix not in seen:
                seen.append(row.fix)
    return seen


_BUILDERS = {
    "followers": _followers,
    "collection": _collection,
    "profile": _profile,
    "github": _github,
    "links": _links,
    "hygiene": _hygiene,
    "channel": _channel,
    "comments": _comments,
    "leaks": _leaks,
    "replies": _replies,
}


# ── The bot itself ──────────────────────────────────────────────────────────

async def _bot(db: Database, config: Config) -> list[Row]:
    rows = []
    address = await watchdog.url(db, config)
    if not address:
        rows.append(Row(NOT_CONNECTED, t("Сторожа нет: мой сбой никто не заметит"), cb.WATCHDOG))
    held = len(await db.peek_notifications())
    silence = await notifier.silence_status(db, config)
    if silence:
        rows.append(Row(INFO, silence + (t(", ждут: {n}").format(n=held) if held else "")))
    return rows


# ── The screen's text ───────────────────────────────────────────────────────

async def sections(db: Database, config: Config, now: datetime | None = None) -> dict[str, list[Row]]:
    """The rows by section, in order: the networks, the checks, the bot
    itself. Section names are Russian keys, translated where shown."""
    now = now or utcnow()
    errors = await tofs_status.last_errors(db)
    checks: list[Row] = []
    for monitor in monitors.MONITORS:
        state = await _state(db, config, monitor)
        label = t(monitor.label)
        if state == "on":
            checks += await _check(db, config, monitor, now)
        elif state == "off":
            checks.append(Row(OFF, t("{label} — выключено").format(label=label)))
        # Unavailable «Для разработчика» is not the owner's to connect; unavailable «Звёзды GitHub» waits
        # for the network, and a network that is not connected is not listed here.
        elif monitor.id in (monitors.DEV_NOTICES, "github"):
            continue
        elif not monitor.requires(config):
            checks.append(Row(NOT_CONNECTED, t("{label} — нужно: {needs}").format(label=label, needs=t(monitor.needs))))
        elif monitor.id == leaks.MONITOR_ID:   # configured, its key not sent yet: where it is sent
            checks.append(Row(NOT_CONNECTED, t("{label} — нужен ключ: 🔌 Подключения → {screen}").format(
                label=label, screen=t(cb.SCREEN_LABELS[cb.LEAKS]))))
        else:                                   # a reputation source: connected on its screen
            checks.append(Row(NOT_CONNECTED, t("{label} — не подключено: 🔌 Подключения → {screen}").format(
                label=label, screen=t(cb.SCREEN_LABELS[cb.REPUTATION]))))
    return {
        "Сети": [await _network(db, config, p, errors) for p in platforms.enabled(config)],
        "Проверки": checks,
        "Сам бот": await _bot(db, config),
    }


def tally(found: dict[str, list[Row]]) -> str:
    """«Всё работает: 12 · посмотреть: 1 · ждут: 2 · выключено: 2»: the
    answer before the list, in words — the lines below carry the icons. Not
    connected is not counted: nothing there to run. Until 1.35.0 «✅ 12 в
    порядке», off not counted."""
    icons = [row.icon for section in found.values() for row in section]
    parts = [t("Всё работает: {n}").format(n=icons.count(OK))]
    if look := sum(icon in NEEDS_A_LOOK for icon in icons):
        parts.append(t("посмотреть: {n}").format(n=look))
    if pending := icons.count(PENDING):
        parts.append(t("ждут: {n}").format(n=pending))
    if off := icons.count(OFF):
        parts.append(t("выключено: {n}").format(n=off))
    return " · ".join(parts)
