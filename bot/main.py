from __future__ import annotations

import logging
import os

from botkit.redact import RedactingFormatter
from telegram.error import InvalidToken
from telegram.ext import Application

from bot import __version__, behavior, connections, health, inbox_bot
from bot.config import Config
from bot.db import Database, known_secrets
from bot.handlers import (
    ALLOWED_UPDATES,
    collect_lock,
    menu_due,
    move_to_menu,
    register_handlers,
    restore_language,
    restore_owner,
)
from bot.i18n import set_language
from bot.monitors import outgoing
from bot.scheduler import setup_scheduler
from bot.updates import SNAPSHOT_KEY, adopt_dev_notices, report_startup_changes

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_config: Config | None = None


def secret_values() -> list[str]:
    """What must never reach a log line, as the bot knows it right now: read
    at the moment a line is written, so before the config exists only the
    patterns (bot token, keys in a query, the li_at cookie) mask. The config
    holds what came from .env; the DB's list (db.known_secrets) what was sent
    in the chat — the Instagram token, the LinkedIn cookie, the watchdog
    address, the reputation keys, the keys of 🔌 Подключения."""
    c = _config
    if c is None:
        return []
    return [*c.secrets(), *known_secrets()]


def log_level() -> int:
    """LOG_LEVEL from the environment (DEBUG, INFO, WARNING, ERROR); INFO when
    it is empty or not a level name — a typo must not stop the bot."""
    level = logging.getLevelName((os.getenv("LOG_LEVEL") or "INFO").strip().upper())
    return level if isinstance(level, int) else logging.INFO


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter(LOG_FORMAT, secret_values))
    logging.basicConfig(level=log_level(), handlers=[handler])
    # httpx logs every request URL at INFO — the Bot API URL with the token
    # on each call. The formatter would mask it; the line is still noise.
    logging.getLogger("httpx").setLevel(logging.WARNING)


setup_logging()
logger = logging.getLogger(__name__)


async def _step(name: str, coro) -> None:
    """A start step that must not stop the bot when Telegram refuses it."""
    try:
        await coro
    except Exception:
        logger.exception("Start step «%s» failed — going on without it", name)


async def _post_init(app: Application) -> None:
    config: Config = app.bot_data["config"]
    db: Database = app.bot_data["db"]

    # First, so the platform's healthcheck hears 503 rather than nothing while
    # the bot starts; 200 once polling runs (bot/health.py).
    app.bot_data["health"] = await health.start(app)
    await db.init()   # also hands the secrets kept in the DB to the log redactor
    await outgoing.bind_site(db, config)
    await restore_owner(config, db)
    await restore_language(config, db)
    await connections.restore(config, db)   # networks connected from the chat

    scheduler = await setup_scheduler(app.bot, config, db, lock=collect_lock(app.bot_data))
    scheduler.start()
    app.bot_data["scheduler"] = scheduler

    # The two constant doors are in the ☰ menu (BOT_PRINCIPLES §2); the row of
    # buttons earlier versions kept under the input field goes, once.
    async def menu() -> None:
        if await menu_due(config, db):
            await move_to_menu(app.bot, config, db)

    # What Telegram did not take — now, at the first /start or at a change of language.
    scheduler.add_job(menu, "interval", minutes=10, id="menu")
    await _step("menu", move_to_menu(app.bot, config, db))

    # «🔄 Бот обновился» after a deploy, and what the update moved in how the
    # bot behaves (bot/behavior.py); neither may block the start. The second
    # needs to know whether the bot ran before — read before the first writes.
    pending = None
    try:
        await adopt_dev_notices(db)   # before the first snapshot is written
    except Exception:
        logger.exception("Developer notices switch failed")
    try:
        pending = await behavior.detect(db, config, ran_before=await db.get_setting(SNAPSHOT_KEY) is not None)
    except Exception:
        logger.exception("Behaviour snapshot failed")
    try:
        await report_startup_changes(app.bot, config, db)
    except Exception:
        logger.exception("Startup update notice failed")
    if pending is not None:
        try:
            await behavior.announce(app.bot, config, db, pending)
        except Exception:
            logger.exception("Behaviour change notice failed")

    # 📥 Входящие: the contact bot runs beside this one when its token is set.
    # The same look every few minutes starts it again when Telegram refused, and tells the owner.
    await _step("contact bot", inbox_bot.watch(app))
    scheduler.add_job(inbox_bot.watch, "interval", args=[app], id="inbox_bot_watch", coalesce=True, max_instances=1,
                      seconds=int(inbox_bot.WATCH_EVERY.total_seconds()))
    logger.info("Bot ready: scheduler + DB initialized")


async def _post_shutdown(app: Application) -> None:
    logger.info("Bot stopping: SocialTracker %s", __version__)
    scheduler = app.bot_data.get("scheduler")
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    await inbox_bot.stop(app)
    runner = app.bot_data.get("health")
    if runner is not None:
        await runner.cleanup()


def build_application(config: Config, db: Database) -> Application:
    """The bot with its handlers. Updates are handled concurrently: by default
    python-telegram-bot awaits one update after another, so a «🔄 Обновить
    данные» that collects for half a minute (every network, each with a timeout)
    held every other button until it was done. The collection itself is
    behind one lock (handlers.collect_lock), shared with the scheduler's daily
    run, so two collections never overlap."""
    app = (
        Application.builder()
        .token(config.bot_token)
        .concurrent_updates(True)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    register_handlers(app, config, db)
    return app


def main() -> None:
    """Start the bot. A setting that is wrong stops it with one readable log
    line, not a traceback: an empty or placeholder BOT_TOKEN, a bad value in
    .env (Config.from_env), a token Telegram refuses. python-telegram-bot puts
    the refused token into its exception text, and an uncaught exception is
    printed past the log formatter that would mask it."""
    global _config
    try:
        config = Config.from_env()
    except RuntimeError as e:
        logger.error("%s", e)
        raise SystemExit(1) from None
    _config = config
    set_language(config.lang)
    db = Database(config.db_path)
    app = build_application(config, db)

    logger.info("Bot starting: SocialTracker %s (commit %s)", __version__, config.app_commit or "unknown")
    # Keep what was sent while the bot was down for a deploy; stale messages are
    # dropped by handlers.drop_stale_messages. Joins, leaves and reactions in
    # the channel only come when asked for (ALLOWED_UPDATES). SIGTERM (a
    # redeploy) stops it cleanly — one of run_polling's default stop signals;
    # Railway sends SIGKILL after the service's draining time.
    try:
        app.run_polling(drop_pending_updates=False, allowed_updates=list(ALLOWED_UPDATES))
    except InvalidToken:
        logger.error("Telegram refused BOT_TOKEN: revoked or mistyped? Copy it again from @BotFather "
                     "(/mybots → the bot → API Token) into .env or the Railway variables")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
