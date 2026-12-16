"""The home screen (bot/ui.py home) and what needs the owner (bot/attention.py):
the open problems of every check first, the most urgent on top, then the
networks a line each, the channel, the reputation report and the security
score — and nothing said as fine before anything was checked."""

from __future__ import annotations

import dataclasses
import json
from datetime import timedelta

from conftest import buttons, mail_event

from bot import attention, humanize, reputation, ui
from bot.db import utcnow
from bot.monitors import hygiene, outgoing
from bot.reporter import day_month

NBSP = " "


async def test_nothing_is_called_fine_before_the_first_collection(db, config):
    screen = await ui.home(db, config)
    assert screen.text.startswith("<b>📊 Соцсети</b>")
    assert "в порядке" not in screen.text
    assert "Данных пока нет — нажми «🔄 Обновить данные»" in screen.text


async def test_a_quiet_day_is_one_fine_line_and_a_line_per_network(db, config, insert):
    for days_ago, count in ((30, 980), (7, 990), (1, 1000), (0, 1000)):
        insert("telegram", count, days_ago)
    insert("youtube", 126, 0)
    text = (await ui.home(db, config)).text
    assert text.startswith(f"<b>📊 Соцсети · 1{NBSP}126 подписчиков</b>\n\n✅ Всё в порядке\n")
    # One change per network — the week, the report's number — and no sparkline (until 1.27.0: the day, the week, ▁▂▄█).
    assert f"Telegram — 1{NBSP}000" in text and "· +10 за неделю" in text and "за день" not in text and "▁" not in text
    assert "YouTube — 126\n" in text                                    # nothing to compare with yet
    # The highlights are the scheduled report's, not the dashboard's.
    assert "🏆" not in text and "🎯" not in text
    assert "🛡 Безопасность: пока ничего не проверено" in text and "/security" not in text


async def test_a_security_mail_stays_on_top_until_security_is_opened(db, config, insert):
    insert("telegram", 1000, 0)
    await mail_event(db, "mail:old", "Security alert", days_ago=8)       # past the week: not on top
    await mail_event(db, "mail:new", "Security alert")
    screen = await ui.home(db, config)
    top = screen.text.split("\n")[2]
    assert top.startswith("🟠 Google:") and top.endswith(day_month(utcnow().date()))
    assert screen.text.count("🟠 Google:") == 1 and "✅ Остальное в порядке" in screen.text
    assert "sec" in buttons(screen.keyboard)                     # the home screen's own button opens it
    await ui.security(db, config)                                # the owner looked
    assert "🟠 Google:" not in (await ui.home(db, config)).text


async def test_sign_ins_logged_as_a_hijack_read_as_one_orange_line(db, config, insert):
    # Production on 2026-12-15: two LinkedIn sign-ins the owner made, stored by
    # 1.33 as «похоже на взлом», took two 🔴 lines of the home screen.
    insert("telegram", 1000, 0)
    old = humanize.dump(humanize.phrase("{icon} {network}: {hijack} — {title}", icon="🔴", network="LinkedIn",
                                        hijack=humanize.phrase("похоже на взлом"),
                                        title=humanize.phrase("новый вход в аккаунт")))
    await db.add_event("mail:li1", "LinkedIn", "new_login", old)
    await db.add_event("mail:li2", "LinkedIn", "new_login", old)
    text = (await ui.home(db, config)).text
    assert f"🟠 LinkedIn: новый вход в аккаунт ×2 — {day_month(utcnow().date())}" in text
    assert "похоже на взлом" not in text and text.count("новый вход") == 1


async def test_the_checklist_problem_is_on_top_and_the_score_below(db, config, insert):
    insert("telegram", 1000, 0)
    changed = utcnow().date() - timedelta(days=393)
    await hygiene.mark_from_mail(db, "telegram", hygiene.PASSWORD_KEY, changed.isoformat(), changed)
    text = (await ui.home(db, config)).text
    assert "🟠 Telegram: пароль не менялся 393 дн." in text
    assert "🛡 Безопасность: проверено 1 из" in text and "🛡 Безопасность: проверено 1 из 14, 🟠" not in text


async def test_the_worst_comes_first_three_at_most(db, config, insert):
    with_site = dataclasses.replace(config, site_ingest_url="https://example.test/ingest", site_ingest_token="x")
    insert("telegram", 1000, 0)
    # The profile of the channel stopped being readable: 🔴, the most urgent.
    await db.set_setting("profile_fail_telegram", "99")
    # A security mail today: 🟠.
    await mail_event(db, "mail:1", "Security alert")
    # The site has refused the counts for two days: 🟠, fixed in ⚙️ Настройки.
    await outgoing.record(None, with_site, db, outgoing.SITE, "rejected:401")
    state = await outgoing.state(db, outgoing.SITE)
    state["fail_since"] = (utcnow() - timedelta(days=2)).isoformat()
    await db.set_setting(outgoing._key(outgoing.SITE), json.dumps(state))
    # The reputation report's Yandex source wants a right: 🟠, the fourth.
    await db.set_setting("rep_yandex_token", "y0_token")
    await db.set_setting(reputation.LAST_KEY, json.dumps({
        "start": "2026-11-21", "end": "2026-11-27", "totals": {"rep_ai": 223}, "failed": {"rep_yandex": "yandex_rights"}}))
    screen = await ui.home(db, with_site)
    lines = screen.text.split("\n")
    assert lines[2].startswith("🔴 Telegram: профиль не читается")
    assert lines[3].startswith("🟠 Google:") and lines[4].startswith("🟠 Цифры на сайт: не доходят — отвечает ошибкой 401")
    assert lines[5] == "…и ещё 1" and lines[6] == "✅ Остальное в порядке"
    assert "🤖 ИИ-ассистенты открывали твои страницы 223 раза" in screen.text
    # 🔴 is fixed on 🔌 Подключения, which the home screen's own buttons open: no extra row.
    assert screen.keyboard.inline_keyboard[0][0].callback_data == "now"


async def test_a_problem_on_a_screen_home_has_no_button_for_gets_one(db, config, insert):
    insert("telegram", 1000, 0)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, json.dumps({
        "start": "2026-11-21", "end": "2026-11-27", "totals": {}, "failed": {"rep_ai": "rejected:403"}}))
    screen = await ui.home(db, config)
    assert "⚠️ Cloudflare: отчёт о репутации без данных — отвечает ошибкой 403" in screen.text
    first_row = screen.keyboard.inline_keyboard[0]
    assert (first_row[0].text, first_row[0].callback_data) == ("⚠️ 🔎 Репутация", "rep")
    # The key sent again and accepted: the failure no longer stands.
    await reputation.forget_failure(db, "rep_ai")
    screen = await ui.home(db, config)
    assert "Cloudflare" not in screen.text and screen.keyboard.inline_keyboard[0][0].callback_data == "now"


async def test_the_reputation_line_has_a_button_to_its_details(db, config, insert):
    """The owner saw «🔎 Репутация …» on the home screen and could not find the
    details: they were behind 🔌 Подключения → 🔎 Репутация → «📨 Отчёт сейчас»
    (until 1.32.0). The line now comes with a button to the screen that shows
    them — one button: a failed source no longer adds «⚠️ 🔎 Репутация» on top."""
    insert("telegram", 1000, 0)
    screen = await ui.home(db, config)
    assert "rep" not in buttons(screen.keyboard)                           # nothing connected: no button
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting("rep_yandex_token", "y0_token")
    await db.set_setting(reputation.LAST_KEY, json.dumps({
        "start": "2026-11-21", "end": "2026-11-27", "totals": {"rep_ai": 223}, "failed": {"rep_yandex": "yandex_rights"}}))
    screen = await ui.home(db, config)
    assert "🤖 ИИ-ассистенты открывали твои страницы 223 раза" in screen.text
    rows = [[b.callback_data for b in row] for row in screen.keyboard.inline_keyboard]
    assert rows[0] == ["now"] and ["dyn", "sec", "rep"] in rows
    assert sum(row.count("rep") for row in rows) == 1


async def test_the_mailbox_that_refuses_its_password_is_said(db, config, insert):
    from bot import mailbox

    with_box = dataclasses.replace(config, mailbox_address="bot@example.test", mailbox_password="app")
    insert("telegram", 1000, 0)
    await db.set_setting(mailbox.ERROR_KEY, mailbox.AUTH)
    screen = await ui.home(db, with_box)
    assert "🟠 Почта для писем безопасности не принимает пароль приложения" in screen.text
    assert screen.keyboard.inline_keyboard[0][0].callback_data == "mail"


async def test_items_are_ranked_critical_warning_unchecked():
    ranked = sorted(
        [attention.Item("unchecked", "c", "rep"), attention.Item("warning", "b", "sec"),
         attention.Item("critical", "a", "conn")],
        key=lambda item: attention._ORDER[item.level],
    )
    assert [item.line for item in ranked] == ["🔴 a", "🟠 b", "⚠️ c"]
