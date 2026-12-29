"""«🧾 Итоги недели» (bot/summary.py), the weekly report: what the owner needs
of the week in about eight lines, on the chart — who wrote and who waits, the
audience, the posts, what was removed, the worst security event, the AI
assistants, how much the bot wrote. What works and what is zero is left out
(1.47.0). The report days send it; the button and /summary send the same.

Whatever carries a date is of the days in the title (1.22.0)."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest
from conftest import buttons, mail_event
from telegram.error import TelegramError

from bot import callbacks as cb
from bot import (
    handlers,
    humanize,
    inbox,
    monitors,
    noise,
    notifier,
    reporter,
    reputation,
    scheduler,
    summary,
    ui,
)
from bot.db import COUNTING_SINCE, utc_stamp, utcnow
from bot.monitors import links, outgoing, replies

NBSP = "\u00a0"


def _week(insert, platform: str, counts: list[int]) -> None:
    """One row a day, the last count today: counts[0] is len(counts) − 1 days ago."""
    for i, count in enumerate(counts):
        insert(platform, count, len(counts) - 1 - i)


async def _lines(db, config, **kwargs) -> list[str]:
    """The report without its title."""
    return (await summary.build(db, config, **kwargs)).splitlines()[1:]


def _run(db, sql: str, *args) -> None:
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute(sql, args)


async def _counted_for_long(db) -> None:
    await db.set_setting(COUNTING_SINCE, utc_stamp(utcnow() - timedelta(days=60)))


def _ai_week(today=None) -> str:
    """A reputation record whose AI week is the report's."""
    start, end, _, _ = reputation.window(today or utcnow().date(), reputation.AI_LAG_DAYS)
    return json.dumps({"windows": {"rep_ai": [start.isoformat(), end.isoformat()]},
                       "totals": {"rep_ai": 65}, "before": {"rep_ai": 104}, "failed": {}})


async def test_a_busy_week_a_fact_a_line(db, config, insert):
    """The layout the owner approved: people first, every line whole, nothing about what works."""
    _week(insert, "telegram", [1157, 1157, 1156, 1158, 1159, 1156, 1156, 1153])
    _week(insert, "linkedin", [4992, 4997, 5005, 5012, 5018, 5023, 5029, 5033])
    _week(insert, "youtube", [126] * 8)
    _week(insert, "github", [10] * 7 + [12])                      # under 1% of the total: counted, not named
    config = dataclasses.replace(config, github_username="me", inbox_bot_token="1:x", anthropic_api_key="k")
    await _counted_for_long(db)
    day = utcnow() - timedelta(days=1)
    await db.add_channel_post(-100, 10, "text", day)
    await db.set_post_reactions(-100, 10, 16, '{"👍": 16}', day)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, _ai_week())
    await mail_event(db, "mail:1", "Security alert", days_ago=2)
    for i in range(3):
        await db.add_awaiting("telegram", f"-100:{i}", day, text="x")
    await db.resolve_awaiting("telegram", "-100:0")
    _run(db, "UPDATE comment_arrivals SET quarter = ?", day.strftime("%Y-%m-%d %H:%M:%S"))
    for i, action in enumerate(["deleted", "gone"]):
        rid = await db.add_review(-200, i, i, "x", "", "", "", "csam", 95, "", auto=action == "deleted")
        if action == "deleted":
            await db.update_review(rid, action=action)
    _run(db, "UPDATE comment_reviews SET gone_at = datetime('now') WHERE auto = 0")
    _run(db, "UPDATE comment_reviews SET reviewed_at = datetime('now', '-1 day')")
    for i in range(6):
        await db.add_sent(i + 1, "replies")
    for i in range(4):
        await db.mark_reacted(i + 1)
    _run(db, "UPDATE sent_messages SET sent_at = datetime('now', '-1 day')")

    text = await summary.build(db, config, offer="💡 …")
    start, end = summary.week_of(utcnow().date())
    assert text.splitlines() == [
        f"<b>🧾 Итоги недели</b> · {reporter.period(start, end)}",
        "✉️ Кто написал: 3 живых комментария",
        "💬 Ждут твоего ответа: 2",
        f"👥 6{NBSP}324 · +39 (LinkedIn +41, Telegram −4)",
        "📣 1 пост · 16 реакций",
        "🧹 Удалил сам: 1 · до меня: 1",
        "🛡 Google: оповещение безопасности",
        "🔎 ИИ-ассистенты: 65, было 104",
        "🔕 Писал тебе 6 раз, ты отреагировал на 4",
        "💡 …",
    ]


async def test_who_wrote_through_the_site_without_the_owner(db, config, insert, monkeypatch):
    insert("telegram", 1000, 0)
    monkeypatch.setattr(inbox, "own_addresses", lambda *a: _own())

    async def _own():
        return {"me@example.com"}
    with_inbox = dataclasses.replace(config, inbox_bot_token="1:x")
    week = summary.week_of(utcnow().date())

    async def arrived(senders):
        async def fake(since, until):
            assert since.date() == week[0] and until.date() == week[1] + timedelta(days=1)
            return senders
        monkeypatch.setattr(db, "inbox_arrived", fake)
    await arrived(["a@b.example", "Me@example.com", str(config.admin_chat_id), "A@b.example"])    # two emails of one person
    assert "✉️ Кто написал: 1 с сайта" in await _lines(db, with_inbox)
    await arrived([])
    # The comments of a week the count does not cover are not told, and «nobody» is not claimed either.
    assert not any(line.startswith("✉️") for line in await _lines(db, with_inbox))
    await _counted_for_long(db)
    assert "✉️ Никто не написал" in await _lines(db, with_inbox)
    await monitors.toggle(db, replies.MONITOR_ID)
    assert not any(line.startswith("✉️") for line in await _lines(db, config))        # neither is watched


async def test_an_empty_week_is_two_lines(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": "ok"}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    assert await _lines(db, config) == [f"👥 Telegram: 1{NBSP}000 · ±0"]


async def test_a_network_without_a_week_ago_count_leaves_no_total_change(db, config, insert):
    _week(insert, "telegram", [1000] * 7 + [1010])
    insert("youtube", 500, 0)
    assert f"👥 1{NBSP}510 (Telegram +10)" in await _lines(db, config)


async def test_problems_come_first_two_at_most(db, config, insert, monkeypatch):
    from bot import attention

    insert("telegram", 1000, 0)
    items = [attention.Item(attention.WARNING_LEVEL, f"Беда {i}", cb.STATUS) for i in range(2)]

    async def fake(*args, **kwargs):
        return [*items, attention.Item(attention.WARNING_LEVEL, "Ждут 2", cb.REPLIES)]     # the 💬 line says it
    monkeypatch.setattr(summary.attention, "items", fake)
    await db.set_setting(links.STATE_KEY, json.dumps({"https://b.tech": {"state": "broken"}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    assert (await _lines(db, config))[:3] == ["🟠 Беда 0", "🟠 Беда 1", "…и ещё 1"]
    items.clear()
    assert (await _lines(db, config))[0] == "🟠 Ссылки в профилях: 1 не открывается"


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
    assert [line for line in await _lines(db, config) if "🔎" in line] == [
        f"🔎 Искали по имени и продуктам: 4, было 2 ({reporter.period(start, end)})"]
    record["totals"]["rep_google"] = 0
    await db.set_setting(reputation.LAST_KEY, json.dumps(record))
    assert "🔎" not in await summary.build(db, config)


async def test_names_and_quotes_are_escaped(db, config, insert):
    """A profile change is other people's text in an HTML message."""
    insert("telegram", 991, 0)
    await db.add_event("profile:telegram:1", "Telegram", "profile", "🟠 Telegram: <i>x</i> & co")
    _run(db, "UPDATE security_events SET occurred_at = datetime('now', '-1 day')")
    assert "🛡 Telegram: &lt;i&gt;x&lt;/i&gt; &amp; co" in await _lines(db, config)


async def test_without_data_it_says_so(db, config):
    text = await summary.build(db, config)
    assert text.split("\n\n")[1] == "Данных пока нет — нажми «🔄 Обновить»."
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None, linkedin_profile_url=None)
    assert "сначала подключи сеть" in await summary.build(db, bare)


async def test_without_followers_it_still_tells_who_wrote_and_what_was_removed(db, config):
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None, linkedin_profile_url=None,
                               inbox_bot_token="1:x")
    await db.add_inbox("tg", "7", "x", now=utcnow() - timedelta(days=1))
    rid = await db.add_review(-200, 1, 1, "x", "", "", "", "csam", 95, "", auto=True)
    await db.update_review(rid, action="deleted")
    _run(db, "UPDATE comment_reviews SET reviewed_at = datetime('now', '-1 day')")
    text = await summary.build(db, bare, offer="💡 <…>")
    assert "💡 &lt;…&gt;" in text                # marked as offered once sent: it has to be there
    assert "✉️ Кто написал: 1 с сайта" in text and "🧹" in text and "сначала подключи сеть" in text


async def test_a_comment_counts_in_the_week_it_came_in_any_zone(db):
    """India's midnight is 18:30 UTC; an edit of a flagged comment moves its review, not its arrival."""
    midnight = utcnow().replace(hour=18, minute=30, second=0, microsecond=0) - timedelta(days=3)
    week = timedelta(days=7)
    for i in (1, 2):
        await db.add_awaiting("telegram", f"-100:{i}", midnight, text="x")
    _run(db, f"UPDATE comment_arrivals SET quarter = '{utc_stamp(midnight + timedelta(minutes=15))}'")
    rid = await db.add_review(-100, 1, 5, "", "", "", "", "spam", 95, "")
    _run(db, f"UPDATE comment_reviews SET arrived_at = '{utc_stamp(midnight + timedelta(minutes=16))}' WHERE id = {rid}")
    assert await db.comments_arrived(midnight, midnight + week) == 1
    assert await db.comments_arrived(midnight - week, midnight) == 0


async def test_before_the_first_collection_it_says_why_there_is_no_data(db, config):
    from bot import tofs_status

    with_instagram = dataclasses.replace(config, instagram_username="semyon")
    await tofs_status.remember_errors(db, {"instagram_token_missing": True})
    text = await summary.build(db, with_instagram)
    assert text.split("\n\n")[1:] == ["🟠 Instagram: нет токена — пришли его: ⚙️ → 🔌 Подключения → 📸 Instagram",
                                       "Данных пока нет — нажми «🔄 Обновить»."]


async def test_collection_gaps_count_only_the_days_a_network_could_have_had(db, config, insert):
    _week(insert, "telegram", [1000] * 8)
    for days in (6, 5, 2, 1, 0):        # every day but two
        insert("youtube", 100, days)
    for days in (2, 1, 0):              # connected two days ago, collected since: no gap
        insert("linkedin", 5000, days)
    assert "⚠️ Пропускал сбор: YouTube — 2 дн." in await _lines(db, config)

    # Before today's collection, today is not missed yet; a number typed by hand has no days to miss.
    _run(db, "DELETE FROM followers WHERE DATE(collected_at) = DATE('now')")
    _run(db, "UPDATE followers SET source = 'manual' WHERE platform = 'youtube'")
    assert "Пропускал" not in await summary.build(db, config)


async def test_security_is_one_line_the_worst_first(db, config, insert):
    insert("telegram", 1000, 0)
    for i in range(3):
        await mail_event(db, f"mail:{i}", "Security alert", days_ago=5 - i)
    await mail_event(db, "mail:old", "Your password has changed", days_ago=9)    # last week: not this one
    await mail_event(db, "mail:today", "Your password has changed")             # today: next week's
    assert "🛡 Google: оповещение безопасности — 3 раза" in await _lines(db, config)
    await mail_event(db, "mail:9", "Your password has changed", days_ago=2)
    (line,) = [line for line in await _lines(db, config) if "Google" in line]
    assert line.startswith("🔴 Google: пароль изменён — это ты?") and line.endswith(" · ещё 1") and "🛡" not in line


async def test_a_very_long_event_is_cut(db, config, insert):
    insert("telegram", 1000, 0)
    await db.add_event("x", "Google", "mail", "🟠 " + "д" * 400)
    _run(db, "UPDATE security_events SET occurred_at = datetime('now', '-1 day')")
    (line,) = [line for line in await _lines(db, config) if line.startswith("🛡")]
    assert line.endswith("…") and len(line) == summary.EVENT_MAX + 2


async def test_the_site_is_named_only_when_it_fails(db, config, insert):
    insert("telegram", 1000, 0)
    with_site = dataclasses.replace(config, site_ingest_url="https://s.example/api", site_ingest_token="t")
    await outgoing.record(None, with_site, db, outgoing.SITE, None,
                          receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert "сайт" not in await summary.build(db, with_site)
    await outgoing.record(None, with_site, db, outgoing.SITE, None, receipt={"deferred": ["telegram"]})
    assert any(line.startswith("⚠️ ") for line in await _lines(db, with_site))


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
    # The FakeBot refuses tags without a parse mode: the report went as HTML. One message: the chart and the text.
    (photo,) = bot.photos
    assert bot.messages == [] and photo["caption"].startswith("<b>🧾 Итоги недели</b> · ") and photo["silent"]
    assert set(buttons(photo["markup"])) == {"open:st", "open:dyn", "open:sec", "open:home"}
    assert await db.sent_counts(utcnow() - timedelta(days=1), utcnow() + timedelta(days=1)) == {}   # asked for: no noise


async def test_a_report_the_picture_cannot_carry_goes_as_text(bot, config, db, insert, monkeypatch):
    insert("telegram", 990, 1)
    insert("telegram", 1000, 0)
    real = summary.build

    async def long(*args, **kwargs):
        return await real(*args, **kwargs) + "\n" + "&amp;" * notifier.CAPTION_LIMIT
    monkeypatch.setattr(summary, "build", long)
    await scheduler.send_report(bot, config, db)
    assert len(bot.messages) == 1 and bot.photos == []
    monkeypatch.setattr(summary, "build", real)

    async def refused(*args, **kwargs):
        raise TelegramError("timed out")
    monkeypatch.setattr(bot, "send_photo", refused)
    await scheduler.send_report(bot, config, db)
    assert len(bot.messages) == 2 and bot.messages[1].startswith("<b>🧾 Итоги недели</b>")


@pytest.mark.parametrize("text, fits", [("<b>" + "a" * 1024 + "</b>", True), ("&amp;" * 1024, True), ("a" * 1025, False),
                                        ("😀" * 512, True), ("😀" * 513, False)])
def test_a_caption_is_measured_as_telegram_does(text, fits):
    assert notifier.fits_caption(text) is fits


async def test_the_report_with_reputation_leads_to_its_details(bot, config, db, insert):
    """The queries and the assistants are on the 🔎 Репутация screen: the row under the report opens it
    while the line is there. Four buttons go two a row: four in one are cut on a phone (1.32.0)."""
    insert("telegram", 1000, 0)
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting(reputation.LAST_KEY, _ai_week())
    await scheduler.send_report(bot, config, db, asked=True)
    rows = [[b.callback_data for b in row] for row in bot.markups[0].inline_keyboard]      # one point: no chart
    assert "🔎" in bot.messages[0] and rows == [["open:st", "open:dyn"], ["open:sec", "open:rep"], ["open:home"]]
    # All zero: no line, and no button to it.
    await db.set_setting(reputation.LAST_KEY, json.dumps({**json.loads(_ai_week()), "totals": {"rep_ai": 0}}))
    await scheduler.send_report(bot, config, db, asked=True)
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
    assert bot.messages == [] and bot.photos[0]["caption"].startswith("<b>🧾 Итоги недели</b> · ")

    await db.set_setting("quiet_if_no_change", "1")
    await scheduler.send_report(bot, config, db)
    assert bot.messages == ["😴 Без изменений за неделю — всё стабильно ✅"] and len(bot.photos) == 1
    await scheduler.send_report(bot, config, db, asked=True)          # asked for: the report is whole
    assert len(bot.photos) == 2

    # A link that does not open, or a day without a collection: not «всё стабильно» either.
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": links.BROKEN}}))
    await db.set_setting(links.CHECKED_KEY, utcnow().isoformat())
    assert not await summary.is_quiet(db, config)
    await db.set_setting(links.STATE_KEY, "{}")
    assert await summary.is_quiet(db, config)
    _run(db, "DELETE FROM followers WHERE date(collected_at) = date('now', '-2 days')")
    assert not await summary.is_quiet(db, config)
    insert("telegram", 1000, 2)

    # Somebody wrote, or a security event: «всё стабильно» would be untrue, the report is sent whole.
    await _counted_for_long(db)
    await db.add_awaiting("youtube", "c1", utcnow(), text="x")
    await db.resolve_awaiting("youtube", "c1")
    assert not await summary.is_quiet(db, config)
    _run(db, "DELETE FROM comment_arrivals")
    assert await summary.is_quiet(db, config)
    # Deleted on the week's first morning, before the hour of the last report: that one did not tell of it.
    rid = await db.add_review(-100, 1, 5, "", "", "", "", "csam", 95, "")
    tz = await notifier.owner_tz(db, config)
    first = reporter.week_of(utcnow().astimezone(tz).date())[0]
    at = utc_stamp(datetime.combine(first, datetime.min.time(), tz) + timedelta(seconds=1))
    _run(db, f"UPDATE comment_reviews SET auto = 1, action = 'deleted', reviewed_at = '{at}' WHERE id = {rid}")
    assert not await summary.is_quiet(db, config)
    _run(db, "DELETE FROM comment_reviews")
    # Danger the bot deleted, or that was gone before a card: no card told of it, so the report must.
    for removed in ("auto = 1, action = 'deleted'", "gone_at = datetime('now')"):
        rid = await db.add_review(-100, 1, 5, "", "", "", "", "csam", 95, "")
        _run(db, f"UPDATE comment_reviews SET {removed} WHERE id = {rid}")
        assert not await summary.is_quiet(db, config)
        _run(db, "DELETE FROM comment_reviews")
    assert await summary.is_quiet(db, config)
    await mail_event(db, "mail:quiet", "Security alert", days_ago=1)
    assert not await summary.is_quiet(db, config)
    await scheduler.send_report(bot, config, db)
    assert len(bot.photos) == 3


async def test_short_report_does_not_hide_unconfirmed_site_counts(bot, config, db, insert):
    _week(insert, "telegram", [1000] * 8)
    cfg = dataclasses.replace(config, site_ingest_url="https://site.example/api", site_ingest_token="t")
    await db.set_setting("quiet_if_no_change", "1")
    await outgoing.record(None, cfg, db, outgoing.SITE, None, receipt={"deferred": ["telegram"]})
    assert not await summary.is_quiet(db, cfg)
    await scheduler.send_report(bot, cfg, db)
    assert "пока не принял ни одного замера" in bot.photos[0]["caption"]
    await outgoing.record(None, cfg, db, outgoing.SITE, None,
                          receipt={"accepted": ["telegram"], "fresh_until": (utcnow() + timedelta(days=1)).isoformat()})
    assert await summary.is_quiet(db, cfg)


async def test_a_useless_check_is_offered_once_and_only_by_the_schedule(bot, config, db, insert, monkeypatch):
    insert("telegram", 1000, 0)

    async def useless(*args, **kwargs):
        return [] if "followers" in await noise._offered(db) else [("followers", 5)]
    monkeypatch.setattr(noise, "useless", useless)
    await scheduler.send_report(bot, config, db, asked=True)
    assert "💡" not in bot.messages[0]
    await scheduler.send_report(bot, config, db)
    assert "💡 «" in bot.messages[1] and "5 сообщений за месяц" in bot.messages[1]
    await scheduler.send_report(bot, config, db)
    assert "💡" not in bot.messages[2]


def test_two_new_admins_of_a_week_are_one_line_with_a_count():
    """The names stay on 🛡 Безопасность's alert; the list counts kinds."""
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
