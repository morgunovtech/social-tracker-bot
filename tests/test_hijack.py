"""Signs that add up (bot/hijack.py): two signs of one account within the
window, at least one strong, are «похоже на взлом»; one strong sign asks
«это ты?»; «✅ Это я» quiets the same sign and counts as a false alarm."""

import json
from datetime import UTC, datetime, timedelta

import aiohttp
import pytest
from aiogram.types import Chat, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import FakeBot, press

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
    assert row["level"] == hijack.HIJACK and hijack.partner_uids(row) == ["a"]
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
    await db.mark_signal_shown(row["id"])                      # the alert went out
    await hijack.label_mine(db, row["id"], NOW - timedelta(minutes=30))   # the alert and its partner are the owner's
    again, _ = await _add(db, "c", _sign("password_changed", True), 0)
    assert again.level == hijack.WARNING and again.mine["uid"] == "b"
    assert "такое же событие 30 мин назад" in hijack.mine_note(again.mine, NOW)   # from the tap
    assert (await db.signal(login["id"]))["label"] == hijack.MINE
    assert await hijack.false_alarms(db, NOW) == (1, 1)        # one 🔴, marked as the owner's
    assert hijack.stats_line(1, 1) == "Тревоги за 90 дн.: 1, из них «✅ Это я» — 1"
    assert hijack.stats_line(0, 0) == ""


async def test_the_quiet_runs_a_day_from_the_tap_not_from_the_sign(db):
    _, row = await _add(db, "a", _sign("password_changed", True), 23 * 60)
    await hijack.label_mine(db, row["id"], NOW)                # tapped 23 h after the sign
    later = NOW + timedelta(hours=2)
    verdict = await hijack.decide(db, _sign("password_changed", True), "b", later)
    assert verdict.level == hijack.WARNING and verdict.mine["uid"] == "a"
    verdict = await hijack.decide(db, _sign("password_changed", True), "c", NOW + timedelta(hours=25))
    assert verdict.level == hijack.ASK


async def test_a_retry_takes_its_attempts_verdict_and_keeps_its_time(db):
    first, row = await _add(db, "b", _sign("password_changed", True), 10)
    assert first.level == hijack.ASK and hijack.partner_uids(row) == []
    await _add(db, "a", _sign("new_login", False, title="новый вход в аккаунт"), 5)
    signal = _sign("password_changed", True)
    verdict = await hijack.decide(db, signal, "b", NOW)        # the first send failed: tried again
    retried = await hijack.record(db, "b", signal, verdict, NOW)
    assert retried["id"] == row["id"] and retried["occurred_at"] == row["occurred_at"]
    assert verdict.level == hijack.HIJACK and retried["level"] == hijack.HIJACK
    assert hijack.partner_uids(retried) == ["a"]               # the button labels what the alert says


async def test_a_retry_counts_the_window_from_its_first_time(db):
    first, _ = await _add(db, "b", _sign("password_changed", True), 8 * 60)      # the send failed
    await _add(db, "a", _sign("new_login", False, title="новый вход в аккаунт"), 60)  # 7 h after it
    signal = _sign("password_changed", True)
    assert first.level == (await hijack.decide(db, signal, "b", NOW)).level == hijack.ASK


async def test_a_retry_pairs_within_one_window_and_tells_the_gap_between_the_signs(db):
    await _add(db, "early", _sign("new_login", False, title="новый вход в аккаунт"), 8 * 60 + 5 * 60)  # T−5h
    await _add(db, "b", _sign("password_changed", True), 8 * 60)                                   # T, failed
    await _add(db, "late", _sign("login_code", False, title="код входа"), 3 * 60)                  # T+5h
    signal = _sign("password_changed", True)
    verdict = await hijack.decide(db, signal, "b", NOW)                # retried 8 h later
    assert [p["uid"] for p in verdict.partners] == ["early"] and verdict.signs == 2
    head = humanize.render(hijack.hijack_headline(signal, verdict, NOW))
    assert head == "🔴 GitHub: похоже на взлом — новый вход в аккаунт, через 5 ч пароль изменён"


async def test_a_retry_with_only_a_later_sign_tells_them_in_order(db):
    await _add(db, "b", _sign("password_changed", True), 8 * 60)                                   # T, failed
    await _add(db, "late", _sign("new_login", False, title="новый вход в аккаунт"), 7 * 60)        # T+1h
    signal = _sign("password_changed", True)
    verdict = await hijack.decide(db, signal, "b", NOW)
    head = humanize.render(hijack.hijack_headline(signal, verdict, NOW))
    assert head == "🔴 GitHub: похоже на взлом — пароль изменён, через 1 ч новый вход в аккаунт"


async def test_a_quieted_weak_sign_does_not_pair(db):
    _, row = await _add(db, "link", _sign("link_added", True, title="ссылка в описании"), 120)
    await hijack.label_mine(db, row["id"], NOW - timedelta(minutes=110))
    quiet, kept = await _add(db, "edit", _sign("link_added", False, title="ссылка в описании"), 60)
    assert quiet.level == hijack.WARNING and kept["level"] == hijack.QUIET
    assert (await _add(db, "key", _sign("new_key", True, title="добавлен SSH-ключ"), 0))[0].level == hijack.ASK


async def test_the_generation_only_moves_up(db):
    key = profile.generation_key("github")
    await db.raise_setting(key, 5)
    await db.raise_setting(key, 3)                                    # a stale check after a restore
    assert await db.get_setting(key) == "5"


async def test_one_fact_from_a_mail_and_the_api_is_one_sign(db):
    await _add(db, "mail-key", _sign("new_key", True, title="добавлен SSH-ключ"), 20)
    await _add(db, "api-key", _sign("new_key", True, title="добавлен SSH-ключ"), 19)
    verdict, _ = await _add(db, "mail-email", _sign("email_changed", True, title="изменена почта аккаунта"), 0)
    assert verdict.level == hijack.HIJACK and verdict.signs == 2
    head = humanize.render(hijack.hijack_headline(_sign("email_changed", True), verdict, NOW))
    assert "(и ещё" not in head


async def test_a_restore_moves_the_profile_generation_past_the_imported_signs(db, tmp_path):
    from bot.db import Database
    await db.add_signal("profile:github:4:2fa_changed:abc", "github", "2fa_changed", True, "", hijack.ASK, [], NOW)
    other = Database(str(tmp_path / "other.db"))
    await other.init()
    await other.set_setting(profile.generation_key("github"), "2")
    await other.restore_from(db._db_path)
    assert await other.get_setting(profile.generation_key("github")) == "5"


async def test_a_backup_merged_into_another_database_keeps_the_pairs(db, tmp_path):
    from bot.db import Database
    _, login = await _add(db, "a", _sign("new_login", False, title="новый вход в аккаунт"), 30)
    _, pair = await _add(db, "b", _sign("password_changed", True), 0)
    other = Database(str(tmp_path / "other.db"))
    await other.init()
    await other.add_signal("x", "linkedin", "new_login", False, "", hijack.WARNING, [], NOW)   # takes id 1 there
    await other.restore_from(db._db_path)
    merged = (await other.signal_ids(["b"]))[0]
    await hijack.label_mine(other, merged)
    labels = {uid: (await other.signal((await other.signal_ids([uid]))[0]))["label"] for uid in ("a", "b", "x")}
    assert labels == {"a": hijack.MINE, "b": hijack.MINE, "x": ""}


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
    update.callback_query.message = Message(
        message_id=1, date=datetime.now(UTC), chat=Chat(id=1, type="private"),
        text="🔴 GitHub: пароль изменён — это ты?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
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
             "emails": [{"email": "me@example.com", "primary": True}], "deny": set(), "auth": [], "paths": []}

    async def user(request):
        state["auth"].append(request.headers.get("Authorization"))
        state["paths"].append(request.path)
        if "/user" in state["deny"]:
            return web.json_response({}, status=401)
        # Only the fields state has: a fine-grained token's /user has no two_factor_authentication.
        return web.json_response({k: state[k] for k in ("login", "two_factor_authentication") if k in state})

    async def listing(request):
        name = request.path.rsplit("/", 1)[1]
        state["paths"].append(f"{request.path}?page={request.query.get('page')}")
        if request.path in state["deny"]:
            return web.json_response({"message": "Not Found"}, status=404)
        size, page = int(request.query.get("per_page", "30")), int(request.query.get("page", "1"))
        return web.json_response(state[name][(page - 1) * size:page * size])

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
    # The login matched: the lists were asked for and refused, nothing was read from /user either.
    assert api["paths"] == ["/user", "/user/keys?page=1", "/user/emails?page=1"]


async def test_a_list_longer_than_a_page_is_read_whole(api, config):
    api["keys"] = [{"id": i, "title": f"k{i}"} for i in range(1, 151)]
    async with aiohttp.ClientSession() as session:
        fields = await github.account(session, _cfg(config))
    assert len(json.loads(fields["ssh_keys"])) == 150
    assert "/user/keys?page=2" in api["paths"] and "/user/keys?page=3" not in api["paths"]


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
    assert await hijack.false_alarms(db) == (1, 0)              # two signs, one alert


async def _github_checks(monkeypatch, config, states):
    platform = github.GitHub()
    snapshots = iter(states)

    async def fetch(self, ctx):
        return next(snapshots)

    monkeypatch.setattr(github.GitHub, "fetch_profile", fetch)
    monkeypatch.setattr(profile.platforms, "enabled", lambda config: [platform])
    return _cfg(config), FakeBot()


async def test_three_signs_in_one_check_are_all_marked_by_the_button(config, db, monkeypatch):
    cfg, bot = await _github_checks(monkeypatch, config, [
        {"name": "S", "two_factor": "on", "ssh_keys": json.dumps({"1": "laptop"}),
         "emails": json.dumps({"me@example.com": True})},
        {"name": "S", "two_factor": "off", "ssh_keys": json.dumps({"1": "laptop", "2": "evil"}),
         "emails": json.dumps({"me@example.com": True, "x@evil.example": False})},
    ])
    await profile.check(bot, cfg, db, None)
    assert await profile.check(bot, cfg, db, None) == 1
    data = next(b.callback_data for r in bot.markups[0].inline_keyboard for b in r if b.text == "✅ Это я")
    await hijack.label_mine(db, int(data.split(":")[1]))
    rows = await db.signals_since("github", NOW - timedelta(hours=1))
    assert len(rows) == 3 and {r["label"] for r in rows} == {hijack.MINE}


async def test_fewer_repositories_and_then_a_key_are_no_hijack(config, db, monkeypatch):
    """The owner hides repositories and adds a key within an hour: the key asks, nothing adds up (1.47.0)."""
    one, two = json.dumps({"1": "laptop"}), json.dumps({"1": "laptop", "2": "new"})
    cfg, bot = await _github_checks(monkeypatch, config, [
        {"repos": "27", "ssh_keys": one}, {"repos": "22", "ssh_keys": one}, {"repos": "22", "ssh_keys": two}])
    await profile.check(bot, cfg, db, None)
    assert await profile.check(bot, cfg, db, None) == 1
    assert bot.messages[0].startswith("🟠 GitHub: публичные репозитории — было 27, стало 22") and bot.silent == [True]
    assert await db.signals_since("github", NOW - timedelta(hours=1)) == []
    assert await profile.check(bot, cfg, db, None) == 1
    assert "это ты?" in bot.messages[1] and "похоже на взлом" not in bot.messages[1]


async def test_a_quieted_fact_is_orange_beside_a_red_one(config, db, monkeypatch):
    from bot import security_log
    cfg, bot = await _github_checks(monkeypatch, config, [
        {"name": "S", "two_factor": "on", "ssh_keys": json.dumps({"1": "laptop"})},
        {"name": "S", "two_factor": "off", "ssh_keys": json.dumps({"1": "laptop"})},
        {"name": "S", "two_factor": "on", "ssh_keys": json.dumps({"1": "laptop"})},
        {"name": "S", "two_factor": "off", "ssh_keys": json.dumps({"1": "laptop", "2": "evil"})},
    ])
    await profile.check(bot, cfg, db, None)
    await profile.check(bot, cfg, db, None)                       # 2FA off: «это ты?»
    (first,) = await db.signals_since("github", NOW - timedelta(hours=1))
    await hijack.label_mine(db, first["id"])                      # mine
    await profile.check(bot, cfg, db, None)                       # on again
    assert await profile.check(bot, cfg, db, None) == 1           # off again (mine) and a new key
    text = bot.messages[-1]
    assert "🟠 GitHub: двухфакторная защита выключена" in text and "🔴 GitHub: новый SSH-ключ «evil»" in text
    assert not bot.silent[-1] and "похоже на взлом" not in text   # the key rings alone: the quieted 2FA is mine
    logged = {security_log.brief(e["detail"]) for e in await db.recent_events() if e["kind"] == "profile"}
    assert "🟠 GitHub: двухфакторная защита выключена" in logged


async def test_the_same_change_made_again_is_a_new_sign_and_a_quieted_one_is_logged_orange(bot, config, db,
                                                                                          monkeypatch):
    from bot import security_log
    platform = github.GitHub()
    snapshots = iter([{"name": "S", "two_factor": state} for state in ("on", "off", "on", "off")])

    async def fetch(self, ctx):
        return next(snapshots)

    monkeypatch.setattr(github.GitHub, "fetch_profile", fetch)
    monkeypatch.setattr(profile.platforms, "enabled", lambda config: [platform])
    cfg = _cfg(config)
    bot = FakeBot()
    await profile.check(bot, cfg, db, None)                       # baseline: 2FA on
    assert await profile.check(bot, cfg, db, None) == 1           # off: «это ты?»
    assert bot.messages[0].startswith("🔴 GitHub: двухфакторная защита выключена, это ты?")
    (first,) = await db.signals_since("github", NOW - timedelta(hours=1))
    await hijack.label_mine(db, first["id"])                      # «✅ Это я»: I am changing it
    await profile.check(bot, cfg, db, None)                       # on again: nothing to say
    assert await profile.check(bot, cfg, db, None) == 1           # off again: a new sign, quieted
    rows = await db.signals_since("github", NOW - timedelta(hours=1))
    assert len(rows) == 2 and rows[1]["uid"] != first["uid"] and rows[1]["level"] == hijack.QUIET
    assert bot.messages[-1].startswith("🟠 GitHub: двухфакторная защита выключена") and bot.silent[-1]
    logged = [e for e in await db.recent_events() if e["kind"] == "profile"]
    assert security_log.line(logged[0]["detail"]).startswith("🟠 GitHub: двухфакторная защита выключена")
    assert security_log.line(logged[1]["detail"]).startswith("🔴 GitHub: двухфакторная защита выключена")
    assert security_log.brief(logged[0]["detail"]) == "🟠 GitHub: двухфакторная защита выключена"


async def test_the_security_screen_shows_the_false_alarm_rate(db, config):
    from bot import ui
    assert "Тревоги за" not in (await ui.security(db, config)).text      # none yet: no line
    _, row = await _add(db, "a", _sign("password_changed", True), 0)
    await hijack.label_mine(db, row["id"])
    assert "Тревоги за" not in (await ui.security(db, config)).text      # a send that failed is no alarm
    await db.mark_signal_shown(row["id"])
    assert "Тревоги за 90 дн.: 1, из них «✅ Это я» — 1" in (await ui.security(db, config)).text
