"""«🧾 Итоги недели» (Weekly summary), the weekly report: everything the bot
watched over the week, in one message — on the report days
(scheduler.send_report) and at any moment by the button on the home screen
or /summary.

The week is the seven whole days that ended yesterday: the follower counts
are collected in the morning, so «now against a week ago» is that week, and
Cloudflare's numbers are of the same days. Built from what the checks keep —
no request to a network or an API on a press, so the button answers at once:

    🧾 Итоги недели · 24–30 ноя

    🟠 Telegram · пароль не менялся 394 дн.

    👥 Аудитория
    LinkedIn — 5 033 · +41 (+0,8%) 🎯
    Instagram — 181 · ±0
    Telegram — 1 153 · −4 (−0,3%)
    ↳ пришли 3, ушли 6
    ↳ 2 напрямую, 1 через папку
    Всего — 6 493 · +37 (+0,6%)
    Неделей раньше: +20

    📣 Канал
    12 постов · 29 реакций
    Лучший пост 25 ноя — 25 реакций
    💬 Комментарии: 40, отмечено 0

    🔎 Репутация
    ИИ-ассистенты — 223 (+12%)
    Поиски по бренду — 4
    ↳ за 21–27 ноя: поисковики отдают данные с задержкой

    🛡 Безопасность
    Чек-лист: 4 из 14, 1 проблема
    Событий не было
    Ссылки в профилях: все 5 открываются

    🤖 Как я работал
    ✅ Собирал данные каждый день
    ✅ Если я остановлюсь, TofsDevOps напишет

Telegram HTML, a fact a line (a phone shows about 32 characters), section
titles bold. One number per network and one method: the stored counts
against a week ago, networks by followers gained; the channel's joins and
leaves explain the Telegram line in the same window instead of telling a
number of their own. A source with nothing (a zero) is left out; a check
that is off or not connected is not mentioned.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from botkit.text import esc

from bot import (
    attention,
    classifier,
    monitors,
    notifier,
    platforms,
    reputation,
    security_log,
    tofs_status,
    watchdog,
)
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.monitors import (
    CRITICAL,
    OK,
    PENDING,
    UNCHECKED,
    WARNING,
    channel,
    comments,
    hygiene,
    links,
    outgoing,
)
from bot.monitors import github as github_news
from bot.reporter import (
    AudienceWeek,
    _fmt,
    audience_week,
    change,
    changed,
    comparison_note,
    day_month,
    mark_legend,
    period,
    usd,
    week_of,
)

DAYS = 7
PROBLEMS_SHOWN = 5
EVENTS_SHOWN = 3
# A profile change quotes the text before and after: the report keeps the start.
EVENT_LEN = 60
# Set once the report has said what 🎯 means; it says so the first time a 🎯 is in it.
MARK_EXPLAINED_KEY = "summary_mark_explained"
MARK = "🎯"
SUB = "↳"


def _short(text: str, limit: int = EVENT_LEN) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _section(title: str, lines: list[str]) -> list[str]:
    """A bold title over its lines; nothing for a section with nothing in it."""
    return [f"<b>{esc(title)}</b>", *lines] if lines else []


async def _problems(db: Database, config: Config) -> list[str]:
    """What needs the owner now, as the home screen lists it — without the
    security events, which have a section of their own below."""
    found = await attention.items(db, config, events=False)
    if not found:
        return [esc(t("{icon} Всё в порядке").format(icon=OK))]
    lines = [esc(item.line) for item in found[:PROBLEMS_SHOWN]]
    if len(found) > PROBLEMS_SHOWN:
        lines.append(esc(t("…и ещё {n}").format(n=len(found) - PROBLEMS_SHOWN)))
    return lines


async def _audience(db: Database, config: Config, audience: AudienceWeek | None, explain: bool) -> list[str]:
    """A network a line, the most grown first, with 🎯 on one that crossed a
    round number this week; under Telegram, who came and left in the same
    window; under GitHub, the stars and the new achievements; the total and the week before; the nearest milestone within a month."""
    if audience is None:
        return []
    lines = []
    for network in audience.networks:
        delta = change(network.delta, network.pct) or comparison_note(network.until)
        line = f"{network.label} — {_fmt(network.count)}" + (f" · {delta}" if delta else "")
        lines.append(esc(line + (f" {MARK}" if network.milestone else "")))
        if network.until is None or network.until < utcnow() - timedelta(days=DAYS):
            continue
        since = network.since or network.until - timedelta(days=DAYS)
        if network.id == "telegram":
            moves = await channel.week_moves(db, config, since, network.until, network.delta)
            lines += [esc(f"{SUB} {move}") for move in moves]
        elif network.id == "github":
            lines += [esc(f"{SUB} {line}") for line in await github_news.week_lines(db, config, since, network.until)]
    if len(audience.networks) > 1:
        total = change(audience.delta, audience.pct) or comparison_note(None)
        lines.append(esc(t("Всего — {total}").format(total=_fmt(audience.total)) + (f" · {total}" if total else "")))
    if audience.previous is not None:
        lines.append(esc(t("Неделей раньше: {delta}").format(delta=change(audience.previous, None))))
    if audience.forecast:
        lines.append(esc(audience.forecast))
    if explain and any(n.milestone for n in audience.networks):
        lines.append(esc(mark_legend()))
    return _section(t("👥 Аудитория"), lines)


async def _channel(db: Database, config: Config, tz, since: datetime, until: datetime) -> list[str]:
    """The channel's week: posts and reactions, the best post, the comments."""
    lines = await channel.week_lines(db, config, tz, since, until)
    if await monitors.is_on(db, config, comments.MONITOR_ID):
        stats = await db.review_stats(since=since, until=until)              # the title's days, as everything here
        if not stats["checked"]:
            lines.append(esc(t("💬 Комментариев не было")))
        else:
            categories = stats["categories"]
            flagged = sum(row["flagged"] for row in categories.values())
            line = t("💬 Комментарии: {checked}, отмечено {flagged}").format(checked=stats["checked"], flagged=flagged)
            if flagged:
                line += " (" + ", ".join(
                    f"{t(comments.LABELS.get(category, category))} — {row['flagged']}"
                    for category, row in sorted(categories.items(), key=lambda kv: -kv[1]["flagged"])
                ) + ")"
            cost = classifier.spent(await db.api_usage(DAYS, (until - timedelta(days=1)).date()))
            if cost is not None:
                line += " · ≈ " + usd(cost)
            lines.append(esc(line))
    return _section(t("📣 Канал"), lines)


async def _reputation_figures(db: Database, config: Config) -> list[reputation.Figure]:
    """The last reputation numbers that are not zero — a zero every week says nothing."""
    return [figure for figure in await reputation.figures(db, config) if figure.total]


async def has_reputation(db: Database, config: Config) -> bool:
    """The report has a «🔎 Репутация» section: its row of buttons then opens
    the screen with the details (scheduler._report_actions)."""
    return bool(await _reputation_figures(db, config))


async def _reputation(db: Database, config: Config, week: tuple[date, date]) -> list[str]:
    """The reputation numbers; a source whose week is not the report's says which it is."""
    lines = []
    for figure in await _reputation_figures(db, config):
        lines.append(esc(f"{figure.name[:1].upper()}{figure.name[1:]} — {_fmt(figure.total)}{figure.change}"))
        if (figure.start, figure.end) != week:
            note = t("за {period}: поисковики отдают данные с задержкой") if figure.search else t("за {period}")
            lines.append(esc(f"{SUB} " + note.format(period=period(figure.start, figure.end))))
    return _section(t("🔎 Репутация"), lines)


async def _security(db: Database, config: Config, tz, since: datetime, until: datetime) -> list[str]:
    """Three lines: the checklist, the week's security mails and profile
    changes (🔴 first, the newest), the links in the profiles."""
    lines = []
    if await monitors.is_on(db, config, "hygiene") and (summary := await hygiene.overall(db, config)):
        if summary.known:
            line = t("Чек-лист: {known} из {total}").format(known=summary.known, total=summary.total)
        else:
            line = t("Чек-лист: пока ничего не проверено")
        if n := len(summary.problems):
            line += f", {n} {plural(n, 'проблема', 'проблемы', 'проблем')}"
        lines.append(esc(line))
    events = await db.events_since(since, until)
    if events:
        rows = [(security_log.line(event["detail"]), event) for event in events]
        rows.sort(key=lambda row: not row[0].startswith(CRITICAL))    # stable: the newest first within a level
        lines.append(esc(t("События: {n}").format(n=len(events))))
        for text, event in rows[:EVENTS_SHOWN]:
            try:
                day = day_month(parse_utc(event["occurred_at"]).astimezone(tz).date())
            except (ValueError, TypeError):
                day = "?"
            lines.append(esc(f"• {day} {_short(text)}"))
        if len(rows) > EVENTS_SHOWN:
            lines.append(esc(t("• …и ещё {n} — в 🛡 Безопасности").format(n=len(rows) - EVENTS_SHOWN)))
    elif await monitors.is_on(db, config, "mail") or await monitors.is_on(db, config, "profile"):
        lines.append(esc(t("Событий не было")))
    if await monitors.is_on(db, config, links.MONITOR_ID):
        counts, checked = await links.last_check(db)
        total = sum(counts.values())
        if checked is not None and total:
            parts = []
            if n := counts.get(links.BROKEN, 0):
                parts.append(f"{n} {plural(n, 'не открывается', 'не открываются', 'не открываются')}")
            if n := counts.get(links.REDIRECT, 0):
                parts.append(t("{n} через переадресацию").format(n=n))
            if n := counts.get(links.TECHNICAL, 0):
                parts.append(t("{n} на технический адрес").format(n=n))
            if parts:
                icon = WARNING if counts.get(links.BROKEN) else monitors.INFO
                lines.append(esc(t("{icon} Ссылки в профилях: {parts}").format(icon=icon, parts=", ".join(parts))))
            else:
                lines.append(esc(t("Ссылки в профилях: все {n} открываются").format(n=total)))
    return _section(t("🛡 Безопасность"), lines)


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


def _delivered(state: dict, fine: str, failing: str, pending: str) -> str:
    """The line of one delivery: it lands, it does not, it has not gone yet."""
    if state.get("fail_since"):
        return f"{UNCHECKED} {failing}"
    return f"{OK} {fine}" if state.get("ok_at") else f"{PENDING} {pending}"


async def _bot(db: Database, config: Config) -> list[str]:
    """How the bot itself worked, in the owner's words, a state a line."""
    lines = []
    gaps = await collection_gaps(db, config)
    if gaps:
        missed = ", ".join(f"{label} — {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps)
        lines.append(t("{icon} Пропускал сбор: {missed}").format(icon=UNCHECKED, missed=missed))
    elif gaps is not None:
        lines.append(t("{icon} Собирал данные каждый день").format(icon=OK))
    address = await watchdog.url(db, config)
    if not address:
        lines.append(t("{icon} Сторожа нет: мой сбой никто не заметит").format(
            icon=monitors.NOT_CONNECTED))
    else:
        who = watchdog.name(address)
        rec = await watchdog.last(db)
        if rec.get("error"):
            lines.append(t("{icon} Сторож {who}: {reason}").format(
                icon=UNCHECKED, who=who, reason=watchdog.reason(rec["error"])))
        elif rec.get("at"):
            lines.append(t("{icon} Если я остановлюсь, {who} напишет").format(icon=OK, who=who))
        else:
            lines.append(t("{icon} Сторож {who}: первая отметка впереди").format(icon=PENDING, who=who))
        if tofs_status.is_tofs_url(address):
            lines.append(_delivered(await outgoing.state(db, outgoing.TOFS), t("TofsDevOps показывает мои строки"),
                                    t("TofsDevOps не получает мои строки"), t("TofsDevOps ещё не получал строк")))
    if config.site_ingest_url and config.site_ingest_token:
        delivery = await outgoing.state(db, outgoing.SITE, config)
        if note := outgoing.site_note(delivery, utcnow()):
            lines.append(f"{UNCHECKED} {note}")
        else:
            lines.append(_delivered(delivery, t("Число подписчиков на сайте обновляется"),
                                    t("Число подписчиков на сайте не обновляется"),
                                    t("Число подписчиков на сайт ещё не отправлялось")))
    return _section(t("🤖 Как я работал"), [esc(line) for line in lines])


async def is_quiet(db: Database, config: Config) -> bool:
    """A week «Коротко без изменений» may turn into one line: no network
    moved, nothing needs the owner, no security event — the line says «всё
    стабильно», and an open 🟠 would make it untrue."""
    if await changed(db, config.enabled_platforms, config.linkedin_stale_days):
        return False
    if config.site_ingest_url and config.site_ingest_token:
        delivery = await outgoing.state(db, outgoing.SITE, config)
        if not delivery.get("ok_at") or delivery.get("fail_since") or outgoing.site_note(delivery, utcnow()):
            return False
    if await attention.items(db, config):
        return False
    return not await db.events_since(utcnow() - timedelta(days=DAYS))


async def build(db: Database, config: Config, now: datetime | None = None, explain: bool = False) -> str:
    """The week as one message of Telegram HTML, in the chat language.
    explain: say what 🎯 means — the first time one is in a report."""
    tz = await notifier.owner_tz(db, config)
    today = (now or utcnow()).astimezone(tz).date()
    week = week_of(today)
    title = f"<b>{esc(t('🧾 Итоги недели'))}</b> · {esc(period(*week))}"
    enabled = platforms.enabled(config)
    if not any([await db.get_latest(p.id) for p in enabled]):
        # Nothing collected yet: why, when a check knows (no token, a failed
        # collection), but no «всё в порядке» — nothing was checked.
        problems = await attention.items(db, config, events=False)
        empty = t("Данных пока нет: сначала подключи сеть — кнопка ниже.") if not enabled \
            else t("Данных пока нет — нажми «🔄 Обновить данные».")
        return "\n\n".join([title, *(["\n".join(esc(item.line) for item in problems)] if problems else []), esc(empty)])
    audience = await audience_week(db, config.enabled_platforms, config.linkedin_stale_days)
    # Whatever carries a date is of the title's days, local midnight to midnight.
    since = datetime.combine(week[0], datetime.min.time(), tz)
    until = datetime.combine(week[1] + timedelta(days=1), datetime.min.time(), tz)
    blocks = [
        await _problems(db, config),
        await _audience(db, config, audience, explain),
        await _channel(db, config, tz, since, until),
        await _reputation(db, config, week),
        await _security(db, config, tz, since, until),
        await _bot(db, config),
    ]
    # «Всё в порядке» is about now; under it the week may say what was missed (until 1.27.0 the two read as a contradiction).
    if blocks[0] == [esc(t("{icon} Всё в порядке").format(icon=OK))] and any(UNCHECKED in line for line in blocks[-1]):
        blocks[0] = [esc(t("{icon} Сейчас всё в порядке").format(icon=OK))]
    return "\n\n".join([title, *("\n".join(block) for block in blocks if block)])
