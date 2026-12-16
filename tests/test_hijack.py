"""Signs that add up (bot/hijack.py): two signs of one account within the
window, at least one strong, are «похоже на взлом»; one strong sign asks
«это ты?»; «✅ Это я» quiets the same sign and counts as a false alarm."""

import json
from datetime import timedelta
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import FakeBot, press
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot import callbacks as cb
from bot import hijack, humanize
from bot.db import utcnow
from bot.monitors import profile
from bot.platforms import github

NOW = utcnow()


def _sign(kind: str, strong: bool, account: str = "github", title: str = "пароль изменён") -> hijack.Signal:
    return hijack.Signal(account, "GitHub", kind, strong, humanize.phrase(title))


async def _add(db, uid: str, signal: hijack.Signal, minutes_ago: float) -> tuple[hijack.Verdict, dict]:
    at = NOW - timedelta(minutes=minutes_ago)
    verdict = await hijack.decide(db, signal, uid, at)
    return verdict, await hijack.record(db, uid, signal, verdict, at)


async def test_one_strong_sign_asks_one_weak_is_orange(db):
    assert (await _add(db, "a", _sign("password_changed", True), 0))[0].level == hijack.ASK
    assert (await _add(db, "b", _sign("new_login", False, account="linkedin"), 0))[0].level == hijack.WARNING


async def test_two_signs_within_the_window_add_up(db):
    await _add(db, "a", _sign("new_login", False, title="новый вход в аккаунт"), 30)
    verdict, row = await _add(db, "b", _sign("password_changed", True), 0)
    assert verdict.level == hijack.HIJACK and [p["uid"] for p in verdict.partners] == ["a"]
    assert row["level"] == hijack.HIJACK and row["partners"] == str(verdict.partners[0]["id"])
    head = humanize.render(hijack.hijack_headline(_sign("password_changed", True), verdict, NOW))
    assert head == "🔴 GitHub: похоже на взлом — новый вход в аккаунт, через 30 мин пароль изменён"


@pytest.mark.parametrize(
    ("first", "minutes_ago", "account", "level"),
    [
        (("new_login", False), 7 * 60, "github", hijack.ASK),          # outside the window
        (("new_login", False), 30, "linkedin", hijack.ASK),            # another account
        (("password_changed", True), 30, "github", hijack.ASK),        # the same fact twice is one sign
    ],
)
async def test_what_does_not_add_up(db, first, minutes_ago, account, level):
    await _add(db, "a", _sign(*first, account=account), minutes_ago)
    assert (await _add(db, "b", _sign("password_changed", True), 0))[0].level == level


async def test_two_weak_signs_stay_orange(db):
    await _add(db, "a", _sign("new_login", False), 10)
    assert (await _add(db, "b", _sign("login_code", False), 0))[0].level == hijack.WARNING


async def test_a_retried_send_does_not_pair_with_itself(db):
    await _add(db, "a", _sign("new_login", False), 10)
    first, row = await _add(db, "b", _sign("password_changed", True), 5)
    again, same = await _add(db, "b", _sign("password_changed", True), 0)
    assert first.level == again.level == hijack.HIJACK and row["id"] == same["id"]


async def test_a_new_channel_owner_is_a_hijack_alone(db):
    verdict, _ = await _add(db, "a", hijack.Signal("telegram", "Telegram", profile.OWNER_CHANGED, True,
                                                    humanize.phrase("сменился владелец канала")), 0)
    assert verdict.level == hijack.HIJACK and not verdict.partners


async def test_mine_quiets_the_same_sign_and_breaks_the_pair(db):
    _, login = await _add(db, "a", _sign("new_login", False), 120)
    verdict, row = await _add(db, "b", _sign("password_changed", True), 60)
    assert verdict.level == hijack.HIJACK
    await hijack.label_mine(db, row["id"])                     # the alert and its partner are the owner's
    again, _ = await _add(db, "c", _sign("password_changed", True), 0)
    assert again.level == hijack.WARNING and again.mine["uid"] == "b"
    assert "такое же событие 1 ч назад" in hijack.mine_note(again.mine, NOW)
    assert (await db.signal(login["id"]))["label"] == hijack.MINE
    assert await hijack.false_alarms(db, NOW) == (1, 1)        # one 🔴, marked as the owner's
    assert hijack.stats_line(1, 1) == "Тревоги за 90 дн.: 1, из них «✅ Это я» — 1"
    assert hijack.stats_line(0, 0) == ""


def test_every_red_carries_steps_and_a_page_only_where_one_opened():
    github_steps = hijack.recovery("github")
    assert github_steps[0] == "Восстановление доступа: https://github.com/password_reset" and len(github_steps) == 4
    assert not any("http" in step for step in hijack.recovery("linkedin"))     # no page that opened: no guess
    assert len(hijack.recovery("somewhere")) == 3


# --- «✅ Это я» ---------------------------------------------------------------

async def test_the_button_labels_the_sign_and_leaves_the_alert(make_update, make_context, db):
    _, row = await _add(db, "a", _sign("password_changed", True), 0)
    update = make_update(callback=f"{cb.MINE}:{row['id']}")
    rows = cb.actions_markup((cb.SECURITY,), mine=row["id"]).inline_keyboard
    assert rows[0][0].text == "✅ Это я" and rows[0][0].callback_data == f"me:{row['id']}"
    update.callback_query.message = SimpleNamespace(text="🔴 GitHub: пароль изменён — это ты?",
                                                    reply_markup=InlineKeyboardMarkup(rows))
    from bot import handlers
    await handlers.on_callback(update, make_context())
    query = update.callback_query
    assert query.answers == [{"text": "✅ Отмечено: это ты", "show_alert": False}]
    assert query.edits[0].endswith("ближайшие сутки пришлю без звука.")
    assert all(not b.callback_data.startswith("me:") for r in query.markups[0].inline_keyboard for b in r)
    assert (await db.signal(row["id"]))["label"] == hijack.MINE


@pytest.mark.parametrize("data", ["me:999", "me:x", "me"])
async def test_a_forged_or_stale_button_changes_nothing(make_update, make_context, db, data):
    query = await press(make_update, make_context, data)
    assert query.edits == [] and len(query.answers) == 1


async def test_a_quieted_sign_comes_without_the_button(bot, config, db):
    from bot import notifier
    from bot.notifier import Priority
    await notifier.send(bot, config, db, "🔴 x", Priority.CRITICAL, actions=(cb.SECURITY,), mine=7)
    assert [b.text for b in bot.markups[0].inline_keyboard[0]] == ["✅ Это я"]
    assert isinstance(bot.markups[0].inline_keyboard[0][0], InlineKeyboardButton)


# --- GitHub with the owner's token ----------------------------------------------

@pytest.fixture
async def api():
    state = {"login": "morgunovtech", "two_factor_authentication": True, "keys": [{"id": 1, "title": "laptop"}],
             "emails": [{"email": "me@example.com", "primary": True}], "deny": set(), "auth": []}

    async def user(request):
        state["auth"].append(request.headers.get("Authorization"))
        if "/user" in state["deny"]:
            return web.json_response({}, status=401)
        return web.json_response({"login": state["login"], "two_factor_authentication": state["two_factor_authentication"]})

    async def listing(request):
        name = request.path.rsplit("/", 1)[1]
        if request.path in state["deny"]:
            return web.json_response({"message": "Not Found"}, status=404)
        return web.json_response(state[name])

    app = web.Application()
    app.router.add_get("/user", user)
    app.router.add_get("/user/keys", listing)
    app.router.add_get("/user/emails", listing)
    server = TestServer(app)
    await server.start_server()
    old = github.API
    github.API = str(server.make_url("")).rstrip("/")
    yield state
    github.API = old
    await server.close()


def _cfg(config, token="ghp_test"):
    import dataclasses
    return dataclasses.replace(config, github_token=token, github_username="MorgunovTech")


async def test_the_owners_token_reads_keys_emails_and_two_factor(api, config):
    async with aiohttp.ClientSession() as session:
        fields = await github.account(session, _cfg(config))
    assert fields == {"two_factor": "on", "ssh_keys": json.dumps({"1": "laptop"}),
                      "emails": json.dumps({"me@example.com": True})}
    assert api["auth"] == ["Bearer ghp_test"]


async def test_what_the_token_cannot_read_is_left_out(api, config):
    api["deny"] |= {"/user/keys", "/user/emails"}
    del api["two_factor_authentication"]                     # a fine-grained token: no field
    async with aiohttp.ClientSession() as session:
        assert await github.account(session, _cfg(config)) == {}


async def test_a_token_of_another_login_or_none_reads_nothing(api, config):
    api["login"] = "someone-else"
    async with aiohttp.ClientSession() as session:
        assert await github.account(session, _cfg(config)) == {}
        assert await github.account(session, _cfg(config, token=None)) == {}
    assert api["auth"] == ["Bearer ghp_test"]                  # no token: not even asked


def test_account_changes_ask_and_two_of_them_are_two_signs():
    platform = github.GitHub()
    old = {"name": "S", "two_factor": "on", "ssh_keys": json.dumps({"1": "laptop"}),
           "emails": json.dumps({"me@example.com": True})}
    new = {"name": "S", "two_factor": "off", "ssh_keys": json.dumps({"1": "laptop", "2": "evil"}),
           "emails": json.dumps({"me@example.com": False, "x@evil.example": True})}
    found = profile.changes(platform, old, new)
    lines = [humanize.render(c.line) for c in found]
    assert "🔴 GitHub: двухфакторная защита выключена, это ты?" in lines
    assert "🔴 GitHub: новый SSH-ключ «evil», это ты?" in lines
    assert "🔴 GitHub: новая почта в аккаунте x@evil[.]example, это ты?" in lines
    assert {s.kind for s, _ in profile.signals(platform, found)} == {"2fa_changed", "new_key", "email_changed"}
    # The token lost its scope: a field gone from the fetch is unknown, never «all keys removed».
    assert profile.changes(platform, old, {"name": "S"}) == []


async def test_a_key_and_a_new_address_in_one_check_are_a_hijack(bot, config, db, monkeypatch):
    platform = github.GitHub()
    snapshots = iter([
        {"name": "S", "ssh_keys": json.dumps({"1": "laptop"}), "emails": json.dumps({"me@example.com": True})},
        {"name": "S", "ssh_keys": json.dumps({"1": "laptop", "2": "evil"}),
         "emails": json.dumps({"me@example.com": True, "x@evil.example": False})},
    ])

    async def fetch(self, ctx):
        return next(snapshots)

    monkeypatch.setattr(github.GitHub, "fetch_profile", fetch)
    monkeypatch.setattr(profile.platforms, "enabled", lambda config: [platform])
    cfg = _cfg(config)
    bot = FakeBot()
    assert await profile.check(bot, cfg, db, None) == 0           # baseline
    assert await profile.check(bot, cfg, db, None) == 1
    head = bot.messages[0].split("\n", 1)[0]
    assert head.startswith("🔴 GitHub: похоже на взлом — ") and bot.silent == [False]
    assert "Что делать сейчас:" in bot.messages[0] and "github.com/password_reset" in bot.messages[0]
    assert "✅ Это я" in [b.text for r in bot.markups[0].inline_keyboard for b in r]
    assert "hijack" in {e["kind"] for e in await db.recent_events()}


async def test_the_security_screen_shows_the_false_alarm_rate(db, config):
    from bot import ui
    assert "Тревоги за" not in (await ui.security(db, config)).text      # none yet: no line
    _, row = await _add(db, "a", _sign("password_changed", True), 0)
    await hijack.label_mine(db, row["id"])
    assert "Тревоги за 90 дн.: 1, из них «✅ Это я» — 1" in (await ui.security(db, config)).text
