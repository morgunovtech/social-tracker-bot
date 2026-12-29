from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from botkit.run import setup_logging, step
from botkit.schema import StartRefused

from bot import __version__, connections, health, inbox_bot, noise, start
from bot.app import TOKEN_REFUSED, App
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
from bot.updates import adopt_dev_notices

AT_ONCE = 50     # updates handled side by side; a storm of taps waits its turn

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


logger = logging.getLogger(__name__)


async def _post_init(app: App) -> None:
    config: Config = app.bot_data["config"]
    db: Database = app.bot_data["db"]

    # First, so the platform's healthcheck hears 503 rather than nothing while
    # the bot starts; 200 once polling runs (bot/health.py).
    app.bot_data["health"] = await health.start(app)
    await db.init()   # also hands the secrets kept in the DB to the log redactor
    noise.counter(db, config)      # its day is the owner's from the first update on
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
    await step("menu", move_to_menu(app.bot, config, db))

    try:
        await adopt_dev_notices(db)
    except Exception:
        logger.exception("Developer notices switch failed")

    # 📥 Входящие: the contact bot runs beside this one when its token is set.
    # The same look every few minutes starts it again when Telegram refused, and tells the owner.
    await step("contact bot", inbox_bot.watch(app))
    scheduler.add_job(inbox_bot.watch, "interval", args=[app], id="inbox_bot_watch", coalesce=True, max_instances=1,
                      seconds=int(inbox_bot.WATCH_EVERY.total_seconds()))
    await step("server settings notice", start.tell_wrong_settings(app.bot, config, db))
    await step("database copy notice", start.tell_no_copy(app.bot, config, db))
    logger.info("Bot ready: scheduler + DB initialized")


async def _post_shutdown(app: App) -> None:
    logger.info("Bot stopping: SocialTracker %s", __version__)
    scheduler = app.bot_data.get("scheduler")
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    await inbox_bot.stop(app)
    runner = app.bot_data.get("health")
    if runner is not None:
        await runner.cleanup()


def build_application(config: Config, db: Database) -> App:
    """The bot with its handlers."""
    app = App.of(config.bot_token)
    register_handlers(app, config, db)
    return app


async def run(config: Config, db: Database) -> None:
    """From the first call to Telegram to the last job finished. Updates are
    handled side by side: a «🔄 Обновить данные» that collects for half a minute
    (every network, each with a timeout) must not hold up every other button.
    The collection itself is behind one lock (handlers.collect_lock), shared
    with the scheduler's daily run, so two collections never overlap."""
    # SIGTERM (a redeploy) while the bot is still starting: python is the first
    # process of the container, where a signal nobody handles is ignored and the
    # stop ends in SIGKILL. The polling puts handlers of its own over these.
    loop, task = asyncio.get_running_loop(), asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):          # Windows
            loop.add_signal_handler(sig, task.cancel)
    app = build_application(config, db)
    try:
        await app.bot.me()          # first: a refused token stops the start before anything runs
        await _post_init(app)
        # Joins, leaves and reactions in the channel only come when asked for (ALLOWED_UPDATES);
        # what waited too long is dropped by handlers.drop_stale_messages.
        await app.poll(ALLOWED_UPDATES, at_once=AT_ONCE, signals=True)
    finally:
        await app.drain()
        await _post_shutdown(app)
        await app.close()


def main() -> None:
    """Start the bot. What it cannot run without stops it with one readable
    log line, not a traceback: an empty or placeholder BOT_TOKEN, an
    ADMIN_CHAT_ID that is not a number, a token Telegram refuses, a database
    of a newer version or a folder it cannot write to. Anything else is logged
    here too: an uncaught exception is printed past the log formatter that
    masks the secrets."""
    global _config
    setup_logging(secret_values)
    try:
        config = Config.from_env()
    except RuntimeError as e:
        logger.error("%s", e)
        raise SystemExit(1) from None
    _config = config
    for x in config.wrong:
        logger.error("%s is not usable — going on with %s", x.name, x.used or "nothing, as if it were not set")
    set_language(config.lang)
    db = Database(config.db_path)
    logger.info("Bot starting: SocialTracker %s (commit %s)", __version__, config.app_commit or "unknown")
    try:
        asyncio.run(run(config, db))
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Stopped while starting")
    except StartRefused as e:
        logger.critical("%s", e)
        raise SystemExit(1) from None
    except TOKEN_REFUSED:
        logger.error("Telegram refused BOT_TOKEN: revoked or mistyped? Copy it again from @BotFather "
                     "(/mybots → the bot → API Token) into .env or the Railway variables")
        raise SystemExit(1) from None
    except Exception:
        logger.exception("The bot stopped on an error")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
