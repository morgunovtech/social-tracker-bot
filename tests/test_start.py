"""What the bot says about its own start and its own jobs (bot/start.py)."""

import asyncio
import dataclasses
import sqlite3
from datetime import timedelta

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from botkit.delivery import StoreRefused

from bot import notifier, scheduler, start
from bot.config import Config
from bot.db import Database, utcnow
from bot.letters import Letters
from bot.monitors import mail, replies


async def test_wrong_settings_are_said_once(bot, db, monkeypatch, tmp_path):
    monkeypatch.setenv("REPORT_HOUR", "secret-in-the-wrong-line")
    monkeypatch.setenv("COMMENTS_CHAT_ID", "@group")
    config = dataclasses.replace(Config.from_env(), db_path=str(tmp_path / "followers.db"))
    for _ in range(2):
        await start.tell_wrong_settings(bot, config, db)
    [text] = bot.messages
    assert "REPORT_HOUR — целое число от 0 до 23. Пока взял: 8." in text and "COMMENTS_CHAT_ID" in text
    assert "secret-in" not in text
    await start.tell_wrong_settings(bot, dataclasses.replace(config, wrong=()), db)      # mended: nothing to say
    await start.tell_wrong_settings(bot, config, db)                                     # broken again
    assert len(bot.messages) == 2


async def test_no_copy_before_an_update_is_said(bot, config, db):
    await start.tell_no_copy(bot, config, db)
    assert bot.messages == []
    db.without_copy = "No space left on device"
    await start.tell_no_copy(bot, config, db)
    assert "No space left on device" in bot.messages[0] and "Что делать" in bot.messages[0]


async def test_a_broken_job_is_told_once_per_streak():
    told, broken = [], [True]

    async def tell(job, why):
        told.append((job, why))

    async def work():
        if broken[0]:
            raise KeyError("x")

    jobs = AsyncIOScheduler()
    start.watch_jobs(jobs, tell)
    jobs.start()
    try:
        async def run(job_id):
            jobs.add_job(work, id=job_id)
            await asyncio.sleep(0.05)

        await run("menu")
        await run("menu")
        assert told == [("menu", "KeyError")]
        for _ in range(2):
            await run("flush_outbox")
        assert len(told) == 1                                  # one bad minute is not news
        await run("flush_outbox")
        assert told[-1] == ("flush_outbox", "KeyError")
        broken[0] = False
        await run("menu")
        broken[0] = True
        await run("menu")
        assert len(told) == 3
    finally:
        jobs.shutdown(wait=False)


async def test_every_job_has_a_name_for_the_owner(bot, config, db):
    jobs = await scheduler.setup_scheduler(bot, config, db)
    named = {job.id for job in jobs.get_jobs()} - set(start._RETRIES)
    assert named <= set(start.JOB_TITLES)


@pytest.mark.parametrize("job", ["mail_check", "scheduled_report"])
async def test_the_notice_names_the_job_in_plain_words(bot, config, db, job):
    await start.job_teller(bot, config, db)(job, "KeyError")
    assert start.JOB_TITLES[job] in bot.messages[0] and job not in bot.messages[0]


async def test_a_folder_the_bot_cannot_write_to_is_a_readable_stop(tmp_path):
    from botkit.schema import StartRefused
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        with pytest.raises(StartRefused, match="not writable"):
            await Database(str(folder / "x.db")).init()
    finally:
        folder.chmod(0o700)


@pytest.mark.parametrize("job_id, module, name", [
    ("profile_check", "profile", "check"), ("mail_check", "mail", "check"), ("replies_poll", "replies", "poll")])
async def test_a_check_that_keeps_breaking_reaches_the_owner(bot, config, db, monkeypatch, job_id, module, name):
    """The real jobs of the bot, not a stand-in: none of them may swallow what broke."""
    async def broken(*args, **kwargs):
        raise KeyError("x")

    monkeypatch.setattr(getattr(scheduler, module), name, broken)
    config = dataclasses.replace(config, security_mail_url="https://mail.example", security_mail_token="t")
    jobs = await scheduler.setup_scheduler(bot, config, db)
    work = jobs.get_job(job_id)
    jobs.remove_all_jobs()
    jobs.start()
    try:
        for n in range(4):
            assert len(bot.messages) == (n == 3)                # after three in a row, once
            jobs.add_job(work.func, args=work.args, kwargs=work.kwargs, id=job_id)
            await asyncio.sleep(0.1)
        assert len(bot.messages) == 1 and "KeyError" in bot.messages[0]
    finally:
        jobs.shutdown(wait=False)


async def test_a_source_that_keeps_breaking_reaches_the_owner(bot, config, db, monkeypatch):
    """One network of the hourly read dies of a changed answer: the others are read, and the job says it broke."""
    async def broken(*args):
        raise KeyError("x")

    async def fine(*args):
        return replies.Seen([], {}, [])

    read = []
    monkeypatch.setattr(scheduler.monitors, "reply_networks", lambda config: ["youtube", "github"])
    monkeypatch.setattr(replies, "SOURCES", {"youtube": broken, "github": fine})
    real = replies._merge

    async def merge(db, network, *args):
        read.append(network)
        return await real(db, network, *args)
    monkeypatch.setattr(replies, "_merge", merge)
    with pytest.raises(KeyError):
        await scheduler._replies_job(bot, config, db)
    assert read == ["github"] and (await replies.state(db))["youtube"]["error"] == replies.FAILED
    assert await replies.poll(config, db, deep=True) == {"github": 0}                        # a screen is not a job


@pytest.mark.parametrize("module, name", [
    ("scheduler", "send_report"), ("replies", "remind"), ("scheduler", "_alert_parts"), ("links", "run")])
async def test_a_step_of_the_day_that_breaks_reaches_the_owner(bot, config, db, monkeypatch, module, name):
    async def collected(*args):
        return scheduler.CollectOutcome()

    async def broken(*args, **kwargs):
        raise KeyError("x")

    done = []

    async def last(*args):
        done.append(1)
    monkeypatch.setattr(scheduler, "collect_and_report", collected)
    monkeypatch.setattr(scheduler.reputation, "offer_once", last)
    monkeypatch.setattr(scheduler if module == "scheduler" else getattr(scheduler, module), name, broken)
    config = dataclasses.replace(config, report_dow="*")
    jobs = scheduler.AsyncIOScheduler(timezone="UTC")
    start.watch_jobs(jobs, start.job_teller(bot, config, db))
    jobs.start()
    try:
        jobs.add_job(scheduler._scheduled_job, args=[bot, config, db, jobs], id="scheduled_report")
        for _ in range(100):                       # up to 5 s: a busy machine is slower than any fixed pause
            await asyncio.sleep(0.05)
            if any("KeyError" in text for text in bot.messages):
                break
    finally:
        jobs.shutdown(wait=False)
    assert done == [1]                                                                   # the steps after it still ran
    assert sum("«ежедневный сбор и отчёт»: KeyError" in text for text in bot.messages) == 1


async def test_a_collection_whose_failure_cannot_even_be_counted_is_told(bot, config, db, monkeypatch):
    """The disk is full: the notice of the second day would never come, because no day is ever counted."""
    async def full(*args, **kwargs):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(scheduler, "collect_and_report", full)
    monkeypatch.setattr(db, "set_setting", full)
    jobs = AsyncIOScheduler(timezone="UTC")
    start.watch_jobs(jobs, start.job_teller(bot, config, db))
    jobs.start()
    try:
        for _ in range(2):
            jobs.add_job(scheduler._scheduled_job, args=[bot, config, db, jobs], id="scheduled_report")
            for _ in range(20):
                await asyncio.sleep(0.05)
    finally:
        jobs.shutdown(wait=False)
    assert [("«ежедневный сбор и отчёт»: OperationalError" in text) for text in bot.messages] == [True]


async def test_a_retry_that_only_filled_data_does_not_end_the_streak(bot, config, db, monkeypatch):
    """The reminder breaks every morning, the retry an hour later goes well and does no reminder: one ⚠️, not one a day."""
    async def collected(*args):
        return scheduler.CollectOutcome()

    async def broken(*args, **kwargs):
        raise KeyError("x")
    monkeypatch.setattr(scheduler, "collect_and_report", collected)
    monkeypatch.setattr(replies, "remind", broken)
    jobs = AsyncIOScheduler(timezone="UTC")
    start.watch_jobs(jobs, start.job_teller(bot, config, db))
    jobs.start()
    try:
        for name in ("scheduled_report", "collect_retry", "scheduled_report"):
            if name == "scheduled_report":
                await db.set_setting(scheduler.LAST_DAILY_RUN_KEY, "")                                   # a new day
            jobs.add_job(scheduler._scheduled_job, args=[bot, config, db, jobs], id=name)
            await asyncio.sleep(0.3)
    finally:
        jobs.shutdown(wait=False)
    assert sum("«ежедневный сбор и отчёт»: KeyError" in text for text in bot.messages) == 1


async def test_a_letter_that_cannot_be_taken_reaches_the_owner(bot, config, db, monkeypatch):
    """A person's mail breaks the bot at every poll: the other one is taken, and the job says it broke."""
    async def fetched(*args):
        return [{"kind": "inbox", "id": "1"}, {"kind": "inbox", "id": "2"}], None

    async def from_mail(bot, config, db, raw):
        if raw["id"] == "1":
            raise KeyError("x")
        return True

    acked = []

    async def ack(session, config, ids):
        acked.extend(ids)
    monkeypatch.setattr(mail, "_fetch", fetched)
    monkeypatch.setattr(mail, "_ack", ack)
    monkeypatch.setattr("bot.inbox.from_mail", from_mail)
    config = dataclasses.replace(config, security_mail_url="https://mail.example", security_mail_token="t")
    with pytest.raises(KeyError):
        await scheduler._mail_job(bot, config, db)
    assert acked == ["2"]


async def test_before_the_first_start_nothing_is_marked_told(bot, config, db):
    """The first collection may come before /start: a dead token is told once there is somebody to tell."""
    nobody = dataclasses.replace(config, admin_chat_id=None)
    outcome = scheduler.CollectOutcome(errors={"linkedin_cookie_expired": True})
    await scheduler.send_alerts(bot, nobody, db, outcome)
    assert bot.messages == []
    await scheduler.send_alerts(bot, config, db, outcome)
    assert len(bot.messages) == 1
    assert await start.job_teller(bot, nobody, db)("mail_check", "KeyError") is False


async def test_a_broken_job_nobody_heard_about_is_told_later():
    told = []

    async def tell(job, why):
        told.append(job)
        return len(told) > 1

    async def broken():
        raise KeyError("x")
    jobs = AsyncIOScheduler(timezone="UTC")
    start.watch_jobs(jobs, tell)
    jobs.start()
    try:
        for _ in range(3):
            jobs.add_job(broken, id="scheduled_report")
            await asyncio.sleep(0.1)
    finally:
        jobs.shutdown(wait=False)
    assert told == ["scheduled_report"] * 2


@pytest.mark.parametrize("flush, refused", [("flush_outbox", "outbox_peek"), ("flush_queue", "quiet_peek")])
async def test_a_queue_the_database_stops_is_a_broken_job(bot, config, db, monkeypatch, flush, refused):
    """The courier swallows what the database refuses: the button needs that, the job of every minute does not."""
    async def no(*args, **kwargs):
        raise StoreRefused("disk is full")
    monkeypatch.setattr(Letters, refused, no)
    await getattr(notifier, flush)(bot, config, db)
    with pytest.raises(StoreRefused):
        await notifier.flush_job(getattr(notifier, flush), bot, config, db)
    monkeypatch.undo()
    await notifier.flush_job(getattr(notifier, flush), bot, config, db)


async def test_a_day_the_machine_slept_through_is_told_a_missed_minute_is_not():
    told = []

    async def tell(job, why):
        told.append((job, why))
        return True

    async def never():
        raise AssertionError("missed, not run")
    jobs = AsyncIOScheduler(timezone="UTC")
    start.watch_jobs(jobs, tell)
    jobs.start()
    try:
        for job in ("scheduled_report", "deploy_watch"):
            jobs.add_job(never, "date", run_date=utcnow() - timedelta(hours=2), id=job, misfire_grace_time=1)
        await asyncio.sleep(0.2)
    finally:
        jobs.shutdown(wait=False)
    assert told == [("scheduled_report", "запуск пропущен, бот в это время не работал")]
