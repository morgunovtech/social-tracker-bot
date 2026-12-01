"""«🧾 Итоги недели» (bot/summary.py), the weekly report: the week every check
saw, in one message — what needs the owner, the followers with their
highlights, the channel, reputation, security, the bot itself — and a quiet
check as a word in the last line, not a line of its own. The report days send
it; the button and /summary send the same at any moment."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from datetime import timedelta

from conftest import buttons

from bot import callbacks as cb
from bot import handlers, humanize, notifier, reporter, reputation, scheduler, summary, ui
from bot.db import utcnow
from bot.monitors import hygiene, links, outgoing
from bot.monitors.mail import Mail, headline

NBSP = " "


async def _mail_event(db, uid: str, subject: str, days_ago: int = 0) -> None:
    """A security mail logged the way the mail monitor logs it."""
    mail = Mail(id=uid, sender="no-reply@accounts.google.com", subject=subject, text="")
    await db.add_event(uid, "Google", "security_alert", humanize.dump(headline(mail)))
    if days_ago:
        with sqlite3.connect(db._db_path) as conn:
            at = (utcnow() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("UPDATE security_events SET occurred_at = ? WHERE uid = ?", (at, uid))


def _week(insert, platform: str, counts: list[int]) -> None:
    """One row a day, the last count today: counts[0] is len(counts) − 1 days ago."""
    for i, count in enumerate(counts):
        insert(platform, count, len(counts) - 1 - i)


async def test_a_busy_week_in_one_message(db, config, insert):
    _week(insert, "telegram", [1157, 1157, 1156, 1158, 1159, 1156, 1156, 1153])
    _week(insert, "linkedin", [4992, 4997, 5005, 5012, 5018, 5023, 5029, 5033])
    _week(insert, "youtube", [126] * 8)
    await hygiene.set_answer(db, "telegram", hygiene.PASSWORD_KEY, (utcnow() - timedelta(days=394)).date().isoformat())
    now = utcnow()
    await db.add_channel_event(-100, "join", 1, "Ivan", "site", now)
    await db.add_channel_event(-100, "leave", 2, "Pete", "", now)
    await db.add_channel_post(-100, 10, "text", now)
    await db.set_post_reactions(-100, 10, 12, '{"👍": 9, "❤": 3}', now)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, json.dumps({
        "start": "2026-11-21", "end": "2026-11-27", "totals": {"rep_ai": 223}, "before": {"rep_ai": 199}, "failed": {}}))
    await _mail_event(db, "mail:1", "Security alert", days_ago=2)

    text = await summary.build(db, config)
    blocks = text.split("\n\n")
    assert blocks[0].startswith("🧾 Итоги недели · ")
    assert blocks[1] == "🟠 Telegram · пароль не менялся 394 дн."                 # what needs the owner first
    assert blocks[2].splitlines() == [
        f"👥 Подписчики — 6{NBSP}312 · +37 за неделю (+0,6%)",
        f"Telegram 1{NBSP}153 (−4) · YouTube 126 (±0) · LinkedIn 5{NBSP}033 (+41)",
        f"🎯 LinkedIn перешагнул 5{NBSP}000!",
        "🏆 Лидер недели: LinkedIn, +0,8%",
    ]
    assert blocks[3].splitlines() == [
        "📣 Канал за 7 дн.: +1 подписка · −1 отписка · 1 пост · 12 реакций",
        f"🏅 Лучший пост — {now.strftime('%d.%m')}, 👍 9 · ❤ 3: https://t.me/test_channel/10",
        "Откуда пришли: по ссылке «site» — 1",
        "🔎 Репутация 21.11–27.11: ИИ-ассистенты — 223 (+12 %)",
    ]
    assert blocks[4].splitlines()[0] == "🛡 Безопасность: проверено 1 из 11, 1 проблема"
    assert blocks[4].splitlines()[1:] == [
        "🔐 События безопасности за неделю — 1:",
        f"• {(now - timedelta(days=2)).strftime('%d.%m')} 🟠 Google: оповещение безопасности",
    ]
    # Mail is not connected and a profile check saw a change: nothing is «без происшествий» this week.
    assert blocks[5] == "🤖 Бот: сбор без пропусков · сторож не подключён"
    assert len(text) < 1500                                                      # compact: one screen, not a report per check


async def test_a_quiet_week_is_short_and_names_what_was_checked(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    await db.set_setting(links.STATE_KEY, json.dumps({f"https://a{i}.tech": {"state": "ok"} for i in range(3)}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    text = await summary.build(db, config)
    assert "✅ Всё в порядке" in text
    # One network: the total is the network, said once; no change is ±0, without a percentage.
    assert f"👥 Подписчики — 1{NBSP}000 · ±0 за неделю" in text and "Telegram 1" not in text
    assert text.splitlines()[-1] == "✅ Без происшествий: профили, ссылки в профилях (3)"
    assert "🔐" not in text and "🔗" not in text and "💬" not in text and "📣" not in text


async def test_without_data_it_says_so(db, config):
    text = await summary.build(db, config)
    assert text.split("\n\n")[1] == "Данных пока нет — нажми «🔄 Обновить данные» или отправь /now."
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None, linkedin_profile_url=None)
    assert "сначала подключи сеть" in await summary.build(db, bare)


async def test_collection_gaps_count_only_the_days_a_network_could_have_had(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    insert("youtube", 100, 6)           # every day but two
    insert("youtube", 100, 5)
    insert("youtube", 100, 2)
    insert("youtube", 100, 1)
    insert("youtube", 100, 0)
    insert("linkedin", 5000, 2)         # connected two days ago, collected since: no gap
    insert("linkedin", 5001, 1)
    insert("linkedin", 5002, 0)
    text = await summary.build(db, config)
    assert "🤖 Бот: пропуски сбора: YouTube — 2 дн." in text and "LinkedIn —" not in text

    # Before today's collection, today is not missed yet; a number typed by hand has no days to miss.
    with sqlite3.connect(db._db_path) as conn:
        conn.execute("DELETE FROM followers WHERE DATE(collected_at) = DATE('now')")
        conn.execute("UPDATE followers SET source = 'manual' WHERE platform = 'youtube'")
    assert "🤖 Бот: сбор без пропусков" in await summary.build(db, config)


async def test_security_events_put_a_hijack_first_and_stop_at_three(db, config, insert):
    insert("telegram", 1000, 0)
    for i, subject in enumerate(["Security alert"] * 3 + ["Your password has changed"]):
        await _mail_event(db, f"mail:{i}", subject, days_ago=4 - i)
    await _mail_event(db, "mail:old", "Your password has changed", days_ago=9)    # last week: not this one
    text = await summary.build(db, config)
    lines = text.splitlines()
    head = lines.index("🔐 События безопасности за неделю — 4:")
    assert "🔴 Google: похоже на взлом — пароль изменён" in lines[head + 1]
    assert lines[head + 4] == "• …и ещё 1 — в 🛡 Безопасности"
    assert "письма безопасности" not in text and "профили" not in text.splitlines()[-1]


async def test_a_broken_link_and_the_comment_check_get_lines_of_their_own(db, config, insert):
    insert("telegram", 1000, 0)
    await db.set_setting(links.STATE_KEY, json.dumps({
        "https://a.tech": {"state": "ok"}, "https://b.tech": {"state": "broken"},
        "https://c.tech": {"state": "redirect", "final": "c.dev"}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    with_claude = dataclasses.replace(config, anthropic_api_key="k")
    for i, category in enumerate(["ok", "ok", "fraud"]):
        await db.add_review(-200, i, i, "x", "", "", "", category, 90, "")
    await db.add_api_usage("claude-haiku-4-5", 3000, 900)
    text = await summary.build(db, with_claude)
    day = utcnow().strftime("%d.%m")
    assert f"🟠 Ссылки в профилях: 3 — 1 не открывается, 1 через переадресацию · проверка {day}" in text
    assert "💬 Комментарии: проверено 3, отмечено 1 (мошенничество — 1)" in text


async def test_the_bot_line_says_what_lands(db, config, insert):
    insert("telegram", 1000, 0)
    with_site = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t")
    await db.set_setting("watchdog_url", "https://hc-ping.com/1b2c3d4e-5f60-7182")
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": None}))
    await outgoing.record(None, with_site, db, outgoing.SITE, None)
    assert "🤖 Бот: сбор без пропусков · сторож ✅ · цифры на сайт ✅" in await summary.build(db, with_site)
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": "not_found"}))
    await outgoing.record(None, with_site, db, outgoing.SITE, "rejected:401")
    text = await summary.build(db, with_site)
    assert "сторож: check не найден — удалён или ссылка скопирована не целиком · цифры на сайт ⚠️" in text


async def test_week_lines_show_the_nearest_forecast_only(db, insert):
    _week(insert, "telegram", [900 + 10 * i for i in range(8)])     # +70 a week: 1 000 next week
    _week(insert, "youtube", [400 + 5 * i for i in range(8)])       # +35 a week: 500 in 2 weeks: further
    lines = await reporter.week_lines(db, ["telegram", "youtube"])
    assert [line for line in lines if line.startswith("🔮")] == [
        f"🔮 Telegram: 1{NBSP}000 примерно через 1 нед. (+70 в неделю)"]


async def test_the_button_sends_the_weekly_report_now_even_through_a_mute(
        make_update, make_context, bot, db, insert):
    assert cb.SUMMARY not in buttons((await ui.home(db, handlers._deps(make_context())[0])).keyboard)  # nothing yet
    insert("telegram", 990, 1)
    insert("telegram", 1000, 0)
    home = make_update()
    await handlers.cmd_home(home, make_context())
    assert buttons(home.message.markups[0])[cb.SUMMARY] == "🧾 Итоги недели"

    await notifier.set_mute(db, timedelta(hours=8))
    update = make_update(callback=cb.SUMMARY)
    await handlers.on_callback(update, make_context())
    assert update.callback_query.answers == [{"text": "🧾 Итоги недели — ниже", "show_alert": False}]
    assert update.callback_query.edits == []                    # the home screen stays as it is
    (text,) = bot.messages
    assert text.startswith("🧾 Итоги недели · ") and bot.silent == [True]
    assert set(buttons(bot.markups[0])) == {"open:dyn", "open:sec", "open:ch"}   # the scheduled report's row
    assert len(bot.photos) == 1                                  # and its chart: the same report, asked for

    await handlers.cmd_summary(make_update(text="/summary"), make_context())
    assert len(bot.messages) == 2 and bot.messages[1].startswith("🧾 Итоги недели · ")


async def test_the_report_day_sends_the_same_and_short_mode_shortens_only_a_quiet_week(bot, config, db, insert):
    _week(insert, "telegram", [1000] * 8)
    await scheduler.send_report(bot, config, db)
    assert bot.messages[0].startswith("🧾 Итоги недели · ") and len(bot.photos) == 1

    await db.set_setting("quiet_if_no_change", "1")
    bot.messages.clear()
    await scheduler.send_report(bot, config, db)
    assert bot.messages == ["😴 Без изменений за неделю — всё стабильно ✅"]
    await scheduler.send_report(bot, config, db, asked=True)          # asked for: the report is whole
    assert bot.messages[-1].startswith("🧾 Итоги недели · ")

    # An open 🟠 would make «всё стабильно» untrue: the report is sent whole.
    await hygiene.set_answer(db, "telegram", hygiene.PASSWORD_KEY, (utcnow() - timedelta(days=400)).date().isoformat())
    assert not await summary.is_quiet(db, config)
    bot.messages.clear()
    await scheduler.send_report(bot, config, db)
    assert bot.messages[0].startswith("🧾 Итоги недели · ")


async def test_before_the_first_collection_it_says_why_there_is_no_data(db, config):
    from bot import tofs_status

    with_instagram = dataclasses.replace(config, instagram_username="semyon")
    await tofs_status.remember_errors(db, {"instagram_token_missing": True})
    text = await summary.build(db, with_instagram)
    assert text.split("\n\n")[1:] == ["🟠 Instagram: нет токена — пришли его через /igtoken",
                                       "Данных пока нет — нажми «🔄 Обновить данные» или отправь /now."]
    assert "в порядке" not in text
