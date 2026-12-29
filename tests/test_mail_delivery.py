"""Alert acknowledgement and the poll counter must survive different failures."""

import dataclasses
import logging
from datetime import UTC, datetime, timedelta

import pytest

from bot import mailbox, notifier
from bot.db import Database
from bot.monitors import mail


@pytest.mark.parametrize("source, threshold", [
    ("worker", mail.UNREACHABLE_AFTER),
    (mailbox.AUTH, mailbox.AUTH_AFTER),
    (mailbox.NETWORK, mailbox.UNREACHABLE_AFTER),
])
async def test_retry_outage_and_recovery_after_restart(bot, config, db, source, threshold):
    cfg = dataclasses.replace(config, mailbox_address="reader@example.test")
    send = bot.send_message

    async def offline(**kwargs):
        raise RuntimeError("simulated interruption")

    async def back():
        bot.send_message = send
        await notifier.flush_outbox(bot, cfg, db)

    async def poll(error=True):
        if source == "worker":
            await mail._track_reachability(bot, cfg, db, "HTTP 500" if error else None)
        else:
            await mailbox._track(bot, cfg, db, mailbox.MailboxError(source) if error else None)

    for _ in range(threshold - 1):
        await poll()
    assert not bot.messages
    bot.send_message = offline
    await poll()
    db = Database(cfg.db_path)
    await poll()
    assert not bot.messages                            # it waits on the disk, also over a restart
    await back()
    await poll()
    assert len(bot.messages) == 1 and bot.messages[0].startswith("⏳ Задержалось с ")
    assert len(bot.messages) == 1 and bot.silent == [source != "worker"]
    bot.send_message = offline
    bot.edit_message_text = offline
    await poll(False)
    await back()
    await poll(False)
    assert len(bot.messages) == 2 and "\n✅" in bot.messages[-1]
    assert not await db.peek_notifications()


async def test_recovery_before_first_delivery_is_a_single_summary(bot, config, db):
    no_owner = dataclasses.replace(config, admin_chat_id=None)
    for _ in range(mail.UNREACHABLE_AFTER):
        await mail._track_reachability(bot, no_owner, db, "HTTP 500")
    assert not bot.messages
    for _ in range(2):
        await mail._track_reachability(bot, config, db, None)
    assert len(bot.messages) == 1 and "не дошло вовремя" in bot.messages[0]
    assert "снова отвечает" in bot.messages[0]


async def test_queued_once_without_mail_in_logs(bot, config, db, caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    cfg = dataclasses.replace(config, mailbox_address="reader@example.test")
    await notifier.set_mute(db, timedelta(hours=1))
    for _ in range(mailbox.AUTH_AFTER + 2):
        await mailbox._track(bot, cfg, db, mailbox.MailboxError(mailbox.AUTH))
    assert len(await db.peek_notifications()) == 1 and not bot.messages

    async def malformed(*args):
        return [{"from": cfg.mailbox_address, "text": "synthetic mail body"}], ""

    monkeypatch.setattr(mail, "_fetch", malformed)
    await mail.check(bot, cfg, db, None)
    assert "Malformed mail" in caplog.text
    assert cfg.mailbox_address not in caplog.text and "synthetic mail body" not in caplog.text


@pytest.mark.parametrize("worker", [True, False])
@pytest.mark.parametrize("still_down", [True, False])
async def test_upgrade_keeps_outage_and_first_recovery_time(bot, config, db, monkeypatch, worker, still_down):
    now = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    source = mail if worker else mailbox
    monkeypatch.setattr(source, "utcnow", lambda: now)
    streak = "mail_fail_streak" if worker else mailbox.NET_STREAK
    since = "mail_fail_since" if worker else mailbox.NET_SINCE
    last = "mail_fail_last" if worker else mailbox.NET_LAST
    await db.set_setting(streak, str(mail.UNREACHABLE_AFTER))
    await db.set_setting(since, (now - timedelta(minutes=30)).isoformat())
    await db.set_setting(last, (now - mail.POLL_INTERVAL).isoformat())

    async def poll(fail=False):
        if worker:
            await mail._track_reachability(bot, config, db, "HTTP 500" if fail else None)
        else:
            await mailbox._track(bot, config, db, mailbox.MailboxError(mailbox.NETWORK) if fail else None)

    if still_down:
        await poll(True)
    assert not bot.messages
    with monkeypatch.context() as patch:
        async def offline(*args, **kwargs):
            return False

        patch.setattr(notifier, "send", offline)
        await poll()
    now += timedelta(hours=1)
    await poll()
    await poll()
    assert len(bot.messages) == 1 and bot.messages[0].startswith("✅")
    assert "30 мин" in bot.messages[0] and "я не проверял" not in bot.messages[0]


@pytest.mark.parametrize("worker", [True, False])
async def test_new_failure_before_recovery_delivery_keeps_the_first_outage(bot, config, db, monkeypatch, worker):
    now = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    source = mail if worker else mailbox
    monkeypatch.setattr(source, "utcnow", lambda: now)
    cfg = dataclasses.replace(config, mailbox_address="reader@example.test")

    async def poll(fail=False):
        if worker:
            await mail._track_reachability(bot, cfg, db, "HTTP 500" if fail else None)
        else:
            await mailbox._track(bot, cfg, db, mailbox.MailboxError(mailbox.NETWORK) if fail else None)

    for _ in range(mail.UNREACHABLE_AFTER):
        await poll(True)
        now += mail.POLL_INTERVAL
    assert len(bot.messages) == 1
    with monkeypatch.context() as patch:
        async def offline(*args, **kwargs):
            return False

        patch.setattr(notifier, "send", offline)
        await poll()
    # A new failure series starts before the recovery notice is delivered.
    now += timedelta(hours=2)
    await poll(True)
    now += mail.POLL_INTERVAL
    await poll()
    end = (bot.messages[1:] or [text for _, text, _ in bot.edits])[0]       # a 🟠 or ⚠️ gets its end written into it
    assert end.startswith("✅")
    assert "30 мин" in end.split("\n")[0]


@pytest.mark.parametrize("worker", [True, False])
async def test_a_later_outage_reports_its_own_length(bot, config, db, monkeypatch, worker):
    now = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    source = mail if worker else mailbox
    monkeypatch.setattr(source, "utcnow", lambda: now)
    cfg = dataclasses.replace(config, mailbox_address="reader@example.test")
    real_send = notifier.send

    async def refused(*args, **kwargs):
        return False

    async def poll(fail=False):
        if worker:
            await mail._track_reachability(bot, cfg, db, "HTTP 500" if fail else None)
        else:
            await mailbox._track(bot, cfg, db, mailbox.MailboxError(mailbox.NETWORK) if fail else None)

    # Outage A (30 min): neither its alert nor its recovery gets through.
    monkeypatch.setattr(notifier, "send", refused)
    for _ in range(mail.UNREACHABLE_AFTER):
        await poll(True)
        now += mail.POLL_INTERVAL
    await poll()
    # Outage B (60 min): its alert gets through.
    monkeypatch.setattr(notifier, "send", real_send)
    now += timedelta(hours=2)
    for _ in range(2 * mail.UNREACHABLE_AFTER):
        await poll(True)
        now += mail.POLL_INTERVAL
    await poll()
    end = (bot.messages[1:] or [text for _, text, _ in bot.edits])[0]       # a 🟠 or ⚠️ gets its end written into it
    assert end.startswith("✅")
    assert "1 ч" in end.split("\n")[0] and "30 мин" not in end.split("\n")[0]


async def test_restore_excludes_mail_delivery_state(db, tmp_path):
    source = Database(str(tmp_path / "old.db"))
    await source.init()
    keys = (mail.WORKER_ALERTED, mail.WORKER_ALERTED + "_outage", mailbox.NET_ALERTED, mailbox.AUTH_ALERTED)
    for key in keys:
        await source.set_setting(key, "1")
    await source.set_setting("report_time", "10:25")
    await db.restore_from(source._db_path)
    assert await db.get_setting("report_time") == "10:25"
    for key in keys:
        assert await db.get_setting(key) is None
