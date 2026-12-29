import asyncio
import dataclasses
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from conftest import COOKIE, whole

from bot import monitors, notifier, reputation, scheduler, summary, watchdog
from bot.db import utcnow
from bot.monitors import collection
from bot.platforms import github as github_platform
from bot.platforms import linkedin as linkedin_platform
from bot.platforms import telegram as telegram_platform
from bot.platforms import youtube as youtube_platform
from bot.scheduler import (
    CollectOutcome,
    _alert_parts,
    _push_subscribers,
    _scheduled_job,
    _send_backup,
    _today_matches_dow,
    collect_and_report,
    get_report_tz,
    save_schedule,
    send_alerts,
    setup_scheduler,
)

SATURDAY = datetime(2026, 11, 7, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("expr", "day", "expected"),
    [
        ("*", 0, True),
        ("sat", 5, True),
        ("sat", 4, False),
        ("mon,thu", 3, True),
        ("mon-fri", 2, True),
        ("mon-fri", 6, False),
        ("fri-mon", 6, True),       # wrap-around
        ("fri-mon", 2, False),
    ],
)
def test_today_matches_dow(expr, day, expected):
    monday = datetime(2026, 11, 2, tzinfo=UTC)
    assert _today_matches_dow(expr, monday + timedelta(days=day)) is expected


async def _build_alerts(db, config, outcome) -> list[str]:
    """The alert lines of the monitors that are on: collection first, then followers."""
    collection_lines, follower_lines = await _alert_parts(db, config, outcome)
    return collection_lines + follower_lines


@pytest.fixture
def collectors(monkeypatch):
    """Replace the network collectors; tests set the values they return."""
    values = {"telegram": 1000, "youtube": 128, "linkedin": (4520, "cookie")}
    seen: dict = {}

    async def telegram(bot, channel_id):
        return values["telegram"]

    async def youtube(session, api_key, channel_id):
        return values["youtube"]

    async def linkedin(session, profile_url, li_at=None, prev=None):
        seen["linkedin_prev"] = prev
        return values["linkedin"]

    monkeypatch.setattr(telegram_platform, "collect_telegram", telegram)
    monkeypatch.setattr(youtube_platform, "collect_youtube", youtube)
    monkeypatch.setattr(linkedin_platform, "collect_linkedin", linkedin)
    values["seen"] = seen
    return values


# --- collect_and_report ------------------------------------------------------

async def test_first_collect_records_everything_but_an_unconfirmed_linkedin_number(bot, config, db, collectors):
    outcome = await collect_and_report(bot, config, db)
    assert set(outcome.collected) == {"telegram", "youtube"}
    # The page carries other profiles' counters: the first cookie value is confirmed by hand, not stored.
    assert outcome.errors == {"linkedin_baseline_needed": 4520} and not outcome.drops and not outcome.milestones
    report = await summary.build(db, config)                           # the weekly report says it first
    assert report.splitlines()[1].startswith("🟠 LinkedIn: по cookie получено 4") and "💼 LinkedIn" in report
    alerts = await _build_alerts(db, config, outcome)
    assert alerts and "«🔢 Ввести число вручную»" in alerts[0] and await _build_alerts(db, config, outcome) == []   # said once

    await db.upsert("linkedin", 4500, source="manual")                 # the owner confirmed
    outcome = await collect_and_report(bot, config, db)
    assert outcome.collected["linkedin"] == (4520, "cookie") and not outcome.errors
    await _build_alerts(db, config, outcome)
    assert await db.get_setting("linkedin_baseline_alerted") == "0"


async def test_drop_spike_and_milestone(bot, config, db, insert, collectors):
    for day in range(14, 0, -1):                       # steady +2/day on YouTube
        insert("youtube", 100 + (14 - day) * 2, day)
    insert("telegram", 1000, 1)
    insert("linkedin", 995, 1)
    collectors.update(telegram=950, youtube=226, linkedin=(1003, "cookie"))

    outcome = await collect_and_report(bot, config, db)

    assert outcome.drops == {"telegram": (1000, 950)}
    assert outcome.spikes == {"youtube": (126, 226)}
    assert outcome.milestones == [("linkedin", 1000)]


async def test_implausible_linkedin_value_is_rejected(bot, config, db, insert, collectors):
    insert("linkedin", 4500, 1)
    collectors["linkedin"] = (120000, "cookie")
    outcome = await collect_and_report(bot, config, db)
    assert collectors["seen"]["linkedin_prev"] == 4500  # parser got the baseline
    assert outcome.errors == {"linkedin": True}
    assert (await db.get_latest("linkedin"))["count"] == 4500


async def test_failures_and_cookie_state(bot, config, db, collectors):
    collectors.update(telegram=None, linkedin=(None, "cookie_expired"))
    await db.set_setting("linkedin_li_at", COOKIE)
    await db.set_setting("linkedin_li_at_set_at", (utcnow() - timedelta(days=340)).isoformat())
    outcome = await collect_and_report(bot, config, db)
    assert outcome.errors == {
        "telegram": True,
        "linkedin_cookie_expired": True,
        "linkedin_cookie_aging": 340,
    }
    assert "🟠 LinkedIn: cookie истёк — пришли новый: ⚙️ → 🔌 Подключения → 💼 LinkedIn" in await summary.build(db, config)


async def test_disabled_platform_is_not_collected(bot, config, db, collectors):
    config = dataclasses.replace(config, linkedin_profile_url=None)
    outcome = await collect_and_report(bot, config, db)
    assert "linkedin" not in outcome.collected and "linkedin_prev" not in collectors["seen"]


async def test_linkedin_without_cookie_is_manual_not_an_error(bot, config, db, collectors):
    collectors["linkedin"] = (None, None)
    outcome = await collect_and_report(bot, config, db)
    assert "linkedin" not in outcome.errors


# --- alerts ------------------------------------------------------------------

async def test_cookie_expiry_alerted_once_until_it_works_again(config, db):
    expired = CollectOutcome(errors={"linkedin_cookie_expired": True})
    assert any("cookie истёк" in line for line in await _build_alerts(db, config, expired))
    assert await _build_alerts(db, config, expired) == []
    working = CollectOutcome(collected={"linkedin": (4520, "cookie")})
    await _build_alerts(db, config, working)
    assert await _build_alerts(db, config, expired) != []


async def test_failure_streak_alerts_on_day_two_then_weekly(config, db):
    failed = CollectOutcome(errors={"youtube": True})
    yesterday = (utcnow().date() - timedelta(days=1)).isoformat()

    async def next_day():
        await db.set_setting("fail_last_date_youtube", yesterday)
        return await _build_alerts(db, config, failed)

    assert await _build_alerts(db, config, failed) == []       # day 1
    assert await _build_alerts(db, config, failed) == []       # same-day retry doesn't count
    assert "2 дн. подряд" in (await next_day())[0]     # day 2
    for _ in range(4):                                 # days 3..6
        assert await next_day() == []
    assert "7 дн. подряд" in (await next_day())[0]
    recovered = CollectOutcome(collected={"youtube": (128, "api")})
    await _build_alerts(db, config, recovered)
    assert await db.get_setting("fail_streak_youtube") == "0"


async def test_send_alerts(bot, config, db):
    await send_alerts(bot, config, db, CollectOutcome())
    assert bot.messages == []
    outcome = CollectOutcome(drops={"telegram": (1000, 950)}, spikes={"youtube": (126, 226)}, milestones=[("linkedin", 1000)],
    )
    await send_alerts(bot, config, db, outcome)
    drop, _, milestone = bot.messages                                 # one message per problem
    spike = await whole(db, bot, 1)                                   # a 🟠 is short: its whole behind «ℹ️ Подробнее»
    assert drop.startswith("🟠 Telegram: −50 подписчиков за день") and "Что делать:" in drop
    assert "наплыв ботов" in spike and "Тех.: порог — в 5 раз больше" in spike
    assert milestone == "🎯 LinkedIn перешагнул 1 000!"                     # a fact: one line


async def test_github_news_is_one_message_that_follows_its_switch(bot, config, db, collectors, monkeypatch):
    config = dataclasses.replace(config, github_username="octo")

    async def user(session, config, login):
        return {"login": "octo", "followers": 5}

    async def news(session, config, db):
        return ["⭐ GitHub: +1 звезда — a +1 (1)", "🍴 GitHub: +1 форк — a +1 (1)"]

    monkeypatch.setattr(github_platform, "user", user)
    monkeypatch.setattr(scheduler.github_news, "collect", news)
    outcome = await collect_and_report(bot, config, db)
    assert outcome.collected["github"][0] == 5
    await send_alerts(bot, config, db, outcome)
    sent = [m for m in bot.messages if "GitHub" in m]
    assert sent == ["⭐ GitHub: +1 звезда — a +1 (1)\n🍴 GitHub: +1 форк — a +1 (1)"]
    await monitors.set_switch(db, "github", False)
    await send_alerts(bot, config, db, outcome)
    assert [m for m in bot.messages if "GitHub" in m] == sent


# --- the daily job -----------------------------------------------------------

@pytest.fixture
def job_scheduler():
    return scheduler.AsyncIOScheduler(timezone=scheduler.UTC)


@pytest.fixture
def mid_month(monkeypatch):
    """The job's calendar on an ordinary Wednesday: on the 1st it also sends the
    month's digest (and on a Sunday the backup), and a test that counts the
    messages of a report day failed on every 1st of the month. Only the job's
    own clock moves; the rows and the report keep the real one."""
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 11, 18, 12, 0, tzinfo=UTC))


@pytest.fixture
def fake_collect(monkeypatch, db):
    """collect_and_report that collects nothing: the report is built from what's in the DB."""
    state = {"errors": {}}

    async def _collect(bot, config, database):
        return CollectOutcome(errors=dict(state["errors"]))

    monkeypatch.setattr(scheduler, "collect_and_report", _collect)
    return state


async def test_report_day_sends_report_and_chart(bot, config, db, insert, fake_collect, job_scheduler):
    insert("telegram", 1000, 1)
    insert("telegram", 1010, 0)
    await db.set_setting("report_dow", "*")
    await _scheduled_job(bot, config, db, job_scheduler)
    (photo,) = bot.photos                                               # one message: the text under the chart
    assert photo["caption"].startswith("<b>🧾 Итоги недели</b>") and photo["photo"][:4] == b"\x89PNG"
    assert not any("🧾" in m for m in bot.messages)
    assert await db.get_setting("last_daily_run") == utcnow().date().isoformat()


async def test_quiet_mode_sends_one_liner(bot, config, db, insert, fake_collect, job_scheduler, mid_month):
    for days_ago in range(8):
        insert("telegram", 1000, days_ago)
    await db.set_setting("report_dow", "*")
    await db.set_setting("quiet_if_no_change", "1")
    await db.set_setting(reputation.OFFERED_KEY, "1")    # a week of data: the reputation offer was made
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.messages == ["😴 Без изменений за неделю — всё стабильно ✅"] and bot.photos == []


async def test_the_daily_job_offers_the_reputation_report_once(bot, config, db, insert, fake_collect, job_scheduler):
    insert("telegram", 1000, 8)
    await _scheduled_job(bot, config, db, job_scheduler)
    offers = [m for m in bot.messages if m.startswith("🔎 Есть ещё репутация, и она пока не подключена")]
    assert len(offers) == 1
    bot.messages.clear()
    await _scheduled_job(bot, config, db, job_scheduler)   # the next day: not again
    assert not any(m.startswith("🔎 Есть ещё") for m in bot.messages)




async def test_not_a_report_day_stays_silent(bot, config, db, insert, fake_collect, job_scheduler, monkeypatch):
    monkeypatch.setattr(scheduler, "_today_matches_dow", lambda *_: False)
    # A Wednesday: not the 1st (monthly digest) and not a Sunday (backup) either.
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 11, 4, 9, 0, tzinfo=UTC))
    insert("telegram", 1000, 0)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.messages == [] and bot.documents == []


async def test_report_day_is_the_owners_local_day(bot, config, db, insert, fake_collect, job_scheduler, monkeypatch):
    """A Saturday 01:00 report in Moscow runs on Friday 22:00 UTC: it must still go out."""
    insert("telegram", 1000, 0)
    await db.set_setting("report_dow", "sat")
    await db.set_setting("report_time", "01:00")
    await db.set_setting("report_tz", "Europe/Moscow")
    friday_utc = datetime(2026, 11, 6, 22, 0, tzinfo=UTC)
    monkeypatch.setattr(scheduler, "utcnow", lambda: friday_utc)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.messages and bot.messages[0].startswith("<b>🧾 Итоги недели</b>")
    assert await db.get_setting("last_daily_run") == "2026-11-07"              # the local date

    bot.messages.clear()
    await db.set_setting("report_dow", "fri")                                   # Friday in UTC, not in Moscow
    await db.set_setting("last_daily_run", "")                                  # the day's report is still due
    await _scheduled_job(bot, config, db, job_scheduler)
    assert not any(m.startswith("🧾") for m in bot.messages)


async def test_failed_platform_is_retried_up_to_the_limit(bot, config, db, fake_collect, job_scheduler):
    fake_collect["errors"] = {"youtube": True}
    await _scheduled_job(bot, config, db, job_scheduler)
    retry = job_scheduler.get_job("collect_retry")
    assert retry is not None and retry.kwargs == {"attempt": 2, "day": utcnow().date().isoformat(), "done": True}

    job_scheduler.remove_job("collect_retry")
    bot.messages.clear()
    await _scheduled_job(bot, config, db, job_scheduler, attempt=scheduler.COLLECT_MAX_ATTEMPTS)
    assert job_scheduler.get_job("collect_retry") is None
    assert bot.messages == []                          # retries never re-send the report


async def test_a_collect_that_raises_is_retried_and_counted_by_day(bot, config, db, job_scheduler, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("db locked")

    monkeypatch.setattr(scheduler, "collect_and_report", boom)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert job_scheduler.get_job("collect_retry") is not None          # the whole run is retried like a platform
    assert await db.get_setting("last_daily_run") is None and bot.messages == []   # a retry may still make it

    last = scheduler.COLLECT_MAX_ATTEMPTS
    await _scheduled_job(bot, config, db, job_scheduler, attempt=last)
    assert len(bot.messages) == 1 and bot.messages[0].startswith("🟠 Ежедневный сбор не выполнился\n\n")

    bot.messages.clear()
    for _ in range(2):                                                 # the next day, and a day counts once
        await db.set_setting(collection.RUN_FAIL_DATE_KEY, (utcnow().date() - timedelta(days=1)).isoformat())
        await _scheduled_job(bot, config, db, job_scheduler, attempt=last)
        await _scheduled_job(bot, config, db, job_scheduler, attempt=last)
        await db.set_setting(collection.RUN_FAIL_STREAK_KEY, "2")
    assert bot.messages == []                                          # told already, once
    await db.set_setting(collection.RUN_FAIL_STREAK_KEY, "6")
    await db.set_setting(collection.RUN_FAIL_DATE_KEY, "")
    await _scheduled_job(bot, config, db, job_scheduler, attempt=last)
    assert bot.messages[0].startswith("🟠 Ежедневный сбор не выполнился 7 дн. подряд\n\n")

    await monitors.set_switch(db, "collection", False)                     # its own notice is off: the watch of the jobs tells
    with pytest.raises(RuntimeError):
        await _scheduled_job(bot, config, db, job_scheduler, attempt=last)
    await monitors.set_switch(db, "collection", True)
    working = CollectOutcome(collected={"telegram": (1000, "api")})
    (back,) = await _build_alerts(db, config, working)
    assert await db.get_setting(collection.RUN_FAIL_STREAK_KEY) == "0"
    assert back.startswith("✅ Ежедневный сбор снова выполняется. Не выполнялся ") and back.endswith("Ничего делать не нужно.")


async def test_a_retry_after_a_run_that_raised_does_the_rest_of_the_day_once(bot, config, db, insert, job_scheduler,
                                                                            monkeypatch):
    """Until 1.38.2 «the rest already ran today» was decided by the attempt's
    number: a run that raised left the report, the reminder, the prune and the
    closing ping to a retry that skipped them."""
    insert("telegram", 1000, 1)
    insert("telegram", 1010, 0)
    await db.set_setting("report_dow", "*")
    old = (utcnow() - timedelta(days=400)).strftime("%Y-%m-%d %H:%M:%S")
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute(
            "INSERT INTO comment_reviews (chat_id, message_id, user_id, category, reviewed_at) VALUES (1, 1, 5, 'ok', ?)",
            (old,),
        )
    runs, reminders, pings = [], [], []

    async def collect(*args, **kwargs):
        runs.append(1)
        if len(runs) == 1:
            raise RuntimeError("database is locked")
        return CollectOutcome()

    async def remind(bot, config, db, also=()):
        reminders.append(1)
        return False

    async def ping(config, db=None, bot=None, errors=None, stats=None, address=None):
        pings.append(address)

    monkeypatch.setattr(scheduler, "collect_and_report", collect)
    monkeypatch.setattr(scheduler.replies, "remind", remind)
    monkeypatch.setattr(scheduler, "_ping_healthcheck", ping)

    await _scheduled_job(bot, config, db, job_scheduler)                # the scheduled run raises
    retry = job_scheduler.get_job("collect_retry")
    today = utcnow().date().isoformat()
    assert retry.kwargs == {"attempt": 2, "day": today, "done": False}
    assert bot.messages == [] and not reminders and not pings and await db.get_setting("last_daily_run") is None

    await _scheduled_job(bot, config, db, job_scheduler, **retry.kwargs)     # an hour later it works
    assert len(bot.photos) == 1 and bot.photos[0]["caption"].startswith("<b>🧾 Итоги недели</b>")      # the report
    assert reminders == [1] and pings == [None]                         # the reminder, the closing ping
    assert await db.get_review_by_message(1, 1) is None                 # the prune
    assert await db.get_setting("last_daily_run") == today

    await _scheduled_job(bot, config, db, job_scheduler)                # one more run the same day: data only
    await _scheduled_job(bot, config, db, job_scheduler, attempt=2, day=today)
    assert not any(m.startswith("<b>🧾") for m in bot.messages) and len(bot.photos) == 1
    assert reminders == [1] and pings == [None]


async def test_a_retry_past_midnight_belongs_to_the_day_of_its_run(bot, config, db, insert, fake_collect,
                                                                  job_scheduler, monkeypatch):
    """Saturday's run raised at 23:30; its retry works at 00:30 on Sunday: Saturday's
    report goes, and Sunday's own run still has its day."""
    insert("telegram", 1000, 0)
    await db.set_setting("report_dow", "sat")
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 11, 8, 0, 30, tzinfo=UTC))
    await _scheduled_job(bot, config, db, job_scheduler, attempt=2, day="2026-11-07")
    assert bot.messages[0].startswith("<b>🧾 Итоги недели</b>") and not bot.documents
    assert await db.get_setting("last_daily_run") == "2026-11-07"

    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 11, 8, 23, 30, tzinfo=UTC))
    await _scheduled_job(bot, config, db, job_scheduler)                # Sunday's own run
    assert await db.get_setting("last_daily_run") == "2026-11-08" and bot.documents == []


async def test_the_daily_run_prunes_old_rows(bot, config, db, fake_collect, job_scheduler):
    old = (utcnow() - timedelta(days=400)).strftime("%Y-%m-%d %H:%M:%S")
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute(
            "INSERT INTO comment_reviews (chat_id, message_id, user_id, category, reviewed_at) VALUES (1, 1, 5, 'ok', ?)",
            (old,),
        )
    await _scheduled_job(bot, config, db, job_scheduler)
    assert await db.get_review_by_message(1, 1) is None


async def test_no_backup_and_no_message_of_its_own_on_sunday_the_1st(bot, config, db, insert, fake_collect,
                                                                     job_scheduler, monkeypatch):
    insert("telegram", 1000, 0)
    first_sunday = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(scheduler, "utcnow", lambda: first_sunday)
    monkeypatch.setattr(scheduler, "_today_matches_dow", lambda *_: False)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert not any("🗓" in m for m in bot.messages)                   # the month rides with the report (1.35.0)
    assert bot.documents == []                                        # the copy is the button's alone (1.47.0)


async def test_the_month_rides_with_the_first_report_after_it(bot, config, db, insert, monkeypatch):
    insert("telegram", 1000, 40)
    insert("telegram", 1100, 0)
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 12, 6, 9, 0, tzinfo=UTC))
    # The first report after the update takes November as said: 1.34.0 sent it on the 1st.
    await scheduler.send_report(bot, config, db)
    assert "🗓" not in bot.messages[-1] and await db.get_setting(scheduler.MONTH_SENT_KEY) == "2026-11"

    await db.set_setting(scheduler.MONTH_SENT_KEY, "2026-10")
    await scheduler.send_report(bot, config, db, asked=True)          # asked for: the week alone
    assert "🗓" not in bot.messages[-1] and await db.get_setting(scheduler.MONTH_SENT_KEY) == "2026-10"
    await scheduler.send_report(bot, config, db)
    assert "<b>🗓 И за ноябрь</b>\nTelegram — " in bot.messages[-1]
    assert await db.get_setting(scheduler.MONTH_SENT_KEY) == "2026-11"
    await scheduler.send_report(bot, config, db)                       # once
    assert "🗓" not in bot.messages[-1]


async def test_a_quiet_week_one_liner_carries_the_month(bot, config, db, insert, monkeypatch):
    insert("telegram", 1000, 40)
    for day in range(8):
        insert("telegram", 1100, day)
    await db.set_setting("quiet_if_no_change", "1")
    await db.set_setting(scheduler.MONTH_SENT_KEY, "2026-10")
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 12, 6, 9, 0, tzinfo=UTC))
    await scheduler.send_report(bot, config, db)
    assert bot.messages[-1].startswith("😴 Без изменений за неделю — всё стабильно ✅\n\n🗓 И за ноябрь\nTelegram — ")


async def test_the_backup_and_the_report_date_follow_the_owners_zone(bot, config, db, insert, monkeypatch):
    """Saturday 20:30 UTC is Sunday 01:30 in Tashkent: the backup has Sunday's date, and
    the report's week ends on the owner's Saturday — the follower rows alone
    stay on UTC days."""
    insert("telegram", 1000, 0)
    await db.set_setting("report_tz", "Asia/Tashkent")
    monkeypatch.setattr(scheduler, "utcnow", lambda: datetime(2026, 11, 7, 20, 30, tzinfo=UTC))
    await _send_backup(bot, config, db)
    assert bot.documents and bot.documents[0]["filename"] == "followers-2026-11-08.db"
    report = await summary.build(db, config, now=datetime(2026, 11, 7, 20, 30, tzinfo=UTC))
    assert report.startswith("<b>🧾 Итоги недели</b> · 1–7\xa0ноя")


async def test_backup_has_no_cookie(bot, config, db):
    await db.set_setting("linkedin_li_at", COOKIE)
    await db.upsert("telegram", 1000)
    await _send_backup(bot, config, db)
    document = bot.documents[0]["document"]
    assert document.startswith(b"SQLite format 3") and COOKIE.encode() not in document


# --- startup catch-up --------------------------------------------------------

async def test_catch_up_after_a_missed_run(bot, config, db, monkeypatch):
    monkeypatch.setattr(scheduler, "utcnow", lambda: SATURDAY)          # 12:00, run time 08:00
    sched = await setup_scheduler(bot, config, db)
    assert sched.get_job("collect_catch_up") is not None
    assert sched.get_job("scheduled_report").misfire_grace_time == scheduler.DAILY_MISFIRE_GRACE_S


async def test_no_catch_up_when_today_already_ran(bot, config, db, monkeypatch):
    monkeypatch.setattr(scheduler, "utcnow", lambda: SATURDAY)
    await db.set_setting("last_daily_run", SATURDAY.date().isoformat())
    assert (await setup_scheduler(bot, config, db)).get_job("collect_catch_up") is None


async def test_no_catch_up_before_run_time(bot, config, db, monkeypatch):
    monkeypatch.setattr(scheduler, "utcnow", lambda: SATURDAY)
    await db.set_setting("report_time", "13:00")
    assert (await setup_scheduler(bot, config, db)).get_job("collect_catch_up") is None


async def test_catch_up_uses_the_local_run_time(bot, config, db, monkeypatch):
    """02:00 in Moscow is 23:00 UTC the day before: at 00:30 UTC today's run has passed."""
    await db.set_setting("report_time", "02:00")
    await db.set_setting("report_tz", "Europe/Moscow")
    after_midnight = datetime(2026, 11, 7, 0, 30, tzinfo=UTC)
    monkeypatch.setattr(scheduler, "utcnow", lambda: after_midnight)
    assert (await setup_scheduler(bot, config, db)).get_job("collect_catch_up") is not None

    await db.set_setting("last_daily_run", "2026-11-07")
    assert (await setup_scheduler(bot, config, db)).get_job("collect_catch_up") is None


# --- time zones --------------------------------------------------------------

async def test_daily_run_follows_the_local_clock_across_dst(bot, config, db):
    await db.set_setting("report_time", "09:00")
    await db.set_setting("report_tz", "Europe/Berlin")
    trigger = (await setup_scheduler(bot, config, db)).get_job("scheduled_report").trigger
    winter = trigger.get_next_fire_time(None, datetime(2026, 1, 15, tzinfo=UTC))
    summer = trigger.get_next_fire_time(None, datetime(2026, 7, 15, tzinfo=UTC))
    assert winter.astimezone(UTC).hour == 8 and summer.astimezone(UTC).hour == 7


async def test_zone_comes_from_settings_then_env(config, db):
    assert (await get_report_tz(db, config)).key == "UTC"
    moscow = dataclasses.replace(config, report_tz="Europe/Moscow")
    assert (await get_report_tz(db, moscow)).key == "Europe/Moscow"
    await db.set_setting("report_tz", "Asia/Almaty")
    assert (await get_report_tz(db, moscow)).key == "Asia/Almaty"
    await db.set_setting("report_tz", "Mars/Olympus")                          # never written by the bot
    assert await get_report_tz(db, moscow) == ZoneInfo("UTC")


async def test_a_schedule_saved_before_zones_stays_in_utc(config, db):
    await db.set_setting("report_time", "08:00")                               # no report_tz: an older version
    moscow = dataclasses.replace(config, report_tz="Europe/Moscow")
    assert (await get_report_tz(db, moscow)).key == "UTC"


async def test_saving_the_schedule_pins_its_zone(config, db):
    moscow = dataclasses.replace(config, report_tz="Europe/Moscow")
    await save_schedule(db, moscow, time=(11, 0))
    assert await db.get_setting("report_tz") == "Europe/Moscow"
    berlin = dataclasses.replace(config, report_tz="Europe/Berlin")             # REPORT_TZ changed later
    assert (await get_report_tz(db, berlin)).key == "Europe/Moscow"


# --- outbound pushes ---------------------------------------------------------

@pytest.fixture
async def receiver():
    """Local endpoint that records requests (stands in for the site and healthchecks)."""
    received: list[dict] = []

    async def handle(request):
        body = await request.json() if request.method == "POST" else None
        received.append({"method": request.method, "auth": request.headers.get("Authorization"), "body": body})
        return web.Response(text="ok")

    async def forbidden(request):
        received.append({"method": request.method, "auth": None, "body": None})
        return web.Response(status=403, text="Forbidden")

    app = web.Application()
    app.router.add_route("*", "/hook", handle)
    app.router.add_get("/wrong-secret", forbidden)
    server = TestServer(app)
    await server.start_server()
    yield server, received
    await server.close()


async def test_site_push_reports_missing_measurements(config, db, receiver):
    import aiohttp

    server, received = receiver
    cfg = dataclasses.replace(config, site_ingest_url=str(server.make_url("/hook")), site_ingest_token="t0k")
    await db.upsert("telegram", 1000)
    await db.upsert("youtube", 128)
    async with aiohttp.ClientSession() as session:
        await _push_subscribers(session, cfg, db)
        first = received[0]["body"]
        assert "linkedin" in first["enabled"] and "linkedin" not in first["samples"]
        assert "linkedin" not in first and first["youtube"] == 128
        await db.upsert("linkedin", 4520)
        await _push_subscribers(session, cfg, db)
    body = received[-1]["body"]
    assert received[0]["auth"] == "Bearer t0k"
    assert (body["telegram"], body["youtube"], body["linkedin"]) == (1000, 128, 4520)
    assert body["updatedAt"].endswith("Z")


async def test_healthcheck_ping(config, receiver):
    server, received = receiver
    await scheduler._ping_healthcheck(dataclasses.replace(config, healthcheck_url=str(server.make_url("/hook"))))
    assert received == [{"method": "GET", "auth": None, "body": None}]


async def test_unconfigured_platforms_are_skipped_silently(bot, config, db, collectors):
    only_telegram = dataclasses.replace(config, youtube_api_key=None, linkedin_profile_url=None)
    outcome = await collect_and_report(bot, only_telegram, db)
    assert set(outcome.collected) == {"telegram"} and not outcome.errors
    report = await summary.build(db, only_telegram)
    assert "YouTube" not in report and "LinkedIn" not in report
    assert "linkedin_prev" not in collectors["seen"]


async def test_site_push_counts_only_enabled_platforms(config, db, receiver):
    import aiohttp

    server, received = receiver
    cfg = dataclasses.replace(
        config, linkedin_profile_url=None,
        site_ingest_url=str(server.make_url("/hook")), site_ingest_token="t0k",
    )
    await db.upsert("telegram", 1000)
    await db.upsert("youtube", 128)
    async with aiohttp.ClientSession() as session:
        await _push_subscribers(session, cfg, db)
    assert set(received[0]["body"]) == {"telegram", "youtube", "updatedAt", "samples", "enabled", "schema"}
    assert "linkedin" not in received[0]["body"]["enabled"]


async def test_rejected_healthcheck_ping_is_a_warning(config, receiver, caplog):
    server, _ = receiver
    await scheduler._ping_healthcheck(dataclasses.replace(config, healthcheck_url=str(server.make_url("/wrong-secret"))))
    assert "did not land: rejected:403" in caplog.text


# --- healthchecks.io signals ---------------------------------------------------

CHECK = "/ping/1b2c3d4e-5f60-7182-93a4-b5c6d7e8f901"


@pytest.fixture
async def hc_check(config):
    """A self-hosted healthchecks instance (its ping paths start with /ping/):
    records (method, path after the check, body) of every signal."""
    signals: list[tuple[str, str, str]] = []

    async def ping(request):
        signals.append((request.method, request.path.removeprefix(CHECK), await request.text()))
        return web.Response(text="OK")

    app = web.Application()
    for kind in ("", "/start", "/fail"):
        app.router.add_route("*", CHECK + kind, ping)
    server = TestServer(app)
    await server.start_server()
    cfg = dataclasses.replace(config, healthcheck_url=str(server.make_url(CHECK)))
    yield cfg, signals
    await server.close()


def test_only_a_healthchecks_address_takes_the_suffixes():
    assert watchdog.is_healthchecks("https://hc-ping.com/1b2c3d4e-5f60")
    assert watchdog.is_healthchecks("https://hc.example.org/ping/1b2c3d4e-5f60")      # self-hosted
    assert not watchdog.is_healthchecks("https://tofs.example/api/heartbeat/s3cr3t/social")
    assert not watchdog.is_healthchecks("https://uptime.example/hook") and not watchdog.is_healthchecks(None)
    assert not watchdog.is_healthchecks("https://[hc-ping.com/abc")                   # broken: not a check


async def test_a_watchdog_never_stands_in_the_way_of_the_collection(bot, config, db, fake_collect, job_scheduler,
                                                                     mid_month, monkeypatch):
    broken = dataclasses.replace(config, healthcheck_url="https://[hc-ping.com/abc")
    await _scheduled_job(bot, broken, db, job_scheduler)
    assert await db.get_setting("last_daily_run") is not None                       # collected all the same

    reads = []

    async def unreadable(*args):                         # locked at the start, readable by the closing ping
        reads.append(1)
        if len(reads) == 1:
            raise RuntimeError("database is locked")

    monkeypatch.setattr(watchdog, "url", unreadable)
    await db.set_setting("last_daily_run", "")
    await _scheduled_job(bot, config, db, job_scheduler)
    assert await db.get_setting("last_daily_run")                                    # the run went on


async def test_a_run_is_started_then_pinged_with_its_stats(bot, db, fake_collect, job_scheduler, mid_month, hc_check, caplog):
    cfg, signals = hc_check
    fake_collect["errors"] = {"youtube": True, "linkedin_cookie_expired": True}     # a flag is not a network
    await _scheduled_job(bot, cfg, db, job_scheduler)
    assert signals == [("GET", "/start", ""), ("POST", "", "platforms ok: 0, failed: 1 (youtube)")]
    assert CHECK not in caplog.text                                                  # the address is never logged

    signals.clear()                                                                  # the retry an hour later
    fake_collect["errors"] = {}
    await _scheduled_job(bot, cfg, db, job_scheduler, attempt=2)
    assert signals == [("GET", "/start", ""), ("POST", "", "platforms ok: 0, failed: 0")]


async def test_a_run_that_raises_signals_fail_with_a_masked_reason(bot, db, job_scheduler, hc_check, monkeypatch, caplog):
    cfg, signals = hc_check

    async def boom(*args, **kwargs):
        raise RuntimeError(f"no luck with {cfg.bot_token} at https://api.example/v1?apikey=s3cr3t-value " + "x" * 5000)

    monkeypatch.setattr(scheduler, "collect_and_report", boom)
    await _scheduled_job(bot, cfg, db, job_scheduler)
    (start, (method, kind, body)) = signals
    assert start == ("GET", "/start", "") and (method, kind) == ("POST", "/fail")
    assert body.startswith("RuntimeError: no luck with <secret> at https://api.example/v1?…")
    assert "s3cr3t" not in body and len(body) <= watchdog.BODY_LIMIT
    assert CHECK not in caplog.text


async def test_another_watchdog_hears_only_the_plain_ping(bot, config, db, fake_collect, job_scheduler, mid_month,
                                                          receiver, monkeypatch):
    server, received = receiver
    cfg = dataclasses.replace(config, healthcheck_url=str(server.make_url("/hook")))
    await _scheduled_job(bot, cfg, db, job_scheduler)
    assert received == [{"method": "GET", "auth": None, "body": None}]               # no /start, no body

    async def boom(*args, **kwargs):
        raise RuntimeError("db locked")

    received.clear()
    monkeypatch.setattr(scheduler, "collect_and_report", boom)
    await _scheduled_job(bot, cfg, db, job_scheduler)
    assert received == []                                                            # no /fail: silence


# --- profile watch -----------------------------------------------------------

async def test_profile_and_mail_jobs_respect_the_switch(bot, config, db, monkeypatch):
    calls = []

    async def check(*args, **kwargs):
        calls.append(kwargs)
        return 0

    async def mailbox_check(*args):
        calls.append("mailbox")
        return 0

    monkeypatch.setattr(scheduler.profile, "check", check)
    monkeypatch.setattr(scheduler.mail, "check", check)
    monkeypatch.setattr(scheduler.mailbox, "check", mailbox_check)
    mail_config = dataclasses.replace(config, security_mail_url="https://w", security_mail_token="t",
                                      mailbox_address="bot@gmail.com", mailbox_password="p")
    await scheduler._profile_job(bot, config, db)
    await scheduler._mail_job(bot, mail_config, db)
    assert calls == [{}, {"security": True, "broken": []}, "mailbox"]

    calls.clear()
    await db.set_setting("monitor_profile", "off")
    await db.set_setting("monitor_mail", "off")
    await scheduler._profile_job(bot, config, db)
    await scheduler._mail_job(bot, mail_config, db)
    # The worker is still asked — people's mail for 📥 Входящие comes through it —, for no security mail.
    assert calls == [{"security": False, "broken": []}]


async def test_collection_streak_stays_current_while_switched_off(config, db):
    await db.set_setting("monitor_collection", "off")
    failed = CollectOutcome(errors={"youtube": True})
    assert await _build_alerts(db, config, failed) == []
    recovered = CollectOutcome(collected={"youtube": (128, "api")})
    await _build_alerts(db, config, recovered)
    assert await db.get_setting("fail_streak_youtube") == "0"


async def test_profile_watch_is_scheduled_soon_after_start(bot, config, db):
    job = (await setup_scheduler(bot, config, db)).get_job("profile_check")
    assert job is not None and job.next_run_time <= utcnow() + timedelta(minutes=1)


# --- priorities: what rings, what waits -----------------------------------------

async def test_alerts_are_silent_and_the_report_is_a_digest(bot, config, db, insert, fake_collect, job_scheduler, mid_month):
    insert("telegram", 1000, 1)
    insert("telegram", 950, 0)
    await db.set_setting("report_dow", "*")
    outcome = CollectOutcome(drops={"telegram": (1000, 950)})
    await send_alerts(bot, config, db, outcome)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.messages[0].startswith("🟠 Telegram: −50") and all(bot.silent)
    assert bot.photos[0]["silent"]


async def test_mute_holds_the_report_and_skips_the_chart(bot, config, db, insert, fake_collect, job_scheduler, mid_month):
    insert("telegram", 1000, 1)
    insert("telegram", 1010, 0)
    await db.set_setting("report_dow", "*")
    await notifier.set_mute(db, timedelta(hours=1))
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.messages == [] and bot.photos == []
    (held,) = await db.peek_notifications()
    assert held["text"].startswith("<b>🧾 Итоги недели</b>")
    # Lifting the mute delivers it as the digest.
    await notifier.set_mute(db, None)
    assert await notifier.flush_queue(bot, config, db) == 1
    assert bot.messages[0].startswith("🌙 Накопилось") and "🧾 Итоги недели · " in bot.messages[0]
    assert "<b>" not in bot.messages[0]                         # the digest is plain: the headline lost its tags


async def test_quiet_hours_do_not_hold_the_report(bot, config, db, insert, fake_collect, job_scheduler, mid_month, monkeypatch):
    insert("telegram", 1000, 1)
    insert("telegram", 1010, 0)
    await db.set_setting("report_dow", "*")
    # «0-23» is half-open (00:00–23:00): at 23:xx the real clock is outside it — the notifier reads a pinned noon.
    monkeypatch.setattr(notifier, "utcnow", lambda: datetime(2026, 11, 4, 12, 0, tzinfo=UTC))
    await notifier.set_quiet_hours(db, "0-23")                      # all day long, for the test
    assert await notifier.in_quiet_hours(db, config)
    await _scheduled_job(bot, config, db, job_scheduler)
    assert bot.photos[0]["caption"].startswith("<b>🧾 Итоги недели</b>")
    sent = len(bot.messages)
    # …but a collection alert at the same hour waits for the digest.
    await send_alerts(bot, config, db, CollectOutcome(drops={"telegram": (1000, 950)}))
    assert len(bot.messages) == sent and len(await db.peek_notifications()) == 1


async def test_flush_job_is_scheduled(bot, config, db):
    sched = await setup_scheduler(bot, config, db)
    assert sched.get_job("flush_queue") is not None


async def test_packet_reports_age_and_source_per_channel(config, db, insert):
    insert("linkedin", 150, 60, source="manual")
    insert("telegram", 0, 1)
    data = await scheduler.subscriber_packet(config, db)
    assert data["schema"] == 2 and data["telegram"] == 0
    assert "youtube" not in data and "youtube" in data["enabled"]
    assert data["samples"]["telegram"]["state"] == "fresh"
    old = data["samples"]["linkedin"]
    assert old["state"] == "stale" and old["source"] == "manual"
    assert old["collectedAt"][:10] == str(utcnow().date() - timedelta(days=60))
    assert data["updatedAt"][:10] == str(utcnow().date())
    await db.upsert("linkedin", 151, source="manual")
    again = await scheduler.subscriber_packet(config, db)
    assert again["samples"]["linkedin"]["state"] == "fresh"
    assert again["samples"]["linkedin"]["staleAfterDays"] == config.linkedin_stale_days


async def test_receipt_distinguishes_pending_skipped_and_silent_loss(config, db, bot):
    import json

    cfg = dataclasses.replace(config, site_ingest_url="https://site.test", site_ingest_token="stub",
                              github_username="example")
    for platform in cfg.enabled_platforms:
        await db.upsert(platform, 100)

    class Endpoint:
        status = 200
        receipt = {"schema": 2, "ok": True, "accepted": ["telegram", "youtube"], "deferred": ["linkedin"],
                   "skipped": ["github"], "missing": []}

        def post(self, url, **kwargs):
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def text(self):
            return json.dumps(self.receipt)

    from bot import ui
    from bot.monitors import outgoing

    endpoint = Endpoint()
    await _push_subscribers(endpoint, cfg, db, bot)
    state = await outgoing.state(db, outgoing.SITE)
    assert state["ok_at"] and state["receipt"]["deferred"] == ["linkedin"]
    screen = (await ui.settings(db, cfg)).text
    assert "Сайт пропустил — GitHub" in screen and "Ждут подтверждения — LinkedIn" in screen
    endpoint.receipt["accepted"] = ["telegram"]
    await _push_subscribers(endpoint, cfg, db, bot)
    assert (await outgoing.state(db, outgoing.SITE))["error"] == "receipt"
    endpoint.receipt = {"ok": False}
    await _push_subscribers(endpoint, cfg, db, bot)
    assert (await outgoing.state(db, outgoing.SITE))["error"] == "receipt"


async def test_a_retry_that_raises_after_a_day_that_was_done_does_not_say_there_was_no_day(
        bot, config, db, job_scheduler, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("db locked")
    monkeypatch.setattr(scheduler, "collect_and_report", boom)
    today = utcnow().date().isoformat()
    await db.set_setting("last_daily_run", today)
    with pytest.raises(RuntimeError):
        await _scheduled_job(bot, config, db, job_scheduler, attempt=scheduler.COLLECT_MAX_ATTEMPTS, day=today)
    assert bot.messages == [] and await db.get_setting(collection.RUN_FAIL_STREAK_KEY) is None


async def test_a_retry_the_machine_slept_through_still_runs(bot, config, db, monkeypatch):
    """The day's attempts say nothing until the last one: a retry skipped for being late would be silence."""
    ran = asyncio.Event()

    async def job(*args, **kwargs):
        assert kwargs == {"attempt": 2, "day": "2026-11-25", "done": False}
        ran.set()
    monkeypatch.setattr(scheduler, "_scheduled_job", job)
    monkeypatch.setattr(scheduler, "COLLECT_RETRY_DELAY", timedelta(hours=-5))
    sched = AsyncIOScheduler(timezone="UTC")
    sched.start()
    try:
        scheduler._schedule_retry(sched, bot, config, db, None, 1, "2026-11-25")
        await asyncio.wait_for(ran.wait(), 2)
    finally:
        sched.shutdown(wait=False)


async def test_a_late_retry_of_an_earlier_day_repeats_nothing_and_moves_nothing_back(
        bot, config, db, job_scheduler, monkeypatch):
    async def collect(*args, **kwargs):
        return CollectOutcome(collected={"telegram": (1000, "api")})
    pruned = []

    async def prune():
        pruned.append(1)
        return {}
    monkeypatch.setattr(scheduler, "collect_and_report", collect)
    monkeypatch.setattr(db, "prune", prune)
    await db.set_setting("last_daily_run", "2026-12-29")
    await _scheduled_job(bot, config, db, job_scheduler, attempt=2, day="2026-12-28", done=True)
    assert pruned == [] and await db.get_setting("last_daily_run") == "2026-12-29"
    await _scheduled_job(bot, config, db, job_scheduler, attempt=2, day="2026-12-28")     # that day's work was never done
    assert pruned == [1] and await db.get_setting("last_daily_run") == "2026-12-29"


async def test_a_day_that_failed_past_midnight_counts_as_itself(db):
    yesterday = (utcnow().date() - timedelta(days=1)).isoformat()
    assert len(await collection.run_failed(db, yesterday)) == 1
    assert await collection.run_failed(db, yesterday) == []
    await collection.run_failed(db, utcnow().date().isoformat())
    assert await db.get_setting(collection.RUN_FAIL_STREAK_KEY) == "2"
