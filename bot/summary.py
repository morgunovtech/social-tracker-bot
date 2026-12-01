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

    👥 Подписчики — 6 493 · +37 за неделю (+0,6%)
    Telegram 1 153 (−4) · YouTube 126 (±0) · Instagram 181 (±0) · LinkedIn 5 033 (+41)
    🏆 Лидер недели: LinkedIn, +0,8%

    📣 Канал за 7 дн.: +3 подписки · −6 отписок · 12 постов · 28 реакций
    🏅 Лучший пост — 27.11, 👍 9 · ❤ 3: https://t.me/channel/1234
    🔎 Репутация 21.11–27.11: ИИ-ассистенты — 223 (+12 %) · поиски по бренду — 0

    🛡 Безопасность: проверено 4 из 14, 1 проблема
    🔐 События безопасности за неделю — 1:
    • 26.11 🟠 YouTube: новая аватарка канала
    💬 Комментарии: проверено 40, отмечено 0 · ≈ $0,04

    🤖 Бот: сбор без пропусков · сторож ✅ · цифры на сайт ✅
    ✅ Без происшествий: ссылки в профилях (5)

What needs the owner comes first (bot/attention.py), then the audience, then
security, then the bot itself. A check with nothing to tell is a word in the
last line rather than a line of its own, so a quiet week is short and still
says what was checked; a check that is off or not connected is not
mentioned. Plain text, like every report: it goes through the notifier.
"""

from __future__ import annotations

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
# A profile change quotes the text before and after: the summary keeps the start.
EVENT_LEN = 100


def _short(text: str, limit: int = EVENT_LEN) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


async def _problems(db: Database, config: Config) -> list[str]:
    """What needs the owner now, as the home screen lists it — without the
    security events, which have a section of their own below."""
    found = await attention.items(db, config, events=False)
    if not found:
        return [t("{icon} Всё в порядке").format(icon=OK)]
    lines = [item.line for item in found[:PROBLEMS_SHOWN]]
    if len(found) > PROBLEMS_SHOWN:
        lines.append(t("…и ещё {n}").format(n=len(found) - PROBLEMS_SHOWN))
    return lines


async def _audience(db: Database, config: Config, tz) -> list[str]:
    """The channel's week and the last reputation report."""
    lines = await channel.week_lines(db, config, tz)
    line = await reputation.line(db, config)
    return lines + ([line] if line else [])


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
    lines = [t("🔐 События безопасности за неделю — {n}:").format(n=len(events))]
    for text, event in rows[:EVENTS_SHOWN]:
        try:
            day = parse_utc(event["occurred_at"]).astimezone(tz).strftime("%d.%m")
        except (ValueError, TypeError):
            day = "?"
        lines.append(f"• {day} {_short(text)}")
    if len(rows) > EVENTS_SHOWN:
        lines.append(t("• …и ещё {n} — в 🛡 Безопасности").format(n=len(rows) - EVENTS_SHOWN))
    return lines


async def _links(db: Database, config: Config, tz, quiet: list[str]) -> list[str]:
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
    return [t("{icon} Ссылки в профилях: {total} — {parts} · проверка {day}").format(
        icon=icon, total=total, parts=", ".join(parts), day=checked.astimezone(tz).strftime("%d.%m"))]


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
    line = t("💬 Комментарии: проверено {checked}, отмечено {flagged}").format(checked=stats["checked"], flagged=flagged)
    if flagged:
        line += " (" + ", ".join(
            f"{t(comments.LABELS.get(category, category))} — {row['flagged']}"
            for category, row in sorted(categories.items(), key=lambda kv: -kv[1]["flagged"])
        ) + ")"
    cost = classifier.spent(await db.api_usage(DAYS))
    if cost is not None:
        line += " · ≈ " + usd(cost)
    return [line]


async def _security(db: Database, config: Config, tz, quiet: list[str]) -> list[str]:
    lines = []
    if await monitors.is_on(db, config, "hygiene") and (summary := await hygiene.overall(db, config)):
        line = hygiene.score_line(summary)
        if n := len(summary.problems):
            line += f", {n} {plural(n, 'проблема', 'проблемы', 'проблем')}"
        lines.append(line)
    lines += await _events(db, config, tz, quiet)
    lines += await _links(db, config, tz, quiet)
    lines += await _comments(db, config, quiet)
    return lines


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


def gaps_text(gaps: list[tuple[str, int]]) -> str:
    """«сбор без пропусков» or «пропуски сбора: Instagram — 2 дн.»."""
    if not gaps:
        return t("сбор без пропусков")
    return t("пропуски сбора: {gaps}").format(
        gaps=", ".join(f"{label} — {n} {plural(n, 'дн.', 'дн.', 'дн.')}" for label, n in gaps))


def _delivered(what: str, state: dict) -> str:
    """«цифры на сайт ✅» — the last delivery landed; ⚠️ while they do not."""
    if state.get("fail_since"):
        return f"{what} {UNCHECKED}"
    return f"{what} {OK if state.get('ok_at') else PENDING}"


async def _bot(db: Database, config: Config) -> list[str]:
    """How the bot itself worked: the daily collection, the watchdog, what it sends out."""
    parts = []
    gaps = await collection_gaps(db, config)
    if gaps is not None:
        parts.append(gaps_text(gaps))
    address = await watchdog.url(db, config)
    if address:
        rec = await watchdog.last(db)
        if rec.get("error"):
            parts.append(t("сторож: {reason}").format(reason=watchdog.reason(rec["error"])))
        else:
            parts.append(t("сторож {icon}").format(icon=OK if rec.get("at") else PENDING))
        if tofs_status.is_tofs_url(address):
            parts.append(_delivered(t("строки в TofsDevOps"), await outgoing.state(db, outgoing.TOFS)))
    else:
        parts.append(t("сторож не подключён"))
    if config.site_ingest_url and config.site_ingest_token:
        parts.append(_delivered(t("цифры на сайт"), await outgoing.state(db, outgoing.SITE)))
    return [t("🤖 Бот: {parts}").format(parts=" · ".join(parts))]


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
    """The week as one plain-text message, in the chat language."""
    tz = await notifier.owner_tz(db, config)
    today = (now or utcnow()).astimezone(tz).date()
    title = t("🧾 Итоги недели · {start}–{end}").format(
        start=(today - timedelta(days=DAYS - 1)).strftime("%d.%m"), end=today.strftime("%d.%m"))
    enabled = platforms.enabled(config)
    if not any([await db.get_latest(p.id) for p in enabled]):
        # Nothing collected yet: why, when a check knows (no token, a failed
        # collection), but no «всё в порядке» — nothing was checked.
        problems = await attention.items(db, config, events=False)
        empty = t("Данных пока нет: сначала подключи сеть — кнопка ниже.") if not enabled \
            else t("Данных пока нет — нажми «🔄 Обновить данные» или отправь /now.")
        return "\n\n".join([title, *(["\n".join(item.line for item in problems)] if problems else []), empty])
    quiet: list[str] = []
    blocks = [
        await _problems(db, config),
        await week_lines(db, config.enabled_platforms),
        await _audience(db, config, tz),
        await _security(db, config, tz, quiet),
        await _bot(db, config),
    ]
    if quiet:
        blocks[-1].append(t("{icon} Без происшествий: {what}").format(icon=OK, what=", ".join(quiet)))
    return "\n\n".join([title, *("\n".join(block) for block in blocks if block)])
