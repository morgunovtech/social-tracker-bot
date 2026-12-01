"""«🩺 Все статусы»: every network, check and delivery, the green ones too.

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

from bot import __version__ as version
from bot import mailbox, monitors, notifier, platforms, reputation, scheduler, summary, tofs_status, watchdog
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
    links,
    mail,
    outgoing,
    profile,
)
from bot.platforms import instagram as ig
from bot.platforms.linkedin import get_active_cookie, get_cookie_age_days

# How late a check may be before its line turns ⚠️: a few of its intervals,
# so one slow run is not a false alarm.
PROFILE_LATE = profile.CHECK_INTERVAL * 3
MAIL_LATE = mail.POLL_INTERVAL * mail.UNREACHABLE_AFTER
DAILY_LATE = timedelta(hours=26)
WEEKLY_LATE = timedelta(days=8)

_LEVEL_ICONS = {"critical": CRITICAL, "warning": WARNING, "unknown": PENDING, "ok": OK}


@dataclass(frozen=True)
class Row:
    icon: str
    text: str

    @property
    def line(self) -> str:
        return f"{self.icon} {self.text}"


def _at(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except (ValueError, TypeError):
        return None


async def _local(db: Database, config: Config, at: datetime) -> str:
    """«сегодня 08:45» / «28.11 06:00» in the owner's zone."""
    return outgoing._local(at, await notifier.owner_tz(db, config))


def _late(at: datetime | None, every: timedelta, now: datetime) -> bool:
    return at is not None and now - at > every


# ── Networks ────────────────────────────────────────────────────────────────

async def _network(db: Database, config: Config, platform, errors: dict) -> Row:
    """Its state as TofsDevOps shows it, when its number was collected, and
    what expires: the Instagram token, the LinkedIn cookie."""
    status = await tofs_status.platform_status(db, config, platform, errors)
    parts = [status["text"]]
    latest = await db.get_latest(platform.id)
    if latest is not None and (at := _at(latest["collected_at"])):
        when = await _local(db, config, at)
        parts.append(t("введено вручную {when}").format(when=when) if latest["source"] == "manual"
                     else t("собрано {when}").format(when=when))
    if platform.id == "instagram":
        expiry = await ig.get_expiry(db)
        if isinstance(expiry, datetime):
            parts.append(t("токен до {date}").format(date=expiry.astimezone(await notifier.owner_tz(db, config))
                                                     .strftime("%d.%m.%Y")))
        elif expiry == ig.NEVER:
            parts.append(t("токен бессрочный"))
    if platform.id == "linkedin" and await get_active_cookie(db, config):
        age = await get_cookie_age_days(db)
        if age is not None:
            parts.append(t("cookie {age} дн.").format(age=age))
    return Row(_LEVEL_ICONS.get(status["level"], PENDING), f"{platform.label} — " + " · ".join(parts))


# ── Checks, one per monitor ─────────────────────────────────────────────────

async def _newest_collection(db: Database, config: Config) -> datetime | None:
    found = [_at(row["collected_at"]) for p in platforms.enabled(config) if (row := await db.get_latest(p.id))]
    found = [at for at in found if at]
    return max(found) if found else None


async def _followers(db: Database, config: Config, now: datetime) -> Row:
    newest = await _newest_collection(db, config)
    if newest is None:
        return Row(PENDING, t("сверяю при каждом сборе — сбора ещё не было"))
    when = await _local(db, config, newest)
    if _late(newest, DAILY_LATE, now):
        return Row(UNCHECKED, t("сверяю при каждом сборе — последний был {when}, больше суток назад").format(when=when))
    return Row(OK, t("сверяю при каждом сборе, последний — {when}").format(when=when))


async def _collection(db: Database, config: Config, now: datetime) -> Row:
    gaps = await summary.collection_gaps(db, config)
    if gaps is None:
        return Row(PENDING, t("сбора по расписанию ещё не было"))
    run = await db.get_setting(scheduler.LAST_DAILY_RUN_KEY)
    tail = t("; последний ежедневный запуск — {date}").format(
        date=datetime.fromisoformat(run).strftime("%d.%m")) if run else ""
    if gaps:
        missed = ", ".join(f"{label} — {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps)
        return Row(UNCHECKED, t("пропуски за неделю: {missed}").format(missed=missed) + tail)
    return Row(OK, t("без пропусков за неделю") + tail)


async def _profile(db: Database, config: Config, now: datetime) -> Row:
    watched = [p for p in platforms.enabled(config) if p.profile_fields]
    read = {p.label: _at(await db.get_setting(profile.checked_key(p.id))) for p in watched}
    if not any(read.values()):
        return Row(PENDING, t("первая сверка — в течение 30 мин"))
    changes = [e for e in await db.events_since(now - timedelta(days=summary.DAYS)) if e["kind"] == "profile"]
    tail = t("; изменений за неделю: {n}").format(n=len(changes))
    late = [label for label, at in read.items() if at is None or _late(at, PROFILE_LATE, now)]
    oldest = min(at for at in read.values() if at)
    when = await _local(db, config, oldest)
    if late:
        return Row(UNCHECKED, t("каждые 30 мин, но {labels} не сверялись с {when}").format(
            labels=", ".join(late), when=when) + tail)
    return Row(OK, t("каждые 30 мин, последний раз {when}").format(
        when=await _local(db, config, max(at for at in read.values() if at))) + tail)


async def _links(db: Database, config: Config, now: datetime) -> Row:
    counts, checked = await links.last_check(db)
    if checked is None:
        return Row(PENDING, t("первая проверка — с ежедневным сбором"))
    total = sum(counts.values())
    broken = counts.get(links.BROKEN, 0)
    found = t("{broken} из {n} не открываются").format(broken=broken, n=total) if broken else \
        t("все {n} открываются").format(n=total) if total else t("ссылок в профилях нет")
    when = await _local(db, config, checked)
    nxt = (checked + links.EVERY).astimezone(await notifier.owner_tz(db, config)).strftime("%d.%m")
    text = t("{found}; проверка {when}, следующая {next}").format(found=found, when=when, next=nxt)
    if _late(checked, links.EVERY + timedelta(days=1), now):
        return Row(UNCHECKED, text)
    return Row(WARNING if broken else OK, text)


async def _hygiene(db: Database, config: Config, now: datetime) -> Row:
    s = await hygiene.overall(db, config)
    if s is None:
        return Row(PENDING, t("нет подключённых аккаунтов"))
    line = t("проверено {known} из {total}").format(known=s.known, total=s.total)
    if s.problems:
        return Row(WARNING, f"{line}; {hygiene.worst(s)}")
    return Row(OK if s.known == s.total else UNMARKED, line + (t(", проблем нет") if s.known else ""))


async def _mail(db: Database, config: Config, now: datetime) -> list[Row]:
    rows = []
    week = [e for e in await db.events_since(now - timedelta(days=summary.DAYS)) if e["kind"] != "profile"]
    tail = t("; тревожных писем за неделю: {n}").format(n=len(week))
    if mailbox.connected(config):
        checked = _at(await db.get_setting(mailbox.CHECKED_KEY))
        error = await db.get_setting(mailbox.ERROR_KEY)
        if error == mailbox.AUTH:
            rows.append(Row(WARNING, t("ящик не принимает пароль приложения")))
        elif checked is None:
            rows.append(Row(PENDING, t("ящик — первая проверка в течение 5 минут")))
        else:
            when = await _local(db, config, checked)
            icon = UNCHECKED if error or _late(checked, MAIL_LATE, now) else OK
            rows.append(Row(icon, t("ящик проверен {when}").format(when=when) + tail))
    if config.security_mail_url and config.security_mail_token:
        polled = _at(await db.get_setting(mail.POLLED_KEY))
        fails = int(await db.get_setting("mail_fail_streak") or "0")
        if fails >= mail.UNREACHABLE_AFTER:
            rows.append(Row(CRITICAL, t("воркер не отвечает, {n} опросов подряд").format(n=fails)))
        elif polled is None:
            rows.append(Row(PENDING, t("воркер — первый опрос в течение 5 минут")))
        else:
            icon = UNCHECKED if fails or _late(polled, MAIL_LATE, now) else OK
            rows.append(Row(icon, t("воркер ответил {when}").format(when=await _local(db, config, polled)) + tail))
    return rows


async def _reputation(db: Database, config: Config, monitor_id: str, now: datetime) -> Row:
    data = await reputation.last(db) or {}
    sent = _at(await db.get_setting(reputation.SENT_KEY))
    code = (data.get("failed") or {}).get(monitor_id)
    if code:
        return Row(WARNING, t("последний отчёт без данных — {reason}").format(reason=reputation.reason(code)))
    if sent is None or monitor_id not in (data.get("totals") or {}):
        return Row(PENDING, t("первый отчёт — с ежедневным сбором"))
    text = t("отчёт {when}: {n}").format(when=await _local(db, config, sent), n=data["totals"][monitor_id])
    return Row(UNCHECKED if _late(sent, WEEKLY_LATE, now) else OK, text)


async def _channel(db: Database, config: Config, now: datetime) -> Row:
    last = _at(await db.channel_last_activity())
    if last is None:
        return Row(PENDING, t("событий ещё не было — первые придут с подпиской, постом или реакцией"))
    return Row(OK, t("последнее событие {when}").format(when=await _local(db, config, last)))


async def _comments(db: Database, config: Config, now: datetime) -> Row:
    fails = int(await db.get_setting(comments.API_FAIL_KEY) or "0")
    if fails >= comments.API_FAIL_AFTER:
        since = _at(await db.get_setting(comments.API_FAIL_SINCE_KEY))
        when = await _local(db, config, since) if since else "?"
        return Row(WARNING, t("Claude не отвечает с {when}").format(when=when))
    checked = (await db.review_stats(summary.DAYS))["checked"]
    limit = await comments.daily_limit(db, config)
    cap = t("лимит {n} в сутки").format(n=limit) if limit else t("без лимита")
    return Row(OK, t("проверено за неделю: {n}; {cap}").format(n=checked, cap=cap))


async def _check(db: Database, config: Config, monitor: monitors.Monitor, now: datetime) -> list[Row]:
    """The line(s) of one monitor: its state when it cannot run, else what it saw."""
    label = t(monitor.label)
    if not monitor.requires(config):
        return [Row(NOT_CONNECTED, t("{label} — не подключено").format(label=label))]
    if not await monitors.is_connected(db, monitor.id):
        return [Row(NOT_CONNECTED, t("{label} — нет ключа").format(label=label))]
    if not await monitors.is_switched_on(db, monitor.id):
        return [Row(OFF, t("{label} — выключено").format(label=label))]
    if monitor.id == "mail":
        rows = await _mail(db, config, now)
    elif monitor.id == "outgoing":
        rows = await _deliveries(db, config, now)
    elif monitor.id.startswith("rep_"):
        rows = [await _reputation(db, config, monitor.id, now)]
    elif builder := _BUILDERS.get(monitor.id):
        rows = [await builder(db, config, now)]
    else:
        rows = [Row(INFO, t("включено — пишет только о проблеме"))]
    return [Row(row.icon, f"{label} — {row.text}") for row in rows]


async def _deliveries(db: Database, config: Config, now: datetime) -> list[Row]:
    """What the bot sends out by itself, each target with its last delivery."""
    targets = []
    if config.site_ingest_url and config.site_ingest_token:
        targets.append((outgoing.SITE, outgoing.host(config.site_ingest_url)))
    address = await watchdog.url(db, config)
    if address:
        targets.append((outgoing.TOFS if tofs_status.is_tofs_url(address) else outgoing.WATCHDOG, watchdog.name(address)))
    if not targets:
        return [Row(NOT_CONNECTED, t("отправлять некуда: ни сайт, ни сторож не заданы"))]
    rows = []
    for target, where in targets:
        what = t(outgoing.TARGETS[target].what).lower() + (f" ({where})" if where else "")
        state = await outgoing.state(db, target)
        failed, landed = _at(state.get("fail_since")), _at(state.get("ok_at"))
        if failed:
            icon = WARNING if now - failed >= outgoing.ALERT_AFTER else UNCHECKED
            rows.append(Row(icon, t("{what}: не доходят с {when} — {reason}").format(
                what=what, when=await _local(db, config, failed), reason=outgoing.reason(state.get("error") or "error"))))
        elif landed:
            icon = UNCHECKED if _late(landed, DAILY_LATE, now) else OK
            rows.append(Row(icon, t("{what}: последняя удачная {when}").format(
                what=what, when=await _local(db, config, landed))))
        else:
            rows.append(Row(PENDING, t("{what}: ещё не отправлялись").format(what=what)))
    return rows


_BUILDERS = {
    "followers": _followers,
    "collection": _collection,
    "profile": _profile,
    "links": _links,
    "hygiene": _hygiene,
    "channel": _channel,
    "comments": _comments,
}


# ── The bot itself ──────────────────────────────────────────────────────────

async def _bot(db: Database, config: Config) -> list[Row]:
    rows = []
    address = await watchdog.url(db, config)
    if not address:
        rows.append(Row(NOT_CONNECTED, t("Сторож — не подключён: если я остановлюсь, никто не скажет")))
    held = len(await db.peek_notifications())
    silence = await notifier.silence_status(db, config)
    if silence:
        rows.append(Row(INFO, silence + (t("; ждут сводки: {n}").format(n=held) if held else "")))
    else:
        rows.append(Row(INFO, t("Пишу сразу: тишина и тихие часы сейчас не действуют")))
    build = t(", сборка {commit}").format(commit=config.app_commit[:7]) if config.app_commit else ""
    rows.append(Row(INFO, t("Версия {version}").format(version=version) + build))
    return rows


# ── The screen's text ───────────────────────────────────────────────────────

async def sections(db: Database, config: Config, now: datetime | None = None) -> dict[str, list[Row]]:
    """The rows by section, in order: the networks, the checks, the bot
    itself. Section names are Russian keys, translated where shown."""
    now = now or utcnow()
    errors = await tofs_status.last_errors(db)
    return {
        "Сети": [await _network(db, config, p, errors) for p in platforms.enabled(config)],
        "Проверки": [row for m in monitors.MONITORS for row in await _check(db, config, m, now)],
        "Сам бот": await _bot(db, config),
    }


def tally(found: dict[str, list[Row]]) -> str:
    """«✅ 17 в порядке · 🟠 1 · ⚠️ 1 · ⏳ 2»: the answer before the list; off
    and not connected are choices, not states, and are not counted."""
    counts: dict[str, int] = {}
    for section in found.values():
        for row in section:
            counts[row.icon] = counts.get(row.icon, 0) + 1
    parts = [t("{icon} {n} в порядке").format(icon=OK, n=counts.get(OK, 0))]
    for icon in (CRITICAL, WARNING, UNCHECKED, UNMARKED, PENDING):
        if counts.get(icon):
            parts.append(f"{icon} {counts[icon]}")
    return " · ".join(parts)
