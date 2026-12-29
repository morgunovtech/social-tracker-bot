"""«🧾 Итоги недели» (Weekly summary), the weekly report: what the owner needs
to know of the week, about eight lines on the 30-day chart — on the report
days (scheduler.send_report) and at any moment by the button on the home
screen or /summary.

The week is the seven whole days that ended yesterday: the follower counts
are collected in the morning, so «now against a week ago» is that week, and
Cloudflare's numbers are of the same days. Built from what the checks keep —
no request to a network or an API on a press, so the button answers at once:

    🧾 Итоги недели · 24–30 ноя
    🟠 Telegram: пароль не менялся 394 дн.
    ✉️ Кто написал: 1 с сайта, 3 живых комментария
    💬 Ждут твоего ответа: 2
    👥 6 550 · +14 (LinkedIn +17, Telegram −3)
    📣 1 пост · 16 реакций
    🧹 Удалил сам: 3 · до меня: 2
    🛡 Google: новый вход в аккаунт
    🔎 ИИ-ассистенты: 65, было 104
    🔕 Писал тебе 6 раз, ты отреагировал на 4

Telegram HTML, a fact a line. People first: who wrote and who waits. A line
with nothing to say is left out, and so is everything that works: until
1.47.0 the report had sections, a line a network, the best post, the
milestones, the price of the comment check and «Как я работал», some thirty
lines. The details are on the screens the buttons under it open.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from botkit.text import esc

from bot import attention, inbox, monitors, noise, notifier, platforms, reputation, security_log
from bot.callbacks import REPLIES
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.monitors import CRITICAL, UNCHECKED, WARNING, channel, links, outgoing, replies
from bot.reporter import _fmt, _signed, audience_week, changed, period, week_of

DAYS = 7
PROBLEMS_SHOWN = 2
EVENT_MAX = 160          # a mail's line can carry a sender's domain of 250 characters


async def _problems(db: Database, config: Config) -> list[str]:
    """What needs the owner now, as the home screen lists it — without the
    security events and the waiting comments, which have lines of their own."""
    found = [item.line for item in await attention.items(db, config, events=False)
             if not (item.screen == REPLIES and item.level == attention.WARNING_LEVEL)]
    if await monitors.is_on(db, config, links.MONITOR_ID):
        counts, checked = await links.last_check(db)
        if checked is not None and (n := counts.get(links.BROKEN, 0)):
            found.append(t("{icon} Ссылки в профилях: {n} {broken}").format(
                icon=WARNING, n=n, broken=plural(n, "не открывается", "не открываются", "не открываются")))
    rest = len(found) - PROBLEMS_SHOWN
    return found[:PROBLEMS_SHOWN] + ([t("…и ещё {n}").format(n=rest)] if rest > 0 else [])


async def _wrote(db: Database, config: Config, since: datetime, until: datetime) -> tuple[int | None, int | None]:
    """How many people wrote in [since, until): through the site, in the comments; None for what is
    not watched. The comments are counted since 1.47.0: a week that began before is not told."""
    site = None
    if config.inbox_bot_token or await db.inbox_any():
        # The owner's own tests of the way in: by mail and in the bot for the sites.
        own = {*await inbox.own_addresses(db, config), str(config.admin_chat_id)}
        site = len({sender.lower() for sender in await db.inbox_arrived(since, until)} - own)
    live = None
    if await monitors.is_on(db, config, replies.MONITOR_ID) and await db.counted_from(since):
        live = await db.comments_arrived(since, until)
    return site, live


async def _people(db: Database, config: Config, since: datetime, until: datetime) -> list[str]:
    site, live = await _wrote(db, config, since, until)
    lines = []
    if site or live:
        parts = [t("{n} с сайта").format(n=site)] if site else []
        if live:
            parts.append(f"{live} {plural(live, 'живой комментарий', 'живых комментария', 'живых комментариев')}")
        lines.append(t("✉️ Кто написал: {parts}").format(parts=", ".join(parts)))
    elif site is not None and live is not None:
        lines.append(t("✉️ Никто не написал"))
    waiting = len(await db.inbox())
    if await monitors.is_on(db, config, replies.MONITOR_ID):
        waiting += len(await db.awaiting())
    if waiting:
        lines.append(t("💬 Ждут твоего ответа: {n}").format(n=waiting))
    return lines


async def _audience(db: Database, config: Config) -> str:
    """The total and its change; in brackets the networks that moved, without the ones too small to
    matter (under 1% of the total). Without a week-ago count of every network, only the networks' own."""
    week = await audience_week(db, config.enabled_platforms, config.linkedin_stale_days)
    if week is None:
        return ""
    if len(week.networks) == 1:
        (only,) = week.networks
        line = f"👥 {only.label}: {_fmt(only.count)}"
        return line if only.delta is None else f"{line} · {_signed(only.delta) if only.delta else '±0'}"
    line = f"👥 {_fmt(week.total)}"
    if week.delta is not None:
        line += f" · {_signed(week.delta) if week.delta else '±0'}"
    moved = [f"{n.label} {_signed(n.delta)}" for n in week.networks if n.delta and n.count * 100 >= week.total]
    return line + (f" ({', '.join(moved)})" if moved else "")


async def _removed(db: Database, since: datetime, until: datetime) -> str:
    """The comments removed without the owner: by the bot, and before it by the group's other bot,
    an admin or the author (Telegram does not say who)."""
    stats = await db.review_stats(since=since, until=until)
    parts = [t("Удалил сам: {n}").format(n=stats["removed"])] if stats["removed"] else []
    if stats["gone"]:
        parts.append((t("до меня: {n}") if parts else t("Удалили до меня: {n}")).format(n=stats["gone"]))
    return "🧹 " + " · ".join(parts) if parts else ""


async def has_reputation(db: Database, config: Config) -> bool:
    """The report has a «🔎» line: its row of buttons then opens the screen
    with the details (scheduler._report_actions)."""
    return bool(await reputation.figures(db, config))


async def _reputation(db: Database, config: Config, week: tuple) -> list[str]:
    """The AI assistants and the brand searches; a source whose week is not the report's says which it is."""
    lines = []
    for figure in await reputation.figures(db, config):
        what = t("🔎 Искали по имени и продуктам: {n}") if figure.search else t("🔎 ИИ-ассистенты: {n}")
        line = what.format(n=_fmt(figure.total))
        if figure.before is not None:
            line += t(", было {n}").format(n=_fmt(figure.before))
        if (figure.start, figure.end) != week:
            line += f" ({period(figure.start, figure.end)})"
        lines.append(line)
    return lines


EVENT_LINES_MAX = 8      # one Telegram message holds 4096 characters
EVENT_CHARS_MAX = 2000


def _kinds(events: list) -> list[tuple[str, int]]:
    """The security mails and profile changes by kind and network, with how many times: 🔴, then 🟠, then the rest."""
    counted: dict[str, int] = {}
    for event in events:                                  # the newest first: dicts keep that order
        text = security_log.brief(event["detail"]) or event["platform"]      # a mail with no words still counts
        counted[text] = counted.get(text, 0) + 1
    return sorted(counted.items(), key=lambda kv: 0 if kv[0].startswith(CRITICAL) else 1 if kv[0].startswith(WARNING) else 2)


def _times(text: str, n: int) -> str:
    return text if n == 1 else t("{what} — {n} {times}").format(what=text, n=n, times=plural(n, "раз", "раза", "раз"))


def event_lines(events: list, limit: int = EVENT_LINES_MAX, chars: int = EVENT_CHARS_MAX) -> list[str]:
    """The 🛡 Безопасность screen's list, a line a kind (_kinds). Past `limit`
    kinds or `chars` characters, one line says how many events are left. Plain text, not escaped."""
    lines, used, rest = [], 0, 0
    for text, n in _kinds(events):
        line = _times(text, n)
        if rest or len(lines) >= limit or used + len(line) > chars:   # 🔴 first: what is cut is the tail
            rest += n
            continue
        lines.append(line)
        used += len(line) + 1
    if rest:
        lines.append(t("…и ещё {n}").format(n=rest))
    return lines


async def _security(db: Database, since: datetime, until: datetime) -> str:
    """The week's worst security event and how many other kinds there were; 🔴 takes the place of 🛡."""
    kinds = _kinds(await db.events_since(since, until))
    if not kinds:
        return ""
    text = _times(*kinds[0])
    icon = CRITICAL if text.startswith(CRITICAL) else "🛡"
    text = re.sub(r"^[^\w«]+", "", text)
    if len(text) > EVENT_MAX:
        text = text[:EVENT_MAX - 1] + "…"
    return f"{icon} {text}" + (t(" · ещё {n}").format(n=len(kinds) - 1) if len(kinds) > 1 else "")


async def collection_gaps(db: Database, config: Config) -> list[tuple[str, int]] | None:
    """The networks that missed days of the week, (label, days missed) —
    counted since each was connected, today only once today's collection ran.
    A number typed in by hand has no days to miss. None when nothing is
    collected by itself; [] when nothing was missed."""
    today = utcnow().date()
    gaps: list[tuple[str, int]] = []
    checked = False
    for platform in platforms.enabled(config):
        latest = await db.get_latest(platform.id)
        first = await db.first_collected_at(platform.id)
        if latest is None or first is None or latest["source"] == "manual":
            continue
        checked = True
        present = set()
        for row in await db.get_history(platform.id, DAYS):
            try:
                present.add(parse_utc(row["collected_at"]).date())
            except (ValueError, TypeError):
                continue
        start = max(today - timedelta(days=DAYS - 1), first.date())
        expected = {start + timedelta(days=i) for i in range((today - start).days)}
        if today in present:
            expected.add(today)
        if missed := len(expected - present):
            gaps.append((platform.label, missed))
    return gaps if checked else None


async def _faults(db: Database, config: Config) -> list[str]:
    """What the bot itself did not manage; that it works is not news."""
    lines = []
    if gaps := await collection_gaps(db, config):
        missed = ", ".join(f"{label} — {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps)
        lines.append(t("{icon} Пропускал сбор: {missed}").format(icon=UNCHECKED, missed=missed))
    if config.site_ingest_url and config.site_ingest_token:
        if note := outgoing.site_note(await outgoing.state(db, outgoing.SITE, config), utcnow()):
            lines.append(f"{UNCHECKED} {note}")
    return lines


async def is_quiet(db: Database, config: Config) -> bool:
    """A week «Коротко без изменений» may turn into one line: no network
    moved, nothing needs the owner, nobody wrote, no comment was removed, no security event — the line
    says «всё стабильно», and an open 🟠 would make it untrue."""
    if await changed(db, config.enabled_platforms, config.linkedin_stale_days):
        return False
    if config.site_ingest_url and config.site_ingest_token:
        delivery = await outgoing.state(db, outgoing.SITE, config)
        if not delivery.get("ok_at") or delivery.get("fail_since") or outgoing.site_note(delivery, utcnow()):
            return False
    if await attention.items(db, config) or await _problems(db, config) or await _faults(db, config):
        return False
    # From the first day the report covers (build), and today too: nothing falls between two reports.
    tz = await notifier.owner_tz(db, config)
    since = datetime.combine(week_of(utcnow().astimezone(tz).date())[0], datetime.min.time(), tz)
    reviewed = await db.review_stats(since=since)
    if reviewed["removed"] or reviewed["gone"]:
        return False    # no card was sent about those: this is where they are told
    return not any(await _wrote(db, config, since, utcnow())) and not await db.events_since(since)


async def build(db: Database, config: Config, now: datetime | None = None, offer: str = "") -> str:
    """The week as one message of Telegram HTML, in the chat language; offer —
    the last line, a check to switch off (bot/noise.py)."""
    tz = await notifier.owner_tz(db, config)
    today = (now or utcnow()).astimezone(tz).date()
    week = week_of(today)
    title = f"<b>{esc(t('🧾 Итоги недели'))}</b> · {esc(period(*week))}"
    enabled = platforms.enabled(config)
    # Whatever carries a date is of the title's days, local midnight to midnight.
    since = datetime.combine(week[0], datetime.min.time(), tz)
    until = datetime.combine(week[1] + timedelta(days=1), datetime.min.time(), tz)
    if not any([await db.get_latest(p.id) for p in enabled]):
        # Nothing collected yet: why, when a check knows (no token, a failed collection).
        problems = await attention.items(db, config, events=False)
        empty = t("Данных пока нет: сначала подключи сеть — кнопка ниже.") if not enabled \
            else t("Данных пока нет — нажми «🔄 Обновить».")
        # 📥 Входящие and the discussion group work without a network that counts followers.
        told = [*(item.line for item in problems), *await _people(db, config, since, until), await _removed(db, since, until),
                await _security(db, since, until), offer]
        told = [esc(line) for line in told if line]
        return "\n\n".join([title, *(["\n".join(told)] if told else []), esc(empty)])
    lines = [
        *await _problems(db, config),
        *await _people(db, config, since, until),
        await _audience(db, config),
        await channel.week_line(db, config, since, until),
        await _removed(db, since, until),
        await _security(db, since, until),
        *await _reputation(db, config, week),
        *await _faults(db, config),
        await noise.week_line(db, since, until),
        offer,
    ]
    return "\n".join([title, *(esc(line) for line in lines if line)])
