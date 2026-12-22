"""Reputation (bot/reputation/): the sources against local servers that play
Google, Yandex, Cloudflare and Bing, the numbers «🧾 Итоги недели» carries and
the details on the 🔎 Репутация screen and «🔄 Обновить», each
source's week, the keys from the chat."""

from __future__ import annotations

import base64
import dataclasses
import json
import re
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import buttons
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from bot import monitors, reputation, ui
from bot.db import utcnow
from bot.reputation import google
from bot.reputation.base import Failure, Week, brand_pattern


def _unb64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
async def gsc(rsa_key, monkeypatch):
    """Google's token endpoint and Search Console API: the JWT's signature is
    checked with the key's public half; .queries is what each query asked."""
    state = {"token_status": 200, "sites": ["sc-domain:morgunov.tech", "https://foundyou.morgunov.tech/"],
             "rows": {}, "bodies": []}

    async def token(request):
        form = await request.post()
        assert form["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
        head, claims, signature = form["assertion"].split(".")
        rsa_key.public_key().verify(_unb64(signature), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        payload = json.loads(_unb64(claims))
        assert payload["scope"] == google.SCOPE and payload["iss"] == "bot@project.iam.gserviceaccount.com"
        if state["token_status"] != 200:
            return web.json_response({"error": "invalid_grant"}, status=state["token_status"])
        return web.json_response({"access_token": "ya29.test", "expires_in": 3600})

    async def sites(request):
        assert request.headers["Authorization"] == "Bearer ya29.test"
        return web.json_response({"siteEntry": [{"siteUrl": s, "permissionLevel": "siteRestrictedUser"}
                                                for s in state["sites"]]})

    async def query(request):
        body = await request.json()
        state["bodies"].append((request.match_info["site"], body))
        return web.json_response({"rows": state["rows"].get(request.match_info["site"], [])})

    app = web.Application()
    app.router.add_post("/token", token)
    app.router.add_get("/webmasters/v3/sites", sites)
    app.router.add_post("/webmasters/v3/sites/{site}/searchAnalytics/query", query)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(google, "API", str(server.make_url("/webmasters/v3")))
    pem = rsa_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    key = json.dumps({"type": "service_account", "client_email": "bot@project.iam.gserviceaccount.com",
                      "private_key": pem, "token_uri": str(server.make_url("/token")), "project_id": "p"})
    yield state, key
    await server.close()


def test_brand_words_and_the_regex():
    """«ё» is typed as «е» more often than not, and a name as one word: the
    pattern takes both, or a week of «семен моргунов» counted 0 (1.22.0)."""
    words = reputation.parse_words("Семён Моргунов, FoundYou; good pass\nfoundyou, x, семен моргунов")
    assert words == ["семён моргунов", "foundyou", "good pass"]          # «семен» after «семён» is a repeat
    many = ", ".join(f"word{i}" for i in range(25))
    assert len(reputation.parse_words(many)) == reputation.MAX_WORDS
    assert len(reputation.parse_words(many, limit=None)) == 25
    assert google.brand_regex(words) == r"(?i)(с[её]м[её]н\s*моргунов|foundyou|good\s*pass)"
    match = re.compile(brand_pattern(words), re.IGNORECASE).search
    for query in ("семен моргунов", "Семён Моргунов", "семёнморгунов", "goodpass", "Good Pass app"):
        assert match(query), query
    assert not match("семь моргунов")


def test_a_key_is_a_service_account_key_or_nothing():
    assert google.parse_key('{"type": "authorized_user", "client_email": "a", "private_key": "b"}') is None
    assert google.parse_key("not json") is None
    assert google.parse_key('{"type": "service_account", "client_email": "a", "private_key": "b"}')["token_uri"] \
        == google.TOKEN_URL


async def test_google_sums_brand_queries_over_every_property(gsc):
    state, key = gsc
    state["rows"] = {
        "sc-domain:morgunov.tech": [{"keys": ["good pass"], "impressions": 40, "clicks": 3},
                                    {"keys": ["семён моргунов"], "impressions": 12, "clicks": 2}],
        "https://foundyou.morgunov.tech/": [{"keys": ["foundyou"], "impressions": 30, "clicks": 3}],
    }
    async with aiohttp.ClientSession() as session:
        week = await google.week(session, key, ["foundyou", "good pass"], date(2026, 11, 15), date(2026, 11, 21))
    assert (week.total, week.clicks, week.places) == (82, 8, 2)
    assert week.top(2) == [("good pass", 40), ("foundyou", 30)]
    site, body = state["bodies"][0]
    assert site == "sc-domain:morgunov.tech"
    assert body["startDate"] == "2026-11-15" and body["endDate"] == "2026-11-21" and body["dimensions"] == ["query"]
    assert body["dimensionFilterGroups"][0]["filters"][0] == {
        "dimension": "query", "operator": "includingRegex", "expression": "(?i)(foundyou|good\\s*pass)"}


async def test_google_check_says_what_the_key_sees(gsc):
    state, key = gsc
    async with aiohttp.ClientSession() as session:
        assert await google.check(session, key) == (None, "sc-domain:morgunov.tech, https://foundyou.morgunov.tech/")
        state["sites"] = []
        assert await google.check(session, key) == ("no_sites", "bot@project.iam.gserviceaccount.com")
        state["token_status"] = 400
        assert (await google.check(session, key))[0] == "rejected:400"
        assert await google.check(session, "{}") == ("key", "")


# --- the report ----------------------------------------------------------------

class FakeSource:
    """A source module: week() answers from .weeks by start date, or raises."""

    def __init__(self, weeks=None, error=None):
        self.weeks, self.error, self.calls = weeks or {}, error, []

    async def week(self, session, secret, words=None, start=None, end=None):
        self.calls.append((secret, words, start, end))
        if self.error:
            raise Failure(self.error)
        return self.weeks.get(start, Week()) if start else self.weeks.get("now", Week())

    async def check(self, session, secret):
        return (None, "seen") if secret != "bad" else ("rejected:401", "")


def _week(total, clicks=0, by=None, where=None):
    w = Week()
    for name, count in (by or {}).items():
        w.add(name, count)
    w.total, w.clicks = total, clicks
    for host, count in (where or {}).items():
        w.where[host] = count
    return w


@pytest.fixture
def sources(monkeypatch):
    fakes = {m: FakeSource() for m in reputation.BY_MONITOR}
    patched = tuple(dataclasses.replace(s, module=fakes[s.monitor]) for s in reputation.SOURCES)
    monkeypatch.setattr(reputation, "SOURCES", patched)
    monkeypatch.setattr(reputation, "BY_MONITOR", {s.monitor: s for s in patched})
    return fakes


async def _connect(db, *monitor_ids):
    for monitor_id in monitor_ids:
        await db.set_setting(monitors.BY_ID[monitor_id].secret, f"key-{monitor_id}")


async def test_the_report_says_what_the_sources_saw(config, db, sources):
    """Each source has its own week: the search engines give their data three
    days late, Cloudflare a day — its week is the weekly summary's. What each
    found is kept, so the screen says it in detail without asking again."""
    today = date(2026, 11, 24)
    start, _, prev_start, _ = reputation.window(today)
    assert (start, prev_start) == (date(2026, 11, 15), date(2026, 11, 8))
    ai_start, _, ai_prev, _ = reputation.window(today, reputation.AI_LAG_DAYS)
    assert (ai_start, ai_prev) == (date(2026, 11, 17), date(2026, 11, 10))
    await _connect(db, "rep_google", "rep_ai")
    await db.set_setting(reputation.WORDS_KEY, "foundyou, good pass")
    sources["rep_google"].weeks = {start: _week(120, 8, {"good pass": 40, "foundyou": 30}),
                                   prev_start: _week(92, 5)}
    sources["rep_ai"].weeks = {ai_start: _week(343, 0, {"ChatGPT-User": 200, "Perplexity-User": 100},
                                               {"foundyou.morgunov.tech": 250}), ai_prev: _week(76)}
    async with aiohttp.ClientSession() as session:
        data = await reputation.build(db, config, session, today)
    kept = json.loads(json.dumps(data))                                 # as the database gives it back
    assert kept == {
        "windows": {"rep_google": ["2026-11-15", "2026-11-21"], "rep_ai": ["2026-11-17", "2026-11-23"]},
        "totals": {"rep_google": 120, "rep_ai": 343}, "before": {"rep_google": 92, "rep_ai": 76}, "failed": {},
        "details": {"rep_google": {"clicks": 8, "by": [["good pass", 40], ["foundyou", 30]], "where": []},
                    "rep_ai": {"clicks": 0, "by": [["ChatGPT-User", 200], ["Perplexity-User", 100]],
                               "where": [["foundyou.morgunov.tech", 250]]}}}
    shown = {"rep_google", "rep_ai"}
    assert reputation.details(kept, shown) == [
        "🔍 Google: 120 показов, 8 кликов по брендовым запросам — неделей раньше было 92 · «good pass» 40, «foundyou» 30",
        "🤖 ИИ-ассистенты открывали твои страницы 343 раза — в 5 раз чаще, чем неделей раньше (76) · ChatGPT-User 200, Perplexity-User 100 · "
        "чаще всего — foundyou.morgunov.tech\n   подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, "
        "не «AI Answer retrievals» из его панели",
        "Поиски — за 15–21\xa0ноя: поисковики отдают данные с задержкой в 3 дня",
    ]
    assert reputation.week_of(kept, shown) == "17–23\xa0ноя"
    # A source switched off since is not said.
    assert reputation.details(kept, {"rep_ai"})[0].startswith("🤖") and len(reputation.details(kept, {"rep_ai"})) == 1
    # The home screen and «🧾 Итоги недели» read it with the change, asking no source again.
    await db.set_setting(reputation.LAST_KEY, json.dumps(data))
    assert await reputation.lines(db, config) == [
        "🤖 ИИ-ассистенты открывали твои страницы 343 раза — в 5 раз чаще, чем неделей раньше (76)",
        "🔍 По имени и продуктам тебя искали в Google 120 раз — неделей раньше было 92"]
    figures = await reputation.figures(db, config)
    assert [(f.search, f.start, f.end) for f in figures] == [
        (False, date(2026, 11, 17), date(2026, 11, 23)), (True, date(2026, 11, 15), date(2026, 11, 21))]
    assert sources["rep_google"].calls[0][:2] == ("key-rep_google", ["foundyou", "good pass"])


async def test_a_zero_is_said_once_the_report_says_anything(config, db, sources):
    """Until 1.23.0 a week without brand searches left «Поиски — за …» standing over nothing."""
    today = date(2026, 11, 24)
    start, _, prev_start, _ = reputation.window(today)
    ai_start, _, ai_prev, _ = reputation.window(today, reputation.AI_LAG_DAYS)
    await _connect(db, "rep_google", "rep_ai")
    await db.set_setting(reputation.WORDS_KEY, "semyon morgunov")
    sources["rep_google"].weeks = {start: _week(0, 0), prev_start: _week(0, 0)}
    sources["rep_ai"].weeks = {ai_start: _week(179, 0, {"ChatGPT-User": 94}, {"s.example": 179}), ai_prev: _week(120)}
    async with aiohttp.ClientSession() as session:
        data = await reputation.build(db, config, session, today)
    lines = reputation.details(data, {"rep_google", "rep_ai"})
    assert "🔍 Google: 0 показов по брендовым запросам" in lines
    assert lines.index("🔍 Google: 0 показов по брендовым запросам") < lines.index("Поиски — за 15–21\xa0ноя: поисковики отдают данные с задержкой в 3 дня")
    sources["rep_ai"].weeks = {}
    async with aiohttp.ClientSession() as session:
        data = await reputation.build(db, config, session, today)
    assert reputation.details(data, {"rep_google", "rep_ai"}) == []      # zeros alone say nothing


async def test_a_record_kept_before_the_windows_still_reads(db, config):
    """A record of 1.21 has one start and end for every source; one before
    1.32.0 has no details: the screen says the totals, without clicks."""
    await _connect(db, "rep_ai", "rep_google")
    record = {"start": "2026-11-15", "end": "2026-11-21", "totals": {"rep_ai": 7, "rep_google": 12},
              "before": {"rep_google": 10}, "failed": {}}
    await db.set_setting(reputation.LAST_KEY, json.dumps(record))
    assert await reputation.lines(db, config) == [
        "🤖 ИИ-ассистенты открывали твои страницы 7 раз",
        "🔍 По имени и продуктам тебя искали в Google 12 раз — неделей раньше было 10"]
    assert reputation.details(record, {"rep_ai", "rep_google"})[0] == \
        "🔍 Google: 12 показов по брендовым запросам — неделей раньше было 10"


async def test_nothing_found_is_said_on_the_screen_not_in_a_message(bot, config, db, sources):
    await _connect(db, "rep_google")
    await db.set_setting(reputation.WORDS_KEY, "foundyou")
    screen = await ui.reputation_screen(db, config)
    assert "Цифр ещё нет — нажми «🔄 Обновить»." in screen.text
    await reputation.update(db, config)
    assert bot.messages == [] and await db.get_setting(reputation.SENT_KEY)  # asked, and the numbers kept
    screen = await ui.reputation_screen(db, config)
    assert screen.text.startswith("<b>🔎 Репутация</b>\n\nЗа неделю подключённые источники ничего не нашли.\n")
    # A source switched on after that report was not asked: no numbers yet, not «nothing found».
    await monitors.set_switch(db, "rep_google", False)
    await _connect(db, "rep_ai")
    assert "Цифр ещё нет — нажми «🔄 Обновить»." in (await ui.reputation_screen(db, config)).text


async def test_a_failing_source_and_missing_words_are_said(bot, config, db, sources):
    await _connect(db, "rep_google", "rep_yandex", "rep_ai")
    sources["rep_ai"].error = "rejected:403"
    await reputation.update(db, config)
    screen = await ui.reputation_screen(db, config)
    assert "⚠️ Google: не смог получить данные — не заданы брендовые слова" in screen.text
    assert "⚠️ Cloudflare: не смог получить данные — отвечает ошибкой 403" in screen.text
    assert "Обновлено: " in screen.text and bot.messages == []


async def test_refresh_asks_once_a_day_sends_nothing_and_needs_a_source(bot, config, db, sources):
    """The report day refreshes the numbers before «🧾 Итоги недели»: no
    message of its own — the details are on the 🔎 Репутация screen."""
    now = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    assert await reputation.refresh(config, db, now=now) is False           # nothing connected
    await _connect(db, "rep_ai")
    sources["rep_ai"].weeks = {reputation.window(now.date(), reputation.AI_LAG_DAYS)[0]: _week(5)}
    assert await reputation.refresh(config, db, now=now)
    assert json.loads(await db.get_setting(reputation.LAST_KEY))["totals"] == {"rep_ai": 5}
    assert bot.messages == []
    assert await reputation.refresh(config, db, now=now + timedelta(hours=3)) is False   # once a day
    await db.set_setting(reputation.SENT_KEY, (now - timedelta(days=1)).isoformat())
    assert await reputation.refresh(config, db, now=now)                    # the next day: again
    await monitors.set_switch(db, "rep_ai", False)
    await db.set_setting(reputation.SENT_KEY, (now - timedelta(days=1)).isoformat())
    assert await reputation.refresh(config, db, now=now) is False           # switched off


# --- offered once while nothing is connected ------------------------------------

async def test_the_report_is_offered_once_a_week_after_the_first_collection(bot, config, db, insert):
    assert await reputation.offer_once(bot, config, db) is False            # nothing collected yet
    insert("telegram", 1000, 3)
    assert await reputation.offer_once(bot, config, db) is False            # a fresh install: not yet
    insert("telegram", 990, 8)
    assert await reputation.offer_once(bot, config, db)
    (text,) = bot.messages
    assert text.startswith("🔎 Есть ещё репутация, и она пока не подключена. Раз в неделю в «🧾 Итоги недели»")
    assert buttons(bot.markups[0]) == {"open:rep": "🔎 Репутация", "open:home": "🏠 Главная"}
    assert await reputation.offer_once(bot, config, db) is False            # once
    assert len(bot.messages) == 1


async def test_no_offer_to_someone_who_connected_a_source(bot, config, db, insert):
    insert("telegram", 1000, 30)
    await _connect(db, "rep_yandex")
    await monitors.set_switch(db, "rep_yandex", False)                      # connected, then switched off
    assert await reputation.offer_once(bot, config, db) is False
    assert await db.get_setting(reputation.OFFERED_KEY) == "1"
    await db.set_setting(monitors.BY_ID["rep_yandex"].secret, "")           # and the key removed
    assert await reputation.offer_once(bot, config, db) is False
    assert bot.messages == []


async def test_the_offer_is_marked_only_once_it_went_out(bot, config, db, insert):
    insert("telegram", 1000, 8)
    no_owner = dataclasses.replace(config, admin_chat_id=None)
    assert await reputation.offer_once(bot, no_owner, db) is False         # nobody to write to yet
    delivered = bot.send_message

    async def down(chat_id, text, **kwargs):
        raise RuntimeError("Telegram is down")

    bot.send_message = down
    with pytest.raises(RuntimeError):
        await reputation.offer_once(bot, config, db)
    assert await db.get_setting(reputation.OFFERED_KEY) is None
    bot.send_message = delivered
    assert await reputation.offer_once(bot, config, db)                     # the next day
    assert await db.get_setting(reputation.OFFERED_KEY) == "1"


async def test_the_screen_and_the_keys_from_the_chat(make_update, make_context, bot, config, db, sources):
    from bot import callbacks as cb
    from bot import handlers

    screen = await ui.reputation_screen(db, config)
    assert "🟠 Брендовые слова не заданы" in screen.text and "Обновить цифры" not in str(screen.keyboard)
    assert "Цифр ещё нет" not in screen.text                              # nothing on: nothing to update
    # The words, then a key that the source refuses, then one it takes.
    context = make_context()
    update = make_update(callback=cb.REP_WORDS)
    assert await handlers.input_conv_start(update, context) == handlers.AWAITING_INPUT
    update = make_update(text=", ".join(f"word{i}" for i in range(22)))       # over the twenty: said, not dropped silently
    await handlers.input_conv_value(update, context)
    assert any("Не вошли — больше 20 слов не беру: word20, word21" in text for text in update.message.replies)
    update = make_update(callback=cb.REP_WORDS)
    await handlers.input_conv_start(update, context)
    update = make_update(text="FoundYou, Good Pass")
    await handlers.input_conv_value(update, context)
    assert await db.get_setting(reputation.WORDS_KEY) == "foundyou, good pass"
    update = make_update(callback=cb.REP_KEYS["rep_ai"])
    await handlers.input_conv_start(update, context)
    update = make_update(text="bad")
    assert await handlers.input_conv_value(update, context) == handlers.AWAITING_INPUT
    assert update.message.deleted and await db.get_setting("rep_cloudflare_token") is None
    update = make_update(text="good-key")
    await handlers.input_conv_value(update, context)
    assert await db.get_setting("rep_cloudflare_token") == "good-key"
    assert any("✅ Cloudflare подключён: seen" in text for text in update.effective_chat.sent)
    screen = await ui.reputation_screen(db, config)
    assert "✅ ИИ-ассистенты — Cloudflare" in screen.text and "🔄 Обновить" in str(screen.keyboard)


async def test_update_says_it_is_on_the_way_and_redraws_the_screen(make_update, make_context, bot, config,
                                                                     db, sources):
    """The owner pressed the report button and saw nothing: the toast was
    gone in a second, and Cloudflare took two minutes (1.20.4). A message says
    the numbers are coming; a second press while they come starts nothing;
    then the screen shows them and the message goes — no report of its own
    (until 1.32.0 one came as a message, and the details lived nowhere else)."""
    import asyncio

    from bot import callbacks as cb
    from bot import handlers

    await _connect(db, "rep_ai")
    start, *_ = reputation.window(utcnow().date(), reputation.AI_LAG_DAYS)
    sources["rep_ai"].weeks = {start: _week(12, 0, {"ChatGPT-User": 12}, {"morgunov.tech": 12})}
    release = asyncio.Event()
    week = sources["rep_ai"].week

    async def slow(*args, **kwargs):
        await release.wait()
        return await week(*args, **kwargs)

    sources["rep_ai"].week = slow
    context = make_context()
    update = make_update(callback=f"{cb.REPUTATION}:now")
    first = asyncio.create_task(handlers.on_callback(update, context))
    for _ in range(200):                       # the database answers from its own thread
        if bot.messages:
            break
        await asyncio.sleep(0.01)
    assert bot.messages == ["⏳ Обновляю цифры репутации. Cloudflare отдаёт данные по запросу в секунду, так что это "
                            "около двух минут на каждый сайт в нём; экран выше обновится сам."]
    again = make_update(callback=f"{cb.REPUTATION}:now")
    await handlers.on_callback(again, context)
    assert again.callback_query.answers == [{"text": "⏳ Уже обновляю цифры — экран обновится сам",
                                             "show_alert": False}]
    release.set()
    await first
    assert len(bot.messages) == 1 and bot.deleted == [(config.admin_chat_id, 1)]     # the «⏳» is gone
    assert "🤖 ИИ-ассистенты открывали твои страницы 12 раз · ChatGPT-User 12" in update.callback_query.edits[-1]
    # Without Cloudflare the sources answer in seconds, and the message says so.
    await db.set_setting(monitors.BY_ID["rep_ai"].secret, "")
    await _connect(db, "rep_yandex")
    await db.set_setting(reputation.WORDS_KEY, "foundyou")
    update = make_update(callback=f"{cb.REPUTATION}:now")
    await handlers.on_callback(update, context)
    assert bot.messages[1] == "⏳ Обновляю цифры репутации — несколько секунд."
    assert "За неделю подключённые источники ничего не нашли." in update.callback_query.edits[-1]


async def test_the_keys_never_leave_in_a_backup(db, tmp_path):
    for key in ("rep_google_key", "rep_yandex_token", "rep_cloudflare_token"):
        await db.set_setting(key, "secret")
    path = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(path)
    import sqlite3

    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM settings WHERE key LIKE 'rep_%_key' OR key LIKE 'rep_%_token'"
                            ).fetchone()[0] == 0


# --- Yandex.Webmaster ------------------------------------------------------------

@pytest.fixture
async def webmaster(monkeypatch):
    from bot.reputation import yandex

    state = {"status": 200, "params": [], "host_errors": {},
             "queries": [{"query_id": str(i), "query_text": f"запрос {i}", "indicators": {"TOTAL_SHOWS": 5.0}}
                         for i in range(498)]}
    state["queries"] += [
        {"query_id": "a", "query_text": "FoundYou проверка фото", "indicators": {"TOTAL_SHOWS": 10.0, "TOTAL_CLICKS": 2.0}},
        {"query_id": "b", "query_text": "goodpass", "indicators": {"TOTAL_SHOWS": 4.0, "TOTAL_CLICKS": 1.0}},
        {"query_id": "c", "query_text": "семён моргунов", "indicators": {"TOTAL_SHOWS": 3.0}},
    ]

    async def user(request):
        assert request.headers["Authorization"] == "OAuth y0_token_value_long_enough"
        if state["status"] != 200:
            return web.json_response({"error_code": "INVALID_OAUTH_TOKEN"}, status=state["status"])
        return web.json_response({"user_id": 42})

    async def hosts(request):
        return web.json_response({"hosts": [
            {"host_id": "https:foundyou.morgunov.tech:443", "ascii_host_url": "https://foundyou.morgunov.tech/",
             "verified": True},
            {"host_id": "http:old.example:80", "verified": False},
            *state.get("more_hosts", []),
        ]})

    async def popular(request):
        state["params"].append((request.match_info["host"], dict(request.query), request.query.getall("query_indicator")))
        error = state["host_errors"].get(request.match_info["host"])
        if error:                       # (status, error_code), as yandex.ru/dev/webmaster documents them
            return web.json_response({"error_code": error[1], "error_message": "…"}, status=error[0])
        offset, limit = int(request.query["offset"]), int(request.query["limit"])
        return web.json_response({"queries": state["queries"][offset:offset + limit], "count": len(state["queries"])})

    app = web.Application()
    app.router.add_get("/v4/user", user)
    app.router.add_get("/v4/user/42/hosts", hosts)
    app.router.add_get("/v4/user/42/hosts/{host}/search-queries/popular", popular)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(yandex, "API", str(server.make_url("/v4")))
    yield state, yandex
    await server.close()


async def test_yandex_counts_brand_queries_of_verified_sites(webmaster):
    state, yandex = webmaster
    async with aiohttp.ClientSession() as session:
        week = await yandex.week(session, "y0_token_value_long_enough", ["foundyou", "good pass", "семён моргунов"],
                                 date(2026, 11, 15), date(2026, 11, 21))
        assert (week.total, week.clicks, week.places) == (17, 3, 1)
        assert week.top() == [("foundyou проверка фото", 10), ("goodpass", 4), ("семён моргунов", 3)]
        host, params, indicators = state["params"][0]
        assert host == "https:foundyou.morgunov.tech:443"
        assert params["date_from"] == "2026-11-15" and params["date_to"] == "2026-11-21"
        assert params["order_by"] == "TOTAL_SHOWS" and indicators == ["TOTAL_SHOWS", "TOTAL_CLICKS"]
        assert [p[1]["offset"] for p in state["params"]] == ["0", "500"]          # the second page, then stop
        assert await yandex.check(session, "y0_token_value_long_enough") == (None, "https://foundyou.morgunov.tech/")
        state["status"] = 403                                                  # INVALID_OAUTH_TOKEN
        assert (await yandex.check(session, "y0_token_value_long_enough"))[0] == "token"
        assert await yandex.check(session, "short") == ("key", "")


# --- Cloudflare --------------------------------------------------------------------

@pytest.fixture
async def cloudflare_api(monkeypatch):
    from bot.reputation import cloudflare

    state = {"asked": [], "errors": None, "counts": {"ChatGPT-User": 3, "Perplexity-User": 1}}

    async def zones(request):
        assert request.headers["Authorization"].startswith("Bearer ")
        return web.json_response({"success": True, "result": [{"id": "z1", "name": "morgunov.tech"}]})

    async def graphql(request):
        body = await request.json()
        variables = body["variables"]
        state["asked"].append(variables)
        if state["errors"]:
            return web.json_response({"data": None, "errors": [{"message": state["errors"]}]})
        agent = variables["agent"].strip("%")
        n = state["counts"].get(agent, 0)
        groups = [{"count": n, "dimensions": {"clientRequestHTTPHost": "foundyou.morgunov.tech"}}] if n else []
        return web.json_response({"data": {"viewer": {"zones": [{"httpRequestsAdaptiveGroups": groups}]}},
                                  "errors": None})

    app = web.Application()
    app.router.add_get("/client/v4/zones", zones)
    app.router.add_post("/client/v4/graphql", graphql)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(cloudflare, "API", str(server.make_url("/client/v4")))
    monkeypatch.setattr(cloudflare, "PAUSE", 0)
    yield state, cloudflare
    await server.close()


async def test_cloudflare_counts_ai_assistants_by_user_agent_and_day(cloudflare_api):
    state, cloudflare = cloudflare_api
    token = "t" * 40
    async with aiohttp.ClientSession() as session:
        week = await cloudflare.week(session, token, None, date(2026, 11, 15), date(2026, 11, 21), pause=0)
        assert (week.total, week.places) == (7 * 4, 1)
        assert week.top() == [("ChatGPT-User", 21), ("Perplexity-User", 7)]
        assert week.top(1, "where") == [("foundyou.morgunov.tech", 28)]
        assert len(state["asked"]) == len(cloudflare.AGENTS) * 7                 # one agent, one day per query
        first = state["asked"][0]
        assert (first["zone"], first["agent"], first["since"], first["until"]) == (
            "z1", "%ChatGPT-User%", "2026-11-15T00:00:00Z", "2026-11-16T00:00:00Z")
        assert await cloudflare.check(session, token) == (None, "morgunov.tech")
        state["errors"] = "zone does not have access to the path"
        assert await cloudflare.check(session, token) == ("not_available", "")  # said at connection, not in a week
        with pytest.raises(Failure):
            await cloudflare.week(session, token, None, date(2026, 11, 15), date(2026, 11, 15), pause=0)


async def test_yandex_skips_a_site_without_data_and_names_a_missing_right(webmaster):
    """The owner's first live report (2026-11-30): a token with webmaster:hostinfo
    alone listed the sites and got 403 on the queries, and a site new to
    Webmaster has no queries yet (404 HOST_NOT_LOADED)."""
    state, yandex = webmaster
    new = "https:fprint.morgunov.tech:443"
    state["more_hosts"] = [{"host_id": new, "ascii_host_url": "https://fprint.morgunov.tech/", "verified": True}]
    state["host_errors"][new] = (404, "HOST_NOT_LOADED")
    async with aiohttp.ClientSession() as session:
        week = await yandex.week(session, "y0_token_value_long_enough", ["foundyou"],
                                 date(2026, 11, 15), date(2026, 11, 21))
        assert (week.total, week.places) == (10, 1)                            # the new site left out
        # The key check asks for one row of a site that has data, not only the list of sites.
        state["params"].clear()
        assert (await yandex.check(session, "y0_token_value_long_enough"))[0] is None
        assert [(host, params["limit"]) for host, params, _ in state["params"]] == [
            ("https:foundyou.morgunov.tech:443", "1")]
        # Only sites without data: the token is fine, nothing to read yet.
        state["host_errors"]["https:foundyou.morgunov.tech:443"] = (404, "HOST_NOT_INDEXED")
        assert (await yandex.check(session, "y0_token_value_long_enough"))[0] is None
        # The right is missing: refused at the key step, in words.
        state["host_errors"]["https:foundyou.morgunov.tech:443"] = (403, "ACCESS_FORBIDDEN")
        error, _ = await yandex.check(session, "y0_token_value_long_enough")
        assert error == "yandex_rights"
        assert "webmaster:verify" in reputation.reason(error)
        with pytest.raises(Failure) as failed:
            await yandex.week(session, "y0_token_value_long_enough", ["foundyou"],
                              date(2026, 11, 15), date(2026, 11, 21))
        assert (failed.value.code, failed.value.api) == ("yandex_rights", "ACCESS_FORBIDDEN")
        # Any other answer still fails the source, with its status.
        state["host_errors"]["https:foundyou.morgunov.tech:443"] = (500, "")
        assert (await yandex.check(session, "y0_token_value_long_enough"))[0] == "rejected:500"
