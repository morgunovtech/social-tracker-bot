import dataclasses
import json
import re
from datetime import date, timedelta

import pytest

from bot import humanize, monitors, notifier, security_log
from bot.db import utcnow
from bot.monitors import hygiene, profile
from bot.platforms import BY_ID
from bot.platforms.base import Platform
from bot.reporter import day_month

TELEGRAM = BY_ID["telegram"]
YOUTUBE = BY_ID["youtube"]


def _admins(*members):
    return json.dumps([{"id": i, "name": n, "status": s} for i, n, s in members])


CHANNEL = {
    "title": "Мой канал",
    "username": "my_channel",
    "description": "Про код. Связь: https://morgunov.tech",
    "photo": "p1",
    "admins": _admins((1, "Owner (@owner)", "creator"), (99, "Bot", "administrator")),
}


# --- module switches ---------------------------------------------------------

async def test_monitors_are_on_by_default_and_toggle(config, db):
    assert await monitors.is_on(db, config, "followers")
    assert await monitors.toggle(db, "followers") is False
    assert not await monitors.is_on(db, config, "followers")
    assert await monitors.toggle(db, "followers") is True


async def test_monitor_needing_configuration_is_off_without_it(config, db):
    assert not await monitors.is_on(db, config, "mail")              # conftest sets no mail worker
    configured = dataclasses.replace(config, security_mail_url="https://w", security_mail_token="t")
    assert await monitors.is_on(db, configured, "mail")
    no_profiles = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None)
    assert not await monitors.is_on(db, no_profiles, "profile")      # LinkedIn has no watched fields


# --- profile diff ------------------------------------------------------------

def test_unchanged_profile_is_silent():
    assert profile.diff(TELEGRAM, CHANNEL, dict(CHANNEL)) == []


def test_text_change_and_a_new_link_is_critical():
    renamed = {**CHANNEL, "title": "Tesla Live", "description": "Розыгрыш BTC: https://scam.example/x"}
    lines = profile.diff(TELEGRAM, CHANNEL, renamed)
    assert lines[0] == "🟠 Telegram: название канала — «Мой канал» → «Tesla Live»"
    assert lines[1].startswith("🔴 Telegram: похоже на взлом — описание канала") and "hxxps://scam[.]example/x" in lines[1]
    assert "https://" not in "".join(lines)                # quoted links are not clickable


def test_link_list_is_capped():
    links = " ".join(f"https://spam{i}.example" for i in range(40))
    (line,) = profile.diff(TELEGRAM, CHANNEL, {**CHANNEL, "description": links})
    listed = line.split("новые ссылки:")[1]
    assert listed.count("hxxps://") == profile.MAX_LINKS and listed.endswith("и ещё 35")


def test_defang():
    assert monitors.defang("см. evil.example/x и https://a.b/c, т.е. v1.2") == (
        "см. evil[.]example/x и hxxps://a[.]b/c, т.е. v1.2"
    )


def test_untrusted_text_loses_direction_and_invisible_characters():
    # U+202E shows «moc.elgoog» as «google.com»; isolates, zero-width marks,
    # the BOM and control characters hide what is really there.
    assert monitors.clean("evil\u202e\u2066moc\u2069\u200b\u200f\ufeff\x07.x") == "evilmoc.x"
    assert monitors.clean("line one\nline\ttwo") == "line one\nline\ttwo"     # newline and tab stay
    assert monitors.defang("support\u202e moc.live") == "support moc[.]live"


def test_admin_names_lose_direction_overrides():
    hijacked = {**CHANNEL, "admins": _admins(
        (1, "Owner (@owner)", "creator"), (99, "Bot", "administrator"), (7, "Supp\u202eort\u200d", "administrator"),
    )}
    (line,) = profile.diff(TELEGRAM, CHANNEL, hijacked)
    assert line == "🔴 Telegram: похоже на взлом — новый админ Support"


def test_long_text_is_cut():
    long_text = {**CHANNEL, "description": "слово " * 100}
    (line,) = profile.diff(TELEGRAM, CHANNEL, long_text)
    assert line.endswith("…»") and len(line) < 2 * profile.SNIPPET_LEN + 80


def test_avatar_and_admin_changes():
    changed = {
        **CHANNEL,
        "photo": "p2",
        "admins": _admins((2, "Stranger (@x)", "creator"), (99, "Bot", "administrator")),
    }
    lines = profile.diff(TELEGRAM, CHANNEL, changed)
    assert "🟠 Telegram: новая аватарка канала" in lines
    assert "🔴 Telegram: похоже на взлом — новый админ Stranger (@x)" in lines
    assert "🟠 Telegram: админ удалён — Owner (@owner)" in lines
    assert "🔴 Telegram: похоже на взлом — сменился владелец: Owner (@owner) → Stranger (@x)" in lines


def test_admin_names_are_defanged():
    hijacked = {**CHANNEL, "admins": _admins(
        (1, "Owner (@owner)", "creator"), (99, "Bot", "administrator"), (7, "support evil.com", "administrator"),
    )}
    (line,) = profile.diff(TELEGRAM, CHANNEL, hijacked)
    assert line == "🔴 Telegram: похоже на взлом — новый админ support evil[.]com"


def test_admin_rename_is_not_a_change():
    renamed = {**CHANNEL, "admins": _admins((1, "New Name", "creator"), (99, "Bot", "administrator"))}
    assert profile.diff(TELEGRAM, CHANNEL, renamed) == []


@pytest.mark.parametrize(("was", "now", "alerted"), [(40, 0, True), (40, 37, False), (40, 36, True), (5, 3, False)])
def test_video_drop(was, now, alerted):
    old = {"videos": str(was)}
    lines = profile.diff(YOUTUBE, old, {"videos": str(now)})
    assert bool(lines) is alerted


def test_field_missing_on_one_side_is_ignored():
    assert profile.diff(TELEGRAM, {"title": "a"}, {"title": "a", "photo": "p"}) == []


# --- profile check -----------------------------------------------------------

class FakeTelegram(Platform):
    id = "telegram"
    label = "Telegram"
    profile_fields = BY_ID["telegram"].profile_fields

    def __init__(self, values):
        self.values = values

    def enabled(self, config):
        return True

    async def fetch_profile(self, ctx):
        return self.values.pop(0)


@pytest.fixture
def watch(monkeypatch):
    """Profile fetches return the queued values in order (None = failed fetch)."""
    values: list = []
    monkeypatch.setattr(profile.platforms, "enabled", lambda config: [FakeTelegram(values)])
    return values


async def test_first_look_is_baseline_then_changes_are_alerted_once(bot, config, db, watch):
    watch += [CHANNEL, {**CHANNEL, "title": "Hacked"}, {**CHANNEL, "title": "Hacked"}]
    assert await profile.check(bot, config, db, None) == 0
    assert await db.get_setting(profile.checked_key("telegram"))               # read: «🩺 Все статусы» says when
    assert await profile.check(bot, config, db, None) == 1
    line = "🟠 Telegram: название канала — «Мой канал» → «Hacked»"
    # The one shape: headline, what it means and usually is, what to do, the technical line last.
    alert = bot.messages[0]
    assert alert.startswith(f"{line}\n\nПрофиль изменился.") and "\n\nЧто делать:\n• " in alert
    assert alert.endswith("Тех.: проверка профиля раз в 30 мин") and bot.silent == [True]
    assert await profile.check(bot, config, db, None) == 0
    # The log keeps the line before translation; the screen renders it (bot/security_log.py).
    (event,) = await db.recent_events()
    assert event["kind"] == "profile" and security_log.line(event["detail"]) == line
    assert humanize.load(event["detail"]) == {
        "key": "{icon} {platform}: {field} — «{before}» → «{after}»",
        "params": {"icon": "🟠", "platform": "Telegram", "field": {"key": "название канала"},
                   "before": "Мой канал", "after": "Hacked"},
    }


async def test_hijack_signs_ring_through_a_mute_while_changes_wait(bot, config, db, watch):
    watch += [CHANNEL, {**CHANNEL, "title": "Hacked"}, {**CHANNEL, "title": "Hacked", "photo": "p2"},
              {**CHANNEL, "title": "Hacked", "photo": "p2", "description": "win https://scam.example"}]
    await profile.check(bot, config, db, None)
    assert await profile.check(bot, config, db, None) == 1          # 🟠 title: delivered, silently
    assert bot.silent == [True]
    await notifier.set_mute(db, timedelta(hours=1))
    assert await profile.check(bot, config, db, None) == 1          # 🟠 avatar: queued, the baseline moves on
    assert len(bot.messages) == 1 and len(await db.peek_notifications()) == 1
    assert await profile.check(bot, config, db, None) == 1          # 🔴 a link: rings through the mute
    assert bot.silent == [True, False] and "🔴 Telegram: похоже на взлом — описание канала" in bot.messages[1]


async def test_failed_send_keeps_the_old_baseline_and_retries(bot, config, db, watch):
    watch += [CHANNEL, {**CHANNEL, "title": "Hacked"}, {**CHANNEL, "title": "Hacked"}]
    await profile.check(bot, config, db, None)
    send = bot.send_message

    async def broken(*args, **kwargs):
        raise RuntimeError("Telegram is down")

    bot.send_message = broken
    assert await profile.check(bot, config, db, None) == 0
    assert await db.recent_events() == []
    bot.send_message = send
    assert await profile.check(bot, config, db, None) == 1  # the same change, alerted now
    assert "«Hacked»" in bot.messages[0]


async def test_field_missing_from_a_fetch_keeps_its_baseline(bot, config, db, watch):
    without_title = {k: v for k, v in CHANNEL.items() if k != "title"}
    watch += [CHANNEL, without_title, {**CHANNEL, "title": "Hacked"}]
    await profile.check(bot, config, db, None)
    assert await profile.check(bot, config, db, None) == 0
    assert await profile.check(bot, config, db, None) == 1      # still compared with «Мой канал»


async def test_unreachable_profile_alerted_once_and_recovery(bot, config, db, watch):
    watch += [CHANNEL] + [None] * (profile.UNREACHABLE_AFTER + 1) + [CHANNEL]
    await profile.check(bot, config, db, None)
    sent = [await profile.check(bot, config, db, None) for _ in range(profile.UNREACHABLE_AFTER + 1)]
    assert sent == [0] * (profile.UNREACHABLE_AFTER - 1) + [1, 0]
    assert bot.messages[0].startswith("🔴 Telegram: профиль не читается") and "Я не вижу профиль" in bot.messages[0]
    assert "сменить пароль" not in bot.messages[0]                   # not a change of the profile
    assert await profile.check(bot, config, db, None) == 1
    # One message with how long it was unreadable, from the first failed check; it rings like the fall.
    assert re.fullmatch(r"✅ Telegram: профиль снова доступен\. Не читался \d+ мин \(\d\d:\d\d–\d\d:\d\d\)\. "
                        r"Ничего делать не нужно\.", bot.messages[1]), bot.messages[1]
    assert bot.silent == [False, False]


async def test_hijack_signs_come_first_in_one_alert(bot, config, db, watch):
    hijacked = {**CHANNEL, "title": "Giveaway", "admins": _admins(
        (1, "Owner (@owner)", "creator"), (99, "Bot", "administrator"), (7, "Thief", "administrator"),
    )}
    watch += [CHANNEL, hijacked]
    await profile.check(bot, config, db, None)
    assert await profile.check(bot, config, db, None) == 1
    head, rest = bot.messages[0].split("\n", 1)
    assert head == "🔴 Telegram: похоже на взлом — новый админ Thief"
    assert rest.startswith("🟠 Telegram: название канала") and "Так выглядит угон" in rest
    assert bot.silent == [False]


# --- hygiene -----------------------------------------------------------------

def _marks(**values: str) -> dict[str, hygiene.Mark]:
    return {key: hygiene.Mark(value, hygiene.BY_YOU, None) for key, value in values.items()}


def test_only_what_a_mail_or_the_owner_can_answer_is_counted():
    youtube = [i.key for i in hygiene.items(YOUTUBE)]
    linkedin = [i.key for i in hygiene.items(BY_ID["linkedin"])]
    telegram = [i.key for i in hygiene.items(TELEGRAM)]
    assert youtube == ["2fa", "backup", "recovery"]           # Google mails about backup codes
    assert linkedin == ["2fa", "recovery"]                    # backup codes elsewhere: advice
    assert telegram == ["2fa", "backup", "sessions"]          # the cloud password's recovery email
    for platform in (YOUTUBE, BY_ID["linkedin"], TELEGRAM):
        assert "unique" in [i.key for i in hygiene.advice(platform)]      # no network or mail shows it
        for item in hygiene.items(platform):
            best = [c for c in item.choices if c.weight == item.best]
            assert any(c.tap for c in best) and any(c.weight < item.best for c in item.taps)


def test_unknown_is_not_a_failure():
    today = utcnow().date()
    empty = hygiene.account(YOUTUBE, {}, today)
    assert (empty.known, empty.total, empty.problems) == (0, 4, ())

    best = _marks(**{"2fa": "app", "backup": "yes", "recovery": "yes", "pwd": today.isoformat()})
    assert hygiene.account(YOUTUBE, best, today) == hygiene.Summary(4, 4, ())

    # Dated today: an undated day 400 days back can fall where _undated_tap reads
    # it as the «больше года» button of 1.22.1 (it did from 2026-12-07 on).
    weak = {k: hygiene.Mark(v, hygiene.BY_YOU, today) for k, v in (("2fa", "sms"), ("pwd", str(today - timedelta(400))))}
    summary = hygiene.account(YOUTUBE, weak, today)
    assert (summary.known, summary.total) == (2, 4)
    recs = [p.todo for p in summary.problems]              # the most important first
    assert "SMS" in recs[0] and "400 дн." in recs[1]          # the 2FA advice outweighs the password age
    assert summary.problems[0].short == "YouTube: 2FA только по SMS"


def test_2fa_on_from_a_mail_is_not_a_problem():
    today = utcnow().date()
    on = {"2fa": hygiene.Mark("on", hygiene.BY_MAIL, today)}
    assert hygiene.account(YOUTUBE, on, today) == hygiene.Summary(1, 4, ())
    item = hygiene.items(YOUTUBE)[0]
    assert hygiene.item_status(item, on) == ("✅", "включена, способ не назван")
    assert "on" not in [c.value for c in item.taps]          # a mail's answer, never a button
    assert hygiene.source(on["2fa"]) == f"из письма от {day_month(today)}"
    assert hygiene.source(hygiene.Mark("yes", hygiene.BY_YOU, None)) == "отмечено тобой"   # before 1.19.0


def _pwd(value: str, given_days_ago: int, by: str = hygiene.BY_YOU) -> dict[str, hygiene.Mark]:
    given = utcnow().date() - timedelta(days=given_days_ago)
    return {hygiene.PASSWORD_KEY: hygiene.Mark(value, by, given)}


def test_a_password_range_stays_a_range():
    """«около полугода» is not 180 days: the owner's range is shown as a range and
    warns when its middle passes a year; a day a mail gave is shown in days."""
    today = utcnow().date()

    def view(ans):
        summary = hygiene.account(YOUTUBE, ans, today)
        return hygiene.password_status(ans, today), [p.short for p in summary.problems]

    assert view(_pwd("half", 0)) == (("✅", "около полугода назад"), [])           # the owner's words
    assert view(_pwd("half", 40)) == (("✅", "4–14 мес. назад"), [])               # 131–405 days by now
    assert view(_pwd("half", 140)) == (                                           # the middle (228 + 140) is past a year
        ("🟠", "7–17 мес. назад"), ["YouTube: пароль, похоже, не менялся больше года"])
    assert view(_pwd("year", 0)) == (("🟠", "больше года назад"), ["YouTube: пароль не менялся больше года"])
    assert view(_pwd("month", 0)) == (("✅", "около месяца назад"), [])
    assert view(_pwd("month", 330)) == (                                          # middle 45.5 + 330 > 365
        ("🟠", "11–14 мес. назад"), ["YouTube: пароль, похоже, не менялся больше года"])
    assert view(_pwd("month", 400)) == (("🟠", "больше года назад"), ["YouTube: пароль не менялся больше года"])

    exact = (today - timedelta(days=400)).isoformat()
    assert view(_pwd(exact, 0, hygiene.BY_MAIL)) == (("🟠", "400 дн. назад"), ["YouTube: пароль не менялся 400 дн."])
    assert view(_pwd(today.isoformat(), 0)) == (("✅", "сегодня"), [])            # «сегодня»: a day, known


def test_a_range_stored_as_a_day_before_1_22_2_is_read_as_the_range():
    today = utcnow().date()
    for days, shown in ((30, "около месяца назад"), (180, "около полугода назад"), (366, "больше года назад")):
        given = today - timedelta(days=3)
        ans = {hygiene.PASSWORD_KEY: hygiene.Mark((given - timedelta(days=days)).isoformat(), hygiene.BY_YOU, given)}
        assert hygiene.password_status(ans, today)[1] == shown
    # A mail's day and a day no button gave stay days.
    mail = {hygiene.PASSWORD_KEY: hygiene.Mark((today - timedelta(days=183)).isoformat(), hygiene.BY_MAIL, today)}
    assert hygiene.password_status(mail, today)[1] == "183 дн. назад"


def test_an_undated_mark_from_before_1_19_0_is_read_as_the_one_button_that_fits():
    """Before 1.19.0 a mark kept no day, but it was tapped between 03.11 and 30.11
    2026 — the owner's Telegram: «больше года» on 03.11, «394 дн.» on 01.12."""
    today = utcnow().date()

    def undated(day):
        return {hygiene.PASSWORD_KEY: hygiene.Mark(day.isoformat(), hygiene.BY_YOU, None)}

    telegram = hygiene.password(undated(date(2026, 11, 3) - timedelta(days=366)), today)
    assert (telegram.day, telegram.age.value, telegram.since) == (None, "year", (today - date(2026, 11, 3)).days)
    half = hygiene.password(undated(date(2026, 11, 20) - timedelta(days=180)), today)
    assert (half.age.value, half.since) == ("half", (today - date(2026, 11, 20)).days)
    tapped_today = hygiene.password(undated(date(2026, 11, 10)), today)          # «сегодня» on 10.11: a day
    assert tapped_today == hygiene.Password(date(2026, 11, 10), None, 0)
    older = hygiene.password(undated(date(2025, 1, 1)), today)                  # no button fits: a day
    assert older == hygiene.Password(date(2025, 1, 1), None, 0)


def test_the_password_buttons_store_a_day_or_a_range():
    today = utcnow().date()
    assert hygiene.password_answer("today", today) == today.isoformat()
    assert [hygiene.password_answer(v, today) for v in ("month", "half", "year")] == ["month", "half", "year"]
    assert [hygiene.password_answer(v, today) for v in ("0", "30", "180", "366")] == [   # 1.22.1's buttons
        today.isoformat(), "month", "half", "year"]
    assert hygiene.password_answer("7", today) is None and hygiene.password_answer("decade", today) is None


async def test_overall_counts_what_is_known_and_names_the_worst_problem(config, db):
    assert await hygiene.report_line(db, config) == "🛡 Безопасность: пока ничего не проверено"

    today = utcnow().date().isoformat()
    for key, value in {"2fa": "on", "backup": "yes", "sessions": "yes", "unique": "yes", "pwd": today}.items():
        await hygiene.set_answer(db, "telegram", key, value)
    summary = await hygiene.overall(db, config)
    assert (summary.known, summary.total, summary.problems) == (4, 4 + 4 + 3, ())      # «unique» is advice
    assert await hygiene.report_line(db, config) == "🛡 Безопасность: проверено 4 из 11, проблем нет"

    await hygiene.set_answer(db, "linkedin", "2fa", "off")
    await hygiene.set_answer(db, "youtube", "recovery", "no")
    line = await hygiene.report_line(db, config)
    assert line == "🛡 Безопасность: проверено 6 из 11, 🟠 LinkedIn: 2FA выключена — и ещё 1 пункт чек-листа"


async def test_overall_puts_the_most_valuable_advice_first(config, db):
    today = utcnow().date().isoformat()
    telegram = {"2fa": "on", "backup": "yes", "sessions": "no", "pwd": today}
    youtube = {"2fa": "app", "backup": "yes", "recovery": "yes", "pwd": today}
    for platform, marks in (("telegram", telegram), ("youtube", youtube), ("linkedin", {"2fa": "off"})):
        for key, value in marks.items():
            await hygiene.set_answer(db, platform, key, value)
    problems = (await hygiene.overall(db, config)).problems
    assert [p.todo.split(":")[0] for p in problems] == ["LinkedIn", "Telegram"]    # 4 beats 2, listed earlier


async def test_nudge_advises_once_then_only_on_problems(config, db, monkeypatch):
    first = await hygiene.nudge(db, config)
    assert first.startswith("🛡 Безопасность: пока ничего не проверено") and first.endswith("🛡 Безопасность")
    assert "совет один раз" in first and "уникальный пароль" in first and "резервные коды 2FA" in first
    assert "LinkedIn: сохрани резервные коды" in first                 # YouTube's are an item, not advice
    assert "подключи их: 🔌 Подключения" in first                      # no security mails yet
    assert await hygiene.nudge(db, config) is None

    month_later = utcnow() + timedelta(days=hygiene.NUDGE_EVERY_DAYS)
    monkeypatch.setattr(hygiene, "utcnow", lambda: month_later)
    assert await hygiene.nudge(db, config) is None                     # nothing known is wrong: silence

    await hygiene.set_answer(db, "telegram", "2fa", "off")
    second = await hygiene.nudge(db, config)
    assert second.count("•") == 1 and "облачный пароль" in second and "совет один раз" not in second


async def test_the_owners_old_marks_are_brought_back_for_review(config, db, monkeypatch):
    await hygiene.set_answer(db, "telegram", "2fa", "on")
    await db.set_setting("hygiene_advised_at", utcnow().date().isoformat())
    assert await hygiene.nudge(db, config) is None
    later = utcnow() + timedelta(days=hygiene.REVIEW_EVERY_DAYS)
    monkeypatch.setattr(hygiene, "utcnow", lambda: later)
    assert "не пересматривались 90 дн." in await hygiene.nudge(db, config)


async def test_a_mail_mark_is_no_review_and_keeps_its_source(db):
    today = utcnow().date()
    await hygiene.mark_from_mail(db, "youtube", hygiene.PASSWORD_KEY, today.isoformat(), today)
    await hygiene.mark_from_mail(db, "youtube", "2fa", "on", today)
    assert await db.get_setting("hygiene_youtube_pwd") == today.isoformat()
    assert await db.get_setting("hygiene_reviewed_at") is None
    marks = await hygiene.marks(db, YOUTUBE)
    assert marks["2fa"] == hygiene.Mark("on", hygiene.BY_MAIL, today)

    await hygiene.mark_from_mail(db, "youtube", "2fa", None, today)      # changed, no telling how
    assert "2fa" not in await hygiene.marks(db, YOUTUBE)


async def test_a_mark_from_before_the_source_was_kept_is_the_owners(db):
    await db.set_setting("hygiene_telegram_2fa", "on")                   # 1.17.1 kept only the value
    assert (await hygiene.marks(db, TELEGRAM))["2fa"] == hygiene.Mark("on", hygiene.BY_YOU, None)


def test_a_mail_mark_must_fit_the_accounts_checklist():
    assert hygiene.accepts("youtube", "2fa", "on").key == "2fa"
    assert hygiene.accepts("telegram", "2fa", "on").key == "2fa"
    assert hygiene.accepts("telegram", "2fa", "app") is None           # the cloud password has no «app»
    assert hygiene.accepts("telegram", "recovery", "yes") is None      # not on Telegram's list
    assert hygiene.accepts("linkedin", "backup", "yes") is None        # advice there, not an item
    assert hygiene.accepts("linkedin", "unique", None) is None
    assert hygiene.accepts("myspace", "2fa", "on") is None
    assert hygiene.accepts(None, "2fa", "on") is None
