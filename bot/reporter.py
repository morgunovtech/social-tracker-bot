from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from bot.db import Database, parse_utc, utcnow
from bot.i18n import language, t
from bot.platforms import BY_ID, LABELS, PLATFORM_IDS

# Crossed when count moves up through one of these.
MILESTONES = [100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]

# Collected values are refreshed daily; older than this means collection is failing.
AUTO_STALE_DAYS = 2
# A week-ago or month-ago baseline is the row of that day or, when that
# collection failed (LinkedIn answers 999 now and then), the newest row up to
# this many days earlier: one missed day used to leave the report without a
# weekly delta, a leader and a forecast at all. The day-ago delta stays exact.
WEEK_BASELINE_SLACK_DAYS = 3
MONTH_BASELINE_SLACK_DAYS = 7
# Telegram's message limit is 4096 characters; the rest is headroom for HTML tags.
HISTORY_LIMIT = 4000

NBSP = "\u00a0"
MINUS = "\u2212"


def _fmt(n: int) -> str:
    """1234567 → «1 234 567» in Russian, "1,234,567" in English. Russian
    groups digits with a (no-break) space — «4,520» reads as a decimal
    fraction there —, English with a comma: "4 520" reads as two numbers."""
    grouped = f"{n:,}"
    if language() == "ru":
        grouped = grouped.replace(",", NBSP)
    return grouped.replace("-", MINUS)


def _signed(diff: int) -> str:
    if diff > 0:
        return f"+{_fmt(diff)}"
    if diff < 0:
        return f"{MINUS}{_fmt(-diff)}"
    return "0"


def _delta_str(current: int, previous: int | None) -> str:
    return "" if previous is None else _signed(current - previous)


def _decimal(text: str) -> str:
    """The decimal separator of the chat language: «6,7» in Russian, "6.7" in English."""
    return text.replace(".", ",") if language() == "ru" else text


_MONTHS = {
    "ru": ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"),
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
}


def day_month(day: date) -> str:
    """«25 ноя» / "Nov 25": a date a reader reads at once — "01.12" is
    the 12th of January to an American — and never broken in two."""
    month = _MONTHS["en" if language() == "en" else "ru"][day.month - 1]
    return f"{month}{NBSP}{day.day}" if language() == "en" else f"{day.day}{NBSP}{month}"


def stamp(at: datetime, today: date | None = None) -> str:
    """«08:00» today, «25 ноя 08:00» on another day — a moment in the reader's zone."""
    return f"{at:%H:%M}" if at.date() == today else f"{day_month(at.date())} {at:%H:%M}"


def week_of(today: date) -> tuple[date, date]:
    """The bot's week, the same on every screen: the seven whole days that ended yesterday."""
    return today - timedelta(days=7), today - timedelta(days=1)


def period(start: date, end: date) -> str:
    """«25 ноя – 1 дек», «1–7 дек»; "Nov 25 – Dec 1", "Dec 1–7"."""
    if (start.year, start.month) == (end.year, end.month):
        if language() == "en":
            return f"{day_month(start)}–{end.day}"
        return f"{start.day}–{day_month(end)}"
    return f"{day_month(start)} – {day_month(end)}"


def usd(value: float) -> str:
    """$2,10 in Russian, $2.10 in English; a sum under a cent keeps four digits: $0,0003."""
    digits = 2 if value >= 0.01 or value == 0 else 4
    return "$" + _decimal(f"{value:.{digits}f}")


def _pct(value: float) -> str:
    """+6.66 → «+6,7%»: the decimal separator of the language and a real minus sign."""
    return _decimal(f"{value:+.1f}%").replace("-", MINUS)


def _crossed_milestone(prev: int | None, current: int) -> int | None:
    """Highest milestone strictly between prev (exclusive) and current (inclusive)."""
    if prev is None or current <= prev:
        return None
    crossed = [m for m in MILESTONES if prev < m <= current]
    return max(crossed) if crossed else None


def measured_at(row: dict | None) -> datetime | None:
    try:
        return parse_utc(row["collected_at"]).astimezone(UTC) if row else None
    except (ValueError, TypeError, OverflowError):
        return None


def stale_days(row: dict, manual_days: int) -> int:
    return manual_days if row["source"] == "manual" else AUTO_STALE_DAYS


def fresh(row: dict, now: datetime, manual_days: int) -> bool:
    at = measured_at(row)
    return at is not None and timedelta() <= now - at < timedelta(days=stale_days(row, manual_days))


async def _week_baseline(db: Database, platform: str, target: date, end: dict | None) -> dict | None:
    """Search only dates in the report window that are 6–10 UTC days before the actual end."""
    at = measured_at(end)
    if at is None:
        return None
    newest = min(target, at.date() - timedelta(days=6))
    oldest = max(target - timedelta(days=WEEK_BASELINE_SLACK_DAYS),
                 at.date() - timedelta(days=7 + WEEK_BASELINE_SLACK_DAYS))
    if newest < oldest:
        return None
    row = await db.get_on_or_before(platform, newest, (newest - oldest).days)
    return row if measured_at(row) is not None else None


def comparison_note(at: datetime | None) -> str:
    if at is None:
        return t("нет сравнения")
    return t("данные за {date} · нет сравнения").format(date=at.date().isoformat())


async def _platform_snapshot(
    db: Database, platform: str, now: datetime, manual_days: int
) -> dict:
    """Fetch all comparison points for a platform in one place."""
    today = now.date()
    yesterday = today - timedelta(days=1)
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)

    latest = await db.get_latest(platform)
    if latest is None:
        return {"latest": None}

    if not fresh(latest, now, manual_days):
        return {"latest": latest, "day": None, "week": None, "month": None, "stale": True}
    day_row = await db.get_by_date(platform, yesterday)
    week_row = await _week_baseline(db, platform, week_ago, latest)
    month_row = await db.get_on_or_before(platform, month_ago, MONTH_BASELINE_SLACK_DAYS)

    return {
        "latest": latest,
        "day": day_row["count"] if day_row else None,
        "week": week_row["count"] if week_row else None,
        "week_at": measured_at(week_row),
        "month": month_row["count"] if month_row else None,
    }


def _compact(current: int, week: int | None) -> str:
    """The home screen's change: the week's, as in the weekly report — «±0 за
    неделю» when nothing moved. '' while there is no week-ago count: that is
    not «no change». (Until 1.35.0 a quiet week fell back to the month's
    change — a remnant of the day-and-week line of 1.20.0 that put «за месяц»
    next to «за неделю».)"""
    if week is None:
        return ""
    delta = current - week
    return t("{delta} за неделю").format(delta=_signed(delta) if delta else "±0")


# The Telegram line's joins and leaves (bot/monitors/channel.week_moves): the
# window and change of the line in, a phrase out ('' for none). Passed in by
# the home screen: the channel monitor imports this module.
Moves = Callable[[datetime, datetime, int | None], Awaitable[str]]


async def home_lines(db: Database, platforms: list[str], manual_days: int = 7,
                     telegram_moves: Moves | None = None) -> list[str]:
    """The networks on the home screen, one line each: the number and what
    changed over the week (_compact) — on Telegram with who came and left in
    the same window, as under the line in «🧾 Итоги недели»; then the
    total's change. The weekly report is bot/summary.py."""
    now = utcnow()
    lines: list[str] = []
    total = 0
    week_sum: int | None = 0
    for platform in PLATFORM_IDS:
        if platform not in platforms:
            continue
        label = LABELS[platform]
        snap = await _platform_snapshot(db, platform, now, manual_days)
        latest = snap["latest"]
        if latest is None:
            lines.append(t("{label} — пока нет данных").format(label=label))
            continue
        count = latest["count"]
        total += count
        head = f"{label} — {_fmt(count)}"
        change = comparison_note(measured_at(latest)) if snap.get("stale") else _compact(count, snap["week"])
        if change and platform == "telegram" and telegram_moves and not snap.get("stale") and snap["week_at"]:
            if moves := await telegram_moves(snap["week_at"], measured_at(latest), count - snap["week"]):
                change += f": {moves}"
        lines.append(f"{head} · {change}" if change else head)
        week_sum = week_sum + snap["week"] if week_sum is not None and snap.get("week") is not None else None
    change = _compact(total, week_sum) if total else ""
    if change and len([p for p in platforms if p in PLATFORM_IDS]) > 1:
        lines.append(t("Всего: {change}").format(change=change))
    return lines


# The weekly report names the next milestone only when it is this close: a
# forecast half a year out is noise.
FORECAST_WEEKS = 4


@dataclass(frozen=True)
class NetworkWeek:
    """One network over the week, as «🧾 Итоги недели» shows it."""

    id: str
    label: str
    count: int
    delta: int | None          # against the week-ago count; None without one
    pct: float | None
    milestone: int | None      # a round number crossed within the week (🎯)
    since: datetime | None     # when the week-ago count was collected …
    until: datetime | None     # … and the latest: the window the channel's joins are counted in


@dataclass(frozen=True)
class AudienceWeek:
    networks: list[NetworkWeek]   # the most grown first, by followers gained
    total: int
    delta: int | None             # None unless every network has a week-ago count
    pct: float | None
    previous: int | None          # the week before's change, when every network has both counts
    forecast: str                 # the nearest milestone within FORECAST_WEEKS, or ''


async def audience_week(db: Database, platforms: list[str], manual_days: int = 7) -> AudienceWeek | None:
    """The audience of the weekly report, one method for every number: the
    stored counts against the ones of a week ago (the day-ago baseline slack
    of the old report). Networks in the order of followers gained — absolute,
    not %: a large network gains people a small one cannot. None before any data."""
    now = utcnow()
    today = now.date()
    found: list[NetworkWeek] = []
    week_total = fortnight_total = 0
    complete = fortnight_complete = True
    nearest: tuple[int, str] | None = None
    for platform in PLATFORM_IDS:
        if platform not in platforms:
            continue
        latest = await db.get_latest(platform)
        if latest is None:
            continue
        count = latest["count"]
        end = latest if fresh(latest, now, manual_days) else None
        week_row = await _week_baseline(db, platform, today - timedelta(days=7), end)
        fortnight_row = await _week_baseline(db, platform, today - timedelta(days=14), week_row)
        week = week_row["count"] if week_row else None
        if week is None:
            complete = False
        else:
            week_total += week
        if fortnight_row is None:
            fortnight_complete = False
        else:
            fortnight_total += fortnight_row["count"]
        delta = count - week if week is not None else None
        pct = delta / week * 100 if delta is not None and week else None
        if delta and delta > 0:
            goal = next((m for m in MILESTONES if m > count), None)
            weeks = math.ceil((goal - count) / delta) if goal else None
            if weeks is not None and weeks <= FORECAST_WEEKS and (nearest is None or weeks < nearest[0]):
                nearest = (weeks, t("🔮 {label}: {goal} через ~{weeks} нед.").format(
                    label=LABELS[platform], goal=_fmt(goal), weeks=weeks))
        found.append(NetworkWeek(platform, LABELS[platform], count, delta, pct, _crossed_milestone(week, count),
                                 measured_at(week_row), measured_at(latest)))
    if not found:
        return None
    found.sort(key=lambda n: (n.delta is None, -(n.delta or 0), -n.count))
    total = sum(n.count for n in found)
    delta = total - week_total if complete else None
    previous = week_total - fortnight_total if complete and fortnight_complete else None
    pct = delta / week_total * 100 if delta is not None and week_total else None
    return AudienceWeek(found, total, delta, pct, previous, nearest[1] if nearest else "")


def round_examples() -> str:
    """«1 000, 5 000, 10 000…» in the chat language: what a round number is."""
    return ", ".join(_fmt(n) for n in (1000, 5000, 10000)) + "…"


def mark_legend() -> str:
    """What 🎯 means, said once under the audience of «🧾 Итоги недели» and
    kept on «❓ Значки»: one sentence for both."""
    return t("🎯 — сеть перешагнула круглое число на этой неделе: {examples}").format(examples=round_examples())


def change(delta: int | None, pct: float | None) -> str:
    """«+41 (+0,8%)», «±0», '' without a baseline."""
    if delta is None:
        return ""
    if not delta:
        return "±0"
    return f"{_signed(delta)} ({_pct(pct)})" if pct is not None else _signed(delta)


async def changed(db: Database, platforms: list[str], manual_days: int = 7) -> bool:
    """Whether any of these networks moved against yesterday or a week ago —
    what «Коротко без изменений» asks before shortening the weekly report."""
    now = utcnow()
    for platform in platforms:
        snap = await _platform_snapshot(db, platform, now, manual_days)
        if snap["latest"] is None:
            continue
        if snap["week"] is None:
            return True  # a quiet-week assurance needs a valid comparison
        count = snap["latest"]["count"]
        if any(base is not None and base != count for base in (snap["day"], snap["week"])):
            return True
    return False


async def build_week_report(db: Database, platforms: list[str], manual_days: int = 7) -> str:
    """📈 Динамика: the week of «🧾 Итоги недели» — the same days, the same
    numbers, the networks alone."""
    audience = await audience_week(db, platforms, manual_days)
    if audience is None:
        return t("📅 Неделя\n\nДанных пока нет — недельное сравнение появится после первых сборов.")
    lines = [t("📅 Неделя · {period}").format(period=period(*week_of(utcnow().date()))), ""]
    for n in audience.networks:
        lines.append(" · ".join(part for part in (f"{n.label} — {_fmt(n.count)}", change(n.delta, n.pct) or comparison_note(n.until)) if part))
    if len(audience.networks) > 1:
        lines.append(" · ".join(part for part in (t("Всего — {total}").format(total=_fmt(audience.total)),
                                                  change(audience.delta, audience.pct) or comparison_note(None)) if part))
    return "\n".join(lines)


_MONTH_NAMES = [
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
]


async def build_month_report(db: Database, today: date | None = None) -> str | None:
    """Digest for the month that just ended (intended for the 1st of the month).

    Compares the latest counts against the first available data point of the
    previous month. Returns None when there is nothing to report. today is
    the owner's local date: at 00:30 on the 1st in Tashkent it is still the
    previous month in UTC.
    """
    today = today or utcnow().date()
    prev_month_last = today.replace(day=1) - timedelta(days=1)
    prev_month_first = prev_month_last.replace(day=1)

    lines = [
        t("🗓 Итоги месяца — {month} {year}").format(
            month=t(_MONTH_NAMES[prev_month_last.month - 1]), year=prev_month_last.year
        ),
        "",
    ]

    total_now = 0
    total_base = 0
    # The total delta is only meaningful when every counted platform has a baseline.
    base_complete = True
    has_data = False

    for platform in PLATFORM_IDS:
        label = LABELS[platform]
        latest = await db.get_latest(platform)
        if latest is None:
            continue

        # Baseline: first data point within the first week of the previous month.
        base_row = None
        for offset in range(7):
            base_row = await db.get_by_date(platform, prev_month_first + timedelta(days=offset))
            if base_row:
                break

        has_data = True
        count_now = latest["count"]
        total_now += count_now

        if base_row is None:
            base_complete = False
            lines.append(t("{label} — {count} (нет данных на начало месяца)").format(label=label, count=_fmt(count_now)))
            continue

        base = base_row["count"]
        total_base += base
        diff = count_now - base
        lines.append(f"{label} — {_fmt(count_now)} · {change(diff, diff / base * 100 if base > 0 else None)}")

    if not has_data:
        return None

    if base_complete:
        lines.append("")
        lines.append(t("Всего — {total}").format(total=_fmt(total_now)) + f" · {change(total_now - total_base, None)}")

    return "\n".join(lines)


async def build_history_all(db: Database, days: int) -> str:
    """Combined history table for all platforms, as Telegram HTML."""
    # Collect per-platform rows indexed by date object
    data: dict[date, dict[str, int]] = {}

    for platform in PLATFORM_IDS:
        rows = await db.get_history(platform, days)
        for row in rows:
            try:
                d = datetime.fromisoformat(row["collected_at"]).date()
            except (ValueError, TypeError):
                continue
            data.setdefault(d, {})[platform] = row["count"]

    title = t("<b>📋 Все платформы · {days} дн.</b>").format(days=days)
    if not data:
        return f"{title}\n\n" + t("За последние {days} дн. данных нет.").format(days=days)

    sorted_dates = sorted(data.keys())

    # Only platforms with data in the period get a column.
    columns = [p for p in PLATFORM_IDS if any(p in row for row in data.values())]

    # Narrow columns keep the table unwrapped on a phone; the legend names them.
    # Each column is as wide as its widest number, not a fixed width: with four
    # networks a 90-day table must still fit one Telegram message.
    legend = ", ".join(f"{BY_ID[p].short} — {LABELS[p]}" for p in columns)
    widths = {
        p: max([len(BY_ID[p].short)] + [len(_fmt(row[p])) for row in data.values() if p in row])
        for p in columns
    }
    table = [f"{t('Дата'):<5}" + "".join(f" {BY_ID[p].short:>{widths[p]}}" for p in columns)]
    for d in sorted_dates:
        row = data[d]
        cells = "".join(f" {_fmt(row[p]) if p in row else '—':>{widths[p]}}" for p in columns)
        table.append(f"{d.strftime('%d.%m'):<5}{cells}")

    def render(rows: list[str], note: str = "") -> str:
        return f"{title}\n{legend}{note}\n\n<pre>" + "\n".join([table[0]] + rows) + "</pre>"

    text = render(table[1:])
    if len(text) > HISTORY_LIMIT:
        # Still too long: the oldest days go, and the note says so. Every row
        # is the same width, so the number that fits is plain arithmetic.
        row_len = len(table[1]) + 1
        note = t(" (поместились последние {n} дн.)")
        overhead = len(render([], note.format(n=999)))
        shown = max(1, (HISTORY_LIMIT - overhead) // row_len)
        text = render(table[-shown:], note.format(n=shown))
    return text


async def build_history_table(db: Database, platform: str, days: int) -> str:
    """One platform's history with the change per collection, as Telegram HTML."""
    label = LABELS.get(platform, platform)
    rows = await db.get_history(platform, days)

    title = t("<b>📋 {label} · {days} дн.</b>").format(label=label, days=days)
    if not rows:
        return f"{title}\n\n" + t("За последние {days} дн. данных нет.").format(days=days)

    table = [f"{t('Дата'):<6} {t('Подписчики'):>11} {t('Изменение'):>10}"]
    prev_count: int | None = None
    for row in rows:
        try:
            date_str = datetime.fromisoformat(row["collected_at"]).strftime("%d.%m")
        except (ValueError, TypeError):
            date_str = str(row["collected_at"])[5:10]

        count = row["count"]
        change = "—" if prev_count is None else _signed(count - prev_count)
        table.append(f"{date_str:<6} {_fmt(count):>11} {change:>10}")
        prev_count = count

    return f"{title}\n\n<pre>" + "\n".join(table) + "</pre>"
