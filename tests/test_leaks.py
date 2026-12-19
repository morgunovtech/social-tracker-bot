"""Breaches of the owner's addresses — Have I Been Pwned (bot/monitors/leaks.py):
its answers, the weekly check and what it says, the free notification mail,
the 🩺 row, the screen and the key from the chat. No request leaves the test."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import timedelta

import aiohttp
import pytest
from conftest import whole

from bot import callbacks as cb
from bot import handlers, i18n, monitors, status, ui
from bot.db import utcnow
from bot.monitors import leaks
from bot.monitors.mail import Mail, kind_of, sender_of

LINKEDIN = {"Name": "LinkedIn", "Title": "LinkedIn", "Domain": "linkedin.com", "BreachDate": "2012-05-05",
            "DataClasses": ["Email addresses", "Passwords"]}
ADOBE = {"Name": "Adobe", "Title": "Adobe", "Domain": "adobe.com", "BreachDate": "2013-10-04",
         "DataClasses": ["Email addresses", "Password hints"]}


# --- what HIBP answers ----------------------------------------------------------

class FakeResponse:
    def __init__(self, status: int, body=None, headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    async def json(self, content_type=None):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    """Plays HIBP: answers in order, records what was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers or {}))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def no_wait(monkeypatch):
    waits: list[float] = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(leaks.asyncio, "sleep", sleep)
    return waits


def test_addresses_people_write():
    assert leaks.parse_emails("Me@Example.com, me@example.com; work@corp.io\n<old@mail.ru> не почта") == [
        "me@example.com", "work@corp.io", "old@mail.ru"]
    assert leaks.parse_emails("") == []
    assert len(leaks.parse_emails(", ".join(f"a{i}@x.io" for i in range(15)))) == leaks.MAX_EMAILS


async def test_lookup_reads_every_answer(no_wait):
    session = FakeSession(FakeResponse(404))
    assert await leaks.lookup(session, "k", "a+b@x.io") == []
    url, headers = session.calls[0]
    assert "/breachedaccount/a%2Bb@x.io?truncateResponse=false" in url
    assert headers["hibp-api-key"] == "k" and headers["user-agent"].startswith("SocialTracker")
    assert await leaks.lookup(FakeSession(FakeResponse(200, [LINKEDIN])), "k", "a@x.io") == [LINKEDIN]
    for answer, code in ((FakeResponse(401), "key"), (FakeResponse(403), "forbidden"),
                         (FakeResponse(503), "http:503"), (aiohttp.ClientConnectionError(), "connect")):
        with pytest.raises(leaks.Failure) as failure:
            await leaks.lookup(FakeSession(answer), "k", "a@x.io")
        assert failure.value.code == code
    # «429»: one wait as long as HIBP asks (within the limit), then a failure.
    session = FakeSession(FakeResponse(429, headers={"retry-after": "2"}), FakeResponse(404))
    assert await leaks.lookup(session, "k", "a@x.io") == [] and no_wait == [2.0]
    with pytest.raises(leaks.Failure) as failure:
        await leaks.lookup(FakeSession(FakeResponse(429, headers={"retry-after": "999"}), FakeResponse(429)),
                           "k", "a@x.io")
    assert failure.value.code == "limit" and no_wait[-1] == leaks.RETRY_LIMIT


async def test_a_key_is_tried_on_hibps_test_address():
    session = FakeSession(FakeResponse(200, [LINKEDIN]))
    assert await leaks.check_key(session, "  k  ") is None
    assert leaks.TEST_ACCOUNT in session.calls[0][0] and session.calls[0][1]["hibp-api-key"] == "k"
    assert await leaks.check_key(FakeSession(FakeResponse(401)), "k") == "key"
    assert leaks.reason("key") == "ключ не подходит — HIBP ответил 401"
    assert leaks.reason("http:500") == "HIBP ответил ошибкой"


# --- the weekly check ----------------------------------------------------------------

@pytest.fixture
async def hibp(db, monkeypatch):
    """The key and two addresses; .found is what HIBP knows by address,
    .fail a failure code for the next lookups."""

    class State:
        found: dict[str, list[dict]] = {}
        fail: str | None = None

    async def lookup(session, key, email):
        if State.fail:
            raise leaks.Failure(State.fail)
        return State.found.get(email, [])

    monkeypatch.setattr(leaks, "lookup", lookup)
    monkeypatch.setattr(leaks, "PAUSE", 0)
    await db.set_setting(leaks.KEY, "key")
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io, work@y.io")
    return State


async def test_the_first_check_says_what_is_known_then_only_what_is_new(bot, config, db, hibp):
    hibp.found = {"me@x.io": [LINKEDIN]}
    assert await leaks.run(bot, config, db) == 1
    assert bot.messages[0] == ("🔓 Утечки почты — первая проверка: 1\n"
                               "• me@x.io — LinkedIn (2012), с паролями\n\n"
                               "Это утечки чужих сайтов, где ты заводил аккаунт на эту почту. Где утекли пароли — "
                               "смени пароль там и везде, где он повторялся. О новых утечках скажу сразу.")
    assert bot.silent == [True]
    # A week has not passed: no request; forced, the same breaches say nothing.
    assert await leaks.run(bot, config, db) == 0
    assert await leaks.run(bot, config, db, force=True) == 0 and len(bot.messages) == 1
    # A new breach is an alert with its meaning and steps.
    hibp.found = {"me@x.io": [LINKEDIN], "work@y.io": [ADOBE]}
    assert await leaks.run(bot, config, db, force=True) == 1
    assert bot.messages[1].startswith("🟠 Почта в утечке: work@y.io — Adobe\n\nЧто делать:")     # short: the list is behind
    alert = await whole(db, bot, 1)
    assert alert.startswith("🟠 Почта в утечке: work@y.io — Adobe\n• work@y.io — Adobe (2013)\n")
    assert "Сайт, где ты заводил аккаунт на эту почту, взломали" in alert
    assert "passwords.google.com" in alert and "Have I Been Pwned, проверка раз в неделю" in alert
    found = await leaks.state(db)
    assert found["breaches"] == {"me@x.io": ["LinkedIn"], "work@y.io": ["Adobe"]} and found["error"] is None
    assert found["info"]["LinkedIn"] == {"title": "LinkedIn", "domain": "linkedin.com", "date": "2012-05-05",
                                         "passwords": True}
    # Two new at once: one alert that counts them.
    hibp.found["me@x.io"] = [LINKEDIN, {**ADOBE, "Name": "Canva", "Title": "Canva"},
                             {**ADOBE, "Name": "Dropbox", "Title": "Dropbox"}]
    await leaks.run(bot, config, db, force=True)
    assert (await whole(db, bot, 2)).startswith("🟠 Почта в новых утечках: 2\n• me@x.io — Canva (2013)\n• me@x.io — Dropbox")


async def test_an_address_added_later_is_a_first_check_not_an_alert(bot, config, db, hibp):
    """Its breaches of years ago came as «🟠 Почта в новых утечках» (until 1.25.5)."""
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    hibp.found = {"me@x.io": [LINKEDIN], "old@z.io": [ADOBE]}
    assert await leaks.run(bot, config, db) == 1
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io, old@z.io")
    assert await leaks.run(bot, config, db, force=True) == 1
    assert bot.messages[1].startswith("🔓 Утечки почты — первая проверка: 1\n• old@z.io — Adobe (2013)")
    assert bot.silent == [True, True]
    # A new breach of the known address and a new address at once: the alert and the quiet list.
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io, old@z.io, work@y.io")
    hibp.found["me@x.io"] = [LINKEDIN, {**ADOBE, "Name": "Canva", "Title": "Canva"}]
    assert await leaks.run(bot, config, db, force=True) == 2
    assert bot.messages[2].startswith("✅ Утечки почты: ни одного из адресов (1) нет в известных утечках")
    assert bot.messages[3].startswith("🟠 Почта в утечке: me@x.io — Canva")


async def test_a_removed_address_leaves_the_screen_at_once(make_update, make_context, bot, config, db, hibp):
    hibp.found = {"me@x.io": [LINKEDIN], "work@y.io": [ADOBE]}
    await leaks.run(bot, config, db)
    context = make_context()
    context.user_data["awaiting"] = "leak_emails"
    await handlers.input_conv_value(make_update(text="me@x.io"), context)
    found = await leaks.state(db)
    assert found["breaches"] == {"me@x.io": ["LinkedIn"]} and list(found["info"]) == ["LinkedIn"]
    assert "Adobe" not in (await ui.leaks_screen(db, config)).text


async def test_check_now_without_a_key_says_why(make_update, make_context, db):
    await db.set_setting(leaks.EMAILS_KEY, "")
    update = make_update(callback=f"{cb.LEAKS}:now")
    await handlers.on_callback(update, make_context())
    assert update.callback_query.answers[0]["text"] == "Для проверки нужны ключ HIBP и почты"


async def test_a_clean_first_check_is_said_once(bot, config, db, hibp):
    await leaks.run(bot, config, db)
    assert bot.messages == ["✅ Утечки почты: ни одного из адресов (2) нет в известных утечках. Проверяю раз в неделю."]
    await leaks.run(bot, config, db, force=True)
    assert len(bot.messages) == 1


async def test_a_refused_key_is_said_once_and_the_known_stays(bot, config, db, hibp):
    hibp.found = {"me@x.io": [LINKEDIN]}
    await leaks.run(bot, config, db)
    hibp.fail = "key"
    assert await leaks.run(bot, config, db, force=True) == 1
    assert bot.messages[1].startswith("🟠 Утечки почты: HIBP не принимает ключ\n")
    assert "Прислать действующий ключ: 🛡 Безопасность → 🔓 Утечки почты → «🔑 Ключ HIBP»." in bot.messages[1]
    assert bot.markups[1] is not None
    assert await leaks.run(bot, config, db, force=True) == 0 and len(bot.messages) == 2
    found = await leaks.state(db)
    assert found["error"] == "key" and found["breaches"] == {"me@x.io": ["LinkedIn"], "work@y.io": []}
    # A failure that is not the key is shown on the screen and in 🩺, not sent.
    hibp.fail = "connect"
    assert await leaks.run(bot, config, db, force=True) == 0
    row = await status._leaks(db, config, utcnow())
    assert row.line == "⚠️ без данных: haveibeenpwned.com не отвечает"
    await db.set_setting(leaks.STATE_KEY, json.dumps({**await leaks.state(db), "error": "key"}))
    assert (await status._leaks(db, config, utcnow())).line.startswith("🟠 без данных: ключ не подходит")
    # A new key forgets the old one's failure.
    await leaks.forget_failure(db)
    assert (await leaks.state(db))["error"] is None


async def test_nothing_runs_without_a_key_or_addresses(bot, config, db, hibp):
    await db.set_setting(leaks.EMAILS_KEY, "")
    assert await leaks.run(bot, config, db, force=True) == 0
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    await db.set_setting(leaks.KEY, "")
    assert not await monitors.is_on(db, config, leaks.MONITOR_ID)
    assert await leaks.run(bot, config, db, force=True) == 0
    assert bot.messages == []


async def test_due_once_a_week(db):
    now = utcnow()
    assert await leaks.due(db, now)
    await db.set_setting(leaks.STATE_KEY, json.dumps({"checked_at": (now - timedelta(days=6)).isoformat()}))
    assert not await leaks.due(db, now)
    await db.set_setting(leaks.STATE_KEY, json.dumps({"checked_at": (now - timedelta(days=7)).isoformat()}))
    assert await leaks.due(db, now + timedelta(minutes=1))


# --- the free notification mail ------------------------------------------------------

@pytest.mark.parametrize("subject", [
    "You've been pwned in the Example data breach",
    "You\u2019ve been pwned!",
    "Fwd: Have I Been Pwned: new breach notification",
    # The breach's own name holds an account word: read as account mail until 1.25.5.
    "You're one of 763,117,241 people pwned in the Verifications.io data breach",
    "You've been pwned in the Example Payments data breach",
    "New breach: SubscriptionBox",
])
def test_hibps_notification_is_a_breach(subject):
    mail = Mail(id="evt:1", sender="noreply@haveibeenpwned.com", subject=subject, text="")
    kind = kind_of(mail)
    assert kind is not None and kind.id == "breach" and kind.level == "warning"
    assert sender_of(mail)[0] == "Have I Been Pwned"


@pytest.mark.parametrize("subject", [
    # HIBP's account mail, as it reached the owner's mailbox (2026-12-01).
    "Verify your email address for Have I Been Pwned API key management",
    "Your Have I Been Pwned subscription has been successfully purchased",
    "Your Have I Been Pwned subscription has now expired",
    "Have I Been Pwned",
])
def test_hibps_own_mail_is_not_a_breach(subject):
    """Its name has «pwned»: its account mail must not read as a breach."""
    assert kind_of(Mail(id="evt:2", sender="noreply@haveibeenpwned.com", subject=subject, text="")) is None


def test_a_breach_is_only_hibps_word():
    """«breach» from anyone else is not HIBP's finding."""
    for sender in ("no-reply@accounts.google.com", "noreply@github.com"):
        kind = kind_of(Mail(id="evt:3", sender=sender, subject="Data breach: you've been pwned", text=""))
        assert kind is None or kind.id != "breach"


# --- 🩺, the screen, the chat ----------------------------------------------------------

async def test_the_status_row(db, config):
    now = utcnow()
    row = await status._leaks(db, config, now)
    assert row.line == "🟠 нет адресов — 🔓 Утечки почты → «📧 Почты»"
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    assert (await status._leaks(db, config, now)).line == "⏳ проверю при ежедневном сборе"
    state = {"checked_at": now.isoformat(), "breaches": {"me@x.io": ["LinkedIn"]}, "info": {}, "error": None}
    await db.set_setting(leaks.STATE_KEY, json.dumps(state))
    assert (await status._leaks(db, config, now)).text.startswith("в утечках: 1, проверено ")
    state["breaches"] = {"me@x.io": []}
    await db.set_setting(leaks.STATE_KEY, json.dumps(state))
    assert (await status._leaks(db, config, now)).line.startswith("✅ утечек нет, проверено ")
    assert (await status._leaks(db, config, now + timedelta(days=9))).line.startswith("⚠️ проверка ")


async def test_the_screen(db, config):
    screen = await ui.leaks_screen(db, config)
    assert "🔑 Ключ: не задан" in screen.text and "📧 Почты: не заданы" in screen.text
    assert "noreply@haveibeenpwned.com" in screen.text and "passwords.google.com" in screen.text
    assert "docs/connect/leaks.md" in screen.text
    assert f"{cb.LEAKS}:now" not in str(screen.keyboard)
    await db.set_setting(leaks.KEY, "key")
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    await db.set_setting(leaks.STATE_KEY, json.dumps({
        "checked_at": utcnow().isoformat(), "breaches": {"me@x.io": ["LinkedIn"]},
        "info": {"LinkedIn": leaks._info(LINKEDIN)}, "error": "limit"}))
    screen = await ui.leaks_screen(db, config)
    assert "🔑 Ключ: задан" in screen.text and "📧 Почты: me@x.io" in screen.text
    assert "🟠 Последняя проверка не удалась: слишком частые запросы" in screen.text
    assert "• me@x.io — LinkedIn (2012), с паролями" in screen.text
    assert f"{cb.LEAKS}:now" in str(screen.keyboard)


async def test_the_screen_in_english(db, config):
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    i18n.set_language("en")
    try:
        screen = await ui.leaks_screen(db, config)
    finally:
        i18n.set_language("ru")
    assert "<b>🔓 Email breaches</b>" in screen.text and "docs/connect/leaks.en.md" in screen.text
    assert not any("а" <= ch <= "я" for ch in screen.text.lower())


async def test_the_key_and_the_addresses_from_the_chat(make_update, make_context, db, monkeypatch):
    answers = ["key"]

    async def check_key(session, key):
        return answers.pop(0)

    monkeypatch.setattr(leaks, "check_key", check_key)
    context = make_context()
    update = make_update(callback=cb.LEAK_KEY)
    assert await handlers.input_conv_start(update, context) == handlers.AWAITING_INPUT
    update = make_update(text="bad-key")
    assert await handlers.input_conv_value(update, context) == handlers.AWAITING_INPUT
    assert update.message.deleted and await db.get_setting(leaks.KEY) is None
    assert any("❌ HIBP не принял ключ: ключ не подходит — HIBP ответил 401" in text
               for text in update.effective_chat.sent)
    answers.append(None)
    update = make_update(text=" good-key ")
    await handlers.input_conv_value(update, context)
    assert update.message.deleted and await db.get_setting(leaks.KEY) == "good-key"
    assert any("✅ Ключ HIBP принят. Теперь пришли почты: «📧 Почты»." in text for text in update.effective_chat.sent)
    update = make_update(callback=cb.LEAK_EMAILS)
    await handlers.input_conv_start(update, context)
    update = make_update(text="Me@X.io, work@y.io")
    await handlers.input_conv_value(update, context)
    assert await db.get_setting(leaks.EMAILS_KEY) == "me@x.io, work@y.io"
    assert any("✅ Почты для проверки: me@x.io, work@y.io" in text for text in update.message.replies)


async def test_check_now_from_the_screen(make_update, make_context, bot, config, db, hibp):
    hibp.found = {"me@x.io": [LINKEDIN]}
    update = make_update(callback=f"{cb.LEAKS}:now")
    await handlers.on_callback(update, make_context())
    assert update.callback_query.answers[0]["text"] == "⏳ Проверяю — по несколько секунд на почту"
    assert bot.messages[0].startswith("🔓 Утечки почты — первая проверка: 1")


async def test_the_key_never_leaves_in_a_backup(db, tmp_path):
    await db.set_setting(leaks.KEY, "secret")
    await db.set_setting(leaks.EMAILS_KEY, "me@x.io")
    path = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        keys = {row[0] for row in conn.execute("SELECT key FROM settings")}
    assert leaks.KEY not in keys and leaks.EMAILS_KEY in keys
