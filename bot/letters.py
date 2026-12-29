"""What the delivery (botkit.delivery) keeps in this database: the quiet queue
(pending_notifications), the messages Telegram did not take (outbox), the full
texts behind «ℹ️ Подробнее» (alert_details) and a few values (settings).

A letter is its text plus Letter.pack() in markup. A row written before 1.48.0
is read too: a bare keyboard, or the action row of an alert ({"actions": …}),
which is Letter.extra now as well (bot/notifier.py). A line of a digest with
more behind it stays in pending_notifications, marked shown, for
HELD_KEEP_DAYS: «ℹ️ N» is dg:<its id>.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

import aiosqlite
from botkit.delivery import OUTBOX_MAX, QUIET_MAX, Letter, StoreRefused, surplus

from bot.callbacks import DIGEST
from bot.db import HELD_KEEP_DAYS, Database, parse_utc, utc_stamp, utcnow

_QUIET, _OUTBOX = ("pending_notifications", "shown_at IS NULL"), ("outbox", "1")


def _refusable(method):
    @wraps(method)
    async def call(*args):
        try:
            return await method(*args)
        except sqlite3.Error as e:
            raise StoreRefused(str(e)) from e
    return call


def _at(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except ValueError:
        return None


def _letter(row: dict) -> Letter:
    try:
        before = json.loads(row["markup"] or "{}")
    except ValueError:
        before = {}
    # What a row of an older version says beside the keyboard; pack() says it itself.
    old = {"html": isinstance(before, dict) and bool(before.get("html")), "keep": bool(row.get("keep")),
           "kinds": (row["kind"],) if row.get("kind") else (), "preview": False}
    return Letter.unpack(row["text"], row["markup"], id=row["id"], at=_at(row["created_at"]), **old)


class Letters:
    """botkit.delivery.Store; a refused statement is StoreRefused."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def _add(self, queue: tuple[str, str], letter: Letter, limit: int) -> int:
        """The row in, the surplus out, in one transaction; how many went out."""
        table, waits = queue
        values = {"text": letter.text, "markup": letter.pack(), "created_at": utc_stamp(letter.at or utcnow())}
        if table == "pending_notifications":
            values |= {"keep": int(letter.keep), "kind": letter.kinds[0] if letter.kinds else ""}
        async with aiosqlite.connect(self.db.path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                             tuple(values.values()))
            rows = await (await db.execute(f"SELECT * FROM {table} WHERE {waits} ORDER BY id")).fetchall()
            over = surplus([_letter(dict(row)) for row in rows], limit) if len(rows) > limit else []
            await db.executemany(f"DELETE FROM {table} WHERE id = ?", [(x.id,) for x in over])
            await db.commit()
        return len(over)

    async def _peek(self, queue: tuple[str, str]) -> list[Letter]:
        return [_letter(row) for row in
                await self.db._rows(f"SELECT * FROM {queue[0]} WHERE {queue[1]} ORDER BY id")]

    @_refusable
    async def quiet_add(self, letter: Letter) -> int:
        return await self._add(_QUIET, letter, QUIET_MAX)

    @_refusable
    async def quiet_peek(self) -> list[Letter]:
        return await self._peek(_QUIET)

    async def shelve(self, letter: Letter) -> str:
        return f"{DIGEST}:{letter.id}"          # the row itself stays (quiet_done)

    @_refusable
    async def shelved(self, row_id: int, now: datetime | None = None) -> Letter | None:
        """The letter behind «ℹ️ N»; None once it is not kept any more."""
        since = utc_stamp((now or utcnow()) - timedelta(days=HELD_KEEP_DAYS))
        row = await self.db._row("SELECT * FROM pending_notifications WHERE id = ? AND shown_at >= ?", (row_id, since))
        return _letter(row) if row else None

    @_refusable
    async def quiet_done(self, letters: list[Letter], opened: set[int]) -> None:
        async with aiosqlite.connect(self.db.path) as db:
            await db.executemany("UPDATE pending_notifications SET shown_at = ? WHERE id = ?",
                                 [(utc_stamp(utcnow()), row_id) for row_id in opened])
            await db.executemany("DELETE FROM pending_notifications WHERE id = ?",
                                 [(x.id,) for x in letters if x.id not in opened])
            await db.commit()

    @_refusable
    async def outbox_add(self, letter: Letter) -> int:
        return await self._add(_OUTBOX, letter, OUTBOX_MAX)

    @_refusable
    async def outbox_peek(self) -> list[Letter]:
        return await self._peek(_OUTBOX)

    @_refusable
    async def outbox_mark(self, letter: Letter) -> None:
        await self.db._run("UPDATE outbox SET markup = ? WHERE id = ?", (letter.pack(), letter.id))

    @_refusable
    async def outbox_delete(self, letter_id: int) -> None:
        await self.db._run("DELETE FROM outbox WHERE id = ?", (letter_id,))

    @_refusable
    async def details_save(self, text: str) -> int:
        return await self.db.save_alert_details(text)

    @_refusable
    async def get(self, key: str) -> str | None:
        return await self.db.get_setting(key)

    @_refusable
    async def set(self, key: str, value: str | None) -> None:
        if value is None:
            await self.db._run("DELETE FROM settings WHERE key = ?", (key,))
        else:
            await self.db.set_setting(key, value)
