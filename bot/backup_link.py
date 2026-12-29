"""The address a server of yours takes the database copy from, every night and
without a hand: GET /backup/<token> on the bot's public domain (bot/health.py
serves it). The copy is the one «📦 Бэкап сейчас» sends — without secrets.

It exists only when the service has a public domain on Railway, which a person
switches on themself (Settings → Networking → Generate Domain); Railway then
names it in RAILWAY_PUBLIC_DOMAIN. Without a domain there is no such route."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import tempfile
from pathlib import Path

from bot.db import Database

_DOMAIN = re.compile(r"[A-Za-z0-9.-]+")


def domain() -> str | None:
    value = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    return value if _DOMAIN.fullmatch(value) else None


def token(bot_token: str) -> str:
    """Derived from the bot's token, so there is nothing to set or to store: a
    new token from @BotFather changes the address too."""
    return hmac.new(bot_token.encode(), b"backup", hashlib.sha256).hexdigest()[:32]


def matches(given: str, bot_token: str) -> bool:
    return hmac.compare_digest(given.encode(), token(bot_token).encode())


def url(bot_token: str) -> str | None:
    host = domain()
    return f"https://{host}/backup/{token(bot_token)}" if host else None


async def copy_bytes(db: Database) -> bytes:
    """A fresh copy of the database with the secrets wiped, as a file's bytes."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "backup.db")
        await db.snapshot_without_secrets(path)
        return await asyncio.to_thread(Path(path).read_bytes)   # off the event loop
