"""«🧾 Итоги недели» (bot/summary.py), the weekly report: the week every check
saw, in one message — what needs the owner, the audience (a network a line,
the most grown first, the joins and leaves of the channel under Telegram, the
total), the channel, reputation, security, how the bot worked. The report
days send it; the button and /summary send the same at any moment.

Telegram HTML, a fact a line: the first version joined facts with «·» and a
phone broke the lines in the middle of a network and its number (1.21.0).
Whatever carries a date is of the days in the title (1.22.0)."""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
from contextlib import closing
from datetime import timedelta

from conftest import buttons, mail_event

from bot import attention, handlers, humanize, notifier, reporter, reputation, scheduler, summary, ui
from bot import callbacks as cb
from bot.db import utcnow
from bot.monitors import links, outgoing

NBSP = " "
# A phone shows about 35 characters of a message line; a line of the report
# may wrap once (a long link name, a quoted change), never break a list.
# 56 since 1.35.0: «Чек-лист: проверено 14 пунктов из 14, не в порядке 14».
PHONE_LINE = 56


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


def _ai_week(today=None) -> str:
    """A reputation record whose AI week is the report's."""
    start, end, _, _ = reputation.window(today or utcnow().date(), reputation.AI_LAG_DAYS)
    return json.dumps({"windows": {"rep_ai": [start.isoformat(), end.isoformat()]},
                       "totals": {"rep_ai": 223}, "before": {"rep_ai": 199}, "failed": {}})


async def test_a_busy_week_a_fact_a_line(db, config, insert):
    _week(insert, "telegram", [1157, 1157, 1156, 1158, 1159, 1156, 1156, 1153])
    _week(insert, "linkedin", [4992, 4997, 5005, 5012, 5018, 5023, 5029, 5033])
    _week(insert, "youtube", [126] * 8)
    day = utcnow() - timedelta(days=1)
    await db.add_channel_event(-100, "join", 1, "Ivan", "site", day)
    for uid in range(2, 7):
        await db.add_channel_event(-100, "leave", uid, "Pete", "", day)
    await db.add_channel_post(-100, 10, "text", day)
    await db.set_post_reactions(-100, 10, 12, '{"👍": 6, "❤": 3, "🔥": 2, "🙏": 1}', day)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, _ai_week())
    await mail_event(db, "mail:1", "Security alert", days_ago=2)

    text = await summary.build(db, config)
    blocks = text.split("\n\n")
    start, end = summary.week_of(utcnow().date())
    assert blocks[0] == f"<b>🧾 Итоги недели</b> · {reporter.period(start, end)}"
    assert blocks[1] == "🟠 Посмотри «🛡 Безопасность» ниже\n✅ Остальное в порядке"   # what needs the owner first
    assert blocks[2].splitlines() == [
        "<b>👥 Аудитория</b>",
        f"LinkedIn — 5{NBSP}033 · +41 (+0,8%) 🎯",                             # the most grown first
        "YouTube — 126 · ±0",
        f"Telegram — 1{NBSP}153 · −4 (−0,3%)",
        "↳ пришли 1, ушли 5",                                                  # the −4, the same window
        "↳ 1 по ссылке «site»",
        f"Всего — 6{NBSP}312 · +37 (+0,6%)",                                   # the total last
    ]
    assert _section(text, "📣 Канал") == [
        "<b>📣 Канал</b>",
        "1 пост · 12 реакций",
        # The link under its words; the emoji are on the 📣 Канал screen.
        f'<a href="https://t.me/test_channel/10">Лучший пост</a> {reporter.day_month(day.date())} — 12 реакций',
    ]
    # The AI week is the report's: no line says which week it is.
    assert _section(text, "🔎 Репутация") == ["<b>🔎 Репутация</b>", "🤖 ИИ-ассистенты открывали твои страницы 223 раза — неделей раньше было 199"]
    assert _section(text, "🛡 Безопасность") == [
        "<b>🛡 Безопасность</b>",
        "🟠 Google: оповещение безопасности",                       # no «Чек-лист: …» line since 1.35.0
    ]
    assert _section(text, "🤖 Как я работал") == [
        "<b>🤖 Как я работал</b>", "✅ Собирал данные каждый день",
        "➖ Сторожа нет: мой сбой никто не заметит"]
    # The reputation is a sentence since 1.35.0 (the owner chose the
    # sentence over the short «ИИ-ассистенты — 223 (+12%)»): it may wrap twice.
    lines = [line for line in _plain(text).splitlines() if not line.startswith(("🤖", "🔍"))]
    assert max(len(line) for line in lines) <= PHONE_LINE, max(lines, key=len)


async def test_the_mark_is_explained_the_first_time_only(bot, config, db, insert):
    """🎯 is explained under the audience the first time a report carries
    one; later reports trust the reader, and «ℹ️ Значки» keeps the legend."""
    _week(insert, "linkedin", [4992] * 7 + [5033])
    _week(insert, "telegram", [1000] * 7 + [1001])
    explain = f"🎯 — сеть перешагнула круглое число на этой неделе: 1{NBSP}000, 5{NBSP}000, 10{NBSP}000…"
    await scheduler.send_report(bot, config, db)
    assert explain in bot.messages[0].splitlines()
    await scheduler.send_report(bot, config, db)
    assert "🎯 —" not in bot.messages[1] and "🎯" in bot.messages[1]
    assert "🎯 — сеть перешагнула круглое число" in ui.how_screen().text


async def test_a_week_with_no_growth_has_no_mark_and_no_explanation(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    assert "🎯" not in await summary.build(db, config, explain=True)


async def test_zero_reputation_figures_are_left_out_and_a_late_week_says_whose(db, config, insert):
    insert("telegram", 1000, 0)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting("rep_google_creds", "{}")
    start, end, _, _ = reputation.window(utcnow().date())
    ai_start, ai_end, _, _ = reputation.window(utcnow().date(), reputation.AI_LAG_DAYS)
    record = {"windows": {"rep_ai": [ai_start.isoformat(), ai_end.isoformat()],
                          "rep_google": [start.isoformat(), end.isoformat()]},
              "totals": {"rep_ai": 0, "rep_google": 4}, "before": {"rep_google": 2}, "failed": {}}
    await db.set_setting(reputation.LAST_KEY, json.dumps(record))
    assert _section(await summary.build(db, config), "🔎 Репутация") == [
        "<b>🔎 Репутация</b>", "🔍 По имени и продуктам тебя искали в Google 4 раза — в 2 раза чаще, чем неделей раньше (2)",
        f"↳ за {reporter.period(start, end)}: поисковики отдают данные с задержкой"]
    record["totals"]["rep_google"] = 0
    await db.set_setting(reputation.LAST_KEY, json.dumps(record))
    assert "🔎" not in await summary.build(db, config)                 # all zero: no section


async def test_names_and_quotes_are_escaped(db, config, insert):
    """A link's name and a profile change are other people's text in an HTML message."""
    insert("telegram", 990, 7)
    insert("telegram", 991, 0)
    day = utcnow() - timedelta(days=1)
    await db.add_channel_event(-100, "join", 1, "Ivan", "<b>promo</b> & co", day)
    line = humanize.phrase("{icon} {platform}: {field} — «{before}» → «{after}»", icon="🟠", platform="Telegram",
                           field=humanize.phrase("название канала"), before="a", after="<i>x</i>")
    await db.add_event("profile:telegram:1", "Telegram", "profile", humanize.dump(line))
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("UPDATE security_events SET occurred_at = ?", (day.strftime("%Y-%m-%d %H:%M:%S"),))
    text = await summary.build(db, config)
    # The report names the changed field; the quotes stay on 🛡 Безопасность.
    assert "1 по ссылке «&lt;b&gt;promo&lt;/b&gt; &amp; co»" in text and "🟠 Telegram: изменилось название канала" in text
    assert "<i>" not in text and "x&lt;/i&gt;" not in text and "<b>promo" not in text


async def test_a_quiet_week_is_short_and_names_what_was_checked(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    await db.set_setting(links.STATE_KEY, json.dumps({f"https://a{i}.tech": {"state": "ok"} for i in range(3)}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    text = await summary.build(db, config)
    assert "✅ Всё в порядке" in text
    # One network: no total line; no change is ±0.
    assert _section(text, "👥 Аудитория") == ["<b>👥 Аудитория</b>", f"Telegram — 1{NBSP}000 · ±0"]
    assert _section(text, "🛡 Безопасность")[-2:] == ["Событий не было", "Ссылки в профилях: все 3 открываются"]
    assert "💬" not in text and "📣" not in text and "🔮" not in text


async def test_without_data_it_says_so(db, config):
    text = await summary.build(db, config)
    assert text.split("\n\n")[1] == "Данных пока нет — нажми «🔄 Обновить»."
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None, linkedin_profile_url=None)
    assert "сначала подключи сеть" in await summary.build(db, bare)


async def test_before_the_first_collection_it_says_why_there_is_no_data(db, config):
    from bot import tofs_status

    with_instagram = dataclasses.replace(config, instagram_username="semyon")
    await tofs_status.remember_errors(db, {"instagram_token_missing": True})
    text = await summary.build(db, with_instagram)
    assert text.split("\n\n")[1:] == ["🟠 Instagram: нет токена — пришли его: ⚙️ → 🔌 Подключения → 📸 Instagram",
                                       "Данных пока нет — нажми «🔄 Обновить»."]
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
    assert "⚠️ Пропускал сбор: YouTube — 2 дн." in _section(text, "🤖 Как я работал")
    assert "✅ Сейчас всё в порядке" in text          # not a flat «всё в порядке» above a week with gaps
    assert "LinkedIn — 5" not in text.split("🤖")[1]

    # Before today's collection, today is not missed yet; a number typed by hand has no days to miss.
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("DELETE FROM followers WHERE DATE(collected_at) = DATE('now')")
        conn.execute("UPDATE followers SET source = 'manual' WHERE platform = 'youtube'")
    assert "✅ Собирал данные каждый день" in _section(await summary.build(db, config), "🤖 Как я работал")


async def test_security_events_put_a_hijack_first_and_count_the_same(db, config, insert):
    """Until 1.35.0 three events cut at 60 characters and «…и ещё 1»: now a
    line per kind and network with how many times, 🔴 first, whole."""
    insert("telegram", 1000, 0)
    for i, subject in enumerate(["Security alert"] * 3 + ["Your password has changed"]):
        await mail_event(db, f"mail:{i}", subject, days_ago=5 - i)
    await mail_event(db, "mail:old", "Your password has changed", days_ago=9)    # last week: not this one
    await mail_event(db, "mail:today", "Your password has changed")             # today: next week's
    lines = _section(await summary.build(db, config), "🛡 Безопасность")
    assert lines[-2].startswith("🔴 Google: пароль изменён — это ты?") and "…" not in lines[-2]
    assert lines[-1] == "🟠 Google: оповещение безопасности — 3 раза"


async def test_the_top_never_says_all_is_well_over_a_security_event(db, config, insert):
    """Until 1.39.1 «✅ Всё в порядке» stood above «🔴 пароль изменён — это ты?»."""
    for day in range(8):
        insert("telegram", 1000, day)
    await mail_event(db, "mail:today", "Your password has changed")             # next week's: not in this report
    assert (await summary.build(db, config)).split("\n\n")[1] == "✅ Всё в порядке"
    await mail_event(db, "mail:1", "Security alert", days_ago=2)
    assert (await summary.build(db, config)).split("\n\n")[1].startswith("🟠 Посмотри «🛡 Безопасность» ниже\n")
    await mail_event(db, "mail:2", "Your password has changed", days_ago=3)     # the worst one sets the icon
    await attention.mark_security_seen(db)                                      # opened the screen: the week still had it
    assert (await summary.build(db, config)).split("\n\n")[1] == "🔴 Посмотри «🛡 Безопасность» ниже\n✅ Остальное в порядке"


async def test_a_security_event_in_a_week_with_gaps_says_no_rest_is_well(db, config, insert):
    for day in (0, 1, 2, 5, 6):                                                 # connected before, two days missed
        insert("telegram", 1000, day)
    await mail_event(db, "mail:1", "Your password has changed", days_ago=2)
    text = await summary.build(db, config)
    assert "⚠️" in _section(text, "🤖 Как я работал")[1]
    assert text.split("\n\n")[1] == "🔴 Посмотри «🛡 Безопасность» ниже"


async def test_a_broken_link_is_a_security_line_and_the_comments_are_the_channels(db, config, insert):
    insert("telegram", 1000, 0)
    await db.set_setting(links.STATE_KEY, json.dumps({
        "https://a.tech": {"state": "ok"}, "https://b.tech": {"state": "broken"},
        "https://c.tech": {"state": "redirect", "final": "c.dev"}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    await db.add_channel_post(-100, 10, "text", utcnow() - timedelta(days=1))
    with_claude = dataclasses.replace(config, anthropic_api_key="k")
    for i, category in enumerate(["ok", "ok", "fraud"]):
        await db.add_review(-200, i, i, "x", "", "", "", category, 90, "")
    with closing(sqlite3.connect(db._db_path)) as conn, conn:                                   # the report's week ended yesterday
        conn.execute("UPDATE comment_reviews SET reviewed_at = datetime('now', '-2 days')")
    await db.add_review(-200, 9, 9, "x", "", "", "", "spam", 90, "")              # today: next week's
    text = await summary.build(db, with_claude)
    assert "🟠 Ссылки в профилях: 1 не открывается, 1 через переадресацию" in _section(text, "🛡 Безопасность")
    assert _section(text, "📣 Канал") == ["<b>📣 Канал</b>", "1 пост", "💬 Комментарии: 3, отмечено 1 (мошенничество — 1)"]


async def test_the_bot_section_says_what_works_in_words(db, config, insert):
    insert("telegram", 1000, 0)
    with_site = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t")
    await db.set_setting("watchdog_url", "https://hc-ping.com/1b2c3d4e-5f60-7182")
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": None}))
    await outgoing.record(None, with_site, db, outgoing.SITE, None,
                          receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert _section(await summary.build(db, with_site), "🤖 Как я работал") == [
        "<b>🤖 Как я работал</b>", "✅ Собирал данные каждый день", "✅ Если я остановлюсь, healthchecks.io напишет",
        "✅ Число подписчиков на сайте обновляется"]
    await db.set_setting("watchdog_last", json.dumps({"at": utcnow().isoformat(), "error": "not_found"}))
    await outgoing.record(None, with_site, db, outgoing.SITE, "rejected:401")
    lines = _section(await summary.build(db, with_site), "🤖 Как я работал")
    assert any(line.startswith("⚠️ Сторож healthchecks.io: ") for line in lines), lines
    assert "⚠️ Число подписчиков на сайте не обновляется" in lines


async def test_the_button_sends_the_weekly_report_now_even_through_a_mute(
        make_update, make_context, bot, db, insert):
    assert cb.SUMMARY not in buttons((await ui.home(db, handlers._deps(make_context())[0])).keyboard)  # nothing yet
    insert("telegram", 990, 1)
    insert("telegram", 1000, 0)
    home = make_update()
    await handlers._reply_screen(home, make_context(), "home")
    assert buttons(home.message.markups[0])[cb.SUMMARY] == "🧾 Итоги недели"

    await notifier.set_mute(db, timedelta(hours=8))
    update = make_update(callback=cb.SUMMARY)
    await handlers.on_callback(update, make_context())
    assert update.callback_query.answers == [{"text": "🧾 Итоги недели — ниже", "show_alert": False}]
    assert update.callback_query.edits == []                    # the home screen stays as it is
    # The FakeBot refuses tags without a parse mode: the report went as HTML.
    (text,) = bot.messages
    assert text.startswith("<b>🧾 Итоги недели</b> · ") and bot.silent == [True]
    assert set(buttons(bot.markups[0])) == {"open:st", "open:dyn", "open:sec", "open:home"}   # the scheduled report's row
    assert len(bot.photos) == 1                                  # and its chart: the same report, asked for



async def test_the_report_with_reputation_leads_to_its_details(bot, config, db, insert):
    """The report's «🔎 Репутация» is a line a figure; the details — the
    queries, the assistants — are on the 🔎 Репутация screen, and the row
    under the report opens it while the section is there. Four buttons go
    two a row: four in one are cut on a phone (1.32.0)."""
    insert("telegram", 1000, 0)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, _ai_week())
    await scheduler.send_report(bot, config, db)
    assert "<b>🔎 Репутация</b>" in bot.messages[0]
    rows = [[b.callback_data for b in row] for row in bot.markups[0].inline_keyboard]
    assert rows == [["open:st", "open:dyn"], ["open:sec", "open:rep"], ["open:home"]]
    # All zero: no section, and no button to it.
    await db.set_setting(reputation.LAST_KEY, json.dumps({**json.loads(_ai_week()), "totals": {"rep_ai": 0}}))
    await scheduler.send_report(bot, config, db)
    assert "🔎" not in bot.messages[1]
    assert [[b.callback_data for b in row] for row in bot.markups[1].inline_keyboard] == [
        ["open:st", "open:dyn", "open:sec"], ["open:home"]]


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

    # A security event of the week would make «всё стабильно» untrue: the report is sent whole.
    await mail_event(db, "mail:quiet", "Security alert", days_ago=1)
    assert not await summary.is_quiet(db, config)
    bot.messages.clear()
    await scheduler.send_report(bot, config, db)
    assert bot.messages[0].startswith("<b>🧾 Итоги недели</b> · ")


async def test_short_report_does_not_hide_unconfirmed_site_counts(bot, config, db, insert):
    _week(insert, "telegram", [1000] * 8)
    cfg = dataclasses.replace(config, site_ingest_url="https://site.example/api", site_ingest_token="t")
    await db.set_setting("quiet_if_no_change", "1")
    await outgoing.record(None, cfg, db, outgoing.SITE, None, receipt={"deferred": ["telegram"]})
    assert not await summary.is_quiet(db, cfg)
    await scheduler.send_report(bot, cfg, db)
    assert "пока не принял ни одного замера" in bot.messages[0]
    await outgoing.record(None, cfg, db, outgoing.SITE, None,
                          receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert await summary.is_quiet(db, cfg)


def test_two_new_admins_of_a_week_are_one_line_with_a_count():
    """The names stay on 🛡 Безопасность's alert; the list counts kinds."""
    from bot import humanize
    from bot.monitors import profile
    lines = profile._admin_changes("Telegram", "[]", '[{"id": 1, "name": "Ann", "status": "administrator"}, {"id": 2, "name": "Bob", "status": "administrator"}]')
    events = [{"detail": humanize.dump(change.line), "platform": "Telegram"} for change in lines]
    found = summary.event_lines(events)
    assert len(found) == 1 and "новый админ — 2 раза" in found[0] and "Ann" not in found[0]


def test_event_lines_stop_at_the_limit_and_count_the_rest():
    """The report is one Telegram message: a busy week must not make it too long."""
    events = [{"detail": "", "platform": f"Сеть {i}"} for i in range(12)]
    found = summary.event_lines(events, limit=8)
    assert len(found) == 9 and found[-1] == "…и ещё 4"


def test_event_lines_stop_at_a_character_budget():
    """A mail's line can carry a 250-character sender domain: the count of kinds alone does not bound the message."""
    events = [{"detail": "", "platform": f"{i}" + "x" * 250} for i in range(16)]
    found = summary.event_lines(events, limit=40, chars=2000)
    assert sum(len(line) for line in found) < 2100 and found[-1].startswith("…и ещё ")
