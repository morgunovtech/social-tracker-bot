import asyncio
import os
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import COOKIE

from bot.db import Database, utcnow


async def test_upsert_keeps_one_row_per_platform_per_day(db):
    await db.upsert("telegram", 1000)
    await db.upsert("telegram", 1005, source="manual")
    await db.upsert("youtube", 128)
    history = await db.get_history("telegram", 7)
    assert [(r["count"], r["source"]) for r in history] == [(1005, "manual")]
    assert (await db.get_latest("youtube"))["count"] == 128
    assert await db.get_latest("linkedin") is None


async def test_history_and_by_date(db, insert):
    insert("telegram", 990, 10)
    insert("telegram", 1000, 3)
    insert("telegram", 1010, 0)
    assert [r["count"] for r in await db.get_history("telegram", 7)] == [1000, 1010]
    assert (await db.get_latest("telegram"))["count"] == 1010


async def test_settings(db):
    assert await db.get_setting("missing") is None
    assert await db.get_setting("missing", "dflt") == "dflt"
    await db.set_setting("report_dow", "sat")
    await db.set_setting("report_dow", "mon")
    assert await db.get_setting("report_dow") == "mon"


async def test_snapshot_drops_the_cookie_completely(db, tmp_path):
    await db.set_setting("linkedin_li_at", COOKIE)
    await db.set_setting("report_dow", "sat")
    await db.upsert("telegram", 1000)
    dest = str(tmp_path / "snapshot.db")

    await db.snapshot_without_secrets(dest)

    with closing(sqlite3.connect(dest)) as conn, conn:
        keys = {row[0] for row in conn.execute("SELECT key FROM settings")}
        counts = conn.execute("SELECT count FROM followers").fetchall()
    assert keys == {"report_dow"} and counts == [(1000,)]
    # Not just unlisted: the bytes must not survive in free pages either.
    assert COOKIE.encode() not in Path(dest).read_bytes()
    assert await db.get_setting("linkedin_li_at") == COOKIE        # live DB untouched


@pytest.mark.skipif(os.getuid() == 0, reason="root can write anywhere")
async def test_unwritable_data_dir_explains_the_fix(tmp_path):
    readonly = tmp_path / "data"
    readonly.mkdir()
    readonly.chmod(0o500)
    try:
        with pytest.raises(RuntimeError, match="chown"):
            await Database(str(readonly / "followers.db")).init()
    finally:
        readonly.chmod(0o700)


# --- restore -----------------------------------------------------------------

async def _backup_db(path, rows, settings) -> Database:
    """A backup file as the bot itself writes it: same schema, given content."""
    backup = Database(str(path))
    await backup.init()
    with closing(sqlite3.connect(backup._db_path)) as conn, conn:
        conn.executemany(
            "INSERT INTO followers (platform, count, source, collected_at) "
            "VALUES (?, ?, 'api', DATETIME('now', ?))",
            [(platform, count, f"-{days} days") for platform, count, days in rows],
        )
        conn.executemany("INSERT INTO settings (key, value) VALUES (?, ?)", settings.items())
    return backup


async def test_restore_merges_and_live_data_wins(db, insert, tmp_path):
    backup = await _backup_db(
        tmp_path / "backup.db",
        rows=[("telegram", 900, 3), ("telegram", 950, 0), ("youtube", 100, 3)],
        settings={"report_time": "09:15", "quiet_if_no_change": "1",
                  "linkedin_li_at": "OLD-COOKIE", "linkedin_li_at_set_at": "2026-01-01T00:00:00+00:00"},
    )
    insert("telegram", 1000, 0)                                   # collected after the wipe
    await db.set_setting("quiet_if_no_change", "0")
    await db.set_setting("linkedin_li_at", COOKIE)

    result = await db.restore_from(backup._db_path)

    assert result["added"] == 2 and result["total"] == 3
    assert [r["count"] for r in await db.get_history("telegram", 7)] == [900, 1000]
    assert await db.get_setting("report_time") == "09:15"         # missing → taken from backup
    assert await db.get_setting("quiet_if_no_change") == "0"      # live wins
    assert await db.get_setting("linkedin_li_at") == COOKIE       # live cookie kept...
    assert await db.get_setting("linkedin_li_at_set_at") is None  # ...without the old one's age


async def test_restore_brings_back_the_cookie_when_live_has_none(db, tmp_path):
    backup = await _backup_db(
        tmp_path / "backup.db", rows=[],
        settings={"linkedin_li_at": "OLD-COOKIE", "linkedin_li_at_set_at": "2026-01-01T00:00:00+00:00"},
    )
    await db.restore_from(backup._db_path)
    assert await db.get_setting("linkedin_li_at") == "OLD-COOKIE"
    assert await db.get_setting("linkedin_li_at_set_at") == "2026-01-01T00:00:00+00:00"


async def test_restore_knows_the_event_a_mail_was_about(db, tmp_path):
    backup = await _backup_db(tmp_path / "backup.db", rows=[], settings={})
    await backup.add_event("evt:1", "LinkedIn", "login", "x", "facts")
    await backup.add_event("evt:2", "Google", "login", "y")
    await db.restore_from(backup._db_path)
    assert await db.event_twin("facts") and not await db.event_twin("other")
    await backup._run("ALTER TABLE security_events DROP COLUMN digest")          # a copy from before 1.47.0
    fresh = Database(str(tmp_path / "fresh.db"))
    await fresh.init()
    await fresh.restore_from(backup._db_path)
    assert len(await fresh.recent_events()) == 2


async def test_restore_brings_no_dates_without_their_secret(db, tmp_path):
    # A Sunday backup: the cookie and the token are wiped from it, their dates are not.
    backup = await _backup_db(
        tmp_path / "backup.db", rows=[],
        settings={"linkedin_li_at_set_at": "2026-01-01T00:00:00+00:00",
                  "instagram_token_set_at": "2026-01-01T00:00:00+00:00", "report_time": "09:15"},
    )
    await db.restore_from(backup._db_path)
    assert await db.get_setting("linkedin_li_at_set_at") is None   # no cookie here to be that old
    assert await db.get_setting("instagram_token_set_at") is None
    assert await db.get_setting("report_time") == "09:15"


async def test_history_is_as_many_days_as_asked(db, insert):
    for days_ago in range(10):
        insert("telegram", 1000 + days_ago, days_ago)
    assert len(await db.get_history("telegram", 7)) == 7           # a week: today and six days back
    assert len(await db.get_history("telegram", 1)) == 1


async def test_restore_twice_adds_nothing(db, tmp_path):
    backup = await _backup_db(tmp_path / "backup.db", rows=[("youtube", 100, 3)], settings={})
    assert (await db.restore_from(backup._db_path))["added"] == 1
    assert (await db.restore_from(backup._db_path))["added"] == 0


async def test_restore_rejects_foreign_files(db, tmp_path):
    text = tmp_path / "notes.db"
    text.write_text("definitely not sqlite " * 100)
    with pytest.raises(ValueError, match="файл повреждён|не читается"):
        await db.restore_from(str(text))

    other = tmp_path / "other.db"
    with closing(sqlite3.connect(other)) as conn, conn:
        conn.execute("CREATE TABLE photos (id INTEGER)")
    with pytest.raises(ValueError, match="таблиц"):
        await db.restore_from(str(other))
    assert await db.get_latest("telegram") is None


async def test_security_events_dedup_by_uid(db):
    assert await db.add_event("mail:1", "Google", "new_login", "🔴 Google: новый вход")
    assert not await db.add_event("mail:1", "Google", "new_login", "🔴 Google: новый вход")
    await db.add_event("mail:2", "LinkedIn", "login_code", "🟠 LinkedIn: код входа")
    assert [e["uid"] for e in await db.recent_events()] == ["mail:2", "mail:1"]


async def test_restore_merges_security_events(db, tmp_path):
    await db.add_event("mail:1", "Google", "new_login", "старое событие")
    backup = str(tmp_path / "backup.db")
    await db.snapshot_without_secrets(backup)

    live = Database(str(tmp_path / "live.db"))
    await live.init()
    await live.add_event("mail:2", "LinkedIn", "login_code", "новое событие")
    await live.restore_from(backup)
    await live.restore_from(backup)                        # twice: still no duplicates
    assert sorted(e["uid"] for e in await live.recent_events()) == ["mail:1", "mail:2"]


async def test_restore_accepts_a_backup_without_the_security_log(db, tmp_path):
    await db.upsert("telegram", 1000)
    backup = str(tmp_path / "old.db")
    await db.snapshot_without_secrets(backup)
    with closing(sqlite3.connect(backup)) as conn, conn:
        conn.execute("DROP TABLE security_events")
    live = Database(str(tmp_path / "live.db"))
    await live.init()
    assert (await live.restore_from(backup))["total"] == 1


async def test_restore_brings_back_the_unanswered_comments(db, tmp_path):
    await db.add_awaiting("youtube", "t1", utcnow() - timedelta(hours=9), author="Ann", text="вопрос")
    await db.add_awaiting("youtube", "t2", utcnow() - timedelta(hours=9), text="отвечен")
    await db.resolve_awaiting("youtube", "t2")
    await db.set_setting("replies_state", '{"youtube": {"error": "access"}}')
    backup = str(tmp_path / "backup.db")
    await db.snapshot_without_secrets(backup)

    live = Database(str(tmp_path / "live.db"))
    await live.init()
    await live.restore_from(backup)
    await live.restore_from(backup)                        # twice: still no duplicates
    assert [(r["item_id"], r["text"]) for r in await live.awaiting()] == [("t1", "вопрос")]
    assert not await live.add_awaiting("youtube", "t2", utcnow())          # answered stays answered
    assert await live.get_setting("replies_state") is None                  # how it was read is live state


async def test_restore_skips_live_state(db, tmp_path):
    await db.set_setting("profile_telegram", '{"title": "old"}')
    await db.set_setting("profile_fail_telegram", "5")
    await db.set_setting("fail_streak_youtube", "3")
    await db.set_setting("hygiene_youtube_2fa", "app")
    backup = str(tmp_path / "backup.db")
    await db.snapshot_without_secrets(backup)

    live = Database(str(tmp_path / "live.db"))
    await live.init()
    await live.restore_from(backup)
    for key in ("profile_telegram", "profile_fail_telegram", "fail_streak_youtube"):
        assert await live.get_setting(key) is None
    assert await live.get_setting("hygiene_youtube_2fa") is None             # the checklist left in 1.35.0


async def test_init_scrubs_the_retired_checklist(db):
    await db.set_setting("hygiene_youtube_2fa", "app")
    await db.set_setting("monitor_hygiene", "off")
    await db.set_setting("hygienic", "kept")                                   # not one of its keys
    await db.init()
    assert await db.get_setting("hygiene_youtube_2fa") is None
    assert await db.get_setting("monitor_hygiene") is None
    assert await db.get_setting("hygienic") == "kept"


async def test_prune_drops_what_no_screen_reads(db):
    now = utcnow()

    def old(days: int) -> str:
        return (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

    with closing(sqlite3.connect(db._db_path)) as conn, conn:
        for message_id, category, days in ((1, "ok", 31), (2, "ok", 29), (3, "drugs", 181), (4, "drugs", 179)):
            conn.execute(
                "INSERT INTO comment_reviews (chat_id, message_id, user_id, category, reviewed_at) VALUES (1, ?, 5, ?, ?)",
                (message_id, category, old(days)),
            )
        for user_id, days in ((1, 91), (2, 89)):
            conn.execute(
                "INSERT INTO channel_events (chat_id, kind, user_id, user_name, via, occurred_at) VALUES (1, 'join', ?, 'n', '', ?)",
                (user_id, old(days)),
            )
    with closing(sqlite3.connect(db._db_path)) as conn, conn:                         # full texts behind a digest's «ℹ️ N»
        for text, days in (("old digest", 8), ("fresh digest", 6)):
            conn.execute(
                "INSERT INTO pending_notifications (text, created_at, shown_at) VALUES (?, ?, ?)",
                (text, old(days), old(days)),
            )
    await db._run("INSERT INTO pending_notifications (text, created_at) VALUES ('still waiting', ?)", (old(30),))   # never expire
    assert await db.prune(now) == {"copies": 0, "comment_reviews": 2, "channel_events": 1, "pending_notifications": 1, "api_usage": 0, "awaiting_replies": 0, "inbox_items": 0}
    assert await db.prune(now) == {"copies": 0, "comment_reviews": 0, "channel_events": 0, "pending_notifications": 0, "api_usage": 0, "awaiting_replies": 0, "inbox_items": 0}
    assert [r["text"] for r in await db.peek_notifications()] == ["still waiting"]
    assert {r["message_id"] for r in [await db.get_review_by_message(1, m) for m in (2, 4)] if r} == {2, 4}
    assert await db.get_review_by_message(1, 1) is None and await db.get_review_by_message(1, 3) is None
    assert [e["user_id"] for e in await db.channel_recent_events(10)] == [2]
    assert await db.count_reviews_since(now - timedelta(days=30)) == 1


async def test_a_counter_in_settings_counts_every_bump(db):
    """Read-then-write lost bumps made side by side; one write transaction keeps them all."""
    counts = await asyncio.gather(*(db.bump_setting("fails") for _ in range(20)))
    assert sorted(counts) == list(range(1, 21)) and await db.counter("fails") == 20
    assert await db.get_setting("fails") == "20"                  # a plain number, as the readers expect
    # A day's counter starts again on another day.
    assert await db.bump_setting("sorted", "2026-12-18") == 1 and await db.bump_setting("sorted", "2026-12-18") == 2
    assert await db.counter("sorted", "2026-12-19") == 0 and await db.bump_setting("sorted", "2026-12-19") == 1


async def test_a_restore_brings_back_the_authors_called_fine(db, tmp_path):
    await db.set_promo_trusted(-100, 5, None, True)
    backup = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(backup)
    fresh = Database(str(tmp_path / "fresh.db"))
    await fresh.init()
    await fresh.restore_from(backup)
    assert await fresh.promo_settled(-100, 5, None) and not await fresh.promo_settled(-100, 6, None)


async def test_a_database_of_an_older_version_keeps_its_rows(db, tmp_path):
    """1.47.0 and older numbered nothing: every table and column they lack is added, and the copy made first is whole."""
    old = tmp_path / "old" / "followers.db"
    old.parent.mkdir()
    con = sqlite3.connect(old)
    con.executescript("""
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO settings VALUES ('quiet_hours', '23-08');
        CREATE TABLE pending_notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        INSERT INTO pending_notifications (text) VALUES ('🟠 held');
    """)
    con.close()
    updated = Database(str(old))
    await updated.init()
    assert updated.without_copy is None
    assert await updated.get_setting("quiet_hours") == "23-08"
    assert [r["text"] for r in await updated.peek_notifications()] == ["🟠 held"]
    copy, = (old.parent / "backups").glob("schema-v000-*.db")
    con = sqlite3.connect(copy)
    assert con.execute("SELECT text FROM pending_notifications").fetchall() == [("🟠 held",)]
    con.close()
    await updated.init()
    assert len(list((old.parent / "backups").iterdir())) == 1      # nothing to update: no copy


async def test_the_waiting_list_finds_a_review_by_the_index(db):
    from bot.db import _NOT_FOR_AN_ANSWER
    plan = await db._rows(f"EXPLAIN QUERY PLAN SELECT * FROM awaiting_replies AS a WHERE {_NOT_FOR_AN_ANSWER}")
    review = [row["detail"] for row in plan if " r " in f"{row['detail']} "]
    assert review and all("(chat_id=? AND message_id=?)" in detail for detail in review)


async def test_a_copy_made_before_an_update_does_not_outlive_the_terms(db):
    """It holds names and texts the living database has long forgotten."""
    folder = Path(db._db_path).parent / "backups"
    folder.mkdir(exist_ok=True)
    old, fresh, other = folder / "schema-v001-a.db", folder / "schema-v002-b.db", folder / "mine.db"
    for path, days in ((old, 31), (fresh, 29), (other, 400)):
        path.write_bytes(b"x")
        at = (utcnow() - timedelta(days=days)).timestamp()
        os.utime(path, (at, at))
    assert (await db.prune())["copies"] == 1
    assert not old.exists() and fresh.exists() and other.exists()
