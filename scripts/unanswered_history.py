#!/usr/bin/env python3
"""List the comments in a channel's discussion group that you never answered.

The bot sees a comment only from the moment it is an admin of the group:
the Bot API keeps no history. This script reads the group's past with your
own account (MTProto, Telethon) and prints the comments nobody of yours
answered — no reply and no reaction from you, the channel, an anonymous
admin or another admin of the group. It only reads: nothing is sent,
deleted or marked, and it is not part of the bot.

    pip install telethon          # not in the bot's requirements on purpose
    export TELEGRAM_API_ID=…      # https://my.telegram.org → API development tools
    export TELEGRAM_API_HASH=…

    python scripts/unanswered_history.py @your_channel             # the last 90 days
    python scripts/unanswered_history.py @your_channel --days 365

The first run asks for your phone and the login code and keeps the session
in ~/.social-tracker-history-user.session (delete the file to log out).

YouTube, Instagram and GitHub need no script: «💭 Без ответа» →
«🔎 Собрать прошлые» in the bot reads their past.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

try:
    from telethon import TelegramClient, errors, functions, types, utils
except ImportError:  # pragma: no cover - the one dependency this script has
    sys.exit("pip install telethon")

SESSION = Path.home() / ".social-tracker-history-user"
EXCERPT_LEN = 120


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set (see the docstring at the top of this script)")
    return value


def _link(group, message_id: int) -> str:
    if getattr(group, "username", None):
        return f"https://t.me/{group.username}/{message_id}"
    return f"https://t.me/c/{group.id}/{message_id}"


def _excerpt(message) -> str:
    text = " ".join((message.message or "").split())
    if not text:
        return "[media]"
    return text if len(text) <= EXCERPT_LEN else text[: EXCERPT_LEN - 1] + "…"


def _author(message) -> str:
    sender = message.sender
    if sender is None:
        return "?"
    if isinstance(sender, types.User):
        name = " ".join(part for part in (sender.first_name, sender.last_name) if part) or str(sender.id)
        return f"{name} (@{sender.username})" if sender.username else name
    return getattr(sender, "title", None) or str(message.sender_id)


async def _ours_reacted(client: TelegramClient, group, message, ours: set[int]) -> bool:
    """Did one of ours react? The few recent reactors come with the message; the full list takes requests of 100."""
    reactions = message.reactions
    if reactions is None:
        return False
    recent = reactions.recent_reactions or []
    if any(utils.get_peer_id(r.peer_id) in ours for r in recent):
        return True
    total = sum(r.count for r in reactions.results)
    if not reactions.can_see_list or total <= len(recent):
        return False
    offset = None
    while True:   # the full list, page by page, until one of ours or its end
        listed = await client(functions.messages.GetMessageReactionsListRequest(
            peer=group, id=message.id, limit=100, offset=offset))
        if any(utils.get_peer_id(r.peer_id) in ours for r in listed.reactions):
            return True
        offset = listed.next_offset
        if not offset or not listed.reactions:
            return False


async def _channel(client, ref: str):
    """The channel by @username, t.me link or id. An id is a number to Telethon
    (a numeric string would be looked up as a phone); one the session has not
    met yet is found among the account's chats."""
    if not re.fullmatch(r"-?\d+", ref):
        return await client.get_entity(ref)
    try:
        return await client.get_entity(int(ref))
    except ValueError:
        await client.get_dialogs()
        return await client.get_entity(int(ref))


async def run(channel_ref: str, days: int) -> int:
    client = TelegramClient(str(SESSION), int(_env("TELEGRAM_API_ID")), _env("TELEGRAM_API_HASH"))
    await client.start()
    async with client:
        me = await client.get_me()
        channel = await _channel(client, channel_ref)
        full = await client(functions.channels.GetFullChannelRequest(channel))
        if not full.full_chat.linked_chat_id:
            sys.exit(f"{channel_ref} has no discussion group")
        group = await client.get_entity(types.PeerChannel(full.full_chat.linked_chat_id))
        ours = {me.id, utils.get_peer_id(channel), utils.get_peer_id(group)}
        async for admin in client.iter_participants(group, filter=types.ChannelParticipantsAdmins()):
            ours.add(admin.id)

        since = datetime.now(UTC) - timedelta(days=days)
        found: dict[int, object] = {}
        answered: set[int] = set()
        async for message in client.iter_messages(group):
            if message.date < since:
                break
            if not isinstance(message, types.Message) or message.action is not None:
                continue
            if message.sender_id in ours:
                if message.reply_to and message.reply_to.reply_to_msg_id:
                    answered.add(message.reply_to.reply_to_msg_id)
                continue
            if getattr(message.sender, "bot", False) or not (message.message or message.media):
                continue
            found[message.id] = message

        waiting = []
        for message_id, message in sorted(found.items()):
            if message_id in answered:
                continue
            try:
                if await _ours_reacted(client, group, message, ours):
                    continue
            except errors.FloodWaitError as e:
                print(f"Telegram asks to wait {e.seconds} s before more reaction lists; "
                      "the rest is listed without checking reactions.", file=sys.stderr)
                waiting += [m for mid, m in sorted(found.items()) if mid >= message_id and mid not in answered]
                break
            waiting.append(message)

    for message in waiting:
        print(f"{message.date:%Y-%m-%d %H:%M}  {_author(message)}  «{_excerpt(message)}»  {_link(group, message.id)}")
    print(f"\n{len(waiting)} of {len(found)} comments in the last {days} days have no reply or reaction of yours.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("channel", help="the channel: @username, t.me link or id")
    parser.add_argument("--days", type=int, default=90, help="how far back to read (default 90)")
    args = parser.parse_args()
    return asyncio.run(run(args.channel, args.days))


if __name__ == "__main__":
    sys.exit(main())
