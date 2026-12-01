"""«🧾 Итоги недели», the weekly report: everything the bot watched over seven
days, in one message — on the report days (scheduler.send_report) and at any
moment by the button on the home screen or /summary.

The home screen is the state of things now, and each check speaks for itself
when it has something to say: a mail, a profile change, the weekly links
check, the reputation report. Nobody reads them as one week. This is that
week, built from what the checks already keep — no request to a network or
an API, so the button answers at once:

    🧾 Итоги недели · 25.11–01.12

    🟠 Telegram · пароль не менялся 394 дн.

    👥 Подписчики — 6 493
    +37 за неделю (+0,6%)
    Telegram — 1 153 · −4
    LinkedIn — 5 033 · +41
    🏆 Лидер недели: LinkedIn, +0,8%

    📣 Канал
    +3 подписки · −6 отписок
    12 постов · 29 реакций
    Лучший пост 25.11 — 25 реакций
    Пришли: 2 напрямую, 1 через папку

    🔎 Репутация · 21.11–27.11
    ИИ-ассистенты — 223 (+12 %)

    🛡 Безопасность
    Чек-лист: 4 из 14, 1 проблема
    💬 Комментарии: 40, отмечено 0
    ✅ Без происшествий: письма безопасности, профили

    🤖 Бот
    ✅ Сбор без пропусков
    ✅ Сторож на связи

Telegram HTML, a fact a line: a phone shows about 35 characters, and a line
of «·»-joined facts broke in the middle of a network and its number (the
first version, 1.21.0). Section titles are bold; the best post is a link
under its words, not an address two lines long. What needs the owner comes
first (bot/attention.py), then the audience, then security, then the bot
itself. A check with nothing to tell is a word in «Без происшествий» rather
than a line of its own, so a quiet week is short and still says what was
checked; a check that is off or not connected is not mentioned.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta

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
from bot.reporter import changed, usd, week_lines

DAYS = 7
PROBLEMS_SHOWN = 5
EVENTS_SHOWN = 3
# A profile change quotes the text before and after: the report keeps the start.
EVENT_LEN = 60


def esc(value: object) -> str:
    """Text into Telegram HTML: no invisible direction marks, tags escaped."""
    return html.escape(monitors.clean(value), quote=False)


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


async def _followers(db: Database, config: Config) -> list[str]:
    lines = await week_lines(db, config.enabled_platforms)
    return [f"<b>{esc(lines[0])}</b>", *(esc(line) for line in lines[1:])] if lines else []


async def _reputation(db: Database, config: Config) -> list[str]:
    found = await reputation.figures(db, config)
    if found is None:
        return []
    start, end, parts = found
    return [f"<b>{esc(t('🔎 Репутация'))}</b> · {start}–{end}", *(esc(part[:1].upper() + part[1:]) for part in parts)]


async def _events(db: Database, config: Config, tz, quiet: list[str]) -> list[str]:
    """The week's security mails and profile changes, 🔴 first, then the
    newest; «Без происшествий» names the checks that saw none."""
    events = await db.events_since(utcnow() - timedelta(days=DAYS))
    if not events:
        if await monitors.is_on(db, config, "mail"):
            quiet.append(t("письма безопасности"))
        if await monitors.is_on(db, config, "profile"):
            quiet.append(t("профили"))
        return []
    rows = [(security_log.line(event["detail"]), event) for event in events]
    rows.sort(key=lambda row: not row[0].startswith(CRITICAL))    # stable: the newest first within a level
    lines = [esc(t("🔐 События за неделю — {n}:").format(n=len(events)))]
    for text, event in rows[:EVENTS_SHOWN]:
        try:
            day = parse_utc(event["occurred_at"]).astimezone(tz).strftime("%d.%m")
        except (ValueError, TypeError):
            day = "?"
        lines.append(esc(f"• {day} {_short(text)}"))
    if len(rows) > EVENTS_SHOWN:
        lines.append(esc(t("• …и ещё {n} — в 🛡 Безопасности").format(n=len(rows) - EVENTS_SHOWN)))
    return lines


async def _links(db: Database, config: Config, quiet: list[str]) -> list[str]:
    """The last weekly check of the links in the profiles."""
    if not await monitors.is_on(db, config, links.MONITOR_ID):
        return []
    counts, checked = await links.last_check(db)
    total = sum(counts.values())
    if checked is None or not total:
        return []
    parts = []
    if n := counts.get(links.BROKEN, 0):
        parts.append(f"{n} {plural(n, 'не открывается', 'не открываются', 'не открываются')}")
    if n := counts.get(links.REDIRECT, 0):
        parts.append(t("{n} через переадресацию").format(n=n))
    if n := counts.get(links.TECHNICAL, 0):
        parts.append(t("{n} на технический адрес").format(n=n))
    if not parts:
        quiet.append(t("ссылки в профилях ({n})").format(n=total))
        return []
    icon = WARNING if counts.get(links.BROKEN) else monitors.INFO
    return [esc(t("{icon} Ссылки в профилях: {parts}").format(icon=icon, parts=", ".join(parts)))]


async def _comments(db: Database, config: Config, quiet: list[str]) -> list[str]:
    """What the comment check looked at, flagged and cost over the week."""
    if not await monitors.is_on(db, config, comments.MONITOR_ID):
        return []
    stats = await db.review_stats(DAYS)
    if not stats["checked"]:
        quiet.append(t("комментарии"))
        return []
    categories = stats["categories"]
    flagged = sum(row["flagged"] for row in categories.values())
    line = t("💬 Комментарии: {checked}, отмечено {flagged}").format(checked=stats["checked"], flagged=flagged)
    if flagged:
        line += " (" + ", ".join(
            f"{t(comments.LABELS.get(category, category))} — {row['flagged']}"
            for category, row in sorted(categories.items(), key=lambda kv: -kv[1]["flagged"])
        ) + ")"
    cost = classifier.spent(await db.api_usage(DAYS))
    if cost is not None:
        line += " · ≈ " + usd(cost)
    return [esc(line)]


async def _security(db: Database, config: Config, tz) -> list[str]:
    """The checklist, the week's events, the links, the comments — and
    the checks that saw nothing, in one last line."""
    quiet: list[str] = []
    lines = []
    if await monitors.is_on(db, config, "hygiene") and (summary := await hygiene.overall(db, config)):
        if summary.known:
            line = t("Чек-лист: {known} из {total}").format(known=summary.known, total=summary.total)
        else:
            line = t("Чек-лист: пока ничего не проверено")
        if n := len(summary.problems):
            line += f", {n} {plural(n, 'проблема', 'проблемы', 'проблем')}"
        lines.append(esc(line))
    lines += await _events(db, config, tz, quiet)
    lines += await _links(db, config, quiet)
    lines += await _comments(db, config, quiet)
    if quiet:
        lines.append(esc(t("{icon} Без происшествий: {what}").format(icon=OK, what=", ".join(quiet))))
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


def _delivery(what: str, state: dict) -> str:
    """«✅ Цифры на сайт доходят», «⚠️ … не доходят», «⏳ … ещё не отправлялись»."""
    if state.get("fail_since"):
        return t("{icon} {what} не доходят").format(icon=UNCHECKED, what=what)
    if state.get("ok_at"):
        return t("{icon} {what} доходят").format(icon=OK, what=what)
    return t("{icon} {what} ещё не отправлялись").format(icon=PENDING, what=what)


async def _bot(db: Database, config: Config) -> list[str]:
    """How the bot itself worked, a state a line, its icon first."""
    lines = []
    gaps = await collection_gaps(db, config)
    if gaps:
        missed = ", ".join(f"{label} — {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps)
        lines.append(t("{icon} Пропуски сбора: {missed}").format(icon=UNCHECKED, missed=missed))
    elif gaps is not None:
        lines.append(t("{icon} Сбор без пропусков").format(icon=OK))
    address = await watchdog.url(db, config)
    if not address:
        lines.append(t("{icon} Сторож не подключён").format(icon=monitors.NOT_CONNECTED))
    else:
        rec = await watchdog.last(db)
        if rec.get("error"):
            lines.append(t("{icon} Сторож: {reason}").format(icon=UNCHECKED, reason=watchdog.reason(rec["error"])))
        elif rec.get("at"):
            lines.append(t("{icon} Сторож на связи").format(icon=OK))
        else:
            lines.append(t("{icon} Сторож: первая отметка впереди").format(icon=PENDING))
        if tofs_status.is_tofs_url(address):
            lines.append(_delivery(t("Строки в TofsDevOps"), await outgoing.state(db, outgoing.TOFS)))
    if config.site_ingest_url and config.site_ingest_token:
        lines.append(_delivery(t("Цифры на сайт"), await outgoing.state(db, outgoing.SITE)))
    return _section(t("🤖 Бот"), [esc(line) for line in lines])


async def is_quiet(db: Database, config: Config) -> bool:
    """A week «Коротко без изменений» may turn into one line: no network
    moved, nothing needs the owner, no security event — the line says «всё
    стабильно», and an open 🟠 would make it untrue."""
    if await changed(db, config.enabled_platforms):
        return False
    if await attention.items(db, config):
        return False
    return not await db.events_since(utcnow() - timedelta(days=DAYS))


async def build(db: Database, config: Config, now: datetime | None = None) -> str:
    """The week as one message of Telegram HTML, in the chat language."""
    tz = await notifier.owner_tz(db, config)
    today = (now or utcnow()).astimezone(tz).date()
    title = f"<b>{esc(t('🧾 Итоги недели'))}</b> · " + \
        f"{(today - timedelta(days=DAYS - 1)).strftime('%d.%m')}–{today.strftime('%d.%m')}"
    enabled = platforms.enabled(config)
    if not any([await db.get_latest(p.id) for p in enabled]):
        # Nothing collected yet: why, when a check knows (no token, a failed
        # collection), but no «всё в порядке» — nothing was checked.
        problems = await attention.items(db, config, events=False)
        empty = t("Данных пока нет: сначала подключи сеть — кнопка ниже.") if not enabled \
            else t("Данных пока нет — нажми «🔄 Обновить данные» или отправь /now.")
        return "\n\n".join([title, *(["\n".join(esc(item.line) for item in problems)] if problems else []), esc(empty)])
    blocks = [
        await _problems(db, config),
        await _followers(db, config),
        _section(t("📣 Канал"), await channel.week_lines(db, config, tz)),
        await _reputation(db, config),
        await _security(db, config, tz),
        await _bot(db, config),
    ]
    return "\n\n".join([title, *("\n".join(block) for block in blocks if block)])
