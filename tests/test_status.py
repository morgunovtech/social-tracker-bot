"""«🩺 Все статусы» (bot/status.py): every network, check and delivery, the
green ones too. Green is «ran on time and found nothing», never only «on»: a
check late past its interval is ⚠️ with when it last ran, one not run yet ⏳;
off and not connected are said and not counted."""

from __future__ import annotations

import dataclasses
import json
import re
from datetime import timedelta

from conftest import buttons

from bot import callbacks as cb
from bot import handlers, monitors, status, ui
from bot.db import utc_stamp, utcnow
from bot.monitors import links, mail, outgoing, profile, replies


def _lines(found) -> dict[str, str]:
    """The rows by the start of their text («Профиль», «Telegram»): line."""
    return {row.text.split(" — ")[0]: row.line for rows in found.values() for row in rows}


async def _all_fresh(db, insert, config):
    now = utcnow()
    for day in range(8):
        for platform in ("telegram", "youtube", "linkedin"):
            insert(platform, 1000, day)
    for platform in ("telegram", "youtube"):
        await db.set_setting(profile.checked_key(platform), (now - timedelta(minutes=10)).isoformat())
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": "ok"}}))
    await db.set_setting(links.CHECKED_KEY, (now - timedelta(days=2)).isoformat())
    await db.add_channel_post(-100, 1, "text", now - timedelta(hours=3))
    fresh = {"error": "", "at": utc_stamp(now - timedelta(minutes=20))}
    heard = {**fresh, "source": replies.telegram_source(config)}
    await db.set_setting(replies.STATE_KEY, json.dumps({"youtube": fresh, "telegram": heard}))
    for key in ("2fa", "recovery"):
        for platform in ("telegram", "youtube", "linkedin"):
            await db.set_setting(f"hygiene_{platform}_{key}", "on")


async def test_a_healthy_bot_is_green_line_by_line(db, config, insert):
    await _all_fresh(db, insert, config)
    found = await status.sections(db, config)
    lines = _lines(found)
    assert lines["Telegram"] == "✅ Telegram — 1\xa0000"
    assert lines["Подписчики"].startswith("✅ Подписчики — сбор ")
    assert lines["Сбор данных"] == "✅ Сбор данных — без пропусков"
    assert lines["Профиль"].startswith("✅ Профиль — сверен ")
    assert lines["Ссылки в профилях"] == "✅ Ссылки в профилях — все 1 открываются"
    assert lines["Жизнь канала"].startswith("✅ Жизнь канала — событие ")
    # Off or not connected is a line each, the way to connect it named (1.35.0: «🩺 Проверки»).
    # Nothing is sent out, so there is no line about it; «Для разработчика», which the
    # hosting switched off, is not the owner's to connect and is not listed.
    assert "Отправки наружу" not in lines
    assert lines["Утечки почты"] == "➖ Утечки почты — нужен ключ: 🔌 Подключения → 🔓 Утечки почты"
    assert lines["Поиски в Google"] == "➖ Поиски в Google — не подключено: 🔌 Подключения → 🔎 Репутация"
    assert lines["Комментарии"].startswith("➖ Комментарии — нужно: ключ Claude")
    assert not [row for row in found["Сам бот"] if "Версия" in row.text or "Пишу сразу" in row.text]
    # A line a phone shows whole, but for what a check needs: no status runs past about 40 characters here.
    shown = [row.line for rows in found.values() for row in rows if row.icon != "➖"]
    assert max(len(line) for line in shown) <= 40, max(shown, key=len)
    assert status.tally(found) == "Всё работает: 9 · посмотреть: 1"         # the ❓ of the checklist; in words, not icons


async def test_a_late_check_is_not_green(db, config, insert):
    await _all_fresh(db, insert, config)
    await db.set_setting(profile.checked_key("youtube"), (utcnow() - timedelta(hours=3)).isoformat())
    await db.set_setting(links.CHECKED_KEY, (utcnow() - timedelta(days=9)).isoformat())
    lines = _lines(await status.sections(db, config))
    assert lines["Профиль"].startswith("⚠️ Профиль — YouTube: не сверялся с ")
    assert lines["Ссылки в профилях"].startswith("⚠️ Ссылки в профилях — ")


async def test_before_the_first_run_it_waits_and_off_says_off(db, config, insert):
    insert("telegram", 1000, 0)
    await monitors.set_switch(db, "links", False)
    found = await status.sections(db, config)
    lines = _lines(found)
    assert lines["Профиль"] == "⏳ Профиль — сверю за 30 мин"
    assert lines["Ссылки в профилях"] == "⬜ Ссылки в профилях — выключено"
    assert lines["LinkedIn"] == "⏳ LinkedIn — пока нет данных"
    assert "ждут: " in status.tally(found) and status.tally(found).endswith(" · выключено: 1")


async def test_deliveries_and_the_mail_worker(db, config, insert):
    insert("telegram", 1000, 0)
    cfg = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t",
                              security_mail_url="https://mail.example", security_mail_token="s")
    await outgoing.record(None, cfg, db, outgoing.SITE, None,
                          receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    await db.set_setting(mail.POLLED_KEY, utcnow().isoformat())
    found = await status.sections(db, cfg)
    rows = [row.line for row in found["Проверки"]]
    hhmm = r"\d\d:\d\d"                                               # today: the time alone
    assert any(re.fullmatch(f"✅ Число подписчиков на сайте — {hhmm}", line) for line in rows)
    assert any(re.fullmatch(f"✅ Письма безопасности — воркер {hhmm}", line) for line in rows)

    # A day without a delivery is 🟠; a worker silent for six polls is 🔴.
    state = {"receiver": outgoing._receiver(cfg), "fail_since": (utcnow() - timedelta(days=2)).isoformat(),
             "error": "rejected:401"}
    await db.set_setting(outgoing._key(outgoing.SITE), json.dumps(state))
    await db.set_setting("mail_fail_streak", str(mail.UNREACHABLE_AFTER))
    rows = [row.line for row in (await status.sections(db, cfg))["Проверки"]]
    assert any(line.startswith("🟠 Число подписчиков на сайте — сбой с ") for line in rows)
    assert "🔴 Письма безопасности — воркер молчит 6 опросов" in rows
    # Each line that is not green leads to where it is looked into, each screen once.
    looks = buttons((await ui.checks_screen(db, cfg)).keyboard)
    assert {cb.SETTINGS, cb.MAIL, cb.SECURITY} <= set(looks) and looks[cb.MAIL] == "✉️ Письма безопасности"


async def test_the_screen_the_button_and_the_command(make_update, make_context, db, insert):
    insert("telegram", 1000, 0)
    home = make_update()
    await handlers._reply_screen(home, make_context(), "home")
    assert buttons(home.message.markups[0])[cb.STATUS] == "🩺 Проверки"
    update = make_update(callback=cb.STATUS)
    await handlers.on_callback(update, make_context())
    text = update.callback_query.edits[0]
    assert text.startswith("<b>🩺 Проверки</b> · ") and "\nВсё работает: " in text and "<b>Проверки</b>" in text
    # A line that is not green leads to where it is looked into: here the checklist nobody filled.
    # One switch per check that can run, two a row, then the looks: 🧩 Мониторинги until 1.35.0.
    keyboard = update.callback_query.markups[0]
    shown = buttons(keyboard)
    assert {data: label for data, label in shown.items() if not data.startswith("mod:")} == {
        "sec": "🛡 Безопасность", "home": "🏠 Главная"}
    assert shown["mod:profile"] == "✅ Профиль" and "mod:leaks" not in shown           # not connected: no switch
    assert all(len(row) <= 2 for row in keyboard.inline_keyboard)
    command = make_update(text="/status")
    await handlers._reply_screen(command, make_context(), "st")
    assert command.message.replies[0] == text
    config, _ = handlers._deps(make_context())
    assert (await ui.checks_screen(db, config)).text.split("\n")[1].startswith("Всё работает: ")   # the count first
