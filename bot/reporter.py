from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bot.db import Database, parse_utc, utcnow
from bot.i18n import language, t
from bot.platforms import BY_ID, LABELS, PLATFORM_IDS

# Crossed when count moves up through one of these.
MILESTONES = [100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]

_BLOCKS = "▁▂▃▄▅▆▇█"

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


def _week_delta(current: int, previous: int | None) -> str:
    """📅 Неделя's change: «±0» for none, as «🧾 Итоги недели» says it."""
    delta = _delta_str(current, previous)
    return "±0" if delta == "0" else delta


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


def _sparkline(values: list[int]) -> str:
    """Render a unicode sparkline. Empty if fewer than 2 points."""
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    if lo == hi:
        return _BLOCKS[0] * len(values)
    span = hi - lo
    return "".join(_BLOCKS[int((v - lo) * 7 / span)] for v in values)


def _crossed_milestone(prev: int | None, current: int) -> int | None:
    """Highest milestone strictly between prev (exclusive) and current (inclusive)."""
    if prev is None or current <= prev:
        return None
    crossed = [m for m in MILESTONES if prev < m <= current]
    return max(crossed) if crossed else None


async def _platform_snapshot(
    db: Database, platform: str, today: date
) -> dict:
    """Fetch all comparison points for a platform in one place."""
    yesterday = today - timedelta(days=1)
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)

    latest = await db.get_latest(platform)
    if latest is None:
        return {"latest": None}

    day_row = await db.get_by_date(platform, yesterday)
    week_row = await db.get_on_or_before(platform, week_ago, WEEK_BASELINE_SLACK_DAYS)
    month_row = await db.get_on_or_before(platform, month_ago, MONTH_BASELINE_SLACK_DAYS)

    # Sparkline: last 14 days, take all available points
    history = await db.get_history(platform, 14)
    spark_values = [r["count"] for r in history[-14:]]

    return {
        "latest": latest,
        "day": day_row["count"] if day_row else None,
        "week": week_row["count"] if week_row else None,
        "month": month_row["count"] if month_row else None,
        "spark_values": spark_values,
    }


def _compact(current: int, day: int | None, week: int | None, month: int | None) -> str:
    """The home screen's change: the day and the week when they moved, else the
    month, else «без изменений» — one line per network fits a phone. '' while
    there is nothing to compare with: that is not «no change»."""
    if day is None and week is None and month is None:
        return ""
    moved = [
        template.format(delta=delta)
        for delta, template in (
            (_delta_str(current, day), t("{delta} за день")),
            (_delta_str(current, week), t("{delta} за неделю")),
        )
        if delta and delta != "0"
    ]
    if not moved:
        month_delta = _delta_str(current, month)
        if month_delta and month_delta != "0":
            moved = [t("{delta} за месяц").format(delta=month_delta)]
    return " · ".join(moved) or t("без изменений")


async def home_lines(db: Database, platforms: list[str]) -> list[str]:
    """The networks on the home screen, one line each: the number, a week of
    sparkline, what changed (_compact); then the total's change. The weekly
    report is bot/summary.py."""
    today = utcnow().date()
    lines: list[str] = []
    total = 0
    day_sum: int | None = 0
    week_sum: int | None = 0
    month_sum: int | None = 0
    for platform in PLATFORM_IDS:
        if platform not in platforms:
            continue
        label = LABELS[platform]
        snap = await _platform_snapshot(db, platform, today)
        latest = snap["latest"]
        if latest is None:
            lines.append(t("{label} — пока нет данных").format(label=label))
            continue
        count = latest["count"]
        total += count
        spark = _sparkline(snap["spark_values"][-7:])
        head = f"{label} — {_fmt(count)}" + (f"  {spark}" if spark else "")
        change = _compact(count, snap["day"], snap["week"], snap["month"])
        lines.append(f"{head} · {change}" if change else head)
        day_sum = day_sum + snap["day"] if day_sum is not None and snap["day"] is not None else None
        week_sum = week_sum + snap["week"] if week_sum is not None and snap["week"] is not None else None
        month_sum = month_sum + snap["month"] if month_sum is not None and snap["month"] is not None else None
    change = _compact(total, day_sum, week_sum, month_sum) if total else ""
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


def _at(row: dict | None) -> datetime | None:
    try:
        return parse_utc(row["collected_at"]) if row else None
    except (ValueError, TypeError):
        return None


async def audience_week(db: Database, platforms: list[str]) -> AudienceWeek | None:
    """The audience of the weekly report, one method for every number: the
    stored counts against the ones of a week ago (the day-ago baseline slack
    of the old report). Networks in the order of followers gained — absolute,
    not %: a large network gains people a small one cannot. None before any data."""
    today = utcnow().date()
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
        week_row = await db.get_on_or_before(platform, today - timedelta(days=7), WEEK_BASELINE_SLACK_DAYS)
        fortnight_row = await db.get_on_or_before(platform, today - timedelta(days=14), WEEK_BASELINE_SLACK_DAYS)
        week = week_row["count"] if week_row else None
        if week is None:
            complete = False
        else:
            week_total += week
        if week is None or fortnight_row is None:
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
                                 _at(week_row), _at(latest)))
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


async def changed(db: Database, platforms: list[str]) -> bool:
    """Whether any of these networks moved against yesterday or a week ago —
    what «Коротко без изменений» asks before shortening the weekly report."""
    today = utcnow().date()
    for platform in platforms:
        snap = await _platform_snapshot(db, platform, today)
        if snap["latest"] is None:
            continue
        count = snap["latest"]["count"]
        if any(base is not None and base != count for base in (snap["day"], snap["week"])):
            return True
    return False


async def build_week_report(db: Database) -> str:
    today = utcnow().date()
    week_start = today - timedelta(days=today.weekday())
    last_week_end = week_start - timedelta(days=1)

    lines = [
        t("📅 Неделя {start} — {end}").format(start=week_start.strftime("%d.%m"), end=today.strftime("%d.%m.%Y")),
        t("В сравнении с концом прошлой недели"),
        "",
    ]

    total_now = 0
    total_prev = 0
    # The total delta is only meaningful when every counted platform has a baseline.
    prev_complete = True
    has_data = False

    for platform in PLATFORM_IDS:
        label = LABELS[platform]

        latest = await db.get_latest(platform)
        if latest is None:
            continue

        has_data = True
        count_now = latest["count"]
        total_now += count_now

        # Walk back from Sunday of last week up to 7 days,
        # taking the most recent available data point inside last week.
        prev_row = None
        for offset in range(7):
            prev_row = await db.get_by_date(platform, last_week_end - timedelta(days=offset))
            if prev_row:
                break

        count_prev = prev_row["count"] if prev_row else None
        if count_prev is not None:
            total_prev += count_prev
            lines.append(
                t("{label} — {count} ({delta}, было {prev})").format(
                    label=label, count=_fmt(count_now), delta=_week_delta(count_now, count_prev), prev=_fmt(count_prev)
                )
            )
        else:
            prev_complete = False
            lines.append(t("{label} — {count} (за прошлую неделю данных нет)").format(label=label, count=_fmt(count_now)))

    if not has_data:
        return t("📅 Неделя\n\nДанных пока нет — недельное сравнение появится после первых сборов.")

    lines.append("")
    total_line = t("📈 Всего — {total}").format(total=_fmt(total_now))
    if prev_complete:
        # This week is since Monday — the home screen's «за неделю» is the last 7 days (until 1.23.0 both read so).
        total_line += t(" ({delta} с понедельника)").format(delta=_week_delta(total_now, total_prev))
    lines.append(total_line)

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

    growth_pct: dict[str, float] = {}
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
        pct = diff / base * 100 if base > 0 else 0.0
        if base > 0:
            growth_pct[label] = pct
        lines.append(f"{label} — {_fmt(count_now)} ({_signed(diff)}, {_pct(pct)})")

    if not has_data:
        return None

    if len(growth_pct) >= 2:
        best = max(growth_pct.items(), key=lambda kv: kv[1])
        worst = min(growth_pct.items(), key=lambda kv: kv[1])
        lines.append("")
        lines.append(t("🏆 Лучшая платформа: {label}, {pct}").format(label=best[0], pct=_pct(best[1])))
        lines.append(t("🐌 Слабее всех: {label}, {pct}").format(label=worst[0], pct=_pct(worst[1])))

    if base_complete:
        lines.append("")
        lines.append(
            t("📈 Всего — {total} ({delta} за месяц)").format(
                total=_fmt(total_now), delta=_signed(total_now - total_base)
            )
        )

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
