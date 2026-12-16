"""BOT_LANG=en: every screen, report and alert renders without a Cyrillic
letter. Russian is the source and the lookup key (bot/i18n.py), so a key that
drifted from its English entry falls back to Russian and shows up here."""

import dataclasses
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import COOKIE, FakeBot, mail_event

from bot import (
    handlers,
    humanize,
    i18n,
    monitors,
    notifier,
    reporter,
    scheduler,
    summary,
    tofs_status,
    ui,
    watchdog,
)
from bot.config import Config
from bot.db import utcnow
from bot.i18n import plural, t
from bot.monitors import channel, collection, comments, followers, hygiene, mail, profile
from bot.platforms import BY_ID, PLATFORMS
from bot.platforms import instagram as ig
from bot.scheduler import CollectOutcome, _send_backup

CYRILLIC = re.compile("[А-Яа-яЁё]")


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("ru")


@pytest.fixture
def config(tmp_path) -> Config:
    return dataclasses.replace(Config.from_env(), db_path=str(tmp_path / "followers.db"), instagram_username="semyon")


def english_only(text: str | None) -> None:
    assert text is not None
    hit = CYRILLIC.search(text)
    assert hit is None, f"Russian leaked at …{text[max(0, hit.start() - 40):hit.start() + 60]}…"


def screen_english(screen: ui.Screen) -> None:
    english_only(screen.text)
    if screen.keyboard is not None:
        for row in screen.keyboard.inline_keyboard:
            for button in row:
                english_only(button.text)


def test_layer():
    assert t("Сохранено") == "Saved"
    assert t("нет такого ключа — остаётся русским") == "нет такого ключа — остаётся русским"
    assert plural(1, "подписчик", "подписчика", "подписчиков") == "follower"
    assert plural(5, "подписчик", "подписчика", "подписчиков") == "followers"
    i18n.set_language("ru")
    assert t("Сохранено") == "Сохранено"
    assert plural(22, "подписчик", "подписчика", "подписчиков") == "подписчика"
    with pytest.raises(ValueError):
        i18n.set_language("de")


def test_numbers_use_the_english_decimal_point():
    assert reporter._pct(6.66) == "+6.7%"
    i18n.set_language("ru")
    assert reporter._pct(6.66) == "+6,7%"
    # Thousands with a no-break space in Russian, a comma in English: "4 520" reads as two numbers there.
    assert reporter._fmt(1234567) == "1\u00a0234\u00a0567"
    i18n.set_language("en")
    assert reporter._fmt(1234567) == "1,234,567" and reporter._fmt(-1234) == "−1,234"


def test_config_lang(monkeypatch):
    monkeypatch.setenv("BOT_LANG", "EN")
    assert Config.from_env().lang == "en"
    monkeypatch.setenv("BOT_LANG", "fr")
    with pytest.raises(RuntimeError):
        Config.from_env()


def test_keyboard_and_its_notes():
    english_only(ui.welcome(claimed=True))
    english_only(t(handlers.NOT_UNDERSTOOD))
    english_only(t(handlers.STALE_BUTTON))
    for row in ui.persistent_keyboard().keyboard:
        for button in row:
            english_only(button.text)


class _Channel(type(BY_ID["telegram"])):
    """The Telegram connector with the profile it returns queued (None — a failed fetch)."""

    def __init__(self, values):
        self.values = values

    def enabled(self, config):
        return True

    async def fetch_profile(self, ctx):
        return self.values.pop(0)


async def _log_while_russian(db, config, monkeypatch) -> None:
    """Fill the security log the way a chat that was Russian until today has it:
    rows today's monitors write, and a row 1.5.0 stored as finished Russian
    text — the one 🛡 Security showed in Russian on an English chat."""
    i18n.set_language("ru")
    try:
        before = {"title": "Channel", "description": "about", "admin_access": "нет"}
        channel = _Channel([before, {**before, "description": "", "admin_access": "есть"}])
        monkeypatch.setattr(profile.platforms, "enabled", lambda config: [channel])
        bot = FakeBot()
        for _ in range(2):
            await profile.check(bot, config, db, None)

        async def fetch(session, config):
            return [
                {"id": "1", "from": "no-reply@accounts.google.com", "subject": "", "text": "New sign-in on Windows"},
                {"id": "2", "from": "security@mail.instagram.com", "subject": "123456 is your Instagram code"},
            ], ""

        async def ack(session, config, ids):
            pass

        monkeypatch.setattr(mail, "_fetch", fetch)
        monkeypatch.setattr(mail, "_ack", ack)
        assert await mail.check(bot, config, db, None) == 2
        await db.add_event("profile:telegram:old", "Telegram", "profile",
                           "🟠 Telegram: доступ бота к списку админов — «нет» → «есть»")
    finally:
        i18n.set_language("en")
    assert len(await db.recent_events()) == 5        # all of them on the screen


async def test_every_screen(config, db, insert, monkeypatch):
    insert("telegram", 1000, 1)
    insert("telegram", 1020)
    insert("youtube", 126)
    insert("linkedin", 4981, 10, source="manual")
    await db.set_setting("linkedin_li_at", COOKIE)
    await db.set_setting("linkedin_li_at_set_at", (utcnow() - timedelta(days=340)).isoformat())
    await db.set_setting("profile_fail_youtube", "3")
    await hygiene.set_answer(db, "telegram", "2fa", "off")
    await _log_while_russian(db, config, monkeypatch)

    screens = [
        await ui.home(db, config),
        ui.loading(),
        await ui.dynamics(db, config),
        await ui.table(db, config),
        await ui.table(db, config, "telegram", 30),
        await ui.security(db, config),
        await ui.settings(db, config),
        await ui.report_days(db, config),
        await ui.report_time(db, config),
        await ui.timezone(db, config),
        await ui.monitors_screen(db, config),
        await ui.linkedin(db, config),
        await ui.instagram(db, config),
        await ui.linkedin_prompt(db),
        ui.linkedin_retry(),
        ui.linkedin_confirm(4500, 9000),
        ui.about_screen(),
        ui.icons_screen(),
        ui.mute_picker(),
        await ui.watchdog_screen(db, config),
        ui.watchdog_off_confirm(),
        ui.input_prompt("watchdog"),
        ui.input_retry(t("✅ Сторож на связи")),
        await ui.when_to_write(db, config),
        await ui.comments_screen(db, config),
        await ui.comments_screen(db, dataclasses.replace(config, anthropic_api_key="k")),
        await ui.channel_screen(db, config),   # empty
        await ui.connections(db, config),
        await ui.connections(db, dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None)),
    ]
    # The channel screen with events, sources and a reacted post; the report line it feeds.
    now = utcnow()
    await db.add_channel_event(-100, "join", 1, "Ivan", "From IG", now)   # a link's name is the owner's text
    await db.add_channel_event(-100, "join", 2, "Anna", channel.VIA_REQUEST, now)
    await db.add_channel_event(-100, "leave", 3, "Pete", "", now)
    await db.add_channel_post(-100, 10, "photo", now)
    await db.set_post_reactions(-100, 10, 4, '{"👍": 3, "❤": 1}', now)
    screens.append(await ui.channel_screen(db, config))
    english_only(await channel.report_line(db, config))
    for via in (*channel.VIA_LABELS, "From IG"):
        english_only(channel.via_label(via))
    await monitors.toggle(db, channel.MONITOR_ID)
    screens.append(await ui.channel_screen(db, config))
    await monitors.toggle(db, channel.MONITOR_ID)
    # Marks from a mail and the owner's own, each with its source on the checklist and the question.
    await hygiene.mark_from_mail(db, "youtube", "2fa", "on", utcnow().date())
    await hygiene.mark_from_mail(db, "linkedin", hygiene.PASSWORD_KEY, "2024-01-01", utcnow().date())
    await hygiene.set_answer(db, "youtube", "recovery", "no")
    await db.set_setting("hygiene_linkedin_2fa", "sms")                        # a mark from before 1.19.0
    await hygiene.set_answer(db, "telegram", hygiene.PASSWORD_KEY, "year")    # a range past the year
    await db.set_setting("hygiene_youtube_pwd", "half")                        # an aged range: months, «probably»
    await db.set_setting("hygiene_youtube_pwd_by", f"you:{(utcnow() - timedelta(days=140)).date().isoformat()}")
    english_only(await hygiene.report_line(db, config))
    for platform in PLATFORMS:
        screens.append(await ui.checklist(db, platform))
        for key in ui.question_keys(platform):
            screens.append(await ui.question(db, platform, key))
    for screen in screens:
        screen_english(screen)
        screen_english(screen.noted(t("Сохранено")))  # the caller translates a note before noted()

    tz = ZoneInfo("Europe/Moscow")
    english_only(ui.next_report("sat", 9, 0, tz))
    english_only(ui.dow_pretty("mon-fri"))
    english_only(ui.dow_pretty("*"))
    english_only(ui.tz_name(tz))
    # The Instagram token and the manual LinkedIn number change the home screen and the settings.
    await db.set_setting("instagram_token", "x" * 60)
    await db.set_setting("instagram_token_set_at", utcnow().isoformat())
    await db.set_setting("cookie_expired_alerted", "1")
    screen_english(await ui.home(db, config))
    screen_english(await ui.linkedin(db, config))
    screen_english(await ui.instagram(db, config))
    # The token's term from debug_token: none, a far date, a date within the week.
    for expiry in (ig.NEVER, (utcnow() + timedelta(days=40)).isoformat(), (utcnow() + timedelta(days=3)).isoformat()):
        await db.set_setting(ig.EXPIRES_KEY, expiry)
        screen_english(await ui.instagram(db, config))
        screen_english(await ui.connections(db, config))
    await db.set_setting(ig.EXPIRES_KEY, "")
    # Quiet hours and a mute: the when screen, the home chip, the mute note.
    # «0-23» is half-open (00:00–23:00): at 23:xx the real clock is outside it, so the
    # notifier reads a pinned noon — the mute deadline is counted from the same clock.
    monkeypatch.setattr(notifier, "utcnow", lambda: datetime(2026, 11, 23, 12, 0, tzinfo=UTC))
    await notifier.set_quiet_hours(db, "0-23")
    await notifier.set_mute(db, timedelta(hours=1))
    screen_english(await ui.when_to_write(db, config))
    screen_english(await ui.settings(db, config))
    screen_english(await ui.home(db, config))
    english_only(await notifier.silence_status(db, config))
    english_only(notifier.what_rings_through())
    await notifier.set_mute(db, None)
    english_only(await notifier.silence_status(db, config))
    # ⏱ Сторож: set in the chat, then a ping that did not land; the offer and every reason.
    await watchdog.save(db, "https://hc-ping.com/1b2c3d4e-5f60-7182")
    screen_english(await ui.watchdog_screen(db, config))
    for code in ("not_found", "rejected:403", "timeout", "connect", "error", "tofs"):
        english_only(watchdog.reason(code))
        await watchdog.record(db, code)
        screen_english(await ui.connections(db, config))
    english_only(t(scheduler.WATCHDOG_OFFER))


async def test_reports_and_tables(config, db, insert):
    for day in range(40, -1, -1):
        insert("telegram", 990 + day * 2, day)
        insert("youtube", 100 + day // 3, day)
        insert("instagram", 150 + day, day)
    insert("linkedin", 4981, 9, source="manual")
    errors = {
        "youtube": True,
        "linkedin_cookie_expired": True,
        "instagram_token_missing": True,
    }
    for errs in (errors, {"linkedin_cookie_aging": 340, "instagram_token_expired": True}, {"instagram_token_expiring": 1}):
        await tofs_status.remember_errors(db, errs)
        english_only(await summary.build(db, config))                       # the weekly report, problems first
    english_only((await reporter.audience_week(db, config.enabled_platforms)).forecast)
    english_only(reporter.mark_legend())
    english_only(await reporter.build_week_report(db, config.enabled_platforms))
    english_only(await reporter.build_month_report(db))
    english_only(await reporter.build_history_all(db, 7))
    english_only(await reporter.build_history_all(db, 0))
    english_only(await reporter.build_history_table(db, "telegram", 7))
    english_only(await reporter.build_history_table(db, "linkedin", 1))
    english_only(await hygiene.report_line(db, config))
    for errs in ({}, errors, {"instagram_token_expired": True}, {"linkedin_cookie_aging": 340},
                 {"instagram_token_expiring": 3}):
        payload = await tofs_status.build(db, config, errs)
        english_only(payload["title"])
        for item in payload["items"]:
            english_only(item["text"])
    await db.set_setting("profile_fail_telegram", "3")
    for item in (await tofs_status.build(db, config, {}))["items"]:
        english_only(item["text"])
    # The security mail line in every state: its name and its text.
    worker = dataclasses.replace(config, security_mail_url="https://mail.example.workers.dev", security_mail_token="t")
    await mail_event(db, "mail:old", "Security alert", days_ago=3)
    for polled, streak in ((None, "0"), (utcnow(), "0"), (utcnow(), "2"), (utcnow(), "6"),
                           (utcnow() - timedelta(hours=2), "0")):
        if polled:
            await db.set_setting(mail.POLLED_KEY, polled.isoformat())
        await db.set_setting("mail_fail_streak", streak)
        line = (await tofs_status.build(db, worker, {}))["items"][-1]
        english_only(line["name"] + " " + line["text"])


async def test_alerts(config, db):
    outcome = CollectOutcome(drops={"telegram": (1000, 900)}, spikes={"youtube": (100, 600)}, milestones=[("instagram", 1000)],
        errors={"linkedin_cookie_expired": True, "youtube": True},
    )
    for line in followers.alert_lines(outcome):
        english_only(line)
    await db.set_setting("fail_streak_youtube", "1")
    for line in await collection.alert_lines(db, outcome):
        english_only(line)
    missing = CollectOutcome(errors={"instagram_token_missing": True})
    for line in await collection.alert_lines(db, missing):
        english_only(line)
    await db.set_setting(ig.EXPIRES_KEY, (utcnow() + timedelta(days=5)).isoformat())
    expiring = CollectOutcome(errors={"instagram_token_expiring": 5})
    lines = await collection.alert_lines(db, expiring)
    assert lines
    for line in lines:
        english_only(line)

    old = {
        "title": "Channel", "username": "chan", "description": "about", "avatar": "a", "videos": "40", "media": "56",
        "name": "Sam", "biography": "bio", "handle": "@chan",
        "admins": '[{"id": "1", "name": "Owner", "status": "creator"}, {"id": "2", "name": "Mod", "status": "administrator"}]',
        "admin_access": "нет",
    }
    new = {
        **old, "title": "Giveaway", "username": "scam", "description": "win https://evil.example", "avatar": "b",
        "videos": "10", "media": "10", "name": "X", "biography": "https://evil.example", "handle": "@scam",
        "admins": '[{"id": "3", "name": "Thief", "status": "creator"}]', "admin_access": "есть",
    }
    for platform in PLATFORMS:
        for line in profile.diff(platform, old, new):
            english_only(line)
    for fails, reachable in ((2, False), (3, True)):
        for line in profile._reachability(BY_ID["telegram"], fails, reachable)[0]:
            english_only(line)
    english_only(humanize.render(profile._quote("")))
    for platform in PLATFORMS:
        changes = profile.diff(platform, old, new)
        if changes:
            english_only(profile.change_alert(changes))
    now = utcnow()
    english_only(profile._reachability(
        BY_ID["telegram"], profile.UNREACHABLE_AFTER, True, now - timedelta(hours=26), now - timedelta(hours=20), now,
        ZoneInfo("Europe/Moscow"),
    )[0][0])
    for key in humanize.EXPLANATIONS:
        english_only(humanize.alert("x", key, "y"))
    for minutes in (1, 59, 61, 120, 60 * 24 * 3 + 61):
        english_only(humanize.fmt_duration(minutes))
    # Recoveries with how long it lasted; the run's and a platform's streak ending.
    await db.set_setting("run_fail_streak", "2")
    await db.set_setting("run_fail_since", (now - timedelta(days=2)).isoformat())
    await db.set_setting("fail_streak_telegram", "3")
    await db.set_setting("fail_since_telegram", (now - timedelta(days=3)).isoformat())
    back = CollectOutcome(collected={"telegram": (1000, "api")})
    for line in await collection.alert_lines(db, back, ZoneInfo("Europe/Moscow")):
        english_only(line)
    await db.set_setting("run_fail_last_date", "")
    await db.set_setting("run_fail_streak", "1")
    for line in await collection.run_failed(db):
        english_only(line)
    # The mail worker silent and back; the comment check down, back and over its limit.
    bot = FakeBot()
    for _ in range(mail.UNREACHABLE_AFTER):
        await mail._track_reachability(bot, config, db, "HTTP 500")
    await mail._track_reachability(bot, config, db, None)
    for _ in range(comments.API_FAIL_AFTER):
        await comments._api_failed(bot, config, db, ValueError("x"))
    await comments._api_recovered(bot, config, db)
    limited = dataclasses.replace(config, comments_daily_limit=1)
    await db.add_review(-1001, 1, 5, "", "", "", "", "ok", 0, "")
    assert await comments.over_daily_limit(bot, limited, db)
    assert len(bot.messages) == 5
    for text in bot.messages:
        english_only(text)

    for platform in PLATFORMS:
        for item in hygiene.items(platform):
            english_only(t(item.label))
            english_only(t(item.question))
            english_only(t(item.advice))
            for choice in item.choices:
                english_only(t(choice.button))
    english_only(await hygiene.nudge(db, config))

    mails = [
        ("security@mail.instagram.com", "123456 is your Instagram code", ""),
        ("no-reply@accounts.google.com", "Security alert", "New sign-in on Windows"),
        ("security-noreply@linkedin.com", "Your password was changed", "You changed your password"),
        ("forwarding-noreply@google.com", "Gmail Forwarding Confirmation", "Confirmation code: 123456789"),
        ("forwarding-noreply@google.com", "Gmail Forwarding Confirmation",
         "To allow forwarding, follow the link: https://mail.google.com/mail/vf-%5BAbC%5D-3dSN"),
        ("someone@example.com", "Hello", "nothing alarming"),
    ]
    for i, (sender, subject, text) in enumerate(mails):
        title, kind, body, link = mail.describe(mail.Mail(id=str(i), sender=sender, subject=subject, text=text))
        english_only(title)
        english_only(body)
    for kind in mail.KINDS:
        english_only(t(kind.title))
        english_only(t(kind.advice))
    english_only(mail._marks_note("linkedin", {"2fa": "app", hygiene.PASSWORD_KEY: "2026-11-30"}))
    english_only(mail._marks_note("youtube", {"recovery": "yes", "2fa": "on"}))
    english_only(mail._marks_note("telegram", {"2fa": None}))


async def test_digest(config, db, make_update, make_context, bot):
    await notifier.set_mute(db, timedelta(hours=1))
    await notifier.send(bot, config, db, "x")
    await notifier.send(bot, config, db, humanize.alert("🟠 y", "follower_drop", "z"), monitor="followers")
    await notifier.set_mute(db, None)
    assert await notifier.flush_queue(bot, config, db) == 2
    english_only(bot.messages[0])                                  # the headlines and the «ℹ️ N» hint
    for row in bot.markups[0].inline_keyboard:
        for button in row:
            english_only(button.text)
    # «ℹ️ N»: the item whole, with its own row; a button whose text is gone says so.
    data = next(b.callback_data for row in bot.markups[0].inline_keyboard for b in row if b.text == "ℹ️ 1")
    for callback in (data, "dg:999"):
        update = make_update(callback=callback)
        await handlers.on_callback(update, make_context())
        for answer in update.callback_query.answers:
            english_only(answer["text"] or "")
    english_only(bot.messages[-1])
    for row in bot.markups[-1].inline_keyboard:
        for button in row:
            english_only(button.text)


async def test_backup_caption(config, db):
    bot = FakeBot()
    await db.upsert("telegram", 1000)
    await _send_backup(bot, config, db)
    english_only(bot.documents[0]["caption"])


async def test_comment_cards(db):
    with_key = dataclasses.replace(Config.from_env(), anthropic_api_key="k")
    await db.add_review(-1001, 7, 5, "Ivan (@ivan)", "buy here", "photo", "https://t.me/c/1/7", "drugs", 92, "an offer with a contact")
    await db.update_review(1, action="banned", label="confirmed")
    screen = await ui.comments_screen(db, with_key)
    screen_english(screen)
    for state in ({"action": "", "label": ""}, {"action": "deleted", "label": "confirmed"},
                  {"action": "banned", "label": "confirmed"}, {"action": "", "label": "false_positive"}):
        review = {**await db.get_review(1), **state}
        text, markup = comments.card(review, "Channel", first_message=True)
        english_only(text)
        if markup is not None:
            for row in markup.inline_keyboard:
                for button in row:
                    english_only(button.text)
    text, _ = comments.card({**await db.get_review(1), "category": "refused", "confidence": 0, "action": "", "label": ""})
    english_only(text)
    text, _ = comments.card({**await db.get_review(1), "edited_at": "2026-11-24 10:00:00"})
    english_only(text)


async def test_behaviour_notice(config, db, monkeypatch):
    """bot/behavior.py: every kind of line the update notice can carry, and its buttons."""
    import json

    from bot import behavior

    bot = FakeBot()
    mail_on = dataclasses.replace(config, security_mail_url="https://mail.example", security_mail_token="x",
                                  anthropic_api_key="k")
    await behavior.announce(bot, mail_on, db, await behavior.detect(db, mail_on, ran_before=False))
    snapshot = json.loads(await db.get_setting(behavior.SNAPSHOT_KEY))
    items = snapshot["items"]
    items["schedule"]["value"] = {"dow": "mon-fri", "time": "04:00", "tz": "Europe/Moscow"}
    items["quiet_hours"]["value"] = "23-8"
    items["short_week"]["value"] = True
    items["monitor:followers"]["value"] = False
    del items["monitor:hygiene"]
    del items["mail:login_code"]
    items["mail:new_login"]["value"] = "critical"
    for th in behavior.THRESHOLDS:
        items[f"threshold:{th.key}"]["value"] = -1
    await db.set_setting(behavior.SNAPSHOT_KEY, json.dumps(snapshot))
    assert await behavior.announce(bot, mail_on, db, await behavior.detect(db, mail_on, ran_before=True))
    english_only(bot.messages[-1])
    for row in bot.markups[-1].inline_keyboard:
        for button in row:
            english_only(button.text)

    # 1.5.0's zone by language, told once to a bot that ran before.
    monkeypatch.setenv("REPORT_TZ", "")
    moscow = dataclasses.replace(config, report_tz="Europe/Moscow")
    await db.set_setting(behavior.SNAPSHOT_KEY, "")
    assert await behavior.announce(bot, moscow, db, await behavior.detect(db, moscow, ran_before=True))
    english_only(bot.messages[-1])


async def test_profile_link_messages(config, db, monkeypatch):
    """bot/monitors/links.py: a broken link, its recovery and the ℹ️ notes, in English."""
    import json

    from bot.monitors import links

    results = {
        "https://gone.example/x": links.Result(links.BROKEN, "gone.example", t("страница не найдена ({status})")
                                               .format(status=404), "HTTP 404"),
        "https://morgunov.tech": links.Result(links.REDIRECT, "s.morgunov.tech"),
        "https://foundyou.pages.dev": links.Result(links.TECHNICAL, "foundyou.pages.dev"),
    }

    async def check_links(session, urls, retry_after=0):
        return {url: results[url] for url in urls}

    monkeypatch.setattr(links, "check_links", check_links)
    await db.set_setting("profile_telegram", json.dumps(
        {"description": "https://gone.example/x morgunov.tech foundyou.pages.dev"}))
    bot = FakeBot()
    assert await links.check(bot, config, db, None) == 2
    results["https://gone.example/x"] = links.Result(links.OK, "gone.example")
    assert await links.check(bot, config, db, None) == 1
    for text in bot.messages:
        english_only(text)


def test_infrastructure_mail_alerts():
    """The new mail kinds — a key, a phone, a new owner in search — whole, in English."""
    for sender, subject in (
        ("noreply@github.com", "[GitHub] A personal access token (classic) has been added to your account"),
        ("noreply@id.yandex.ru", "The phone number linked to your Yandex account has been changed"),
        ("sc-noreply@google.com", "New owner for https://s.morgunov.tech/"),
    ):
        text, kind, *_ = mail.describe(mail.Mail(id="1", sender=sender, subject=subject, text=""))
        assert kind is not None
        english_only(text)
    english_only(t(monitors.BY_ID["mail"].description))


async def test_reputation_report_and_screen(config, db, monkeypatch):
    """bot/reputation/: the details, their failure lines, the screen and the key prompts, in English."""
    import dataclasses as dc

    import aiohttp

    from bot import reputation
    from bot.reputation.base import Failure, Week

    def week(total, clicks=0, by=None, where=None):
        w = Week(total=total, clicks=clicks)
        w.by.update(by or {})
        w.where.update(where or {})
        return w

    class Source:
        def __init__(self, result=None, error=None):
            self.result, self.error = result, error

        async def week(self, *args, **kwargs):
            if self.error:
                raise Failure(self.error)
            return self.result

    fakes = {"rep_google": Source(week(120, 8, {"good pass": 40})), "rep_yandex": Source(error="rejected:401"),
             "rep_ai": Source(week(343, 0, {"ChatGPT-User": 200}, {"foundyou.morgunov.tech": 250}))}
    patched = tuple(dc.replace(s, module=fakes[s.monitor]) for s in reputation.SOURCES)
    monkeypatch.setattr(reputation, "SOURCES", patched)
    for s in patched:
        await db.set_setting(monitors.BY_ID[s.monitor].secret, "k")
    await db.set_setting(reputation.WORDS_KEY, "foundyou, good pass")
    await db.upsert("telegram", 1000)
    async with aiohttp.ClientSession() as session:
        await reputation.update(db, config, session)
    for line in reputation.details(await reputation.last(db), set(fakes)):
        english_only(line)
    english_only(reputation.search_line("Яндекс", week(15), week(10), clicks=False))   # a record before 1.32.0
    for code in ("key", "no_sites", "no_words", "not_available", "rejected:403", "timeout"):
        english_only(reputation.failure_line("Яндекс", code))
    english_only(reputation.reason("no_sites", "bot@project.iam.gserviceaccount.com"))
    english_only(t(reputation.OFFER))
    screen_english(await ui.reputation_screen(db, config))
    for kind in ("rep_words", "rep_google", "rep_yandex", "rep_ai"):
        screen_english(ui.input_prompt(kind))


async def test_weekly_summary(config, db, insert):
    """«🧾 Итоги недели» with every part filled, then a quiet week and no data, in English."""
    import json

    from bot import reputation
    from bot.monitors import links, outgoing

    english_only(await summary.build(db, config))                               # no data yet
    for day in range(30, -1, -1):
        if day not in (3, 4):                                                   # two missed days
            insert("telegram", 990 + (30 - day) * 3, day)
        insert("youtube", 126, day)
    english_only(await summary.build(db, config))                               # a quiet week
    with_all = dataclasses.replace(config, anthropic_api_key="k", site_ingest_url="https://s.example/api",
                                   site_ingest_token="t")
    await hygiene.set_answer(db, "telegram", "2fa", "off")
    now = utcnow()
    day = now - timedelta(days=1)                                               # in the week and in its count
    await db.add_channel_event(-100, "join", 1, "Ivan", "From IG", day)
    await db.add_channel_event(-100, "join", 2, "Anna", "", day)
    await db.add_channel_post(-100, 10, "photo", day)
    await db.set_post_reactions(-100, 10, 4, '{"👍": 3, "❤": 1}', day)
    await db.set_post_reactions(-100, 11, 9, '{"🔥": 9}', day)                 # a post from before the bot watched
    await db.set_setting("rep_cloudflare_token", "cf")
    await db.set_setting("rep_google_key", "{}")
    await db.set_setting(reputation.LAST_KEY, json.dumps({"start": "2026-11-21", "end": "2026-11-27",
        "totals": {"rep_ai": 223, "rep_google": 4}, "before": {"rep_ai": 199, "rep_google": 2}, "failed": {}}))
    await db.add_event("profile:youtube:1", "YouTube", "profile", humanize.dump(
        humanize.phrase("🟠 {platform}: новая {field}", platform="YouTube", field=humanize.phrase("аватарка канала"))))
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": "broken"},
        "https://b.tech": {"state": "redirect"}, "https://c.tech": {"state": "technical"}}))
    await db.set_setting(links.CHECKED_KEY, now.isoformat())
    for i, category in enumerate(["ok", "fraud", "spam"]):
        await db.add_review(-200, i, i, "x", "", "", "", category, 90, "")
    with sqlite3.connect(db._db_path) as conn:                                   # in the report's week
        conn.execute("UPDATE comment_reviews SET reviewed_at = datetime('now', '-2 days')")
    await db.add_api_usage(next(iter(comments.classifier.PRICES)), 3000, 900,     # a model with a price: «≈ $…»
                           (utcnow() - timedelta(days=2)).date())
    await watchdog.save(db, "https://hc-ping.com/1b2c3d4e-5f60-7182")
    await outgoing.record(None, with_all, db, outgoing.SITE, "rejected:401")
    text = await summary.build(db, with_all)
    english_only(text)
    assert "<b>🧾 Weekly summary</b> · " in text and "⚠️ Missed collections: Telegram — 2 days" in text
    assert "↳ joined 2, left 0, +19 more without a notice" in text and "Total — 1,206 · +21 (+1.8%)" in text
    assert "<b>📣 Channel</b>\n1 post · 4 reactions\n" in text and "/11" not in text    # the week's best post
    assert "↳ for Nov\xa021–27: the search engines give their data late" in text
    assert "1 doesn't open, 1 through a redirect, 1 to a technical address" in text and " · ≈ $0.0" in text
    await watchdog.record(db, "not_found")
    await db.set_setting(links.STATE_KEY, json.dumps({"https://a.tech": {"state": "ok"}}))
    english_only(await summary.build(db, with_all))
    screen_english(await ui.home(db, with_all))

    # «🩺 All statuses» in its states: waiting, late, failing, off, fine.
    from bot.monitors import mail, profile

    screen = await ui.status_screen(db, with_all)
    screen_english(screen)
    assert ", 1 problem" in screen.text and "problems 1" not in screen.text
    assert re.search(r"Total — \d,\d{3} · \+", text) and " %)" not in text      # 1,206; (+12%) as everywhere
    late = (utcnow() - timedelta(days=3)).isoformat()
    for key in (profile.checked_key("telegram"), mail.POLLED_KEY, links.CHECKED_KEY, reputation.SENT_KEY):
        await db.set_setting(key, late)
    await db.set_setting("mail_fail_streak", "1")
    await db.set_setting(comments.API_FAIL_KEY, str(comments.API_FAIL_AFTER))
    await db.set_setting(comments.API_FAIL_SINCE_KEY, late)
    await db.set_setting(ig.EXPIRES_KEY, ig.NEVER)
    mail_on = dataclasses.replace(with_all, security_mail_url="https://mail.example", security_mail_token="s",
                                  mailbox_address="bot@example.com", mailbox_password="p", instagram_username="x")
    screen_english(await ui.status_screen(db, mail_on))
    await db.set_setting("mail_fail_streak", str(mail.UNREACHABLE_AFTER))
    await monitors.set_switch(db, "links", False)
    await notifier.set_mute(db, timedelta(hours=1))
    screen_english(await ui.status_screen(db, mail_on))
    await notifier.set_mute(db, None)


async def test_sample_controls_and_site_receipt_in_english(config, db):
    from bot.monitors import outgoing, replies

    cfg = dataclasses.replace(config, site_ingest_url="https://site.test", site_ingest_token="stub")
    screen_english(ui.voice_clear_confirm())
    await replies.set_voice_enabled(db, False)
    screen_english(await ui.replies_screen(db, cfg))
    await outgoing.record(None, cfg, db, outgoing.SITE, None, "site.test",
                          receipt={"accepted": ["telegram"], "deferred": ["youtube"], "skipped": ["github"]})
    screen = await ui.settings(db, cfg)
    screen_english(screen)
    assert "Skipped by the site — GitHub" in screen.text
    english_only(outgoing.reason("receipt"))
