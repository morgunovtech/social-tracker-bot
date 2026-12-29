import dataclasses
import json
import re
from datetime import timedelta

import pytest
from conftest import refuse_everything, whole

from bot import humanize, monitors, notifier, security_log
from bot.monitors import profile
from bot.platforms import BY_ID
from bot.platforms.base import Platform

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
    # A link alone asks: the owner adds links too; only a second sign makes it «похоже на взлом» (bot/hijack.py).
    assert lines[1].startswith("🔴 Telegram: описание канала — ") and "hxxps://scam[.]example/x" in lines[1]
    assert lines[1].split("\n")[0].endswith(", это ты?")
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
    assert line == "🔴 Telegram: новый админ Support, это ты?"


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
    assert "🔴 Telegram: новый админ Stranger (@x), это ты?" in lines
    assert "🟠 Telegram: админ удалён — Owner (@owner)" in lines
    assert "🔴 Telegram: похоже на взлом — сменился владелец: Owner (@owner) → Stranger (@x)" in lines


def test_admin_names_are_defanged():
    hijacked = {**CHANNEL, "admins": _admins(
        (1, "Owner (@owner)", "creator"), (99, "Bot", "administrator"), (7, "support evil.com", "administrator"),
    )}
    (line,) = profile.diff(TELEGRAM, CHANNEL, hijacked)
    assert line == "🔴 Telegram: новый админ support evil[.]com, это ты?"


def test_admin_rename_is_not_a_change():
    renamed = {**CHANNEL, "admins": _admins((1, "New Name", "creator"), (99, "Bot", "administrator"))}
    assert profile.diff(TELEGRAM, CHANNEL, renamed) == []


@pytest.mark.parametrize(("was", "now", "alerted"), [(40, 0, True), (40, 37, False), (40, 36, True), (5, 3, False)])
def test_video_drop(was, now, alerted):
    old = {"videos": str(was)}
    lines = profile.diff(YOUTUBE, old, {"videos": str(now)})
    assert bool(lines) is alerted


@pytest.mark.parametrize(("now", "strong", "line"), [
    (22, False, "🟠 GitHub: публичные репозитории — было 27, стало 22 (−5)"),       # the owner tidying up (16 Dec 2026)
    (0, True, "🔴 GitHub: публичные репозитории — было 27, стало 0 (−27), это ты?"),
])
def test_fewer_repositories_is_no_hijack_unless_none_is_left(now, strong, line):
    github, old, new = BY_ID["github"], {"repos": "27"}, {"repos": str(now)}
    assert profile.diff(github, old, new) == [line]
    assert [c.strong for c in profile.changes(github, old, new)] == [strong]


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
    # A 🟠 is short: the headline and what to do; the whole behind «ℹ️ Подробнее» (BOT_PRINCIPLES §3).
    assert bot.messages[0].startswith(f"{line}\n\nЧто делать:\n• ") and "Тех.:" not in bot.messages[0]
    # The one shape: headline, what it means and usually is, what to do, the technical line last.
    alert = await whole(db, bot, 0)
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
    assert bot.silent == [True, False] and bot.messages[1].startswith("🔴 Telegram: описание канала")
    # The earlier changes are the same sign («profile»): one strong sign asks, with the steps of Telegram.
    assert "похоже на взлом" not in bot.messages[1] and "Что делать, если это не ты:" in bot.messages[1]
    assert "Завершить все другие сеансы" in bot.messages[1]


async def test_a_change_telegram_did_not_take_waits_and_one_nobody_can_be_told_of_keeps_the_baseline(bot, config, db, watch):
    watch += [CHANNEL, {**CHANNEL, "title": "Hacked"}, {**CHANNEL, "title": "Hacked"}, {**CHANNEL, "title": "Hacked"}]
    await profile.check(bot, config, db, None)
    assert await profile.check(bot, dataclasses.replace(config, admin_chat_id=None), db, None) == 0
    assert await db.recent_events() == []
    send, bot.send_message = bot.send_message, refuse_everything
    assert await profile.check(bot, config, db, None) == 1  # the same change, taken now
    bot.send_message = send
    assert await profile.check(bot, config, db, None) == 0 and bot.messages == []
    await notifier.flush_outbox(bot, config, db)
    assert len(bot.messages) == 1 and "«Hacked»" in bot.messages[0]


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
    assert head == "🔴 Telegram: новый админ Thief, это ты?"
    assert rest.startswith("🟠 Telegram: название канала") and "Так выглядит угон" in rest
    assert bot.silent == [False]

































