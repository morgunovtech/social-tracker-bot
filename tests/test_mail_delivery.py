"""Alert acknowledgement and the poll counter must survive different failures."""

import dataclasses
import logging
from datetime import timedelta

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
    bot.send_message = send
    await poll()
    await poll()
    assert len(bot.messages) == 1 and bot.silent == [source != "worker"]
    bot.send_message = offline
    await poll(False)
    bot.send_message = send
    await poll(False)
    await poll(False)
    assert len(bot.messages) == 2 and bot.messages[-1].startswith("✅")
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
