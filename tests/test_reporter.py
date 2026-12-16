from datetime import timedelta

from bot import reporter
from bot.db import utcnow
from bot.reporter import (
    _crossed_milestone,
    _delta_str,
    audience_week,
    build_history_all,
    build_history_table,
    build_month_report,
    build_week_report,
    change,
    changed,
    day_month,
    period,
)

NBSP = reporter.NBSP


def _line(report: str, label: str) -> str:
    return next(line for line in report.splitlines() if line.startswith(f"{label} —"))


def test_numbers_read_the_russian_way():
    assert reporter._fmt(1234567) == f"1{NBSP}234{NBSP}567"      # «1,234» would read as a fraction
    assert reporter._signed(-5) == "−5" and reporter._signed(0) == "0"
    assert reporter._pct(6.666) == "+6,7%" and reporter._pct(-1.25) == "−1,2%"


def test_crossed_milestone_picks_highest_crossed():
    assert _crossed_milestone(None, 1000) is None
    assert _crossed_milestone(999, 1000) == 1000
    assert _crossed_milestone(1000, 1001) is None          # already past it
    assert _crossed_milestone(240, 1100) == 1000           # 250, 500, 1000 → highest
    assert _crossed_milestone(1100, 990) is None           # drops never cross


def test_delta_str():
    assert _delta_str(10, None) == ""
    assert _delta_str(1010, 10) == f"+1{NBSP}000"
    assert _delta_str(5, 10) == "−5"
    assert _delta_str(5, 5) == "0"


async def test_the_audience_is_sorted_by_followers_gained_and_says_the_week_before(db, insert):
    """The weekly report's audience (bot/summary.py): one method — the counts
    against a week ago —, the most grown first by followers, not by %."""
    assert await audience_week(db, ["telegram", "youtube"]) is None
    insert("telegram", 980, 14)
    insert("telegram", 995, 7)
    insert("telegram", 1010, 0)                                     # +15, 1,5%
    insert("youtube", 100, 14)
    insert("youtube", 120, 7)
    insert("youtube", 128, 0)                                       # +8, 6,7%: more %, fewer people
    week = await audience_week(db, ["telegram", "youtube", "linkedin"])
    assert [n.label for n in week.networks] == ["Telegram", "YouTube"]  # a network without data is not a row
    telegram = week.networks[0]
    assert (telegram.delta, round(telegram.pct, 1), telegram.milestone) == (15, 1.5, 1000)   # crossed this week: 🎯
    assert (week.total, week.delta, week.previous) == (1138, 23, 35)  # the week before: 995 + 120 − 980 − 100
    assert change(week.delta, week.pct) == "+23 (+2,1%)" and change(0, 0.0) == "±0" and change(None, None) == ""


async def test_a_missed_day_does_not_erase_the_weekly_baseline(db, insert):
    insert("telegram", 990, 8)                               # the collection 7 days ago failed
    insert("telegram", 1010, 0)
    week = await audience_week(db, ["telegram"])
    assert week.delta == 20 and week.previous is None        # no count two weeks back: nothing said
    insert("youtube", 100, 11)                               # too far back for a week: no change, no total's
    insert("youtube", 130, 0)
    week = await audience_week(db, ["telegram", "youtube"])
    assert week.delta is None and week.networks[-1].label == "YouTube" and week.networks[-1].delta is None


async def test_the_forecast_is_said_only_within_a_month(db, insert):
    insert("telegram", 910, 7)
    insert("telegram", 960, 0)                               # +50 a week: 1 000 next week
    assert (await audience_week(db, ["telegram"])).forecast == f"🔮 Telegram: 1{NBSP}000 через ~1 нед."
    insert("youtube", 300, 7)
    insert("youtube", 310, 0)                                # +10 a week: 500 in 19 weeks — noise
    week = await audience_week(db, ["youtube"])
    assert week.forecast == ""


def test_dates_are_said_in_words():
    from datetime import date

    assert day_month(date(2026, 11, 25)) == f"25{NBSP}ноя" and day_month(date(2026, 5, 1)) == f"1{NBSP}мая"
    assert period(date(2026, 11, 24), date(2026, 11, 30)) == f"24–30{NBSP}ноя"
    assert period(date(2026, 11, 25), date(2026, 12, 1)) == f"25{NBSP}ноя – 1{NBSP}дек"


async def test_changed_is_what_short_mode_asks(db, insert):
    insert("telegram", 1000, 7)
    insert("telegram", 1000, 0)
    assert not await changed(db, ["telegram"])
    insert("youtube", 120, 1)
    insert("youtube", 121, 0)
    assert await changed(db, ["telegram", "youtube"]) and not await changed(db, ["telegram"])


async def test_dynamics_is_the_week_of_the_weekly_report(db, insert):
    """One week on every screen (until 1.27.0 📈 Динамика counted from Monday,
    the home screen the last 7 days, the report 7 whole days): the report's."""
    both = ["telegram", "linkedin"]
    insert("telegram", 1000, 7)
    insert("telegram", 1010, 0)
    insert("linkedin", 4520, 0)                              # added this week: no baseline
    text = await build_week_report(db, both)
    start, end = reporter.week_of(utcnow().date())
    assert text.splitlines()[0] == f"📅 Неделя · {period(start, end)}"
    assert _line(text, "Telegram").endswith("· +10 (+1,0%)") and _line(text, "LinkedIn") == (
        f"LinkedIn — 4{NBSP}520 · данные за {utcnow().date()} · нет сравнения")
    assert _line(text, "Всего") == f"Всего — 5{NBSP}530 · нет сравнения"       # no total change without every baseline

    insert("linkedin", 4500, 7)
    assert "· +30 (+0,5%)" in _line(await build_week_report(db, both), "Всего")
    audience = await audience_week(db, both)                  # the same numbers as «🧾 Итоги недели»
    assert (audience.delta, audience.networks[0].delta) == (30, 20)


async def test_month_report_total_needs_every_baseline(db, insert):
    today = utcnow().date()
    prev_month_first = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    back = (today - prev_month_first).days
    insert("telegram", 900, back)
    insert("telegram", 1000, 0)
    insert("youtube", 500, back)
    insert("youtube", 550, 0)
    insert("linkedin", 4520, 0)                              # no start-of-month baseline

    text = await build_month_report(db)
    assert "нет данных на начало месяца" in _line(text, "LinkedIn")
    assert "за месяц" not in text
    assert "🏆" not in text and "🐌" not in text               # the order and the percent say it (as in 1.22.0's report)
    assert _line(text, "Telegram").endswith("· +100 (+11,1%)")

    insert("linkedin", 4400, back)
    text = await build_month_report(db)
    assert _line(text, "Всего").endswith("· +270")


async def test_month_report_without_data(db):
    assert await build_month_report(db) is None


async def test_history_tables(db, insert):
    insert("telegram", 1000, 1)
    insert("telegram", 1007, 0)
    table = await build_history_table(db, "telegram", 7)
    assert table.startswith("<b>📋 Telegram · 7 дн.</b>") and "+7" in table
    assert table.count("<pre>") == table.count("</pre>") == 1

    insert("youtube", 128, 0)
    combined = await build_history_all(db, 7)
    assert f"1{NBSP}007" in combined and "128" in combined
    assert "TG — Telegram, YT — YouTube\n" in combined                  # no LinkedIn column yet
    assert await build_history_table(db, "linkedin", 7) == (
        "<b>📋 LinkedIn · 7 дн.</b>\n\nЗа последние 7 дн. данных нет."
    )


async def test_longest_history_fits_one_telegram_message(db, insert):
    for day in range(91):
        for platform in reporter.PLATFORM_IDS:
            insert(platform, 10_000_000 + day, day)
    longest = max(
        [len(await build_history_all(db, 90))]
        + [len(await build_history_table(db, p, 90)) for p in reporter.PLATFORM_IDS]
    )
    assert longest < 4096


async def test_a_single_old_point_cannot_stand_for_a_quiet_week(db, insert):
    insert("linkedin", 150, 7)
    report = await build_week_report(db, ["linkedin"])
    assert "±0" not in report and "нет сравнения" in report
    assert str(utcnow().date() - timedelta(days=7)) in report
    assert await changed(db, ["linkedin"])
    assert "без изменений" not in (await reporter.home_lines(db, ["linkedin"]))[0]
    insert("linkedin", 150, 0)
    assert "±0" in await build_week_report(db, ["linkedin"])
    assert not await changed(db, ["linkedin"])


async def test_short_or_stale_windows_never_produce_totals_or_forecasts(db, insert):
    insert("telegram", 100, 7)
    insert("telegram", 110, 1)
    insert("youtube", 100, 9)
    insert("youtube", 130, 2)
    insert("linkedin", 900, 7)
    insert("linkedin", 999, 5, source="manual")
    week = await audience_week(db, ["telegram", "youtube", "linkedin"])
    assert {n.id: n.delta for n in week.networks} == {"telegram": 10, "linkedin": None, "youtube": None}
    assert week.delta is week.previous is None and not week.forecast
    insert("youtube", 130, 0)
    assert (await audience_week(db, ["telegram", "youtube"])).delta == 40


async def test_manual_freshness_and_previous_week_use_real_intervals(db, insert):
    insert("linkedin", 80, 14)
    insert("linkedin", 90, 10)
    insert("linkedin", 100, 3, source="manual")
    week = await audience_week(db, ["linkedin"], manual_days=4)
    assert week.delta == 10 and week.previous is None
    assert (await audience_week(db, ["linkedin"], manual_days=3)).delta is None


async def test_manual_week_skips_a_too_recent_baseline_on_both_screens(db, insert):
    for days, value in [(17, 50), (14, 70), (10, 80), (7, 90), (3, 100)]:
        insert("linkedin", value, days, source="manual")
    week = await audience_week(db, ["linkedin"])
    assert week.delta == 20 and week.previous == 30
    assert week.networks[0].since.date() == utcnow().date() - timedelta(days=10)
    assert "+20 за неделю" in (await reporter.home_lines(db, ["linkedin"]))[0]
