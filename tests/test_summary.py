"""«🧾 Итоги недели» (bot/summary.py), the weekly report: the week every check
saw, in one message — what needs the owner, the followers with their
highlights, the channel, reputation, security, the bot itself — and a quiet
check as a word in «Без происшествий», not a line of its own. The report days
send it; the button and /summary send the same at any moment.

Telegram HTML, a fact a line: the first version joined facts with «·» and a
phone broke the lines in the middle of a network and its number (1.21.0)."""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
from datetime import timedelta

from conftest import buttons

from bot import callbacks as cb
from bot import handlers, humanize, notifier, reporter, reputation, scheduler, summary, ui
from bot.db import utcnow
from bot.monitors import hygiene, links, outgoing
from bot.monitors.mail import Mail, headline

NBSP = " "
# A phone shows about 35 characters of a message line; a line of the report
# may wrap once (a long link name, a quoted change), never break a list.
PHONE_LINE = 48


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


def _plain(text: str) -> str:
    """The message as the reader sees it: no tags."""
    return re.sub(r"<[^>]+>", "", text)


def _section(text: str, title: str) -> list[str]:
    """The lines under a bold title, up to the next blank line."""
    block = next(b for b in text.split("\n\n") if b.startswith(f"<b>{title}"))
    return block.splitlines()


async def test_a_busy_week_a_fact_a_line(db, config, insert):
    _week(insert, "telegram", [1157, 1157, 1156, 1158, 1159, 1156, 1156, 1153])
    _week(insert, "linkedin", [4992, 4997, 5005, 5012, 5018, 5023, 5029, 5033])
    _week(insert, "youtube", [126] * 8)
    await hygiene.set_answer(db, "telegram", hygiene.PASSWORD_KEY, (utcnow() - timedelta(days=394)).date().isoformat())
    now = utcnow()
    await db.add_channel_event(-100, "join", 1, "Ivan", "site", now)
    await db.add_channel_event(-100, "leave", 2, "Pete", "", now)
    await db.add_channel_post(-100, 10, "text", now)
    await db.set_post_reactions(-100, 10, 12, '{"👍": 6, "❤": 3, "🔥": 2, "🙏": 1}', now)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, json.dumps({
        "start": "2026-11-21", "end": "2026-11-27", "totals": {"rep_ai": 223}, "before": {"rep_ai": 199}, "failed": {}}))
    await _mail_event(db, "mail:1", "Security alert", days_ago=2)

    text = await summary.build(db, config)
    blocks = text.split("\n\n")
    assert blocks[0].startswith("<b>🧾 Итоги недели</b> · ")
    assert blocks[1] == "🟠 Telegram · пароль не менялся 394 дн."                 # what needs the owner first
    assert blocks[2].splitlines() == [
        f"<b>👥 Подписчики — 6{NBSP}312</b>",
        "+37 за неделю (+0,6%)",
        f"Telegram — 1{NBSP}153 · −4",                                         # a network a line
        "YouTube — 126 · ±0",
        f"LinkedIn — 5{NBSP}033 · +41",
        f"🎯 LinkedIn перешагнул 5{NBSP}000!",
        "🏆 Лидер недели: LinkedIn, +0,8%",
    ]
    assert _section(text, "📣 Канал") == [
        "<b>📣 Канал</b>",
        "+1 подписка · −1 отписка",
        "1 пост · 12 реакций",
        # The link under its words; the emoji are on the 📣 Канал screen.
        f'<a href="https://t.me/test_channel/10">Лучший пост</a> {now.strftime("%d.%m")} — 12 реакций',
        "Пришли: 1 по ссылке «site»",
    ]
    assert _section(text, "🔎 Репутация") == ["<b>🔎 Репутация</b> · 21.11–27.11", "ИИ-ассистенты — 223 (+12 %)"]
    assert _section(text, "🛡 Безопасность") == [
        "<b>🛡 Безопасность</b>",
        "Чек-лист: 1 из 11, 1 проблема",
        "🔐 События за неделю — 1:",
        f"• {(now - timedelta(days=2)).strftime('%d.%m')} 🟠 Google: оповещение безопасности",
    ]
    assert _section(text, "🤖 Бот") == ["<b>🤖 Бот</b>", "✅ Сбор без пропусков", "➖ Сторож не подключён"]
    lines = _plain(text).splitlines()
    assert max(len(line) for line in lines) <= PHONE_LINE, max(lines, key=len)


async def test_names_and_quotes_are_escaped(db, config, insert):
    """A link's name and a profile change are other people's text in an HTML message."""
    insert("telegram", 1000, 0)
    await db.add_channel_event(-100, "join", 1, "Ivan", "<b>promo</b> & co", utcnow())
    line = humanize.phrase("{icon} {platform}: {field} — «{before}» → «{after}»", icon="🟠", platform="Telegram",
                           field=humanize.phrase("название канала"), before="a", after="<i>x</i>")
    await db.add_event("profile:telegram:1", "Telegram", "profile", humanize.dump(line))
    text = await summary.build(db, config)
    assert "1 по ссылке «&lt;b&gt;promo&lt;/b&gt; &amp; co»" in text and "&lt;i&gt;x&lt;/i&gt;" in text
    assert "<i>" not in text and "<b>promo" not in text


async def test_a_quiet_week_is_short_and_names_what_was_checked(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    await db.set_setting(links.STATE_KEY, json.dumps({f"https://a{i}.tech": {"state": "ok"} for i in range(3)}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    text = await summary.build(db, config)
    assert "✅ Всё в порядке" in text
    # One network: the total is the network, said once; no change is ±0.
    assert f"<b>👥 Подписчики — 1{NBSP}000</b>\n±0 за неделю" in text and "Telegram —" not in text
    assert _section(text, "🛡 Безопасность")[-1] == "✅ Без происшествий: профили, ссылки в профилях (3)"
    assert "🔐" not in text and "💬" not in text and "📣" not in text


async def test_without_data_it_says_so(db, config):
    text = await summary.build(db, config)
    assert text.split("\n\n")[1] == "Данных пока нет — нажми «🔄 Обновить данные» или отправь /now."
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None, linkedin_profile_url=None)
    assert "сначала подключи сеть" in await summary.build(db, bare)


async def test_before_the_first_collection_it_says_why_there_is_no_data(db, config):
    from bot import tofs_status

    with_instagram = dataclasses.replace(config, instagram_username="semyon")
    await tofs_status.remember_errors(db, {"instagram_token_missing": True})
    text = await summary.build(db, with_instagram)
    assert text.split("\n\n")[1:] == ["🟠 Instagram: нет токена — пришли его через /igtoken",
                                       "Данных пока нет — нажми «🔄 Обновить данные» или отправь /now."]
    assert "в порядке" not in text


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
    assert "⚠️ Пропуски сбора: YouTube — 2 дн." in _section(text, "🤖 Бот") and "LinkedIn — 5" not in text.split("🤖")[1]

    # Before today's collection, today is not missed yet; a number typed by hand has no days to miss.
    with sqlite3.connect(db._db_path) as conn:
        conn.execute("DELETE FROM followers WHERE DATE(collected_at) = DATE('now')")
        conn.execute("UPDATE followers SET source = 'manual' WHERE platform = 'youtube'")
    assert "✅ Сбор без пропусков" in _section(await summary.build(db, config), "🤖 Бот")


async def test_security_events_put_a_hijack_first_and_stop_at_three(db, config, insert):
    insert("telegram", 1000, 0)
    for i, subject in enumerate(["Security alert"] * 3 + ["Your password has changed"]):
        await _mail_event(db, f"mail:{i}", subject, days_ago=4 - i)
    await _mail_event(db, "mail:old", "Your password has changed", days_ago=9)    # last week: not this one
    lines = _section(await summary.build(db, config), "🛡 Безопасность")
    head = lines.index("🔐 События за неделю — 4:")
    assert "🔴 Google: похоже на взлом — пароль изменён" in lines[head + 1]
    assert lines[head + 4] == "• …и ещё 1 — в 🛡 Безопасности"
    assert not any(line.startswith("✅ Без происшествий") and "профили" in line for line in lines)


async def test_a_broken_link_and_the_comment_check_get_lines_of_their_own(db, config, insert):
    insert("telegram", 1000, 0)
    await db.set_setting(links.STATE_KEY, json.dumps({
        "https://a.tech": {"state": "ok"}, "https://b.tech": {"state": "broken"},
        "https://c.tech": {"state": "redirect", "final": "c.dev"}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    with_claude = dataclasses.replace(config, anthropic_api_key="k")
    for i, category in enumerate(["ok", "ok", "fraud"]):
        await db.add_review(-200, i, i, "x", "", "", "", category, 90, "")
    lines = _section(await summary.build(db, with_claude), "🛡 Безопасность")
    assert "🟠 Ссылки в профилях: 1 не открывается, 1 через переадресацию" in lines
    assert "💬 Комментарии: 3, отмечено 1 (мошенничество — 1)" in lines


async def test_the_bot_section_says_what_lands(db, config, insert):
    insert("telegram", 1000, 0)
    with_site = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t")
    await db.set_setting("watchdog_url", "https://hc-ping.com/1b2c3d4e-5f60-7182")
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": None}))
    await outgoing.record(None, with_site, db, outgoing.SITE, None)
    assert _section(await summary.build(db, with_site), "🤖 Бот") == [
        "<b>🤖 Бот</b>", "✅ Сбор без пропусков", "✅ Сторож на связи", "✅ Цифры на сайт доходят"]
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": "not_found"}))
    await outgoing.record(None, with_site, db, outgoing.SITE, "rejected:401")
    lines = _section(await summary.build(db, with_site), "🤖 Бот")
    assert "⚠️ Сторож: check не найден — удалён или ссылка скопирована не целиком" in lines
    assert "⚠️ Цифры на сайт не доходят" in lines


async def test_week_lines_show_the_nearest_forecast_only(db, insert):
    _week(insert, "telegram", [900 + 10 * i for i in range(8)])     # +70 a week: 1 000 next week
    _week(insert, "youtube", [400 + 5 * i for i in range(8)])       # +35 a week: 500 in 2 weeks: further
    lines = await reporter.week_lines(db, ["telegram", "youtube"])
    assert [line for line in lines if line.startswith("🔮")] == [f"🔮 Telegram: 1{NBSP}000 через ~1 нед."]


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
    # The FakeBot refuses tags without a parse mode: the report went as HTML.
    (text,) = bot.messages
    assert text.startswith("<b>🧾 Итоги недели</b> · ") and bot.silent == [True]
    assert set(buttons(bot.markups[0])) == {"open:st", "open:dyn", "open:sec"}   # the scheduled report's row
    assert len(bot.photos) == 1                                  # and its chart: the same report, asked for

    await handlers.cmd_summary(make_update(text="/summary"), make_context())
    assert len(bot.messages) == 2 and bot.messages[1].startswith("<b>🧾 Итоги недели</b> · ")


async def test_a_held_report_comes_back_as_html(bot, config, db, insert):
    """A mute holds the scheduled report: the digest shows its title without
    tags, and «ℹ️ N» brings it back as the HTML it was."""
    _week(insert, "telegram", [1000 + i for i in range(8)])
    await notifier.set_mute(db, timedelta(hours=1))
    await scheduler.send_report(bot, config, db)
    assert bot.messages == [] and bot.photos == []
    await notifier.set_mute(db, None)
    assert await notifier.flush_queue(bot, config, db) == 1
    assert "· 🧾 Итоги недели · " in bot.messages[0] and "<b>" not in bot.messages[0]
    row_id = int(next(b.callback_data for row in bot.markups[0].inline_keyboard for b in row
                      if b.callback_data.startswith("dg:")).split(":")[1])
    text, _, html = await notifier.held_item(db, config, row_id)
    assert html and "<b>🧾 Итоги недели</b>" in text


async def test_the_report_day_sends_the_same_and_short_mode_shortens_only_a_quiet_week(bot, config, db, insert):
    _week(insert, "telegram", [1000] * 8)
    await scheduler.send_report(bot, config, db)
    assert bot.messages[0].startswith("<b>🧾 Итоги недели</b> · ") and len(bot.photos) == 1

    await db.set_setting("quiet_if_no_change", "1")
    bot.messages.clear()
    await scheduler.send_report(bot, config, db)
    assert bot.messages == ["😴 Без изменений за неделю — всё стабильно ✅"]
    await scheduler.send_report(bot, config, db, asked=True)          # asked for: the report is whole
    assert bot.messages[-1].startswith("<b>🧾 Итоги недели</b> · ")

    # An open 🟠 would make «всё стабильно» untrue: the report is sent whole.
    await hygiene.set_answer(db, "telegram", hygiene.PASSWORD_KEY, (utcnow() - timedelta(days=400)).date().isoformat())
    assert not await summary.is_quiet(db, config)
    bot.messages.clear()
    await scheduler.send_report(bot, config, db)
    assert bot.messages[0].startswith("<b>🧾 Итоги недели</b> · ")
