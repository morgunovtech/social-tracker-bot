"""Comments waiting for the owner's answer, in every network, one reminder a day.

The owner wants to answer every comment that comes in — a reply, a reaction,
an emoji — and forgets some. This monitor keeps the list: a comment from
someone else is recorded when it arrives (Telegram) or when the hourly poll
sees it (YouTube, Instagram, GitHub), and it leaves the list when the owner
answers it. Once a day, with the daily run, the comments that have waited
longer than OVERDUE come in one 🟠 message — never a message per comment.

What counts as an answer, network by network:
- Telegram, the channel's discussion group (the bot an admin there): a reply
  to the comment or a reaction on it, by the owner, the channel's own voice,
  an anonymous admin or another admin of the group.
- YouTube: a reply in the comment's thread from the channel. A ♥ or a like
  is not in the API (an API key sees no ratings): those are marked by hand.
- Instagram: a reply from the account. Likes are not in the API either.
- GitHub (issues and pull requests; discussions with GITHUB_TOKEN): a
  comment, a review or a reaction from the owner; a closed one leaves too.

The poll takes only comments written after the monitor first ran (SINCE_KEY):
the past is the «🔎 Собрать прошлые» button's (poll with deep=True), and the
past of Telegram — which the Bot API never gives — scripts/unanswered_history.py's.

Drafts in the owner's voice come from bot/drafts.py, on a press; the bot
never posts an answer itself.
"""

from __future__ import annotations

import asyncio
import dataclasses
import html
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import aiohttp
from aiogram import Bot
from aiogram.types import Message, MessageReactionUpdated
from botkit.text import esc

from bot import callbacks, classifier, drafts, monitors, noise, notifier
from bot.config import Config
from bot.db import REPLY_PAUSE, REPLY_VOICE, VOICE_OFF, Database, parse_utc, utc_stamp, utcnow
from bot.i18n import plural, t
from bot.monitors import comments
from bot.notifier import Priority
from bot.platforms import github
from bot.platforms import instagram as ig

logger = logging.getLogger(__name__)

MONITOR_ID = "replies"
# A comment waiting this long is in the next daily reminder.
OVERDUE = timedelta(hours=8)
POLL_INTERVAL = timedelta(hours=1)
# When the monitor first ran: the regular poll takes nothing older.
SINCE_KEY = "replies_since"
# Per network: the last poll's error code ('' — read fine) and when.
STATE_KEY = "replies_state"
# The owner's own answers, comment and reply: the drafts' examples of his voice.
VOICE_KEY = REPLY_VOICE
VOICE_KEEP = 40
# Instagram: comments_count per post at the last poll; a post whose count did not move is not re-read.
IG_COUNTS_KEY = "replies_ig_counts"
# Instagram: reads in a row of a post no longer in the account's list that Graph answered
# «no such object» — a deleted post; an outage or a rate limit does not count.
IG_FAILED_KEY = "replies_ig_failed"
IG_GONE_AFTER = 24   # a day of hourly reads: its waiting comments are given up on as gone
# Instagram: where a post's comments read stopped at the page cap, and its count when the read
# began; the next poll goes on from there, and the count is kept once the read reaches the end.
IG_CURSORS_KEY = "replies_ig_cursors"
# GitHub: when each issue with reactions was last checked for the owner's: the oldest checks go first.
GH_CHECKED_KEY = "replies_gh_checked"

TEXT_LEN = 1000      # a comment as stored
SAMPLE_LEN = 400     # a comment or a reply kept as an example of the voice
CONTEXT_LEN = 200    # the post, video or repository it is under
EXCERPT_LEN = 140    # a comment in a list
REMIND_SHOWN = 10    # comments named in the daily reminder; the rest are «и ещё N»

TELEGRAM, YOUTUBE, INSTAGRAM, GITHUB = "telegram", "youtube", "instagram", "github"
LABELS = {TELEGRAM: "Telegram", YOUTUBE: "YouTube", INSTAGRAM: "Instagram", GITHUB: "GitHub"}
# Why a network could not be read.
FAILED, NO_ACCESS, NO_TOKEN = "failed", "access", "token"
# What became of a comment that stopped waiting.
ANSWERED, GONE = "answered", "gone"

# A comment without text keeps its kind instead, as ⟦photo⟧: drawn with the label of comments.MEDIA_LABELS.
_MEDIA_OPEN, _MEDIA_CLOSE = "⟦", "⟧"

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
_TIMEOUT = aiohttp.ClientTimeout(total=20)
# The scan of the past reads this much at most: threads in pages of 100, posts, issues in pages of 100.
YT_DEEP_PAGES = 20
IG_DEEP_MEDIA_PAGES = 10
IG_COMMENT_PAGES = 4
IG_DEEP_COMMENT_PAGES = 20
# GitHub search pages of 100 (issues) or 50 (discussions): search has a limit of its own, 10 a minute without a token.
GH_POLL_PAGES = 5
GH_DEEP_PAGES = 10
# GitHub reactions are one REST call per issue (60 an hour without a token): at most this many a poll.
GH_REACTION_CHECKS = 15
# YouTube: pages of 100 replies read in a thread before it is left for the next poll.
YT_REPLY_PAGES = 5

# The hourly poll and the scan of the past never run side by side: each reads the
# stored rows, then the network, and resolves what the network no longer lists.
_poll_lock = asyncio.Lock()
# The examples of the voice, and the state of the networks (the poll and Telegram's
# updates both write it): read, changed and written whole, one writer at a time.
_voice_lock = asyncio.Lock()
_state_lock = asyncio.Lock()


# ── What a source saw ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class Found:
    """A comment nobody of the owner's has answered yet, as a source saw it."""

    item_id: str
    created_at: datetime
    author: str = ""
    text: str = ""
    context: str = ""
    link: str = ""
    thread_id: str = ""
    past: bool = False   # read on by the hourly poll for the scan of the past: taken at any age, shown at once


@dataclass
class Seen:
    """One read of a source: the comments still waiting, the ones that stopped
    (item id → ANSWERED or GONE, with the owner's reply when there is one),
    and pairs of the owner's answers seen along the way (the scan only);
    settings: the source's checkpoints, written once the read is stored."""

    waiting: list[Found] = field(default_factory=list)
    resolved: dict[str, tuple[str, str]] = field(default_factory=dict)
    voice: list[tuple[str, str]] = field(default_factory=list)
    settings: dict[str, str] = field(default_factory=dict)


class SourceError(Exception):
    """A network could not be read; code is FAILED, NO_ACCESS or NO_TOKEN."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _flat(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _when(raw: str) -> datetime:
    return parse_utc(raw.replace("Z", "+00:00"))


async def _json_setting(db: Database, key: str) -> dict:
    try:
        found = json.loads(await db.get_setting(key) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


# ── The owner's voice ───────────────────────────────────────────────────────

async def set_voice_enabled(db: Database, enabled: bool) -> None:
    # Replace the examples and their collection preference atomically. A poll
    # already in flight must see the pause before appending another pair.
    async with _voice_lock:
        await db.set_reply_saving(enabled)


async def voice_paused(db: Database) -> bool:
    return await db.get_setting(REPLY_PAUSE) == VOICE_OFF


async def voice(db: Database) -> list[dict]:
    """The owner's answers kept as examples, oldest first: {"comment", "reply"}."""
    try:
        samples = json.loads(await db.get_setting(VOICE_KEY) or "[]")
    except ValueError:
        return []
    return [s for s in samples if isinstance(s, dict) and s.get("reply")] if isinstance(samples, list) else []


async def remember_voice(db: Database, pairs: list[tuple[str, str]]) -> None:
    """Keep the owner's answers (the comment and his reply), newest last, VOICE_KEEP at most."""
    async with _voice_lock:
        if await voice_paused(db):
            return
        samples = await voice(db)
        for comment, reply in pairs:
            reply = _flat(reply, SAMPLE_LEN)
            if not reply:
                continue
            samples = [s for s in samples if s["reply"] != reply]
            samples.append({"comment": _flat(comment, SAMPLE_LEN), "reply": reply})
        await db.save_reply_examples(json.dumps(samples[-VOICE_KEEP:], ensure_ascii=False))


# ── Telegram: the discussion group, as it happens ───────────────────────────

def _tg_id(chat_id: int, message_id: int) -> str:
    return f"{chat_id}:{message_id}"


def media_text(media: str) -> str:
    return f"{_MEDIA_OPEN}{media}{_MEDIA_CLOSE}"


def shown_text(row: dict) -> str:
    """A stored comment as the owner reads it: a picture without words is «📷 фото»."""
    text = row["text"]
    if text.startswith(_MEDIA_OPEN) and text.endswith(_MEDIA_CLOSE):
        kind = text[1:-1]
        return t(comments.MEDIA_LABELS.get(kind, kind))
    return text


async def _ours(bot: Bot, config: Config, watch: comments.Watch, user, sender_chat) -> bool:
    """Is this the owner's side speaking: the owner, the channel, an anonymous admin or an admin of the group?"""
    if sender_chat is not None:
        return sender_chat.id in (watch.group_id, watch.channel_id)
    if user is None:
        return False
    return user.id == config.admin_chat_id or user.id in await comments.admin_ids(bot, watch)


async def _group_seen(db: Database, config: Config, watch: comments.Watch) -> None:
    """The group's updates reach the bot: Telegram's line of the state says so,
    with the connection the group was looked up for (once a run and connection) —
    until then the status cannot tell «all answered» from «not seeing the group»."""
    source = watch.group_source
    if source and watch.replies_seen != source:
        watch.replies_seen = source
        await _set_state(db, TELEGRAM, "", source=source)


async def on_group_message(bot: Bot, config: Config, db: Database, watch: comments.Watch, message: Message) -> None:
    """A new message in the discussion group: someone's comment starts
    waiting; the owner's reply to one ends its wait (and is kept as an
    example of his voice)."""
    if not await monitors.is_on(db, config, MONITOR_ID):
        return
    group = await comments.group_id(bot, config, watch)
    if group is None or message.chat.id != group:
        return
    await _group_seen(db, config, watch)
    if message.is_automatic_forward:
        return
    parent = message.reply_to_message
    if await _ours(bot, config, watch, message.from_user, message.sender_chat):
        if parent is None or parent.is_automatic_forward:
            return
        # Updates are handled side by side: the reply may come before the comment is written down.
        row = await db.resolve_awaiting(TELEGRAM, _tg_id(group, parent.message_id), mark_unseen=True)
        await noise.answered(db, row)
        reply = message.text or message.caption or ""
        if row is not None:
            comment = row["text"]
        elif await _ours(bot, config, watch, parent.from_user, parent.sender_chat):
            comment = ""
        else:
            comment = parent.text or parent.caption or ""
        if reply and comment and not comment.startswith(_MEDIA_OPEN):
            await remember_voice(db, [(comment, reply)])
        return
    comment = comments.extract(message, watch.channel_id)
    if comment is None:
        return
    context = (parent.text or parent.caption or "") if parent is not None and parent.is_automatic_forward else ""
    await db.add_awaiting(
        TELEGRAM, _tg_id(group, message.message_id), message.date or utcnow(),
        author=comment.user_name, text=comment.text[:TEXT_LEN] or media_text(comment.media),
        context=_flat(context, CONTEXT_LEN), link=comments.message_link(group, message.message_id, watch.group_username),
    )


async def on_reaction(
    bot: Bot, config: Config, db: Database, watch: comments.Watch, reaction: MessageReactionUpdated,
) -> None:
    """A reaction in the discussion group: the owner's side reacting to a comment ends its wait."""
    if not reaction.new_reaction or not await monitors.is_on(db, config, MONITOR_ID):
        return
    group = await comments.group_id(bot, config, watch)
    if group is None or reaction.chat.id != group:
        return
    await _group_seen(db, config, watch)
    if await _ours(bot, config, watch, reaction.user, reaction.actor_chat):
        await noise.answered(db, await db.resolve_awaiting(TELEGRAM, _tg_id(group, reaction.message_id), mark_unseen=True))


# ── YouTube ─────────────────────────────────────────────────────────────────

async def _yt(session: aiohttp.ClientSession, method: str, params: dict) -> dict:
    async with session.get(f"{YOUTUBE_API}/{method}", params=params, timeout=_TIMEOUT) as resp:
        if resp.status == 200:
            return await resp.json(content_type=None)
        logger.warning("YouTube %s: HTTP %d", method, resp.status)
        raise SourceError(NO_ACCESS if resp.status in (401, 403) else FAILED)


def _yt_author(snippet: dict) -> str:
    return (snippet.get("authorChannelId") or {}).get("value", "")


async def _yt_channel_replies(session: aiohttp.ClientSession, key: str, thread: str, channel: str) -> tuple[list[dict], bool]:
    """The channel's replies in a thread, page by page until one is found;
    and whether every page was read (False: stopped at YT_REPLY_PAGES)."""
    params = {"part": "snippet", "parentId": thread, "maxResults": 100, "textFormat": "plainText", "key": key}
    for _ in range(YT_REPLY_PAGES):
        data = await _yt(session, "comments", params)
        mine = [r["snippet"] for r in data.get("items", []) if _yt_author(r["snippet"]) == channel]
        if mine or not data.get("nextPageToken"):
            return mine, True
        params = {**params, "pageToken": data["nextPageToken"]}
    return [], False


async def youtube(session: aiohttp.ClientSession, config: Config, db: Database, deep: bool) -> Seen:
    """The channel's comment threads, newest first (one page an hour, every
    page for the scan), and the threads still waiting that were not among them.
    A thread is answered once the channel replied in it."""
    key, channel = config.youtube_api_key, config.youtube_channel_id
    base = {"part": "snippet,replies", "textFormat": "plainText", "key": key}
    threads: list[dict] = []
    page = None
    for _ in range(YT_DEEP_PAGES if deep else 1):
        params = {**base, "allThreadsRelatedToChannelId": channel, "maxResults": 100, "order": "time"}
        if page:
            params["pageToken"] = page
        data = await _yt(session, "commentThreads", params)
        threads += data.get("items", [])
        page = data.get("nextPageToken")
        if not page:
            break
    seen = Seen()
    listed = {thread["id"] for thread in threads}
    missing = sorted({row["item_id"] for row in await db.awaiting(YOUTUBE)} - listed)
    for start in range(0, len(missing), 50):
        chunk = missing[start:start + 50]
        # By id: maxResults is not allowed with id (YouTube answers 400).
        items = (await _yt(session, "commentThreads", {**base, "id": ",".join(chunk)})).get("items", [])
        threads += items
        back = {thread["id"] for thread in items}
        seen.resolved.update({tid: (GONE, "") for tid in chunk if tid not in back})   # deleted or held back
    for thread in threads:
        snippet = thread["snippet"]
        top = snippet["topLevelComment"]["snippet"]
        if _yt_author(top) == channel:
            continue
        replies = [r["snippet"] for r in (thread.get("replies") or {}).get("comments", [])]
        mine = [r for r in replies if _yt_author(r) == channel]
        if not mine and snippet.get("totalReplyCount", 0) > len(replies):
            mine, whole = await _yt_channel_replies(session, key, thread["id"], channel)
            if not mine and not whole:
                continue      # too many replies to read in one poll: neither waiting nor answered — next time
        if mine:
            reply = min(mine, key=lambda r: r.get("publishedAt", ""))
            seen.resolved[thread["id"]] = (ANSWERED, reply.get("textDisplay", ""))
            if deep:
                seen.voice.append((top.get("textDisplay", ""), reply.get("textDisplay", "")))
            continue
        video = snippet.get("videoId", "")
        seen.waiting.append(Found(
            item_id=thread["id"], created_at=_when(top["publishedAt"]), author=top.get("authorDisplayName", ""),
            text=top.get("textDisplay", "")[:TEXT_LEN], thread_id=video,
            link=f"https://www.youtube.com/watch?v={video}&lc={thread['id']}" if video else "",
        ))
    # The titles of the videos the new ones are under: one call for fifty videos.
    known = await db.awaiting_known(YOUTUBE, [f.item_id for f in seen.waiting])
    videos = sorted({f.thread_id for f in seen.waiting if f.item_id not in known and f.thread_id})
    titles: dict[str, str] = {}
    for start in range(0, len(videos), 50):
        data = await _yt(session, "videos", {"part": "snippet", "id": ",".join(videos[start:start + 50]), "key": key})
        titles |= {v["id"]: v["snippet"].get("title", "") for v in data.get("items", [])}
    seen.waiting = [dataclasses.replace(f, context=_flat(titles.get(f.thread_id, ""), CONTEXT_LEN)) for f in seen.waiting]
    return seen


# ── Instagram ───────────────────────────────────────────────────────────────

async def _ig(session: aiohttp.ClientSession, path: str, params: dict) -> dict:
    try:
        data = await ig._get(session, path, params)
    except ig.InstagramAuthError as e:
        raise SourceError(NO_ACCESS) from e
    if data is None:
        raise SourceError(FAILED)
    return data


async def _ig_pages(
    session: aiohttp.ClientSession, path: str, params: dict, pages: int,
) -> tuple[list[dict], bool, str]:
    """Up to `pages` pages of a Graph list: the items, True when it ended
    before the cap, and the cursor to go on from when it did not."""
    items: list[dict] = []
    for _ in range(pages):
        data = await _ig(session, path, params)
        items += data.get("data", [])
        after = (data.get("paging") or {}).get("cursors", {}).get("after")
        if not after or not (data.get("paging") or {}).get("next"):
            return items, True, ""
        params = {**params, "after": after}
    return items, False, params["after"]


async def _ig_missing(session: aiohttp.ClientSession, media_id: str, token: str) -> bool:
    """Does Graph say this post does not exist (code 100)? An outage, a rate
    limit or no answer is not evidence: False."""
    try:
        async with session.get(f"{ig._GRAPH_URL}/{media_id}", params={"fields": "id", "access_token": token},
                               timeout=_TIMEOUT) as resp:
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return False
    error = data.get("error") if isinstance(data, dict) else None
    return resp.status in (400, 404) and isinstance(error, dict) and error.get("code") == 100


async def instagram(session: aiohttp.ClientSession, config: Config, db: Database, deep: bool) -> Seen:
    """The account's posts (the latest 25 an hour, all of them for the scan);
    the comments of a post whose count moved or that has comments waiting.
    Needs the token's instagram_manage_comments permission."""
    token = await ig.get_active_token(db, config)
    if not token:
        raise SourceError(NO_TOKEN)
    try:
        user_id = await ig.get_account_id(db, config, session, token)
    except ig.InstagramAuthError as e:
        raise SourceError(NO_ACCESS) from e
    if not user_id:
        raise SourceError(FAILED)
    me = (config.instagram_username or "").lower()
    fields = {"fields": "id,caption,permalink,timestamp,comments_count", "access_token": token}
    media, _, _ = await _ig_pages(session, f"{user_id}/media", {**fields, "limit": 50 if deep else 25},
                                  IG_DEEP_MEDIA_PAGES if deep else 1)
    by_id = {m["id"]: m for m in media}
    counts = await _json_setting(db, IG_COUNTS_KEY)
    failed = await _json_setting(db, IG_FAILED_KEY)
    cursors = await _json_setting(db, IG_CURSORS_KEY)
    waiting = await db.awaiting(INSTAGRAM)
    to_read = {m["id"] for m in media if m.get("comments_count") and (deep or counts.get(m["id"]) != m["comments_count"])}
    to_read |= {row["thread_id"] for row in waiting if row["thread_id"]}
    to_read |= {media_id for media_id, at in cursors.items() if isinstance(at, dict)}
    seen = Seen()
    for media_id in sorted(to_read):
        post = by_id.get(media_id, {})
        # A read that stopped at the page cap goes on where it stopped (the scan starts over);
        # one the scan of the past began keeps the scan's rules: old comments too, shown at once.
        resume = cursors.get(media_id) if not deep and isinstance(cursors.get(media_id), dict) else None
        past = bool(resume and resume.get("deep"))
        params = {"fields": "id,text,timestamp,username,replies{id,text,timestamp,username}", "limit": 50,
                  "access_token": token}
        if resume and resume.get("after"):
            params["after"] = str(resume["after"])
        try:
            listed, complete, after = await _ig_pages(
                session, f"{media_id}/comments", params, IG_DEEP_COMMENT_PAGES if deep else IG_COMMENT_PAGES)
        except SourceError as e:
            # One post that cannot be read does not stop the others. A post still in the account's
            # list is read again in an hour; one gone from it that Graph says does not exist, a day
            # in a row — gone. An outage or a rate limit is only tried again.
            if e.code != FAILED:
                raise
            if resume:   # an outage or a cursor Graph no longer takes: the post stays, its next read starts over
                cursors[media_id] = {**resume, "after": ""}
            if media_id not in by_id and await _ig_missing(session, media_id, token):
                failed[media_id] = int(failed.get(media_id, 0)) + 1
                if failed[media_id] >= IG_GONE_AFTER:
                    seen.resolved |= {row["item_id"]: (GONE, "") for row in waiting if row["thread_id"] == media_id}
                    del failed[media_id]
                    cursors.pop(media_id, None)
            continue
        failed.pop(media_id, None)
        ids = set()
        for item in listed:
            ids.add(item["id"])
            if str(item.get("username", "")).lower() == me:
                continue
            mine = [r for r in (item.get("replies") or {}).get("data", []) if str(r.get("username", "")).lower() == me]
            if mine:
                reply = min(mine, key=lambda r: r.get("timestamp", ""))
                seen.resolved[item["id"]] = (ANSWERED, reply.get("text", ""))
                if deep or past:
                    seen.voice.append((item.get("text", ""), reply.get("text", "")))
                continue
            seen.waiting.append(Found(
                item_id=item["id"], created_at=_when(item["timestamp"]), author=f"@{item.get('username', '')}",
                text=item.get("text", "")[:TEXT_LEN], thread_id=media_id,
                context=_flat(post.get("caption", ""), CONTEXT_LEN), link=post.get("permalink", ""), past=past,
            ))
        # The count the read began with: kept once the read reached the end, so a post whose
        # count does not move is not read again; a new comment moves it and starts a new read.
        began = resume.get("count") if resume else by_id.get(media_id, {}).get("comments_count")
        if not complete:
            cursors[media_id] = {"after": after, "count": began, "deep": deep or past}
            continue
        cursors.pop(media_id, None)
        if "after" not in params:   # a whole list, from its first page: a waiting comment not in it is gone
            seen.resolved |= {row["item_id"]: (GONE, "") for row in waiting
                              if row["thread_id"] == media_id and row["item_id"] not in ids}
        if began is not None:
            counts[media_id] = began
    # Written after the comments are: a read that fails to store them is not marked as done.
    seen.settings = {IG_COUNTS_KEY: json.dumps(counts), IG_FAILED_KEY: json.dumps(failed),
                     IG_CURSORS_KEY: json.dumps(cursors)}
    # A waiting comment on a post that is no longer in the list keeps its stored caption and link.
    stored = {row["item_id"]: row for row in waiting}
    seen.waiting = [dataclasses.replace(f, context=f.context or stored[f.item_id]["context"],
                                        link=f.link or stored[f.item_id]["link"]) if f.item_id in stored else f
                    for f in seen.waiting]
    return seen


# ── GitHub ──────────────────────────────────────────────────────────────────

async def _graphql(session: aiohttp.ClientSession, config: Config, query: str, **variables) -> dict:
    headers = {"Authorization": f"Bearer {config.github_token}", "User-Agent": "social-tracker-bot"}
    async with session.post(f"{github.API}/graphql", json={"query": query, "variables": variables},
                            headers=headers, timeout=_TIMEOUT) as resp:
        if resp.status != 200:
            logger.warning("GitHub discussions: HTTP %d", resp.status)
            raise SourceError(FAILED)
        data = await resp.json(content_type=None)
    return data if isinstance(data, dict) else {}


async def _discussions(session: aiohttp.ClientSession, config: Config, login: str, deep: bool) -> tuple[list[Found], bool]:
    """Discussions on the owner's repositories he has not commented on,
    and whether the list is whole; GraphQL only, so with GITHUB_TOKEN only."""
    query = ("query($q:String!,$after:String){search(query:$q,type:DISCUSSION,first:50,after:$after){"
             "pageInfo{hasNextPage endCursor} nodes{... on Discussion{"
             "id url title body createdAt author{login} repository{nameWithOwner}}}}}")
    search = f"user:{login} -author:{login} -commenter:{login}"
    found: list[Found] = []
    after = None
    for _ in range(GH_DEEP_PAGES if deep else GH_POLL_PAGES):
        data = await _graphql(session, config, query, q=search, after=after)
        # GraphQL answers 200 to a rate limit too: an error or no list is a failed read, not an empty one.
        result = (data.get("data") or {}).get("search")
        if not isinstance(result, dict) or not isinstance(result.get("nodes"), list) or data.get("errors"):
            logger.warning("GitHub discussions: no list in the answer")
            raise SourceError(FAILED)
        found += [
            Found(item_id=node["id"], created_at=_when(node["createdAt"]), author=(node.get("author") or {}).get("login", ""),
                  text=_flat(f"{node.get('title', '')}\n{node.get('body', '')}", TEXT_LEN),
                  context=node["repository"]["nameWithOwner"], link=node["url"])
            for node in result["nodes"] if isinstance(node, dict) and node.get("id")
        ]
        page = result.get("pageInfo") or {}
        if not page.get("hasNextPage") or not page.get("endCursor"):
            return found, True
        after = page["endCursor"]
    return found, False


async def _in_list(session: aiohttp.ClientSession, config: Config, path: str, login: str, **params) -> bool | None:
    """Whether the owner is among the authors of a list (reactions, comments, reviews); None: GitHub did not say."""
    data = await github.api(session, config, path, per_page=100, **params)
    if not isinstance(data, list):
        return None
    return any(str((r.get("user") or {}).get("login", "")).lower() == login.lower() for r in data)


async def _reacted(session: aiohttp.ClientSession, config: Config, repo: str, number: int, login: str) -> bool | None:
    return await _in_list(session, config, f"/repos/{repo}/issues/{number}/reactions", login)


async def _took_part(session: aiohttp.ClientSession, config: Config, repo: str, number: str, pull: bool,
                     since: str, login: str) -> bool | None:
    """Whether the owner answered an item somebody else then closed: a comment after the reminder, a reaction, a review."""
    item = f"/repos/{repo}/issues/{number}"
    asked = [_in_list(session, config, f"{item}/comments", login, since=since.replace(" ", "T") + "Z"),
             _in_list(session, config, f"{item}/reactions", login)]
    if pull:
        asked.append(_in_list(session, config, f"/repos/{repo}/pulls/{number}/reviews", login))
    said = await asyncio.gather(*asked)
    return True if True in said else None if None in said else False


async def _left(session: aiohttp.ClientSession, config: Config, row: dict, login: str) -> str | None:
    """Why an item left the unanswered: ANSWERED by the owner, or GONE — closed by somebody else or deleted.
    None: GitHub did not say; the item stays until the next poll.
    Asked only about one a reminder named: the answer says whether the reminder was of use (bot/noise.py)."""
    if not row["reminded_at"]:
        return ANSWERED
    if "#" not in row["item_id"]:
        # A discussion: the search leaves out only those he commented on, closed ones stay in it.
        data = await _graphql(session, config, "query($id:ID!){node(id:$id){id}}", id=row["item_id"])
        if (data.get("data") or {}).get("node"):
            return ANSWERED
        # A rate limit comes with HTTP 200 and no node too.
        errors = data.get("errors") or []
        return GONE if "data" in data and all(e.get("type") in ("NOT_FOUND", "FORBIDDEN") for e in errors) else None
    repo, number = row["item_id"].rsplit("#", 1)
    issue = await github.api(session, config, f"/repos/{repo}/issues/{number}", missing=False)
    if not isinstance(issue, dict):
        return GONE if issue is False else None
    closed_by = str((issue.get("closed_by") or {}).get("login", "")).lower()
    if issue.get("state") == "open" or closed_by == login.lower():
        return ANSWERED
    # Closed by somebody else within the hour the owner may have answered in.
    part = await _took_part(session, config, repo, number, "pull_request" in issue, row["reminded_at"], login)
    return None if part is None else ANSWERED if part else GONE


def _gh_id(item: dict) -> str:
    return f"{item['repository_url'].split('/repos/', 1)[-1]}#{item['number']}"


async def github_items(session: aiohttp.ClientSession, config: Config, db: Database, deep: bool) -> Seen:
    """Open issues and pull requests on the owner's repositories that he
    neither wrote, commented on, reviewed nor reacted to; bots' are left out.
    Up to GH_POLL_PAGES searches an hour (search has its own limit)."""
    login = config.github_username or ""
    query = f"user:{login} is:open archived:false -author:{login} -commenter:{login} -reviewed-by:{login}"
    items: list[dict] = []
    complete, timed_out = False, False
    for page in range(1, (GH_DEEP_PAGES if deep else GH_POLL_PAGES) + 1):
        data = await github.api(session, config, "/search/issues", q=query, per_page=100, sort="created",
                                order="desc", page=page)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise SourceError(FAILED)
        items += data["items"]
        # A search that ran out of time answers 200 with incomplete_results: what it found is new
        # to the list, what it left out says nothing.
        timed_out = timed_out or bool(data.get("incomplete_results"))
        if len(items) >= data.get("total_count", 0) or not data["items"]:
            complete = not timed_out
            break
    items = [item for item in items if (item.get("user") or {}).get("type") != "Bot"]
    # Search cannot filter by reactions: one call per issue, GH_REACTION_CHECKS a poll, the
    # longest unchecked first, so every waiting issue gets its turn. Answered ones are not checked.
    waiting = await db.awaiting(GITHUB)
    open_ids = {row["item_id"] for row in waiting}
    known = await db.awaiting_known(GITHUB, [_gh_id(item) for item in items])
    reacted = [_gh_id(item) for item in items if (item.get("reactions") or {}).get("total_count")
               and (_gh_id(item) in open_ids or _gh_id(item) not in known)]
    checked = await _json_setting(db, GH_CHECKED_KEY)
    turn = set(sorted(reacted, key=lambda item_id: str(checked.get(item_id, "")))[:GH_REACTION_CHECKS])
    now = utc_stamp(utcnow())
    seen = Seen()
    for item in items:
        repo, item_id = item["repository_url"].split("/repos/", 1)[-1], _gh_id(item)
        if item_id in turn:
            checked[item_id] = now
            if await _reacted(session, config, repo, item["number"], login):
                seen.resolved[item_id] = (ANSWERED, "")
                continue
        kind = "PR" if item.get("pull_request") else "issue"
        seen.waiting.append(Found(
            item_id=item_id, created_at=_when(item["created_at"]), author=(item.get("user") or {}).get("login", ""),
            text=_flat(f"{item.get('title', '')}\n{item.get('body') or ''}", TEXT_LEN),
            context=f"{repo} · {kind} #{item['number']}", link=item.get("html_url", ""),
        ))
    seen.settings[GH_CHECKED_KEY] = json.dumps({k: v for k, v in checked.items() if k in set(reacted)})
    discussions_complete = False
    if config.github_token:
        discussions, discussions_complete = await _discussions(session, config, login, deep)
        seen.waiting += discussions
    # Not among the unanswered any more: answered, closed or gone — said only by a whole list.
    # A discussion's id has no «#»; without a token its rows are left as they are.
    still = {f.item_id for f in seen.waiting} | set(seen.resolved)
    for row in waiting:
        if row["item_id"] not in still and (complete if "#" in row["item_id"] else discussions_complete):
            left = await _left(session, config, row, login)
            if left:
                seen.resolved[row["item_id"]] = (left, "")
    return seen


SOURCES: dict[str, Callable[[aiohttp.ClientSession, Config, Database, bool], Awaitable[Seen]]] = {
    YOUTUBE: youtube, INSTAGRAM: instagram, GITHUB: github_items,
}


# ── The poll ────────────────────────────────────────────────────────────────

async def since(db: Database) -> datetime:
    """When the monitor first ran; set now on the first call."""
    raw = await db.get_setting(SINCE_KEY)
    if raw:
        return parse_utc(raw)
    now = utcnow()
    await db.set_setting(SINCE_KEY, utc_stamp(now))
    return now


async def state(db: Database) -> dict[str, dict]:
    try:
        found = json.loads(await db.get_setting(STATE_KEY) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


async def _set_state(db: Database, network: str, error: str, **extra: str) -> None:
    async with _state_lock:
        current = await state(db)
        current[network] = {"error": error, "at": utc_stamp(utcnow()), **extra}
        await db.set_setting(STATE_KEY, json.dumps(current))


def telegram_source(config: Config) -> str:
    """The Telegram connection the group belongs to: the discussion group set by hand, or the channel."""
    return comments.connection(config)


def telegram_heard(found: dict, config: Config) -> bool:
    """Has the discussion group of the current connection been heard from (state(), _group_seen)?"""
    entry = found.get(TELEGRAM)
    return isinstance(entry, dict) and entry.get("source") == telegram_source(config)


async def _merge(db: Database, network: str, seen: Seen, start: datetime, deep: bool) -> int:
    """Write one read into the table; the number of comments that started waiting."""
    pairs = list(seen.voice)
    for item_id, (status, reply) in seen.resolved.items():
        row = await db.resolve_awaiting(network, item_id, status)
        if status == "answered":
            await noise.answered(db, row)
        if row is not None and reply and not deep:
            pairs.append((row["text"], reply))
    if pairs:
        await remember_voice(db, pairs)
    added = 0
    for found in seen.waiting:
        past = deep or found.past
        if not past and found.created_at < start:
            continue
        if await db.add_awaiting(network, found.item_id, found.created_at, thread_id=found.thread_id,
                                 author=found.author, text=found.text, context=found.context, link=found.link,
                                 reminded=past):
            added += 1
    return added


async def poll(config: Config, db: Database, *, deep: bool = False,
               broken: list[Exception] | None = None) -> dict[str, int]:
    """Read YouTube, Instagram and GitHub (Telegram comes by itself); network →
    comments that started waiting. deep: every page there is — the scan of the
    past; what it finds is shown on the screen at once, not in the reminder.
    broken: what a source died of is added to it (a source that said «no» is not broken)."""
    async with _poll_lock:
        start = await since(db)
        added: dict[str, int] = {}
        async with aiohttp.ClientSession() as session:
            for network in monitors.reply_networks(config):
                source = SOURCES.get(network)
                if source is None:
                    continue
                try:
                    seen = await source(session, config, db, deep)
                except SourceError as e:
                    await _set_state(db, network, e.code)
                    continue
                except Exception as e:
                    logger.exception("Reading %s comments failed", network)
                    if broken is not None:
                        broken.append(e)
                    await _set_state(db, network, FAILED)
                    continue
                added[network] = await _merge(db, network, seen, start, deep)
                for key, value in seen.settings.items():
                    await db.set_setting(key, value)
                await _set_state(db, network, "")
        return added


# ── What the owner sees ─────────────────────────────────────────────────────

def overdue(rows: list[dict], now: datetime | None = None) -> list[dict]:
    cutoff = (now or utcnow()) - OVERDUE
    return [row for row in rows if parse_utc(row["created_at"]) <= cutoff]


def row_line(row: dict) -> str:
    """One comment as a line of Telegram HTML: the network, where, who, what,
    the link. Someone else's words are defanged: a link in them is not clickable."""
    where = f" · {esc(monitors.defang(_flat(row['context'], 60)))}" if row["context"] else ""
    who = f" · {esc(monitors.defang(row['author']))}" if row["author"] else ""
    text = esc(monitors.defang(_flat(shown_text(row), EXCERPT_LEN)))
    link = f' <a href="{html.escape(row["link"])}">{t("открыть")}</a>' if row["link"].startswith("https://") else ""
    return f"• <b>{LABELS[row['network']]}</b>{where}{who}: «{text}»{link}"


# Telegram takes 4096 characters a message; the HTML tags count before parsing, so this is safe.
MESSAGE_LIMIT = 3900


def _fit(lines: list[str]) -> str:
    """The reminder in one message: past MESSAGE_LIMIT the last whole lines give way to a pointer."""
    text = "\n".join(lines)
    if len(text) <= MESSAGE_LIMIT:
        return text
    tail = t("…остальное — на экранах «💬 Комментарии» и «📥 Входящие».")
    kept: list[str] = []
    size = len(tail) + 1
    for line in lines:      # each line is whole HTML: cutting between lines leaves no tag open
        if size + len(line) + 1 > MESSAGE_LIMIT:
            break
        kept.append(line)
        size += len(line) + 1
    return "\n".join([*kept, tail])


# 1.47.0, once: what was named in a reminder over a week before and never answered stops waiting.
# Every reminder used to end with «И ещё 17 ждут», and the seventeen were not going to be answered.
TAIL_DROPPED_KEY = "replies_tail_dropped"
TAIL_AGE = timedelta(days=7)


async def _drop_old_tail(db: Database) -> None:
    if await db.get_setting(TAIL_DROPPED_KEY):
        return
    dropped = await db.dismiss_reminded(utcnow() - TAIL_AGE)
    await db.set_setting(TAIL_DROPPED_KEY, "1")
    logger.info("Old reminders dropped: %d comment(s) no longer wait", dropped)


async def _vanished(bot: Bot, db: Database, row: dict) -> bool:
    """A comment of the channel's group that somebody deleted since: Telegram tells of it only when asked."""
    if row["network"] != TELEGRAM:
        return False
    chat_id, message_id = map(int, row["item_id"].split(":"))
    if await comments.still_there(bot, chat_id, message_id) is not False:
        return False
    await db.resolve_awaiting(TELEGRAM, row["item_id"], status=GONE)
    return True


async def remind(bot: Bot, config: Config, db: Database, also: list[str] | None = None) -> str:
    """The daily reminder: the comments that crossed OVERDUE since the last
    one, in one 🟠 message: the first REMIND_SHOWN by name, the rest as a number, none twice; also — the
    lines of 📥 Входящие (bot/inbox.py, daily), in the same message. Nothing
    new on either — no message (the home screen keeps the count of all that wait). The text
    that went out, "" when none did."""
    await _drop_old_tail(db)
    fresh: list[dict] = []
    if await monitors.is_on(db, config, MONITOR_ID):
        fresh = [row for row in overdue(await db.awaiting()) if row["reminded_at"] is None
                 and not await _vanished(bot, db, row)]
    also = also or []
    if not fresh and not also:
        return ""
    lines: list[str] = []
    actions: list[str] = []
    if fresh:
        hours = int(OVERDUE.total_seconds() // 3600)
        lines.append(t("{icon} Без ответа дольше {hours} ч: {n} {comments}").format(
            icon=monitors.WARNING, hours=hours, n=len(fresh),
            comments=plural(len(fresh), "комментарий", "комментария", "комментариев")))
        lines += [row_line(row) for row in fresh[:REMIND_SHOWN]]
        if len(fresh) > REMIND_SHOWN:
            lines.append(t("…и ещё {n}").format(n=len(fresh) - REMIND_SHOWN))
        lines += ["", t("Ответь или поставь реакцию — комментарий уйдёт из списка сам. Черновики ответов в твоём "
                        "стиле — на экране «💬 Комментарии».")]
        actions.append(callbacks.REPLIES)
    if also:
        if lines:
            lines.append("")
        lines += also
        actions.append(callbacks.INBOX)
    text = _fit(lines)
    sent = await notifier.send(bot, config, db, text, Priority.NORMAL, actions=actions,
                               monitor=MONITOR_ID if fresh else None, counts=bool(fresh),
                               no_preview=True, html=True,
                               keep=bool(also))   # 📥 lines are named once: a full night queue must not drop them
    if sent and fresh:   # before the first /start nothing goes out: these wait for the next reminder
        await db.mark_reminded([row["id"] for row in fresh])
    return text if sent else ""


async def make_drafts(config: Config, db: Database) -> list[tuple[dict, str]]:
    """Drafts for the oldest waiting comments (drafts.AT_ONCE), in the owner's
    voice: each row with its draft, '' where the model called it spam. One call
    to Claude on the owner's key, spent as the comment check is (api_usage)."""
    rows = (await db.awaiting())[:drafts.AT_ONCE]
    if not rows:
        return []
    prompt = drafts.build_prompt(rows, await voice(db), LABELS, shown_text)
    client = classifier.make_client(config.anthropic_api_key)
    try:
        written = await drafts.write(
            client, config.comments_model, prompt, len(rows),
            on_usage=lambda usage: db.add_api_usage(usage.model, usage.input_tokens, usage.output_tokens),
        )
    finally:
        await client.close()
    return [(row, written[n]) for n, row in enumerate(rows, 1)]
