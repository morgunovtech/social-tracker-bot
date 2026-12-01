"""«🩺 Все статусы» (bot/status.py): every network, check and delivery, the
green ones too. Green is «ran on time and found nothing», never only «on»: a
check late past its interval is ⚠️ with when it last ran, one not run yet ⏳;
off and not connected are said and not counted."""

from __future__ import annotations

import dataclasses
import json
from datetime import timedelta

from conftest import buttons

from bot import callbacks as cb
from bot import handlers, monitors, status, ui
from bot.db import utcnow
from bot.monitors import links, mail, outgoing, profile


def _lines(found) -> dict[str, str]:
    """The rows by the start of their text («Профиль», «Telegram»): line."""
    return {row.text.split(" — ")[0]: row.line for rows in found.values() for row in rows}


async def _all_fresh(db, insert):
    now = utcnow()
    for day in range(8):
        for platform in ("telegram", "youtube", "linkedin"):
            insert(platform, 1000, day)
    for platform in ("telegram", "youtube"):
        await db.set_setting(profile.checked_key(platform), (now - timedelta(minutes=10)).isoformat())
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": "ok"}}))
    await db.set_setting(links.CHECKED_KEY, (now - timedelta(days=2)).isoformat())
    await db.add_channel_post(-100, 1, "text", now - timedelta(hours=3))
    for key in ("2fa", "recovery"):
        for platform in ("telegram", "youtube", "linkedin"):
            await db.set_setting(f"hygiene_{platform}_{key}", "on")


async def test_a_healthy_bot_is_green_line_by_line(db, config, insert):
    await _all_fresh(db, insert)
    found = await status.sections(db, config)
    lines = _lines(found)
    assert lines["Telegram"].startswith("✅ Telegram — 1\xa0000 · собрано ")
    assert lines["Подписчики"].startswith("✅ Подписчики — сверяю при каждом сборе, последний — ")
    assert lines["Сбор данных"].startswith("✅ Сбор данных — без пропусков за неделю")
    assert lines["Профиль"].startswith("✅ Профиль — каждые 30 мин, последний раз ")
    assert lines["Ссылки в профилях"].startswith("✅ Ссылки в профилях — все 1 открываются; проверка ")
    assert lines["Жизнь канала"].startswith("✅ Жизнь канала — последнее событие ")
    # Off or not connected is a choice, said and not counted.
    assert lines["Письма безопасности"] == "➖ Письма безопасности — не подключено"
    assert lines["Поиски в Google"] == "➖ Поиски в Google — нет ключа"
    assert lines["Отправки наружу"] == "➖ Отправки наружу — отправлять некуда: ни сайт, ни сторож не заданы"
    assert "🟠" not in status.tally(found) and "⚠️" not in status.tally(found)


async def test_a_late_check_is_not_green(db, config, insert):
    await _all_fresh(db, insert)
    await db.set_setting(profile.checked_key("youtube"), (utcnow() - timedelta(hours=3)).isoformat())
    await db.set_setting(links.CHECKED_KEY, (utcnow() - timedelta(days=9)).isoformat())
    lines = _lines(await status.sections(db, config))
    assert lines["Профиль"].startswith("⚠️ Профиль — каждые 30 мин, но YouTube не сверялись с ")
    assert lines["Ссылки в профилях"].startswith("⚠️ Ссылки в профилях — ")


async def test_before_the_first_run_it_waits_and_off_says_off(db, config, insert):
    insert("telegram", 1000, 0)
    await monitors.set_switch(db, "links", False)
    found = await status.sections(db, config)
    lines = _lines(found)
    assert lines["Профиль"] == "⏳ Профиль — первая сверка — в течение 30 мин"
    assert lines["Ссылки в профилях"] == "⬜ Ссылки в профилях — выключено"
    assert lines["LinkedIn"] == "⏳ LinkedIn — пока нет данных"
    assert "⏳" in status.tally(found)


async def test_deliveries_and_the_mail_worker(db, config, insert):
    insert("telegram", 1000, 0)
    cfg = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t",
                              security_mail_url="https://mail.example", security_mail_token="s")
    await outgoing.record(None, cfg, db, outgoing.SITE, None)
    await db.set_setting(mail.POLLED_KEY, utcnow().isoformat())
    found = await status.sections(db, cfg)
    rows = [row.line for row in found["Проверки"]]
    assert any(line.startswith("✅ Отправки наружу — цифры на сайт (s.example): последняя удачная сегодня") for line in rows)
    assert any(line.startswith("✅ Письма безопасности — воркер ответил сегодня") for line in rows)

    # A day without a delivery is 🟠; a worker silent for six polls is 🔴.
    state = {"fail_since": (utcnow() - timedelta(days=2)).isoformat(), "error": "rejected:401"}
    await db.set_setting(outgoing._key(outgoing.SITE), json.dumps(state))
    await db.set_setting("mail_fail_streak", str(mail.UNREACHABLE_AFTER))
    rows = [row.line for row in (await status.sections(db, cfg))["Проверки"]]
    assert any(line.startswith("🟠 Отправки наружу — цифры на сайт (s.example): не доходят с ") for line in rows)
    assert "🔴 Письма безопасности — воркер не отвечает, 6 опросов подряд" in rows


async def test_the_screen_the_button_and_the_command(make_update, make_context, db, insert):
    insert("telegram", 1000, 0)
    home = make_update()
    await handlers.cmd_home(home, make_context())
    assert buttons(home.message.markups[0])[cb.STATUS] == "🩺 Все статусы"
    update = make_update(callback=cb.STATUS)
    await handlers.on_callback(update, make_context())
    text = update.callback_query.edits[0]
    assert text.startswith("<b>🩺 Все статусы</b> · ") and "\n✅ " in text and "<b>Проверки</b>" in text
    assert buttons(update.callback_query.markups[0]) == {"home": "🏠 Главная"}
    command = make_update(text="/status")
    await handlers.cmd_status(command, make_context())
    assert command.message.replies[0] == text
    config, _ = handlers._deps(make_context())
    assert (await ui.status_screen(db, config)).text.split("\n")[1].startswith("✅ ")   # the count first
