from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from botkit.redact import redact, without_query
from botkit.text import esc

from bot import (
    backup_link,
    inbox,
    mailbox,
    monitors,
    noise,
    notifier,
    platforms,
    reputation,
    start,
    summary,
    tofs_status,
    watchdog,
)
from bot.callbacks import CONNECTIONS, DYNAMICS, REPUTATION, SECURITY, STATUS, WATCHDOG
from bot.chart import render_chart
from bot.config import DOW_ORDER, Config, normalize_tz
from bot.db import Database, known_secrets, parse_utc, utcnow
from bot.i18n import t
from bot.monitors import collection, comments, followers, leaks, links, mail, outgoing, profile, replies
from bot.monitors import github as github_news
from bot.notifier import Priority
from bot.platforms import LABELS, PLATFORM_IDS
from bot.platforms.base import Context
from bot.reporter import _crossed_milestone, fresh, measured_at, month_section, previous_month, stale_days
from bot.updates import run_dependency_watch, run_deploy_watch

UTC = ZoneInfo("UTC")

# Failed platforms are re-collected up to this many times, an hour apart.
COLLECT_MAX_ATTEMPTS = 3
COLLECT_RETRY_DELAY = timedelta(hours=1)

# The daily job still runs if it starts up to this many seconds late
# (APScheduler's default grace is 1 second).
DAILY_MISFIRE_GRACE_S = 3600
# On startup, a daily run missed while the bot was down is caught up after this delay.
CATCH_UP_DELAY = timedelta(seconds=30)
LAST_DAILY_RUN_KEY = "last_daily_run"

# Translated where it is sent: t(CHART_CAPTION).
CHART_CAPTION = "📉 Подписчики за 30 дней"

logger = logging.getLogger(__name__)


@dataclass
class CollectOutcome:
    """Result of one collection pass: the alert-worthy events. The weekly
    report is built when it is sent (send_report), from what is stored."""

    errors: dict[str, bool | int] = field(default_factory=dict)
    collected: dict[str, tuple[int, str]] = field(default_factory=dict)  # platform -> (count, source)
    drops: dict[str, tuple[int, int]] = field(default_factory=dict)  # platform -> (prev, new)
    spikes: dict[str, tuple[int, int]] = field(default_factory=dict)  # platform -> (prev, new)
    milestones: list[tuple[str, int]] = field(default_factory=list)  # (platform, milestone)
    news: list[str] = field(default_factory=list)  # GitHub's new stars and forks (bot/monitors/github.py)
    broken: list[Exception] = field(default_factory=list)  # what a step died of: the daily job raises it at its end


def _today_matches_dow(dow_expr: str, now: datetime | None = None) -> bool:
    """Return True if today, in the zone of `now` (UTC by default), matches the
    cron day-of-week expression."""
    if dow_expr == "*":
        return True
    today_idx = (now or utcnow()).weekday()  # 0=Mon..6=Sun
    today_short = DOW_ORDER[today_idx]

    if "-" in dow_expr and "," not in dow_expr:
        a, _, b = dow_expr.partition("-")
        try:
            a_idx = DOW_ORDER.index(a.strip())
            b_idx = DOW_ORDER.index(b.strip())
        except ValueError:
            return False
        if a_idx <= b_idx:
            return a_idx <= today_idx <= b_idx
        # Wrap-around (e.g. fri-mon)
        return today_idx >= a_idx or today_idx <= b_idx

    days = {d.strip() for d in dow_expr.split(",")}
    return today_short in days


async def collect_and_report(bot: Bot, config: Config, db: Database) -> CollectOutcome:
    """Collect from every enabled platform, persist, and build a report.

    Alert-worthy events (drops, milestones, failures) are recorded on the
    returned CollectOutcome; deciding whether to notify is the caller's job.
    """
    outcome = CollectOutcome()

    async def record(platform: str, count: int, source: str) -> None:
        """Persist a count and detect drops / spikes / milestone crossings vs the stored value."""
        prev_row = await db.get_latest(platform)
        prev = prev_row["count"] if prev_row else None
        if prev is not None:
            # Spike check reads history, so it runs before today's upsert.
            if count > prev and await followers.is_spike(db, platform, prev, count - prev):
                outcome.spikes[platform] = (prev, count)
        await db.upsert(platform, count, source=source)
        outcome.collected[platform] = (count, source)
        if prev is None:
            return
        if followers.is_drop(prev, count):
            outcome.drops[platform] = (prev, count)
        milestone = _crossed_milestone(prev, count)
        if milestone is not None:
            outcome.milestones.append((platform, milestone))

    enabled = platforms.enabled(config)
    async with aiohttp.ClientSession() as session:
        for platform in enabled:
            prev_row = await db.get_latest(platform.id)
            ctx = Context(bot, session, config, db, prev=prev_row["count"] if prev_row else None)
            snap = await platform.collect(ctx)
            outcome.errors.update(snap.flags)
            if snap.count is not None:
                await record(platform.id, snap.count, snap.source)
            elif snap.error:
                outcome.errors[platform.id] = True

        if config.github_username:
            with _step(outcome.broken, "GitHub stars check failed"):
                outcome.news = await github_news.collect(session, config, db)

        # Push finalized counts to the website (reuses the open session).
        with _step(outcome.broken, "Site push bookkeeping failed"):
            await _push_subscribers(session, config, db, bot)

    # Every collection, the daily one and «🔄 Обновить» alike: the home
    # screen (bot/attention.py) and TofsDevOps read its problems from here.
    await tofs_status.remember_errors(db, outcome.errors)
    return outcome


async def subscriber_packet(config: Config, db: Database) -> dict:
    """Keep the original flat counters. The delivery time never re-dates a measurement."""
    enabled = config.enabled_platforms
    rows = {ch: await db.get_latest(ch) for ch in enabled}
    now = utcnow()
    samples = {}
    payload = {"schema": 2, "updatedAt": now.isoformat().replace("+00:00", "Z"),
               "enabled": enabled, "samples": samples}
    for ch, row in rows.items():
        at = measured_at(row)
        if row is None or at is None or at > now:
            continue
        payload[ch] = row["count"]
        samples[ch] = {
            "collectedAt": at.isoformat().replace("+00:00", "Z"),
            "source": "manual" if row["source"] == "manual" else "auto",
            "staleAfterDays": stale_days(row, config.linkedin_stale_days),
            "state": "fresh" if fresh(row, now, config.linkedin_stale_days) else "stale",
        }
    return payload


def site_receipt(text: str, packet: dict) -> tuple[str | None, dict]:
    """Check the site's actual disposition. Old custom webhooks may answer plain ok."""
    if text.strip() == "ok":
        return None, {"legacy": True}
    try:
        reply = json.loads(text)
    except ValueError:
        return "receipt", {}
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        return "receipt", {}
    sent = set(packet["samples"])
    if "schema" not in reply:
        stored = reply.get("stored")
        if not isinstance(stored, dict) or not sent <= stored.keys():
            return "receipt", {}
        return None, {"legacy": True}
    if reply["schema"] != 2:
        return "receipt", {}
    groups = {}
    for group in ("accepted", "deferred", "skipped", "missing"):
        channels = reply.get(group)
        if not isinstance(channels, list) or any(ch not in PLATFORM_IDS for ch in channels):
            return "receipt", {}
        groups[group] = set(channels)
    accepted = groups["accepted"] | groups["deferred"]
    # This site publishes four networks. Other receivers can accept GitHub too.
    unsupported = groups["skipped"] & {"github"}
    if (groups["accepted"] & groups["deferred"] or accepted & groups["skipped"]
            or (accepted | (unsupported & sent)) != sent or groups["missing"] & sent):
        return "receipt", {}
    # A legacy or partial acknowledgement is evidence of transport only.
    # Do not silently upgrade a missing channel to success if it was omitted by the receiver.
    expected = set(packet["enabled"]) - unsupported
    groups["missing"].update(expected - sent)
    receipt = {key: sorted(value) for key, value in groups.items() if value}
    readings = [packet["samples"][ch] for ch in groups["accepted"]]
    if readings and all(sample["state"] == "fresh" for sample in readings):
        expiry = min(parse_utc(s["collectedAt"]) + timedelta(days=s["staleAfterDays"]) for s in readings)
        receipt["fresh_until"] = expiry.isoformat()
    return None, receipt


async def _push_subscribers(
    session: aiohttp.ClientSession, config: Config, db: Database, bot: Bot | None = None,
) -> None:
    """Report a failed delivery separately from collection, including a negative HTTP 200 receipt."""
    if not config.site_ingest_url or not config.site_ingest_token:
        return
    error: str | None = None
    receipt = {}
    try:
        payload = await subscriber_packet(config, db)
        async with session.post(
            config.site_ingest_url,
            json=payload,
            headers={"Authorization": f"Bearer {config.site_ingest_token}"},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status == 200:
                error, receipt = site_receipt(await resp.text(), payload)
            else:
                error = f"rejected:{resp.status}"
            if error:
                logger.warning("Site push not confirmed: %s", error)
            else:
                logger.info("Subscriber count receipt: %s", receipt)
    except Exception as e:
        logger.warning("Site push errored: %s", type(e).__name__)
        error = outgoing.error_code(e)
    await outgoing.record(bot, config, db, outgoing.SITE, error, outgoing.host(config.site_ingest_url), receipt=receipt)


async def _alert_parts(db: Database, config: Config, outcome: CollectOutcome) -> tuple[list[str], list[str]]:
    """(collection health alerts, follower alerts) of the monitors that are
    switched on — each a message of its own.

    Drops and milestones are naturally deduped (the stored value moves past
    them); collection health keeps its dedup state in settings.
    """
    # Collection health keeps its streaks current even while switched off,
    # so switching it back on doesn't alert on a stale streak.
    collection_lines = await collection.alert_lines(db, outcome, await get_report_tz(db, config))
    if not await monitors.is_on(db, config, "collection"):
        collection_lines = []
    follower_lines = followers.alert_lines(outcome) if await monitors.is_on(db, config, "followers") else []
    return collection_lines, follower_lines


# The weekly report when «Тихая неделя — одной строкой» is on and the week was quiet.
NO_CHANGE = "😴 Без изменений за неделю — всё стабильно ✅"
# The last month whose «🗓 И за …» went out with a weekly report, as YYYY-MM.
MONTH_SENT_KEY = "month_reported"


async def _month_due(db: Database, config: Config) -> tuple[str, tuple[str, list[str]]] | None:
    """(the month as YYYY-MM, its section) when the month before today has not
    been in a scheduled report yet. With nothing stored the month before is
    taken as said: until 1.35.0 it came on the 1st as a message of its own,
    and a fresh install has no start of a month to compare with."""
    today = utcnow().astimezone(await get_report_tz(db, config)).date()
    month = f"{previous_month(today):%Y-%m}"
    sent = await db.get_setting(MONTH_SENT_KEY)
    if sent is None:
        await db.set_setting(MONTH_SENT_KEY, month)
        return None
    if sent >= month:
        return None
    section = await month_section(db, today)
    return (month, section) if section else None


async def send_report(bot: Bot, config: Config, db: Database, asked: bool = False) -> None:
    """The weekly report (bot/summary.py) under the 30-day chart, one message:
    on the report days, and at any moment by «🧾 Итоги недели» (asked). A report
    too long for a picture's caption, or one Telegram did not take with the
    picture, goes as text alone. «Коротко без изменений» turns a quiet week into
    one line on schedule; asked for, the report is whole. A report held by a mute
    goes out with the digest, as text; asked for, nothing waits."""
    # The month that ended rides along with the first scheduled report after it (1.35.0).
    month = None if asked else await _month_due(db, config)
    if not asked and await is_quiet_mode(db, config) and await summary.is_quiet(db, config):
        text = t(NO_CHANGE)
        if month:
            text = "\n\n".join([text, "\n".join([month[1][0], *month[1][1]])])
        if await notifier.send(bot, config, db, text, Priority.DIGEST, actions=(STATUS, DYNAMICS),
                               counts=False) and month:
            await db.set_setting(MONTH_SENT_KEY, month[0])
        logger.info("Quiet mode: sent no-change one-liner")
        return
    offer = [] if asked else await noise.useless(db, config)
    text = await summary.build(db, config, offer=noise.offer_line(offer))
    if month:
        text += "\n\n" + "\n".join([f"<b>{esc(month[1][0])}</b>", *(esc(line) for line in month[1][1])])
    actions = await _report_actions(db, config)
    held = not asked and await notifier.deferred(db, config, Priority.DIGEST)
    chart = await _build_chart_png(db) if not held and notifier.fits_caption(text) else None
    sent = await notifier.send(bot, config, db, text, Priority.DIGEST, actions=actions, no_preview=True, asked=asked,
                               html=True, counts=False, photo=chart)
    if sent and month:
        await db.set_setting(MONTH_SENT_KEY, month[0])
    if sent:
        await noise.mark_offered(db, offer)


async def _report_actions(db: Database, config: Config) -> tuple[str, ...]:
    """The buttons under the report: the screens it leads to — 🔌 Подключения
    first while no network is connected (the report then says «кнопка ниже»),
    then 🩺 Проверки: the report names the problems, the statuses show
    the green ones too; 🔎 Репутация while the report has its numbers — the
    details are on that screen (1.32.0)."""
    first = () if config.enabled_platforms else (CONNECTIONS,)
    last = (REPUTATION,) if await summary.has_reputation(db, config) else ()
    return first + (STATUS, DYNAMICS, SECURITY) + last


async def send_alerts(bot: Bot, config: Config, db: Database, outcome: CollectOutcome) -> None:
    """Send proactive alerts for a collection pass, scheduled or manual («🔄 Обновить»).

    Must run after every collect: the next pass compares against the stored
    value, so a drop or spike that isn't alerted now is never alerted.
    Before the owner's first /start there is nobody to tell, and nothing is marked told.
    """
    if config.admin_chat_id is None:
        return
    with _step(outcome.broken, "Alert send failed"):
        collection_lines, follower_lines = await _alert_parts(db, config, outcome)
        # One message per problem (BOT_PRINCIPLES §3), each with the screen it
        # leads to and its own monitor's «⚙️ Не присылать такие».
        batch = [(text, "collection", CONNECTIONS) for text in collection_lines]
        batch += [(text, "followers", DYNAMICS) for text in follower_lines]
        if outcome.news and await monitors.is_on(db, config, "github"):
            batch.append(("\n".join(outcome.news), "github", DYNAMICS))
        for text, monitor, screen in batch:
            await notifier.send(bot, config, db, text, notifier.priority_for(text), actions=(screen,), monitor=monitor,
                                **collection.trouble(text))
        if batch:
            logger.info("Sent %d proactive alert(s)", len(batch))
    with _step(outcome.broken, "Watchdog offer failed"):
        await offer_watchdog(bot, config, db, outcome)


# Offered once, as soon as there is something to watch (BOT_PRINCIPLES §6).
WATCHDOG_OFFER = (
    "⏱ Ещё один шаг — сторож. Пока я работаю, о проблемах пишу сам; если остановлюсь — упадёт сервер, "
    "кончится место, отзовут токен — сказать об этом будет некому. Сторож — бесплатный healthchecks.io: "
    "я отмечаюсь у него после каждого ежедневного сбора, а не отметился — он пишет тебе. Две минуты, кнопка ниже."
)


async def offer_watchdog(bot: Bot, config: Config, db: Database, outcome: CollectOutcome) -> bool:
    """After the first collection that read a network: the watchdog, once."""
    if not outcome.collected:
        return False
    return await offer_watchdog_once(bot, config, db)


async def offer_watchdog_once(bot: Bot, config: Config, db: Database) -> bool:
    """The watchdog, once ever, unless one is already set (in the chat or in
    HEALTHCHECK_URL): after the first collection, or as soon as a network is
    connected from the chat — the greeting promises it after the first network."""
    if await db.get_setting(watchdog.OFFERED_KEY) == "1":
        return False
    if await watchdog.url(db, config):
        return False
    if await notifier.send(bot, config, db, t(WATCHDOG_OFFER), Priority.DIGEST, actions=(WATCHDOG,)):
        await db.set_setting(watchdog.OFFERED_KEY, "1")
        return True
    return False


async def _build_chart_png(db: Database, days: int = 30) -> bytes | None:
    series: dict[str, list[tuple[datetime, int]]] = {}
    for platform in PLATFORM_IDS:
        rows = await db.get_history(platform, days)
        points = []
        for row in rows:
            try:
                points.append((parse_utc(row["collected_at"]), row["count"]))
            except (ValueError, TypeError):
                continue
        series[LABELS[platform]] = points
    # Rendering is sync CPU work — keep the event loop free.
    return await asyncio.to_thread(render_chart, series)


async def _send_backup(bot: Bot, config: Config, db: Database) -> None:
    """The database as a file, by «📦 Бэкап сейчас» (until 1.47.0 also every
    Sunday by itself: a server of yours can take the same copy every night,
    bot/backup_link.py); the owner's local date names it.

    The LinkedIn cookie and the Instagram token are wiped from the copy:
    the message that brings either is deleted from the chat, so the backup must not
    bring them back.
    """
    try:
        today = utcnow().astimezone(await get_report_tz(db, config)).date()
        data = await backup_link.copy_bytes(db)
        await notifier.send_document(
            bot, config, db, data, f"followers-{today.isoformat()}.db",
            t(
                "📦 Бэкап базы по кнопке. Чтобы вернуть из него историю, ответь на это сообщение "
                "командой /restore. LinkedIn cookie и токен Instagram в копию не входят: после "
                "восстановления пришли их заново: ⚙️ → 🔌 Подключения → 💼 LinkedIn и 📸 Instagram."
            ),
        )
        logger.info("DB backup sent (%d bytes)", len(data))
    except Exception:
        logger.exception("DB backup failed")


async def _bot_username(bot) -> str | None:
    try:
        return (await bot.me()).username if bot is not None else None      # aiogram asks Telegram once
    except Exception:   # Telegram did not answer, or a stand-in bot
        return None


def _run_stats(outcome: CollectOutcome) -> str:
    """The closing ping's body for healthchecks.io: counts and the names of the
    networks that failed — never an account, a number of followers or a key."""
    failed = [p for p in PLATFORM_IDS if outcome.errors.get(p)]
    line = f"platforms ok: {len(outcome.collected)}, failed: {len(failed)}"
    return f"{line} ({', '.join(failed)})" if failed else line


def _failure_body(exc: BaseException, config: Config) -> str:
    """/fail's body: the exception, masked like a log line (the same secrets:
    .env's and those sent in the chat) and without any URL query."""
    secrets = [*config.secrets(), *known_secrets()]
    return without_query(redact(f"{type(exc).__name__}: {exc}", secrets))[:watchdog.BODY_LIMIT]


async def _ping_healthcheck(config: Config, db: Database | None = None, bot=None,
                            errors: dict | None = None, stats: str | None = None, address: str | None = None) -> None:
    """Dead man's switch: no ping today → the watchdog (healthchecks.io, a
    TofsDevOps heartbeat) notifies the admin. The address set in the chat
    wins over HEALTHCHECK_URL (bot/watchdog.py); the answer's body is read —
    healthchecks.io says «OK (not found)» with HTTP 200 for a deleted check —
    and the outcome is kept for the ⏱ Сторож screen. To TofsDevOps the ping
    carries a line per network for its main screen (bot.tofs_status); to a
    healthchecks check, the run's stats line (a POST)."""
    address = address or await watchdog.url(db, config)   # the run's own, when it heard /start
    if not address:
        return
    if db is not None and tofs_status.is_tofs_url(address):
        payload = await tofs_status.build(db, config, errors, await _bot_username(bot))
        delivery = await tofs_status.send(address, payload, mark=True)
        error = None if delivery.landed else "tofs"
        # The lines are what TofsDevOps shows: a day of refused lines is told
        # even while the plain mark still lands.
        await outgoing.record(bot, config, db, outgoing.TOFS, delivery.lines_error)
    else:
        error = await watchdog.probe(address, stats if watchdog.is_healthchecks(address) else None)
        if db is not None:
            await outgoing.record(bot, config, db, outgoing.WATCHDOG, error, watchdog.name(address))
    if error is None:
        logger.info("Watchdog ping: %s took the mark", watchdog.name(address))
    else:
        # e.g. a deleted check or a wrong secret: the watchdog will think the bot is dead.
        logger.warning("Watchdog ping to %s did not land: %s — check the address", watchdog.name(address), error)
    if db is not None:
        await watchdog.record(db, error)


async def _watchdog_address(db: Database, config: Config) -> str | None:
    try:
        return await watchdog.url(db, config)
    except Exception:
        logger.exception("Watchdog address could not be read — no /start for this run")
        return None


async def _run_day(db: Database, config: Config) -> str | None:
    """The owner's local date of a run that starts now; None when the database
    cannot say (the retry then takes its own date)."""
    try:
        return utcnow().astimezone(await get_report_tz(db, config)).date().isoformat()
    except Exception:
        logger.exception("The run's day could not be read — the retry takes its own")
        return None


def _schedule_retry(
    scheduler: AsyncIOScheduler, bot: Bot, config: Config, db: Database, lock: asyncio.Lock | None, attempt: int,
    day: str | None = None, done: bool = False,
) -> datetime:
    """The next attempt of today's collect, an hour from now; replaces a pending one.
    day: the owner's local date of the run it retries — the retry stays that day's.
    done: the rest of that day's work was done, only the collection is tried again."""
    run_at = utcnow() + COLLECT_RETRY_DELAY
    scheduler.add_job(
        _scheduled_job,
        trigger=DateTrigger(run_date=run_at, timezone=UTC),
        args=[bot, config, db, scheduler, lock],
        kwargs={"attempt": attempt + 1, "day": day, "done": done},
        id="collect_retry",
        replace_existing=True,
        misfire_grace_time=None,       # however late (the machine slept): it knows its day, and nothing comes after it
    )
    return run_at


@contextmanager
def _step(broken: list[Exception], failed: str) -> Iterator[None]:
    """One part of a job. When it breaks, the parts after it still run, and the job raises
    what is in broken at its end: start.watch_jobs tells the owner."""
    try:
        yield
    except Exception as e:
        logger.exception(failed)
        broken.append(e)


async def _scheduled_job(
    bot: Bot, config: Config, db: Database, scheduler: AsyncIOScheduler, lock: asyncio.Lock | None = None,
    attempt: int = 1, day: str | None = None, done: bool = False,
) -> bool | None:
    """Daily collect. Pushes the report only on configured report day(s); other
    daily outputs: instant problem alerts, retries for failed platforms, monthly
    digest (1st), watchdog ping.

    lock is handlers.collect_lock: a manual collection in progress is waited for, never
    doubled. day, done: for a retry, see _schedule_retry.
    False: the day's work was not done by this run, so it is no sign that what
    broke before works again (start.watch_jobs).
    """
    lock = lock or asyncio.Lock()
    # healthchecks.io: /start now, then /fail or the ping with the run's stats
    # (every attempt, so a started run never hangs); TofsDevOps hears neither.
    # Never in the way of the collection: a DB that cannot be read goes to
    # the retry below, a watchdog that cannot be reached is only logged.
    address = await _watchdog_address(db, config)
    await watchdog.signal(address, "start")
    try:
        async with lock:
            outcome = await collect_and_report(bot, config, db)
    except Exception as exc:
        # No ping on failure — /fail to healthchecks.io, silence to TofsDevOps:
        # the watchdog fires. The whole run is retried like a failed platform,
        # and an owner without a watchdog hears on the second day in a row
        # (bot/monitors/collection.py).
        logger.exception("Scheduled collection failed")
        await watchdog.signal(address, "fail", _failure_body(exc, config))
        if attempt < COLLECT_MAX_ATTEMPTS:
            _schedule_retry(scheduler, bot, config, db, lock, attempt, day or await _run_day(db, config), done)
        elif done or ((run_day := day or await _run_day(db, config))
                      and await db.get_setting(LAST_DAILY_RUN_KEY) == run_day):
            raise                # the day was done before, only this retry was not
        if attempt == 1:
            lines = await collection.run_failed(db)      # what breaks here reaches the owner: no day is counted
            if await monitors.is_on(db, config, "collection"):
                for text in lines:
                    await notifier.send(bot, config, db, text, notifier.priority_for(text), monitor="collection",
                                        **collection.trouble(text))
        return False

    # The report time and days and the 1st of the month are in the owner's
    # zone; the follower rows stay on UTC days.
    tz = await get_report_tz(db, config)
    local_now = utcnow().astimezone(tz)
    if day:
        # A retry belongs to the day of the run it retries, past the owner's midnight too.
        try:
            local_now = datetime.combine(date.fromisoformat(day), local_now.time(), tz)
        except ValueError:
            pass
    today = local_now.date()
    # The rest of the day — prune, the reminder, the report, the
    # closing ping, the weekly checks — goes once a day, with the first run
    # that collected: the scheduled one, or its retry when that one raised
    # (until 1.38.2 a retry never did it, and such a day lost its report).
    last_run = await db.get_setting(LAST_DAILY_RUN_KEY) or ""
    first_today = not done and last_run != today.isoformat()
    if first_today and last_run < today.isoformat():      # a late retry of an earlier day does not move it back
        await db.set_setting(LAST_DAILY_RUN_KEY, today.isoformat())
    # Proactive alerts: sent immediately, not held for the report day.
    broken = outcome.broken
    await send_alerts(bot, config, db, outcome)

    # Retry failed platforms in an hour (cookie expiry is excluded — retrying won't help).
    failed = [p for p in PLATFORM_IDS if outcome.errors.get(p)]
    if failed and attempt < COLLECT_MAX_ATTEMPTS:
        run_at = _schedule_retry(scheduler, bot, config, db, lock, attempt, today.isoformat(), done=True)
        logger.info(
            "Collection failed for %s — retry %d/%d at %s",
            failed, attempt + 1, COLLECT_MAX_ATTEMPTS, run_at.strftime("%H:%M UTC"),
        )

    if not first_today:
        # A later run of the day (a retry for a failed platform, a run after the
        # report time was moved) only fills data and alerts; the rest already
        # ran today. A healthchecks check still gets its closing ping (it heard /start).
        if watchdog.is_healthchecks(address):
            await _ping_healthcheck(config, db, bot, outcome.errors, _run_stats(outcome), address)
        if broken:
            raise broken[0]
        return False

    # What no screen reads any more goes (bot/db.py, the retention constants).
    with _step(broken, "Prune failed"):
        removed = await db.prune()
        if any(removed.values()):
            logger.info("Pruned old rows: %s", removed)

    # The comments that crossed 8 hours without the owner's answer and what came
    # to 📥 Входящие (new questions and thanks, items waiting over a day), in one message a day.
    with _step(broken, "Daily unanswered reminder failed"):
        part = await inbox.daily(db, config)
        if sent := await replies.remind(bot, config, db, also=part.lines):
            await inbox.mark_daily(db, part, sent)
            logger.info("Daily unanswered reminder sent")

    # Report push on configured day(s)
    dow = await db.get_setting("report_dow") or config.report_dow
    if _today_matches_dow(dow, local_now):
        # The report's «🔎 Репутация» is of its own week: the sources are asked
        # first (about two minutes a Cloudflare zone, once a day at most).
        with _step(broken, "Reputation refresh failed — the report shows the last numbers"):
            if await reputation.refresh(config, db):
                logger.info("Reputation numbers refreshed for the report")
        with _step(broken, "Scheduled report send failed"):
            await send_report(bot, config, db)
            logger.info("Scheduled report sent to admin")
    else:
        logger.info("Today is not a report day (dow=%s) — collected, no push", dow)

    # Weekly on Sundays: vulnerabilities / PRs waiting for a human
    if today.weekday() == 6:
        with _step(broken, "Dependency watch failed"):
            await run_dependency_watch(bot, config, db)

    await _ping_healthcheck(config, db, bot, outcome.errors, _run_stats(outcome), address)

    # Weekly, counted from the last check (the first one with the first run):
    # where the links in the profile descriptions lead. After the mark, so a
    # slow site never delays it.
    with _step(broken, "Profile link check failed"):
        sent = await links.run(bot, config, db)
        if sent:
            logger.info("Sent %d profile link message(s)", sent)

    # Weekly too: the owner's addresses against Have I Been Pwned (a key of its paid API).
    with _step(broken, "Breach check failed"):
        if await leaks.run(bot, config, db):
            logger.info("Breach check told something")

    # While no source is connected, the reputation says once that it exists.
    with _step(broken, "Reputation report offer failed"):
        if await reputation.offer_once(bot, config, db):
            logger.info("Reputation report offered")
    if broken:
        raise broken[0]


async def _profile_job(bot: Bot, config: Config, db: Database) -> None:
    """Profile integrity check every profile.CHECK_INTERVAL; changes are alerted at once.
    What breaks here is raised, as in the two jobs below: start.watch_jobs tells the owner."""
    if not await monitors.is_on(db, config, "profile"):
        return
    async with aiohttp.ClientSession() as session:
        sent = await profile.check(bot, config, db, session)
    if sent:
        logger.info("Sent %d profile alert(s)", sent)
    # A channel that stopped being readable shows on the TofsDevOps screen
    # within half an hour, not at tomorrow's collection; not a mark.
    address = await watchdog.url(db, config)
    if tofs_status.is_tofs_url(address):
        payload = await tofs_status.build(db, config, None, await _bot_username(bot))
        delivery = await tofs_status.send(address, payload, mark=False)
        await outgoing.record(bot, config, db, outgoing.TOFS, delivery.lines_error)


async def _mail_job(bot: Bot, config: Config, db: Database) -> None:
    """Poll the mail-worker and the separate mailbox (whichever is connected)
    every mail.POLL_INTERVAL; each security email is alerted at once.

    The worker is asked even while «Письма безопасности» is switched off in
    🩺 Проверки: people's mail for 📥 Входящие comes through it too, and the
    switch is only about the security alerts (mail.check, security=False).
    The separate mailbox carries security mail alone: off, it is not read."""
    security = await monitors.is_on(db, config, "mail")
    sent = 0
    broken: list[Exception] = []
    if config.security_mail_url and config.security_mail_token:
        with _step(broken, "Mail worker check failed"):
            async with aiohttp.ClientSession() as session:
                sent += await mail.check(bot, config, db, session, security=security, broken=broken)
    if security and mailbox.connected(config):
        with _step(broken, "Mailbox check failed"):
            sent += await mailbox.check(bot, config, db)
    if sent:
        logger.info("Sent %d security mail alert(s)", sent)
    if broken:
        raise broken[0]


async def _replies_job(bot: Bot, config: Config, db: Database) -> None:
    """Read the comments of YouTube, Instagram and GitHub every
    replies.POLL_INTERVAL; Telegram's come by themselves. Says nothing:
    the daily run reminds (replies.remind)."""
    if not await monitors.is_on(db, config, replies.MONITOR_ID):
        return
    broken: list[Exception] = []
    added = await replies.poll(config, db, broken=broken)
    if any(added.values()):
        logger.info("Comments waiting for an answer: %s", added)
    if broken:
        raise broken[0]


async def get_report_schedule(db: Database, config: Config) -> tuple[str, int, int]:
    """Return (day_of_week, hour, minute), preferring DB over config."""
    dow = await db.get_setting("report_dow") or config.report_dow
    stored_time = await db.get_setting("report_time")
    if stored_time:
        try:
            h, m = stored_time.split(":")
            return dow, int(h), int(m)
        except (ValueError, AttributeError):
            pass
    return dow, config.report_hour, config.report_minute


async def get_report_tz(db: Database, config: Config) -> ZoneInfo:
    """The zone the report time and days are in."""
    stored = await db.get_setting("report_tz")
    if stored:
        try:
            return ZoneInfo(normalize_tz(stored))
        except ValueError:
            logger.warning("Unknown report_tz %r in settings — using UTC", stored)
            return UTC
    if await db.get_setting("report_time") or await db.get_setting("report_dow"):
        return UTC  # saved by a version without the zone setting, which kept them in UTC
    return ZoneInfo(config.report_tz)


# Set beside report_tz when the bot wrote the zone itself at the first /start
# (handlers.adopt_owner_language: UTC for an English Telegram, the country's
# zone for a few others): stored so the schedule stays put, but nobody chose it.
AUTO_TZ_KEY = "report_tz_auto"


async def zone_chosen(db: Database) -> bool:
    """The owner chose the report's zone: TIMEZONE (REPORT_TZ, its name
    before 1.5.0) on the host, or a zone picked in the chat. Otherwise the
    zone is only the language's default — the one the bot wrote at the first
    /start included (AUTO_TZ_KEY) — and the home screen asks for one."""
    if (os.getenv("TIMEZONE") or os.getenv("REPORT_TZ") or "").strip():
        return True
    return bool(await db.get_setting("report_tz")) and await db.get_setting(AUTO_TZ_KEY) != "1"


async def save_schedule(
    db: Database, config: Config, *, dow: str | None = None, time: tuple[int, int] | None = None
) -> None:
    """Store the report day(s) and/or time together with the zone they are in,
    so a TIMEZONE changed later can't move a schedule already set."""
    tz = await get_report_tz(db, config)  # before the write: a stored schedule changes the answer
    if dow is not None:
        await db.set_setting("report_dow", dow)
    if time is not None:
        await db.set_setting("report_time", f"{time[0]:02d}:{time[1]:02d}")
    await db.set_setting("report_tz", tz.key)


async def is_quiet_mode(db: Database, config: Config) -> bool:
    stored = await db.get_setting("quiet_if_no_change")
    if stored is not None:
        return stored == "1"
    return config.quiet_if_no_change


async def reschedule(scheduler: AsyncIOScheduler, db: Database, config: Config) -> None:
    """Move the daily job to the stored report time. Job fires daily; dow filter is
    applied inside the job so we always have daily data for trends, but push only
    on report day(s).
    """
    dow, hour, minute = await get_report_schedule(db, config)
    tz = await get_report_tz(db, config)
    scheduler.reschedule_job(
        "scheduled_report",
        trigger=CronTrigger(hour=hour, minute=minute, timezone=tz),
    )
    logger.info("Rescheduled daily collect to %02d:%02d %s (push dow=%s)", hour, minute, tz.key, dow)


async def setup_scheduler(
    bot: Bot, config: Config, db: Database, lock: asyncio.Lock | None = None
) -> AsyncIOScheduler:
    """lock: handlers.collect_lock, so the daily run and «🔄 Обновить» never collect at once."""
    dow, hour, minute = await get_report_schedule(db, config)
    tz = await get_report_tz(db, config)
    scheduler = AsyncIOScheduler(timezone=UTC)
    start.watch_jobs(scheduler, start.job_teller(bot, config, db))
    scheduler.add_job(
        _scheduled_job,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=tz),
        args=[bot, config, db, scheduler, lock],
        id="scheduled_report",
        replace_existing=True,
        misfire_grace_time=DAILY_MISFIRE_GRACE_S,
        coalesce=True,
    )
    # Hourly: did the newest commit on main fail to deploy?
    scheduler.add_job(
        run_deploy_watch,
        trigger=IntervalTrigger(hours=1, timezone=UTC),
        args=[bot, config, db],
        id="deploy_watch",
        replace_existing=True,
    )
    # Every minute: what quiet hours or a mute held back goes out as one digest.
    scheduler.add_job(
        notifier.flush_job,
        trigger=IntervalTrigger(minutes=1, timezone=UTC),
        args=[notifier.flush_queue, bot, config, db],
        id="flush_queue",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    # Every minute: what Telegram did not take goes out once it is back.
    scheduler.add_job(
        notifier.flush_job,
        trigger=IntervalTrigger(minutes=1, timezone=UTC),
        args=[notifier.flush_outbox, bot, config, db],
        id="flush_outbox",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    # Twice a minute: a flagged comment still in the group two minutes later gets its card.
    scheduler.add_job(
        comments.look_again,
        trigger=IntervalTrigger(seconds=30, timezone=UTC),
        args=[bot, config, db],
        id="comments_look_again",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    # A comment removed without asking whose card a restart cut off.
    scheduler.add_job(
        comments.report_interrupted,
        trigger=IntervalTrigger(minutes=5, timezone=UTC),
        args=[bot, config, db],
        id="comments_interrupted",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    # Every minute: the urgent 📥 cards quiet hours or a mute held back.
    scheduler.add_job(
        inbox.flush,
        trigger=IntervalTrigger(minutes=1, timezone=UTC),
        args=[bot, config, db],
        id="inbox_flush",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    logger.info("Scheduler started: daily collect at %02d:%02d %s, push on %s", hour, minute, tz.key, dow)

    now = utcnow()
    scheduler.add_job(
        _profile_job,
        trigger=IntervalTrigger(seconds=int(profile.CHECK_INTERVAL.total_seconds()), timezone=UTC),
        args=[bot, config, db],
        id="profile_check",
        replace_existing=True,
        next_run_time=now + CATCH_UP_DELAY,  # the first look after a start refreshes the baseline
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        _replies_job,
        trigger=IntervalTrigger(seconds=int(replies.POLL_INTERVAL.total_seconds()), timezone=UTC),
        args=[bot, config, db],
        id="replies_poll",
        replace_existing=True,
        next_run_time=now + CATCH_UP_DELAY,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        _mail_job,
        trigger=IntervalTrigger(seconds=int(mail.POLL_INTERVAL.total_seconds()), timezone=UTC),
        args=[bot, config, db],
        id="mail_check",
        replace_existing=True,
        next_run_time=now + CATCH_UP_DELAY,
        coalesce=True,
        max_instances=1,
    )

    # A freshly added cron job only fires in the future: if the bot was down at
    # today's run time, run it shortly instead of losing the day.
    local_now = now.astimezone(tz)
    due = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if local_now >= due and await db.get_setting(LAST_DAILY_RUN_KEY) != local_now.date().isoformat():
        run_at = now + CATCH_UP_DELAY
        scheduler.add_job(
            _scheduled_job,
            trigger=DateTrigger(run_date=run_at, timezone=UTC),
            args=[bot, config, db, scheduler, lock],
            id="collect_catch_up",
            replace_existing=True,
            misfire_grace_time=DAILY_MISFIRE_GRACE_S,
        )
        logger.info(
            "Missed today's %02d:%02d %s run — catching up at %s",
            hour, minute, tz.key, run_at.strftime("%H:%M:%S UTC"),
        )
    return scheduler
