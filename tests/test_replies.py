"""«Комментарии без ответа»: what starts waiting, what an answer is in each
network, the daily reminder, the drafts in the owner's voice and the screen —
with a fake Telegram, a local HTTP server for YouTube, Instagram and GitHub
and a fake Claude."""

from __future__ import annotations

import asyncio
import dataclasses
import importlib.util
import json
import sqlite3
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import ADMIN_ID, buttons, press
from telegram.ext import ApplicationHandlerStop

from bot import attention, classifier, drafts, handlers, monitors, notifier, status, ui
from bot import callbacks as cb
from bot.db import utc_stamp, utcnow
from bot.monitors import comments, replies
from bot.platforms import github
from bot.platforms import instagram as ig

ROOT = Path(__file__).resolve().parent.parent

CHANNEL = "@test_channel"
GROUP = -1001234567890
CHANNEL_ID = -1001000000001
ADMIN_OF_GROUP = 300
YT_CHANNEL = "UCtest"                     # YOUTUBE_CHANNEL_ID in conftest


@pytest.fixture
def group_bot(bot):
    bot.chats[CHANNEL] = SimpleNamespace(linked_chat_id=GROUP)
    bot.chats[GROUP] = SimpleNamespace(title="Обсуждение", username=None, linked_chat_id=CHANNEL_ID)
    bot.admins = [SimpleNamespace(user=SimpleNamespace(id=ADMIN_OF_GROUP))]
    return bot


def message(text: str = "", user_id: int = 5, message_id: int = 7, *, reply_to=None, sender_chat=None,
            automatic: bool = False, photo: list | None = None, caption: str = ""):
    return SimpleNamespace(
        message_id=message_id, edit_date=None, date=utcnow() - timedelta(hours=1), reply_to_message=reply_to,
        chat=SimpleNamespace(id=GROUP, type="supergroup"),
        from_user=SimpleNamespace(id=user_id, is_bot=False, full_name="Иван", username="ivan"),
        sender_chat=sender_chat, is_automatic_forward=automatic, text=text, caption=caption,
        photo=photo or [], video=None, animation=None, sticker=None, document=None, forward_origin=None,
    )


def reaction(message_id: int, user_id: int | None = ADMIN_ID, actor_chat=None, emoji: bool = True):
    return SimpleNamespace(
        chat=SimpleNamespace(id=GROUP, type="supergroup"), message_id=message_id,
        user=SimpleNamespace(id=user_id) if user_id is not None else None, actor_chat=actor_chat,
        new_reaction=(SimpleNamespace(type="emoji", emoji="🔥"),) if emoji else (),
    )


POST = message("Новый пост про безопасность", message_id=1, automatic=True, sender_chat=SimpleNamespace(id=CHANNEL_ID))


async def _waiting(db, network=None) -> dict[str, dict]:
    return {row["item_id"]: row for row in await db.awaiting(network)}


# --- the table ---------------------------------------------------------------

async def test_a_comment_waits_once_and_loses_its_text_when_answered(db):
    when = utcnow() - timedelta(hours=2)
    assert await db.add_awaiting("youtube", "t1", when, author="Ann", text="hi", link="https://x")
    assert not await db.add_awaiting("youtube", "t1", when, text="again")           # known already
    row = await db.resolve_awaiting("youtube", "t1")
    assert row["text"] == "hi"                                                        # returned as it was
    assert await db.awaiting() == [] and await db.resolve_awaiting("youtube", "t1") is None
    assert not await db.add_awaiting("youtube", "t1", when)                           # answered stays answered
    assert await db.awaiting_known("youtube", ["t1", "t2"]) == {"t1"}


async def test_old_waiting_comments_expire_and_old_answers_go(db):
    now = utcnow()
    await db.add_awaiting("github", "o/r#1", now - timedelta(days=100), author="a", text="old")
    await db.add_awaiting("github", "o/r#2", now - timedelta(days=1), text="new")
    await db.add_awaiting("github", "o/r#3", now - timedelta(days=400), text="done")
    await db.resolve_awaiting("github", "o/r#3")
    with closing(sqlite3.connect(db._db_path)) as conn, conn:          # seen and answered long ago
        conn.execute("UPDATE awaiting_replies SET seen_at = ? WHERE item_id = 'o/r#1'",
                     (utc_stamp(now - timedelta(days=100)),))
        conn.execute("UPDATE awaiting_replies SET resolved_at = ? WHERE item_id = 'o/r#3'",
                     (utc_stamp(now - timedelta(days=400)),))
    pruned = await db.prune(now)
    assert pruned["awaiting_replies"] == 2                                           # one expired, one deleted
    assert list(await _waiting(db)) == ["o/r#2"]
    assert not await db.add_awaiting("github", "o/r#1", now)                         # expired is not new again


# --- Telegram: the discussion group -----------------------------------------

async def test_a_comment_waits_and_the_owners_reply_answers_it(group_bot, config, db):
    watch = comments.Watch()
    comment = message("Как включить 2FA?", message_id=10, reply_to=POST)
    await replies.on_group_message(group_bot, config, db, watch, comment)
    row = (await _waiting(db, "telegram"))[f"{GROUP}:10"]
    assert row["author"] == "Иван (@ivan)"
    assert row["text"] == "Как включить 2FA?" and row["context"] == "Новый пост про безопасность"
    assert row["link"] == "https://t.me/c/1234567890/10"

    # The channel's own post and the owner's own comment do not wait.
    await replies.on_group_message(group_bot, config, db, watch, POST)
    await replies.on_group_message(group_bot, config, db, watch, message("моё", user_id=ADMIN_ID, message_id=11))
    assert list(await _waiting(db)) == [f"{GROUP}:10"]

    answer = message("В настройках → Безопасность", user_id=ADMIN_ID, message_id=12, reply_to=comment)
    await replies.on_group_message(group_bot, config, db, watch, answer)
    assert await db.awaiting() == []
    assert await replies.voice(db) == [{"comment": "Как включить 2FA?", "reply": "В настройках → Безопасность"}]


async def test_a_reaction_from_our_side_answers_a_comment(group_bot, config, db):
    watch = comments.Watch()
    for n in (20, 21, 22, 23):
        await replies.on_group_message(group_bot, config, db, watch, message(f"коммент {n}", message_id=n, reply_to=POST))
    await replies.on_reaction(group_bot, config, db, watch, reaction(20, user_id=5))              # a stranger's 🔥
    await replies.on_reaction(group_bot, config, db, watch, reaction(20, emoji=False))            # a reaction taken back
    assert len(await db.awaiting()) == 4
    await replies.on_reaction(group_bot, config, db, watch, reaction(20))                          # the owner
    await replies.on_reaction(group_bot, config, db, watch, reaction(21, user_id=ADMIN_OF_GROUP))  # an admin
    await replies.on_reaction(group_bot, config, db, watch,
                              reaction(22, user_id=None, actor_chat=SimpleNamespace(id=CHANNEL_ID)))  # as the channel
    assert list(await _waiting(db)) == [f"{GROUP}:23"]


async def test_a_picture_without_words_waits_as_its_kind(group_bot, config, db):
    await replies.on_group_message(group_bot, config, db, comments.Watch(),
                                   message(message_id=30, photo=[SimpleNamespace(file_id="p", file_size=10)]))
    row = (await db.awaiting())[0]
    assert row["text"] == "⟦photo⟧" and replies.shown_text(row) == "📷 фото"
    assert "«📷 фото»" in replies.row_line(row)


async def test_switched_off_nothing_is_recorded(group_bot, config, db):
    await monitors.toggle(db, replies.MONITOR_ID)
    await replies.on_group_message(group_bot, config, db, comments.Watch(), message("x", message_id=40))
    assert await db.awaiting() == []


async def test_a_reaction_update_is_routed_and_stopped(group_bot, config, db, make_context):
    context = make_context()
    context.bot_data["comments_watch"] = watch = comments.Watch()
    await replies.on_group_message(group_bot, config, db, watch, message("вопрос", message_id=50))
    update = SimpleNamespace(effective_chat=SimpleNamespace(type="supergroup"), message=None,
                             message_reaction=reaction(50), effective_user=None, callback_query=None)
    context.bot = group_bot
    with pytest.raises(ApplicationHandlerStop):
        await handlers.on_group_update(update, context)
    assert await db.awaiting() == []


async def test_an_answer_handled_before_the_comment_still_counts(group_bot, config, db):
    """Updates are handled side by side: the owner's reaction or reply may be written before the comment."""
    watch = comments.Watch()
    await replies.on_reaction(group_bot, config, db, watch, reaction(60))
    await replies.on_group_message(group_bot, config, db, watch, message("Вопрос?", message_id=60, reply_to=POST))
    asked = message("Ещё вопрос", message_id=61, reply_to=POST)
    await replies.on_group_message(group_bot, config, db, watch,
                                   message("Ответ", user_id=ADMIN_ID, message_id=62, reply_to=asked))
    await replies.on_group_message(group_bot, config, db, watch, asked)
    assert await db.awaiting() == []
    assert await replies.voice(db) == [{"comment": "Ещё вопрос", "reply": "Ответ"}]


async def test_two_readers_of_the_group_share_one_lookup(group_bot, config):
    """The comment review and this monitor ask for the group at once: both get it, one lookup is made."""
    asked = []
    chats = group_bot.chats

    async def slow(chat_id):
        asked.append(chat_id)
        await asyncio.sleep(0.01)
        return chats[chat_id]

    group_bot.get_chat = slow
    watch = comments.Watch()
    found = await asyncio.gather(comments.group_id(group_bot, config, watch), comments.group_id(group_bot, config, watch))
    assert found == [GROUP, GROUP] and asked == [CHANNEL, GROUP]


# --- YouTube -----------------------------------------------------------------

def _yt_comment(author: str, text: str, when: str = "2026-12-09T08:00:00Z") -> dict:
    return {"snippet": {"authorChannelId": {"value": author}, "authorDisplayName": f"@{author}",
                        "textDisplay": text, "publishedAt": when}}


def _thread(tid: str, author: str, text: str, *, video: str = "v1", replies_: list | None = None,
            total: int | None = None, when: str | None = None) -> dict:
    top = _yt_comment(author, text, when or utc_stamp(utcnow() - timedelta(hours=1)).replace(" ", "T") + "Z")
    listed = replies_ or []
    return {"id": tid, "snippet": {"videoId": video, "topLevelComment": top,
                                   "totalReplyCount": len(listed) if total is None else total},
            "replies": {"comments": listed}}


@pytest.fixture
async def yt(monkeypatch):
    """A local YouTube Data API: threads by channel or by id, a thread's replies, video titles."""
    state = {"threads": [], "by_id": {}, "replies": {}, "status": 200, "calls": []}

    async def threads(request):
        state["calls"].append(dict(request.query))
        if state["status"] != 200:
            return web.Response(status=state["status"])
        if "id" in request.query:
            if "maxResults" in request.query:      # YouTube: «maxResults is not supported with id» — 400
                return web.Response(status=400)
            ids = request.query["id"].split(",")
            return web.json_response({"items": [state["by_id"][i] for i in ids if i in state["by_id"]]})
        assert request.query["allThreadsRelatedToChannelId"] == YT_CHANNEL and request.query["order"] == "time"
        return web.json_response({"items": state["threads"]})

    async def thread_replies(request):
        listed = state["replies"].get(request.query["parentId"], [])
        if not state.get("per_page"):
            return web.json_response({"items": listed})
        start = int(request.query.get("pageToken", "0"))
        end = start + state["per_page"]
        return web.json_response({"items": listed[start:end], **({"nextPageToken": str(end)} if end < len(listed) else {})})

    async def videos(request):
        return web.json_response({"items": [{"id": v, "snippet": {"title": f"Видео {v}"}}
                                            for v in request.query["id"].split(",")]})

    app = web.Application()
    app.router.add_get("/commentThreads", threads)
    app.router.add_get("/comments", thread_replies)
    app.router.add_get("/videos", videos)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(replies, "YOUTUBE_API", str(server.make_url("")).rstrip("/"))
    yield state
    await server.close()


async def test_youtube_threads_wait_until_the_channel_replies(yt, config, db):
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    await db.add_awaiting("youtube", "answered", utcnow() - timedelta(hours=3), text="Классное видео")
    await db.add_awaiting("youtube", "deleted", utcnow() - timedelta(hours=3), text="удалён")
    yt["threads"] = [
        _thread("new", "UCann", "Когда следующее?"),
        _thread("answered", "UCbob", "Классное видео", replies_=[_yt_comment(YT_CHANNEL, "Спасибо!")]),
        _thread("mine", YT_CHANNEL, "Закреплённый комментарий"),
        _thread("deep", "UCcat", "Вопрос", replies_=[_yt_comment("UCdan", "+1")], total=3),
        _thread("old", "UCeve", "Давний", when="2026-01-01T00:00:00Z"),
    ]
    yt["replies"]["deep"] = [_yt_comment("UCdan", "+1"), _yt_comment(YT_CHANNEL, "Отвечу в видео")]
    assert await replies.poll(config, db) == {"youtube": 1}
    waiting = await _waiting(db, "youtube")
    assert list(waiting) == ["new"]                     # «old» is before the monitor started: the scan's
    new = waiting["new"]
    assert new["author"] == "@UCann" and new["context"] == "Видео v1"
    assert new["link"] == "https://www.youtube.com/watch?v=v1&lc=new"
    assert [c for c in yt["calls"] if "id" in c][0]["id"] == "deleted"          # looked up by id, not found: gone
    assert await replies.voice(db) == [{"comment": "Классное видео", "reply": "Спасибо!"}]
    assert (await replies.state(db))["youtube"]["error"] == ""

    # The scan of the past takes the old one too, already shown — not in the next reminder.
    assert await replies.poll(config, db, deep=True) == {"youtube": 1}
    old = (await _waiting(db, "youtube"))["old"]
    assert old["reminded_at"] is not None


async def test_youtube_reads_a_long_thread_page_by_page(yt, config, db, monkeypatch):
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    yt["per_page"] = 1
    monkeypatch.setattr(replies, "YT_REPLY_PAGES", 2)
    yt["threads"] = [_thread("p2", "UCann", "Вопрос", total=2), _thread("p3", "UCbob", "Другой", total=3)]
    yt["replies"]["p2"] = [_yt_comment("UCdan", "+1"), _yt_comment(YT_CHANNEL, "Ответ на второй странице")]
    yt["replies"]["p3"] = [_yt_comment("UCdan", "+1"), _yt_comment("UCeve", "+1"), _yt_comment(YT_CHANNEL, "Поздно")]
    assert await replies.poll(config, db) == {"youtube": 0}   # p2 answered on page two; p3 past the cap — later
    assert await db.awaiting() == [] and (await replies.state(db))["youtube"]["error"] == ""


async def test_youtube_refused_is_no_access(yt, config, db):
    yt["status"] = 403
    assert await replies.poll(config, db) == {}
    assert (await replies.state(db))["youtube"]["error"] == replies.NO_ACCESS
    found = await attention.items(db, config)
    assert any(item.text == "YouTube: нет доступа к комментариям" for item in found)
    screen = await ui.replies_screen(db, config)
    assert "ключ YouTube API отклонён" in screen.text


# --- Instagram ---------------------------------------------------------------

@pytest.fixture
async def graph(monkeypatch):
    """A local Graph API: the account's posts and each post's comments."""
    state = {"media": [], "comments": {}, "reads": [], "error": None, "broken": set(), "down": set(), "per_page": 0}

    async def media(request):
        if state["error"]:
            return web.json_response({"error": state["error"]}, status=400)
        return web.json_response({"data": state["media"]})

    async def post_comments(request):
        media_id = request.match_info["media"]
        state["reads"].append(media_id)
        if media_id in state["broken"]:      # a deleted post: Graph's «object does not exist»
            return web.json_response({"error": {"code": 100, "error_subcode": 33, "message": "does not exist"}}, status=400)
        if media_id in state["down"]:        # an outage: no evidence of anything
            return web.json_response({"error": {"code": 2, "message": "Service temporarily unavailable"}}, status=503)
        listed = state["comments"].get(media_id, [])
        if not state["per_page"]:
            return web.json_response({"data": listed})
        start = int(request.query.get("after", "0"))
        end = start + state["per_page"]
        paging = {"cursors": {"after": str(end)}, "next": "more"} if end < len(listed) else {}
        return web.json_response({"data": listed[start:end], "paging": paging})

    async def one_post(request):
        media_id = request.match_info["media"]
        if media_id in state["broken"]:
            return web.json_response({"error": {"code": 100, "error_subcode": 33, "message": "does not exist"}}, status=400)
        if media_id in state["down"]:
            return web.json_response({"error": {"code": 2, "message": "Service temporarily unavailable"}}, status=503)
        return web.json_response({"id": media_id})

    app = web.Application()
    app.router.add_get("/17841/media", media)
    app.router.add_get("/{media}/comments", post_comments)
    app.router.add_get("/{media}", one_post)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(ig, "_GRAPH_URL", str(server.make_url("")).rstrip("/"))
    yield state
    await server.close()


@pytest.fixture
async def ig_config(config, db):
    await db.set_setting(ig.TOKEN_KEY, "IGtoken")
    await db.set_setting(ig.USER_ID_KEY, "17841")
    await db.set_setting(ig.USERNAME_KEY, "me")
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    return dataclasses.replace(config, instagram_username="me", youtube_api_key=None)


def _ig_comment(cid: str, user: str, text: str, answers: list | None = None) -> dict:
    when = (utcnow() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    return {"id": cid, "username": user, "text": text, "timestamp": when,
            "replies": {"data": [{"id": f"{cid}r", "username": u, "text": t_, "timestamp": when} for u, t_ in answers or []]}}


async def test_instagram_comments_wait_and_a_reply_answers(graph, ig_config, db):
    graph["media"] = [{"id": "m1", "caption": "Мой пост", "permalink": "https://www.instagram.com/p/A/", "comments_count": 2},
                      {"id": "m2", "caption": "Тихий", "permalink": "https://www.instagram.com/p/B/", "comments_count": 1},
                      {"id": "m3", "caption": "Без комментариев", "comments_count": 0}]
    graph["comments"] = {"m1": [_ig_comment("c1", "ann", "Где купить?"),
                                _ig_comment("c2", "bob", "Круто", answers=[("Me", "Спасибо 🙌")])],
                         "m2": [_ig_comment("c3", "me", "моё")]}
    assert await replies.poll(ig_config, db) == {"instagram": 1}
    row = (await _waiting(db, "instagram"))["c1"]
    assert row["author"] == "@ann" and row["context"] == "Мой пост" and row["link"] == "https://www.instagram.com/p/A/"
    assert sorted(graph["reads"]) == ["m1", "m2"]                   # a post without comments is not read

    # An hour later: m2's count did not move — not read; m1 has a comment waiting — read, and c1 is gone.
    graph["reads"].clear()
    graph["comments"]["m1"] = [graph["comments"]["m1"][1]]
    graph["media"][0]["comments_count"] = 1
    graph["media"][1]["comments_count"] = 1
    await replies.poll(ig_config, db)
    assert graph["reads"] == ["m1"] and await db.awaiting() == []


async def test_instagram_without_the_permission_or_a_token(graph, ig_config, db):
    graph["error"] = {"type": "OAuthException", "code": 10, "message": "(#10) Application does not have permission"}
    await replies.poll(ig_config, db)
    assert (await replies.state(db))["instagram"]["error"] == replies.NO_ACCESS
    assert "instagram_manage_comments" in (await ui.replies_screen(db, ig_config)).text

    await db.set_setting(ig.TOKEN_KEY, "")
    await replies.poll(ig_config, db)
    assert (await replies.state(db))["instagram"]["error"] == replies.NO_TOKEN


async def test_one_unreadable_post_does_not_stop_the_others(graph, ig_config, db, monkeypatch):
    monkeypatch.setattr(replies, "IG_GONE_AFTER", 2)
    await db.add_awaiting("instagram", "old", utcnow() - timedelta(days=3), thread_id="gone", text="под удалённым")
    graph["media"] = [{"id": "m1", "caption": "Пост", "permalink": "https://www.instagram.com/p/A/", "comments_count": 1}]
    graph["comments"] = {"m1": [_ig_comment("c1", "ann", "Привет")]}
    graph["broken"] = {"gone"}

    # The read keeps its checkpoints for the poll to write once the comments are stored.
    async with aiohttp.ClientSession() as session:
        seen = await replies.instagram(session, ig_config, db, False)
    assert await db.get_setting(replies.IG_COUNTS_KEY) is None and json.loads(seen.settings[replies.IG_COUNTS_KEY]) == {"m1": 1}

    assert await replies.poll(ig_config, db) == {"instagram": 1}
    assert sorted(await _waiting(db, "instagram")) == ["c1", "old"]
    assert (await replies.state(db))["instagram"]["error"] == ""
    await replies.poll(ig_config, db)                     # the post is still gone: its comment is given up on
    assert sorted(await _waiting(db, "instagram")) == ["c1"]


async def test_an_outage_never_gives_a_post_up(graph, ig_config, db, monkeypatch):
    monkeypatch.setattr(replies, "IG_GONE_AFTER", 2)
    await db.add_awaiting("instagram", "old", utcnow() - timedelta(days=3), thread_id="older", text="под старым постом")
    graph["down"] = {"older"}            # an older post, out of the latest 25, and Graph is down for it
    for _ in range(3):
        await replies.poll(ig_config, db)
    assert sorted(await _waiting(db, "instagram")) == ["old"]
    assert json.loads(await db.get_setting(replies.IG_FAILED_KEY)) == {}


async def test_an_outage_keeps_a_post_that_only_its_cursor_remembers(graph, ig_config, db, monkeypatch):
    monkeypatch.setattr(replies, "IG_COMMENT_PAGES", 1)
    graph["per_page"] = 1
    await db.set_setting(replies.IG_CURSORS_KEY, json.dumps({"older": {"after": "1", "count": 2}}))
    graph["comments"] = {"older": [_ig_comment("c1", "ann", "первый"), _ig_comment("c2", "bob", "второй")]}
    graph["down"] = {"older"}
    await replies.poll(ig_config, db)               # down: the post stays, its next read starts over
    assert json.loads(await db.get_setting(replies.IG_CURSORS_KEY)) == {"older": {"after": "", "count": 2}}
    graph["down"] = set()
    graph["reads"].clear()
    await replies.poll(ig_config, db)               # from the first page, and the cap again
    await replies.poll(ig_config, db)               # on from the cursor: the end
    assert graph["reads"] == ["older", "older"]
    assert sorted(await _waiting(db, "instagram")) == ["c1", "c2"]


async def test_the_scan_s_rules_go_on_with_its_cursor(graph, ig_config, db, monkeypatch):
    monkeypatch.setattr(replies, "IG_DEEP_COMMENT_PAGES", 1)
    monkeypatch.setattr(replies, "IG_COMMENT_PAGES", 1)
    graph["per_page"] = 1
    old = (utcnow() - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    graph["media"] = [{"id": "m1", "caption": "Давний", "permalink": "https://www.instagram.com/p/D/", "comments_count": 2}]
    graph["comments"] = {"m1": [{**_ig_comment("c1", "ann", "первый"), "timestamp": old},
                                {**_ig_comment("c2", "bob", "второй"), "timestamp": old}]}
    assert await replies.poll(ig_config, db, deep=True) == {"instagram": 1}      # the scan, cut by its cap
    assert await replies.poll(ig_config, db) == {"instagram": 1}                 # the hour goes on by the scan's rules
    rows = await _waiting(db, "instagram")
    assert sorted(rows) == ["c1", "c2"] and all(row["reminded_at"] for row in rows.values())


async def test_a_long_post_is_read_on_from_where_the_cap_stopped(graph, ig_config, db, monkeypatch):
    monkeypatch.setattr(replies, "IG_COMMENT_PAGES", 1)
    graph["per_page"] = 1
    graph["media"] = [{"id": "m1", "caption": "Длинный", "permalink": "https://www.instagram.com/p/L/", "comments_count": 2}]
    graph["comments"] = {"m1": [_ig_comment("c1", "ann", "Спасибо", answers=[("me", "🙏")]),
                                _ig_comment("c2", "bob", "А второй?")]}
    await replies.poll(ig_config, db)        # the first page only: answered — the count is not kept yet
    assert await db.awaiting() == [] and json.loads(await db.get_setting(replies.IG_COUNTS_KEY)) == {}
    await replies.poll(ig_config, db)        # the count did not move, the read goes on: c2 waits
    assert sorted(await _waiting(db, "instagram")) == ["c2"]
    assert json.loads(await db.get_setting(replies.IG_COUNTS_KEY)) == {"m1": 2}
    assert json.loads(await db.get_setting(replies.IG_CURSORS_KEY)) == {}


# --- GitHub ------------------------------------------------------------------

def _issue(repo: str, number: int, user: str = "stranger", *, kind: str = "User", reactions: int = 0,
           pr: bool = False, title: str = "Bug") -> dict:
    item = {"number": number, "title": title, "body": "Steps…", "user": {"login": user, "type": kind},
            "repository_url": f"https://api.github.com/repos/{repo}", "html_url": f"https://github.com/{repo}/issues/{number}",
            "created_at": (utcnow() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reactions": {"total_count": reactions}}
    if pr:
        item["pull_request"] = {"url": "x"}
    return item


@pytest.fixture
async def gh(monkeypatch):
    """A local GitHub: the issue search, an issue's reactions, GraphQL for discussions."""
    state = {"items": [], "reactions": {}, "queries": [], "status": 200, "discussions": [], "graphql": [], "kept_discussions": (), "asked_discussions": [],
             "total": None, "more_discussions": False, "graphql_errors": False, "reaction_reads": [],
             "incomplete": False, "issues": {}, "wrote": {}, "since": []}

    async def issue(request):
        found = state["issues"].get(int(request.match_info["n"]))
        return web.json_response(found) if found else web.Response(status=404)

    async def written(request):
        """The comments of an issue, the reviews of a pull request: state["wrote"][number]."""
        state["since"] += [request.query["since"]] if "since" in request.query else []
        found = state["wrote"].get(int(request.match_info["n"]), [])
        return web.Response(status=502) if found is None else web.json_response([{"user": {"login": who}} for who in found])

    async def search(request):
        state["queries"].append(request.query["q"])
        if state["status"] != 200:
            return web.Response(status=state["status"])
        total = len(state["items"]) if state["total"] is None else state["total"]
        return web.json_response({"total_count": total, "items": state["items"],
                                  "incomplete_results": state["incomplete"]})

    async def issue_reactions(request):
        key = f"{request.match_info['owner']}/{request.match_info['repo']}#{request.match_info['n']}"
        state["reaction_reads"].append(key)
        return web.json_response([{"user": {"login": login}} for login in state["reactions"].get(key, [])])

    async def graphql(request):
        state["graphql"].append(request.headers.get("Authorization"))
        if state["graphql_errors"]:          # GraphQL says «rate limited» with HTTP 200
            return web.json_response({"data": None, "errors": [{"type": "RATE_LIMITED", "message": "limit"}]})
        if (one := (await request.json())["variables"].get("id")) is not None:
            state["asked_discussions"].append(one)
            found = one in state["kept_discussions"]
            missing = {} if found else {"errors": [{"type": "NOT_FOUND"}]}
            return web.json_response({"data": {"node": {"id": "D"} if found else None}, **missing})
        page = {"hasNextPage": state["more_discussions"], "endCursor": "next" if state["more_discussions"] else None}
        return web.json_response({"data": {"search": {"pageInfo": page, "nodes": state["discussions"]}}})

    app = web.Application()
    app.router.add_get("/search/issues", search)
    app.router.add_get("/repos/{owner}/{repo}/issues/{n}", issue)
    app.router.add_get("/repos/{owner}/{repo}/issues/{n}/reactions", issue_reactions)
    app.router.add_get("/repos/{owner}/{repo}/issues/{n}/comments", written)
    app.router.add_get("/repos/{owner}/{repo}/pulls/{n}/reviews", written)
    app.router.add_post("/graphql", graphql)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(github, "API", str(server.make_url("")).rstrip("/"))
    yield state
    await server.close()


async def test_only_the_owners_answer_on_github_makes_the_reminder_useful(gh, config, db, monkeypatch):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    for n in range(1, 6):
        await db.add_awaiting("github", f"octo/a#{n}", utcnow() - timedelta(hours=9), text="x")
    await db.mark_reminded([row["id"] for row in await db.awaiting() if row["item_id"] != "octo/a#5"])
    gh["issues"] = {1: {"state": "open"}, 2: {"state": "closed", "closed_by": {"login": "Octo"}},
                    3: {"state": "closed", "closed_by": {"login": "stranger"}}}         # 4 is deleted, 5 was never named
    credited = []

    async def answered(_db, row):
        credited.append(row["item_id"])
    monkeypatch.setattr(replies.noise, "answered", answered)
    await replies.poll(cfg, db)
    assert await db.awaiting() == [] and sorted(credited) == ["octo/a#1", "octo/a#2", "octo/a#5"]


async def test_an_answer_counts_when_somebody_else_then_closes_the_item(gh, config, db, monkeypatch):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    for n in range(1, 6):
        await db.add_awaiting("github", f"octo/a#{n}", utcnow() - timedelta(hours=9), text="x")
    await db.mark_reminded([row["id"] for row in await db.awaiting()])
    closed = {"state": "closed", "closed_by": {"login": "stranger"}}
    gh["issues"] = dict.fromkeys((1, 2, 4, 5), closed) | {3: {**closed, "pull_request": {}}}
    gh["wrote"] = {1: ["stranger", "Octo"], 2: ["stranger"], 3: ["octo"], 5: None}                 # 5: GitHub did not say
    gh["reactions"] = {"octo/a#4": ["octo"]}
    credited = []

    async def answered(_db, row):
        credited.append(row["item_id"])
    monkeypatch.setattr(replies.noise, "answered", answered)
    await replies.poll(cfg, db)
    assert sorted(credited) == ["octo/a#1", "octo/a#3", "octo/a#4"]
    assert [row["item_id"] for row in await db.awaiting()] == ["octo/a#5"]
    assert all(utcnow() - timedelta(minutes=5) < replies._when(since) <= utcnow() for since in gh["since"])


async def test_a_deleted_discussion_is_not_the_owners_answer(gh, config, db, monkeypatch):
    cfg = dataclasses.replace(config, github_username="octo", github_token="t", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    for item in ("D_commented", "D_deleted", "D_unnamed"):
        await db.add_awaiting("github", item, utcnow() - timedelta(hours=9), text="x")
    await db.mark_reminded([row["id"] for row in await db.awaiting() if row["item_id"] != "D_unnamed"])
    gh["kept_discussions"] = {"D_commented"}
    credited = []

    async def answered(_db, row):
        credited.append(row["item_id"])
    monkeypatch.setattr(replies.noise, "answered", answered)
    await replies.poll(cfg, db)
    assert await db.awaiting() == [] and sorted(credited) == ["D_commented", "D_unnamed"]
    assert gh["asked_discussions"] == ["D_commented", "D_deleted"]


async def test_github_issues_wait_unless_reacted_to_and_leave_when_answered(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    await db.add_awaiting("github", "octo/a#9", utcnow() - timedelta(hours=5), text="answered since")
    gh["items"] = [_issue("octo/a", 1), _issue("octo/b", 2, pr=True, reactions=1),
                   _issue("octo/a", 3, user="dependabot[bot]", kind="Bot"), _issue("octo/a", 4, reactions=2)]
    gh["reactions"] = {"octo/b#2": ["octo"], "octo/a#4": ["stranger"]}
    assert await replies.poll(cfg, db) == {"github": 2}
    assert gh["queries"][0] == "user:octo is:open archived:false -author:octo -commenter:octo -reviewed-by:octo"
    waiting = await _waiting(db, "github")
    assert sorted(waiting) == ["octo/a#1", "octo/a#4"]               # #9 left the list: answered or closed
    assert waiting["octo/a#1"]["context"] == "octo/a · issue #1"
    assert gh["graphql"] == []                                       # discussions need a token


async def test_github_discussions_with_a_token(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", github_token="ghp_test", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    gh["discussions"] = [{"id": "D_1", "url": "https://github.com/octo/a/discussions/5", "title": "Idea",
                          "body": "What if", "createdAt": (utcnow() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "author": {"login": "fan"}, "repository": {"nameWithOwner": "octo/a"}}]
    assert await replies.poll(cfg, db) == {"github": 1}
    assert gh["graphql"] == ["Bearer ghp_test"]
    assert (await db.awaiting())[0]["link"] == "https://github.com/octo/a/discussions/5"


async def test_github_discussions_leave_only_by_a_whole_list(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", github_token="ghp_test", youtube_api_key=None)
    await db.add_awaiting("github", "D_old", utcnow() - timedelta(hours=5), text="Старое обсуждение")
    gh["more_discussions"] = True                       # more than the poll reads: the list is cut
    await replies.poll(cfg, db)
    assert len(gh["graphql"]) == replies.GH_POLL_PAGES and "D_old" in await _waiting(db, "github")

    gh["more_discussions"], gh["graphql_errors"] = False, True
    assert await replies.poll(cfg, db) == {}
    assert (await replies.state(db))["github"]["error"] == replies.FAILED and "D_old" in await _waiting(db, "github")

    gh["graphql_errors"] = False                        # a whole list without it: answered
    await replies.poll(cfg, db)
    assert "D_old" not in await _waiting(db, "github")


@pytest.mark.parametrize("item_id, answer, left", [
    ("D_1", {"data": None, "errors": [{"type": "RATE_LIMITED"}]}, None),
    ("D_1", {"data": {"node": None}, "errors": [{"type": "INTERNAL"}]}, None),
    ("D_1", {}, None),
    ("D_1", {"data": {"node": None}, "errors": [{"type": "NOT_FOUND"}]}, replies.GONE),
    ("D_1", {"data": {"node": {"id": "D_1"}}}, replies.ANSWERED),
    ("octo/a#1", 404, replies.GONE), ("octo/a#1", 502, None), ("octo/a#1", 403, None)])
async def test_a_failed_question_is_not_a_deleted_item(config, monkeypatch, item_id, answer, left):
    async def graphql(*args, **kwargs):
        return answer

    class Session:
        def get(self, *args, **kwargs):
            return self

        async def __aenter__(self):
            return SimpleNamespace(status=answer)

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(replies, "_graphql", graphql)
    assert await replies._left(Session(), config, {"item_id": item_id, "reminded_at": "2026-12-01 10:00:00"}, "octo") == left


async def test_github_an_unfinished_search_answers_nothing(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    await db.add_awaiting("github", "octo/a#9", utcnow() - timedelta(hours=5), text="ждёт")
    gh["items"], gh["total"] = [_issue("octo/a", 1)], 1000
    await replies.poll(cfg, db)
    assert len(gh["queries"]) == replies.GH_POLL_PAGES
    assert sorted(await _waiting(db, "github")) == ["octo/a#1", "octo/a#9"]


async def test_github_a_timed_out_search_finds_but_answers_nothing(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    await db.add_awaiting("github", "octo/a#9", utcnow() - timedelta(hours=5), text="ждёт")
    gh["items"], gh["incomplete"] = [_issue("octo/a", 1)], True     # 200, but the search ran out of time
    assert await replies.poll(cfg, db) == {"github": 1}
    assert sorted(await _waiting(db, "github")) == ["octo/a#1", "octo/a#9"]


async def test_the_poll_and_the_scan_take_turns(gh, config, db, monkeypatch):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    inside, overlapped = 0, False
    real = replies.SOURCES[replies.GITHUB]

    async def slow(*args):
        nonlocal inside, overlapped
        inside += 1
        overlapped = overlapped or inside > 1
        await asyncio.sleep(0.05)
        try:
            return await real(*args)
        finally:
            inside -= 1

    monkeypatch.setitem(replies.SOURCES, replies.GITHUB, slow)
    await asyncio.gather(replies.poll(cfg, db), replies.poll(cfg, db, deep=True))
    assert not overlapped


async def test_github_reaction_checks_take_turns(gh, config, db, monkeypatch):
    monkeypatch.setattr(replies, "GH_REACTION_CHECKS", 2)
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.set_setting(replies.SINCE_KEY, utc_stamp(utcnow() - timedelta(days=1)))
    gh["items"] = [_issue("octo/a", n, reactions=1) for n in (1, 2, 3)]
    gh["reactions"] = {"octo/a#3": ["octo"]}
    await replies.poll(cfg, db)
    assert gh["reaction_reads"] == ["octo/a#1", "octo/a#2"] and "octo/a#3" in await _waiting(db, "github")
    await replies.poll(cfg, db)                         # the unchecked one goes first
    assert sorted(gh["reaction_reads"][2:]) == ["octo/a#1", "octo/a#3"]
    assert sorted(await _waiting(db, "github")) == ["octo/a#1", "octo/a#2"]


async def test_github_down_keeps_the_list(gh, config, db):
    cfg = dataclasses.replace(config, github_username="octo", youtube_api_key=None)
    await db.add_awaiting("github", "octo/a#9", utcnow() - timedelta(hours=5), text="still waiting")
    gh["status"] = 502
    assert await replies.poll(cfg, db) == {}
    assert (await replies.state(db))["github"]["error"] == replies.FAILED
    assert len(await db.awaiting()) == 1


async def test_restored_pause_wins_over_examples_collected_before_it(db, tmp_path):
    paused = type(db)(str(tmp_path / "paused.db"))
    await paused.init()
    await replies.set_voice_enabled(paused, False)
    await replies.remember_voice(db, [("question", "answer")])   # a fresh instance collected first
    assert await replies.voice(db)
    await db.restore_from(paused._db_path)
    assert await db.get_setting(replies.VOICE_KEY) == replies.VOICE_OFF
    await replies.remember_voice(db, [("q", "a")])
    assert await replies.voice(db) == []


async def test_a_comment_closed_during_the_reminder_stays_unmarked(db):
    await db.add_awaiting("youtube", "late", utcnow() - timedelta(hours=9), text="x")
    row = (await db.awaiting())[0]
    await db.resolve_all_awaiting(row["id"])
    await db.mark_reminded([row["id"]])
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        assert conn.execute("SELECT reminded_at FROM awaiting_replies").fetchone()[0] is None


# --- the daily reminder ------------------------------------------------------

async def test_one_reminder_a_day_for_what_crossed_8_hours(bot, config, db):
    now = utcnow()
    await db.add_awaiting("youtube", "late", now - timedelta(hours=9), author="Ann",
                          text="Смотри https://evil.example/x <b>", context="Видео", link="https://www.youtube.com/watch?v=v&lc=late")
    await db.add_awaiting("youtube", "young", now - timedelta(hours=2), text="рано")
    await db.add_awaiting("github", "o/r#1", now - timedelta(days=3), text="давний", reminded=True)
    assert await replies.remind(bot, config, db)
    text = bot.messages[0]
    assert text.startswith("🟠 Без ответа дольше 8 ч: 1 комментарий")
    assert "hxxps://evil[.]example/x &lt;b&gt;" in text                            # someone else's link, defanged
    assert '<a href="https://www.youtube.com/watch?v=v&amp;lc=late">открыть</a>' in text
    assert "рано" not in text and "давний" not in text and "ещё" not in text        # each named once, no tail (1.47.0)
    assert not await replies.remind(bot, config, db)                                # the same ones: no second message
    assert len(bot.messages) == 1

    await monitors.toggle(db, replies.MONITOR_ID)
    await db.add_awaiting("youtube", "late2", now - timedelta(hours=10), text="ещё")
    assert not await replies.remind(bot, config, db)                                # switched off


async def test_the_old_tail_is_dropped_once(bot, config, db):
    """Seventeen comments nobody was going to answer hung under every reminder (1.47.0)."""
    for item, days in (("old", 9), ("recent", 3)):
        await db.add_awaiting("youtube", item, utcnow() - timedelta(days=days), text="x")
    await db.mark_reminded([row["id"] for row in await db.awaiting()])
    await db.add_awaiting("youtube", "scanned", utcnow() - timedelta(days=30), text="x", reminded=True)
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("UPDATE awaiting_replies SET reminded_at = datetime('now', '-8 days') WHERE item_id = 'old'")
        # «🔎 Собрать прошлые» before 1.47.0: both times of one moment, and no reminder ever named it.
        conn.execute("UPDATE awaiting_replies SET seen_at = datetime('now', '-9 days') WHERE item_id != 'recent'")
        conn.execute("UPDATE awaiting_replies SET reminded_at = seen_at WHERE item_id = 'scanned'")
    assert not await replies.remind(bot, config, db) and bot.messages == []
    assert {row["item_id"] for row in await db.awaiting()} == {"recent", "scanned"}
    await db.resolve_awaiting("youtube", "scanned")
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("UPDATE awaiting_replies SET reminded_at = datetime('now', '-8 days')")
    await replies.remind(bot, config, db)
    assert [row["item_id"] for row in await db.awaiting()] == ["recent"]             # once: later ones wait


async def test_a_comment_deleted_since_is_not_reminded_of(bot, config, db):
    """Somebody removed it in the app, or another bot did: Telegram sends no word of it."""
    long_ago = utcnow() - timedelta(hours=9)
    for i in (1, 2):
        await db.add_awaiting("telegram", f"-100:{i}", long_ago, author=f"Автор {i}", text="x")
    bot.gone.add((-100, 1))
    assert await replies.remind(bot, config, db)
    assert "1 комментарий" in bot.messages[0] and "Автор 1" not in bot.messages[0]
    assert [row["item_id"] for row in await db.awaiting()] == ["-100:2"]


async def test_before_the_first_start_the_reminder_waits(bot, config, db):
    await db.add_awaiting("youtube", "late", utcnow() - timedelta(hours=9), text="x")
    assert not await replies.remind(bot, dataclasses.replace(config, admin_chat_id=None), db)
    assert (await db.awaiting())[0]["reminded_at"] is None and bot.messages == []
    assert await replies.remind(bot, config, db) and len(bot.messages) == 1


async def test_the_status_waits_for_the_first_read_and_sees_a_stale_one(config, db):
    now = utcnow()
    assert (await status._replies(db, config, now)).icon == status.PENDING      # YouTube not read yet

    def read(at):
        return json.dumps({n: {"error": "", "at": utc_stamp(at), "source": replies.telegram_source(config)}
                           for n in monitors.reply_networks(config)})

    await db.set_setting(replies.STATE_KEY, read(now - timedelta(minutes=30)))
    assert (await status._replies(db, config, now)).icon == status.OK
    await db.set_setting(replies.STATE_KEY, read(now - timedelta(hours=5)))
    row = await status._replies(db, config, now)
    assert row.icon == status.UNCHECKED and row.text.startswith("YouTube: не читал с")


async def test_the_home_and_the_status_count_the_late_ones(config, db):
    await db.add_awaiting("youtube", "late", utcnow() - timedelta(hours=9), text="x")
    found = await attention.items(db, config)
    assert any(item.line == "🟠 1 комментарий в YouTube ждёт твоего ответа больше 8 ч" and item.screen == cb.REPLIES for item in found)
    rows = [row for section in (await status.sections(db, config)).values() for row in section]
    late = [row for row in rows if "без ответа дольше 8 ч: 1" in row.text]
    assert len(late) == 1 and late[0].fix == cb.REPLIES and late[0].icon != "✅"


# --- drafts in the owner's voice ---------------------------------------------

class FakeClaude:
    def __init__(self, payload: dict | None, stop_reason: str = "end_turn"):
        self.payload, self.stop_reason, self.calls, self.closed = payload, stop_reason, [], False
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content = [SimpleNamespace(type="text", text=json.dumps(self.payload))] if self.payload is not None else []
        usage = SimpleNamespace(input_tokens=1200, output_tokens=300, iterations=None)
        return SimpleNamespace(stop_reason=self.stop_reason, content=content, model="claude-opus-5-5", usage=usage)

    async def close(self):
        self.closed = True


async def test_drafts_learn_the_voice_and_never_see_the_author(config, db, monkeypatch):
    cfg = dataclasses.replace(config, anthropic_api_key="sk-test")
    await replies.remember_voice(db, [("Круто!", "Спасибо, бро 🙌"), ("@alice_fan топ", "@alice_fan спасибо!")])
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), author="Secret Name", text="Когда стрим?",
                          context="Видео про 2FA", link="https://www.youtube.com/watch?v=v&lc=a")
    await db.add_awaiting("github", "o/r#1", utcnow() - timedelta(hours=3), author="spammer", text="buy now",
                          context="Анонс для @some-user")
    fake = FakeClaude({"drafts": [{"n": 1, "text": "Скоро! [уточнить: дата]"}, {"n": 2, "text": ""}, {"n": 9, "text": "x"}]})
    monkeypatch.setattr(classifier, "make_client", lambda key: fake)
    written = await replies.make_drafts(cfg, db)
    assert [(row["item_id"], draft) for row, draft in written] == [("a", "Скоро! [уточнить: дата]"), ("o/r#1", "")]
    prompt = fake.calls[0]["messages"][0]["content"]
    assert "<comment>Круто!</comment>\n<reply>Спасибо, бро 🙌</reply>" in prompt
    assert "[1] YouTube, under: Видео про 2FA\nКогда стрим?" in prompt
    assert "Secret Name" not in prompt and "spammer" not in prompt
    assert "alice_fan" not in prompt and "<reply>@… спасибо!</reply>" in prompt          # an @mention is masked
    assert "some-user" not in prompt and "under: Анонс для @…" in prompt                 # in the context too
    assert fake.calls[0]["output_config"]["format"]["schema"] == drafts.SCHEMA and fake.closed
    assert [(u["model"], u["calls"]) for u in await db.api_usage(1)] == [("claude-opus-5-5", 1)]   # spent like a check

    [screen] = ui.drafts_screens(written)
    assert "<code>Скоро! [уточнить: дата]</code>" in screen.text and "без черновика: похоже на спам" in screen.text


def test_long_drafts_go_on_in_the_next_message():
    row = {"network": "youtube", "context": "Видео", "author": "Ann", "text": "вопрос " * 20,
           "link": "https://www.youtube.com/watch?v=v&lc=a"}
    screens = ui.drafts_screens([(row, "ответ " * 110)] * drafts.AT_ONCE)
    assert len(screens) == 2 and all(len(s.text) <= notifier.SAFE_LIMIT for s in screens)
    assert sum(s.text.count("<code>") for s in screens) == drafts.AT_ONCE            # none is lost
    assert screens[0].keyboard is None and screens[-1].keyboard is not None


async def test_the_drafts_that_do_not_fit_come_as_a_second_message(make_update, make_context, config, db, monkeypatch):
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), text="вопрос")
    row = (await db.awaiting())[0]

    async def make(config, db):
        return [(row, "ответ " * 110)] * drafts.AT_ONCE

    monkeypatch.setattr(replies, "make_drafts", make)
    context = make_context()
    context.bot_data["config"] = dataclasses.replace(config, anthropic_api_key="sk-test")
    update = make_update(callback="rp:draft")
    await handlers.on_callback(update, context)
    assert update.callback_query.edits[-1].count("<code>") + context.bot.messages[-1].count("<code>") == drafts.AT_ONCE


def test_a_cut_off_or_refused_answer_is_an_error():
    for stop in ("refusal", "max_tokens"):
        with pytest.raises(ValueError):
            drafts.parse(SimpleNamespace(stop_reason=stop, content=[]), 3)
    with pytest.raises(ValueError, match="no text"):
        drafts.parse(SimpleNamespace(stop_reason="end_turn", content=[]), 3)
    # A comment the answer left out is not spam (spam is an empty text): the owner is asked to try again.
    partial = [SimpleNamespace(type="text", text=json.dumps({"drafts": [{"n": 1, "text": "Спасибо!"}]}))]
    with pytest.raises(ValueError, match=r"no draft for \[2\]"):
        drafts.parse(SimpleNamespace(stop_reason="end_turn", content=partial), 2)


async def test_two_replies_at_once_are_both_kept(db):
    await asyncio.gather(replies.remember_voice(db, [("a", "первый")]), replies.remember_voice(db, [("b", "второй")]))
    assert sorted(s["reply"] for s in await replies.voice(db)) == ["второй", "первый"]


def test_the_history_script_takes_a_channel_id(monkeypatch):
    fake = ModuleType("telethon")
    for name in ("TelegramClient", "errors", "functions", "types", "utils"):
        setattr(fake, name, None)
    monkeypatch.setitem(sys.modules, "telethon", fake)
    spec = importlib.util.spec_from_file_location("unanswered_history", ROOT / "scripts" / "unanswered_history.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    class Client:     # Telethon knows an id only once the session has met the chat
        def __init__(self):
            self.known, self.asked = {}, []

        async def get_entity(self, ref):
            self.asked.append(ref)
            if isinstance(ref, int) and ref not in self.known:
                raise ValueError(ref)
            return self.known.get(ref, ref)

        async def get_dialogs(self):
            self.known[-1001234567890] = "the channel"

    client = Client()
    assert asyncio.run(script._channel(client, "-1001234567890")) == "the channel"
    assert client.asked == [-1001234567890, -1001234567890]                      # a number, not a phone
    assert asyncio.run(script._channel(client, "@my_channel")) == "@my_channel"


async def test_the_status_is_not_green_before_the_group_is_heard_from(config, db, monkeypatch):
    now = utcnow()
    await db.set_setting(replies.STATE_KEY, json.dumps({"youtube": {"error": "", "at": utc_stamp(now)}}))
    row = await status._replies(db, config, now)
    assert row.icon == status.PENDING and row.text == "Telegram: жду первое сообщение"
    watch = comments.Watch(group_id=-100555, group_checked_at=now, group_source=comments.connection(config))
    message = SimpleNamespace(chat=SimpleNamespace(id=-100555), is_automatic_forward=True)
    await replies.on_group_message(None, config, db, watch, message)              # the channel's own post
    assert (await status._replies(db, config, now)).text == "всё отвечено"
    assert replies.telegram_heard(await replies.state(db), config)
    # Another channel connected: its group is not heard from yet, whatever the old one said.
    other = dataclasses.replace(config, telegram_channel_id="@another_channel", comments_chat_id=None)
    assert (await status._replies(db, other, now)).text == "Telegram: жду первое сообщение"
    assert "⏳ Telegram — из группы обсуждения ещё ничего не пришло" in (await ui.replies_screen(db, other)).text


async def test_the_poll_and_telegram_do_not_lose_each_others_state(db):
    await asyncio.gather(*(replies._set_state(db, network, "") for network in ("telegram", "youtube", "github")))
    assert sorted(await replies.state(db)) == ["github", "telegram", "youtube"]


async def test_the_voice_keeps_the_latest_without_repeats(db):
    await replies.remember_voice(db, [(f"c{n}", f"r{n}") for n in range(replies.VOICE_KEEP + 5)])
    await replies.remember_voice(db, [("again", "r44"), ("empty", "  ")])
    kept = await replies.voice(db)
    assert len(kept) == replies.VOICE_KEEP and kept[-1] == {"comment": "again", "reply": "r44"}
    assert [s["reply"] for s in kept].count("r44") == 1


# --- the screen and its buttons ------------------------------------------------

async def test_the_screen_lists_and_clears(make_update, make_context, config, db, monkeypatch):
    await db.add_awaiting("youtube", "a", utcnow() - timedelta(hours=9), text="первый")
    await db.add_awaiting("youtube", "b", utcnow() - timedelta(hours=1), text="второй")
    screen = await ui.replies_screen(db, config)
    assert screen.text.startswith("<b>💬 Комментарии</b>\n\n<b>Ждут твоего ответа: 2</b>, дольше 8 ч — 1\n• ")
    assert "Ответишь или поставишь реакцию — уйдут отсюда сами." in screen.text
    assert "Проверка на опасные — с ключом Claude: кнопка ниже." in screen.text
    assert "⏳ Telegram — из группы обсуждения ещё ничего не пришло" in screen.text
    assert "⏳ YouTube — ещё не читал" in screen.text
    assert "с ключом Claude" in screen.text
    assert buttons(screen.keyboard) == {"rp:scan": "🔎 Собрать прошлые", "rp:clear": "✅ Все отвечены",
                                        "cm": "🛡 Проверка на опасные",
                                        "rp:voice": "Удалить примеры ответов", "home": "🏠 Главная"}

    query = await press(make_update, make_context, "rp:clear")
    assert "Отметить все 2 комментария отвеченными?" in query.edits[-1]
    yes = next(data for data in buttons(query.markups[-1]) if data.startswith("rp:clear:yes:"))
    # A comment that comes while the owner reads the question is not in his «yes».
    await db.add_awaiting("youtube", "c", utcnow(), text="третий")
    query = await press(make_update, make_context, yes)
    assert "Отметил отвеченными: 2." in query.edits[-1] and [r["item_id"] for r in await db.awaiting()] == ["c"]
    await db.resolve_all_awaiting(upto=10**9)
    query = await press(make_update, make_context, "rp")
    assert "✅ Все комментарии отвечены." in query.edits[-1]


async def test_the_draft_button(make_update, make_context, config, db, monkeypatch):
    query = await press(make_update, make_context, "rp:draft")                       # no key, nothing waits
    assert query.answers[0]["text"] == "Для черновиков нужны ключ Claude и комментарии без ответа"


async def test_the_scan_button_says_what_it_found(make_update, make_context, config, db, monkeypatch):
    async def poll(config, db, *, deep=False):
        assert deep
        return {"youtube": 3}

    monkeypatch.setattr(replies, "poll", poll)
    query = await press(make_update, make_context, "rp:scan")
    assert len(query.answers) == 1 and query.answers[0]["text"] == "🔎 Собираю — до пары минут"
    assert "Нашёл старых без ответа: YouTube — 3." in query.edits[-1]
    assert "scripts/unanswered_history.py" in query.edits[-1]


async def test_a_long_list_fits_one_message_and_pages_on(make_update, make_context, config, db):
    for n in range(40):
        await db.add_awaiting("youtube", f"t{n:02}", utcnow() - timedelta(hours=60 - n), author="A" * 32,
                              text="слово " * 40, context="Т" * 60, link=f"https://www.youtube.com/watch?v=v&lc=t{n:02}")
    first = await ui.replies_screen(db, config)
    shown = first.text.count("lc=t")
    assert len(first.text) <= notifier.SAFE_LIMIT and 0 < shown < ui.REPLIES_SHOWN
    assert f"…и ещё {40 - shown}" in first.text and buttons(first.keyboard)[f"rp:o:{shown}"] == "Следующие →"

    query = await press(make_update, make_context, f"rp:o:{shown}")
    assert "lc=t00" not in query.edits[-1] and f"lc=t{shown:02}" in query.edits[-1]
    second = await ui.replies_screen(db, config, shown)
    assert buttons(second.keyboard)["rp"] == "← К первым"


def test_the_home_offers_the_screen_when_a_network_is_there(config):
    assert monitors.reply_networks(config) == ["telegram", "youtube"]
    bare = dataclasses.replace(config, telegram_channel_id=None, youtube_api_key=None)
    assert monitors.reply_networks(bare) == []
    assert not monitors.BY_ID[replies.MONITOR_ID].requires(bare)


@pytest.mark.parametrize("mode", ["answer", "all", "expiry"])
async def test_closed_identity_only_in_live_backup_and_restore(db, tmp_path, mode):
    now = utcnow()
    marker = "private-sample-value"
    await db.add_awaiting("youtube", "id", now - timedelta(days=2), thread_id=marker,
                          author=marker, text=marker, link=marker, context=marker, reminded=True)
    await replies.remember_voice(db, [(marker, marker)])
    if mode == "answer":
        await db.resolve_awaiting("youtube", "id")
    elif mode == "all":
        await db.resolve_all_awaiting(100)
    else:
        await db.prune(now + timedelta(days=100))
    await db.add_awaiting("youtube", "still-open", now, text="pending")
    backup = tmp_path / "export.db"
    await db.snapshot_without_secrets(str(backup))
    assert marker.encode() not in backup.read_bytes()
    restored = type(db)(str(tmp_path / "restored.db"))
    await restored.init()
    await restored.restore_from(str(backup))
    assert await replies.voice(db) and not await replies.voice(restored)
    for path in (db._db_path, backup, restored._db_path):
        with closing(sqlite3.connect(path)) as conn, conn:
            row = conn.execute("SELECT author, text, thread_id, link, context, reminded_at, seen_at, "
                               "created_at = resolved_at FROM awaiting_replies WHERE item_id = 'id'").fetchone()
            assert row == ("", "", "", "", "", None, None, 1)
            assert conn.execute("SELECT text FROM awaiting_replies WHERE status = 'waiting'").fetchone() == ("pending",)
    assert not await restored.add_awaiting("youtube", "id", now)


async def test_old_marks_scrubbed_on_upgrade_and_restore(db, tmp_path):
    old = type(db)(str(tmp_path / "old.db"))
    await old.init()
    await old.add_awaiting("github", "fixed", utcnow(), thread_id="old-thread", context="old-context")
    await replies.remember_voice(old, [("old-comment", "old-reply")])
    with closing(sqlite3.connect(old._db_path)) as conn, conn:
        conn.execute("UPDATE awaiting_replies SET status='answered', resolved_at=CURRENT_TIMESTAMP")
    await db.restore_from(old._db_path)
    assert not await replies.voice(db)
    await old.init()
    for store in (db, old):
        with closing(sqlite3.connect(store._db_path)) as conn, conn:
            assert conn.execute("SELECT context, thread_id FROM awaiting_replies").fetchone() == ("", "")


async def test_examples_can_be_erased_and_collection_paused(db, make_update, make_context, tmp_path):
    await replies.remember_voice(db, [("question", "answer")])
    query = await press(make_update, make_context, "rp:voice")
    assert "rp:voice:off" in buttons(query.markups[-1]) and await replies.voice(db)
    query = await press(make_update, make_context, "rp:voice:off")
    assert "rp:voice:on" in buttons(query.markups[-1])
    await replies.remember_voice(db, [("question", "answer")])
    assert not await replies.voice(db)
    backup = str(tmp_path / "pause.db")
    await db.snapshot_without_secrets(backup)
    restored = type(db)(str(tmp_path / "restored.db"))
    await restored.init()
    await restored.restore_from(backup)
    await replies.remember_voice(restored, [("q", "a")])
    assert not await replies.voice(restored)
    await press(make_update, make_context, "rp:voice:on")
    await replies.remember_voice(db, [("q", "a")])
    assert await replies.voice(db) == [{"comment": "q", "reply": "a"}]


async def test_restore_can_pause_examples_between_read_and_write(db, tmp_path, monkeypatch):
    paused = type(db)(str(tmp_path / "paused.db"))
    await paused.init()
    await replies.set_voice_enabled(paused, False)
    assert await db.get_setting(replies.VOICE_KEY) is None
    run = db._run

    async def restore_then_write(sql, params=()):
        # Finish the restore after the poll read the preference, before its upsert.
        await db.restore_from(paused._db_path)
        return await run(sql, params)

    with monkeypatch.context() as patch:
        patch.setattr(db, "_run", restore_then_write)
        await replies.remember_voice(db, [("question", "answer")])
    assert await db.get_setting(replies.VOICE_KEY) == replies.VOICE_OFF
    assert await replies.voice(db) == []
    await replies.set_voice_enabled(db, True)
    await replies.remember_voice(db, [("new", "allowed")])
    assert await replies.voice(db) == [{"comment": "new", "reply": "allowed"}]


async def test_restoring_pause_after_live_reply_survives_restart_and_chat_backup(db, tmp_path):
    paused = type(db)(str(tmp_path / "paused-owner.db"))
    await paused.init()
    await replies.set_voice_enabled(paused, False)
    await replies.remember_voice(db, [("live question", "live reply")])
    await db.restore_from(paused._db_path)
    await db.init()
    await replies.remember_voice(db, [("another question", "another reply")])
    assert not await replies.voice(db)
    backup = str(tmp_path / "export.db")
    await db.snapshot_without_secrets(backup)
    with closing(sqlite3.connect(backup)) as conn, conn:
        assert conn.execute("SELECT value FROM settings WHERE key = ?", (replies.VOICE_KEY,)).fetchone() == ("off",)
    await replies.set_voice_enabled(db, True)
    await replies.remember_voice(db, [("new", "allowed")])
    assert await replies.voice(db) == [{"comment": "new", "reply": "allowed"}]


async def test_late_reminder_only_marks_the_still_waiting_comment(db):
    for item in ("closed", "waiting"):
        await db.add_awaiting("youtube", item, utcnow() - timedelta(hours=9), text="sample")
    selected = await db.awaiting()
    await db.resolve_awaiting("youtube", "closed")
    await db.mark_reminded([r["id"] for r in selected])
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        assert dict(conn.execute("SELECT item_id, reminded_at IS NOT NULL FROM awaiting_replies")) == {
            "closed": 0, "waiting": 1,
        }


async def test_pause_is_independent_of_the_sample_row_and_imports_old_copies(db, tmp_path):
    old = type(db)(str(tmp_path / "legacy.db"))
    await old.init()
    # 1.33.0 has just the marker at the samples key.
    await old.set_setting(replies.VOICE_KEY, replies.VOICE_OFF)
    await db.restore_from(old._db_path)
    assert await replies.voice_paused(db)
    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (replies.VOICE_KEY,))
    await db.save_reply_examples('[{"comment":"not allowed","reply":"blocked"}]')
    assert await db.get_setting(replies.VOICE_KEY) is None
    assert await replies.voice_paused(db)
    await db.init()
    assert await db.get_setting(replies.VOICE_KEY) == replies.VOICE_OFF
    await replies.set_voice_enabled(db, True)
    assert not await replies.voice_paused(db)
    await replies.remember_voice(db, [("safe", "new")])
    assert await replies.voice(db) == [{"comment": "safe", "reply": "new"}]


async def test_active_backup_cannot_resume_a_live_pause(db, tmp_path):
    other = type(db)(str(tmp_path / "active.db"))
    await other.init()
    await replies.remember_voice(other, [("old", "reply")])
    await replies.set_voice_enabled(db, False)
    await db.restore_from(other._db_path)
    await db.init()
    assert await replies.voice_paused(db)
    assert not await replies.voice(db)


async def test_resume_in_1330_survives_reupgrade_without_resetting_the_new_examples(db):
    await replies.set_voice_enabled(db, False)
    # 1.33.0's explicit Resume on the same volume, then an ordinary answer.
    await db.set_setting(replies.VOICE_KEY, "[]")
    await db.set_setting(replies.VOICE_KEY, '[{"comment":"later","reply":"answer"}]')
    await db.init()
    assert not await replies.voice_paused(db)
    assert await replies.voice(db) == [{"comment": "later", "reply": "answer"}]
