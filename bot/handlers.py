from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import inspect
import logging
import os
import re
import tempfile
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

import aiohttp
from aiogram import F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatMemberStatus, ChatType, MessageOriginType, ParseMode
from aiogram.exceptions import AiogramError, TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    BufferedInputFile,
    ErrorEvent,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    Message,
    ReplyKeyboardRemove,
    ReplyParameters,
    Update,
)
from botkit.text import chunks, esc

from bot import (
    backup_link,
    classifier,
    connections,
    hijack,
    inbox,
    inbox_bot,
    linkcheck,
    mailbox,
    monitors,
    noise,
    notifier,
    platforms,
    reputation,
    start,
    ui,
    watchdog,
)
from bot import callbacks as cb
from bot.app import App, Context, Stop, chat_of, is_command, user_of
from bot.config import DEFAULT_TZ, DOW_ORDER, Config, normalize_dow, normalize_tz
from bot.db import DETAILS_MAX, HELD_KEEP_DAYS, Database, utcnow
from bot.i18n import LANGUAGES, english, set_language, t
from bot.monitors import NO_PREVIEW, channel, comments, leaks, replies
from bot.monitors import github as github_news
from bot.platforms import BY_ID, PLATFORM_IDS, github
from bot.platforms import instagram as ig
from bot.platforms.linkedin import collect_linkedin, plausible_count
from bot.platforms.telegram import channel_info, collect_telegram
from bot.platforms.youtube import collect_youtube
from bot.reporter import _fmt
from bot.scheduler import (
    AUTO_TZ_KEY,
    CHART_CAPTION,
    _build_chart_png,
    _send_backup,
    collect_and_report,
    get_report_schedule,
    get_report_tz,
    is_quiet_mode,
    offer_watchdog_once,
    reschedule,
    save_schedule,
    send_alerts,
    send_report,
    zone_chosen,
)

logger = logging.getLogger(__name__)

# Where a dialog stands: what the owner's next message is.
END = -1
LI_AWAITING_NUMBER = 1
AWAITING_INPUT = 2       # a cookie, a token or a time zone, by button (ui.input_prompt)

# End a dangling input conversation after this many seconds of silence.
LI_CONV_TIMEOUT = 120
# What each entry button asks for.
INPUT_KINDS = {cb.LI_COOKIE: "cookie", cb.IG_TOKEN: "token", cb.TZ_OTHER: "tz", cb.WD_URL: "watchdog",
               cb.REP_WORDS: "rep_words", **{entry: monitor for monitor, entry in cb.REP_KEYS.items()},
               **{entry: f"conn_{platform}" for platform, entry in cb.CONN_ADD.items()},
               cb.CLAUDE_KEY: "conn_anthropic", cb.MAIL_BOX: "mail_box", cb.MAIL_WORKER: "mail_worker",
               cb.LEAK_KEY: "leak_key", cb.LEAK_EMAILS: "leak_emails", cb.LC_URL: "lc_url",
               **{entry: f"lc_{source}" for source, entry in cb.LC_KEYS.items()}, cb.INBOX_TOKEN: "inbox_token"}
LC_KEY_KINDS = {f"lc_{source}": source for source in cb.LC_KEYS}
# One word that is a domain with a zone of letters, a path maybe: «пример.рф», «evil.example/x» — not «привет.».
_BARE_SITE = re.compile(r"^[^\s/@]+\.[^\W\d_]{2,}(?:[/?#]\S*)?$")
# A service-account key file is small; anything bigger is not one.
KEY_FILE_MAX_BYTES = 20_000

# Longest period of «📋 По дням»: keeps the table under Telegram's 4096-char message limit.
HISTORY_MAX_DAYS = 90

# Bot API getFile refuses files above 20 MB.
RESTORE_MAX_BYTES = 20 * 1024 * 1024

# Messages queued while the bot restarts (a deploy) are handled after start;
# older ones (a long outage) are dropped rather than replayed.
PENDING_MAX_AGE = timedelta(minutes=10)

# What the bot asks Telegram for. Joins and leaves (chat_member) and the
# reactions on posts (message_reaction_count) are not sent unless asked
# for; the list replaces Telegram's default, so everything else the bot
# handles is named too.
ALLOWED_UPDATES = (
    "message",
    "edited_message",     # a comment edited into spam is reviewed again
    "callback_query",
    "my_chat_member",
    "channel_post",
    "chat_member",
    "message_reaction_count",
    "message_reaction",   # the owner's reaction on a comment answers it (bot/monitors/replies.py)
)


def _labels(key: str) -> set[str]:
    """A button of the row that sat under the input field until 1.40.0: a phone
    may still show it, in either language — whatever the bot speaks now."""
    return {key, english(key)}


HOME_LABELS, ABOUT_LABELS = _labels(ui.HOME_BUTTON_TEXT), _labels(ui.ABOUT_BUTTON_TEXT)
REPLY_LABELS = HOME_LABELS.union(ABOUT_LABELS, *map(_labels, ui.OLD_REPLY_TEXTS))
# The lines of Telegram's ☰ menu: «🏠 Главная» and «📖 Как я работаю».
MENU_COMMANDS = ("menu", "how")
# The answer to anything the bot does not understand, and to a stale button.
NOT_UNDERSTOOD = "Не понял. Всё — кнопками на главном экране."
STALE_BUTTON = "Кнопка устарела — вот главная. Она всегда в меню ☰ слева от поля ввода."


def _deps(context: Context) -> tuple[Config, Database]:
    return context.bot_data["config"], context.bot_data["db"]


# ---------------------------------------------------------------------------
# Showing screens
# ---------------------------------------------------------------------------

def _markup(screen: ui.Screen) -> dict:
    return {"reply_markup": screen.keyboard, "parse_mode": ParseMode.HTML, "link_preview_options": NO_PREVIEW}


async def _reply(update: Update, screen: ui.Screen):
    return await update.message.answer(screen.text, **_markup(screen))


async def _send(message, screen: ui.Screen):
    return await message.answer(screen.text, **_markup(screen))


async def _ask_again(message, context: Context, screen: ui.Screen) -> None:
    """The value was not taken: why, and the question again. If another button
    ended the dialog meanwhile, an answer would go to that one's: said here."""
    dialog = context.user_data.get(DIALOG)
    if dialog is not None and dialog.over:
        over = t("Но этот ввод уже закончен: чтобы прислать ещё раз, снова нажми его кнопку.")
        screen = ui.Screen(f"{screen.text}\n\n{ui.esc(over)}")
    await _send(message, screen)


async def _out_of_chat(
    update: Update, sorry: str = "🟠 Удалить сообщение с ключом не получилось — удали его из чата вручную."
) -> str:
    """A message with a secret leaves the chat history before any check can
    bail out. '' when it is gone, otherwise the line that asks the owner to
    delete it — replies go to the chat: the message they would answer is gone."""
    try:
        await update.message.delete()
        return ""
    except Exception:
        return "\n" + t(sorry)


async def _safe_edit(query, text: str, **kwargs) -> None:
    """Rewrite the message under the button, ignoring Telegram's 'Message is not modified'.

    Repeated taps on the same inline button produce identical content; without
    this the second tap raises TelegramBadRequest and looks like a dead button.
    """
    try:
        # By its id: a message too old for Telegram to describe has no methods of its own.
        await query.bot.edit_message_text(
            text, chat_id=query.message.chat.id, message_id=query.message.message_id, **kwargs)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            raise


async def _show(query, screen: ui.Screen) -> None:
    """Replace the menu message the button sits on: the chat doesn't fill up with menus."""
    await _safe_edit(query, screen.text, **_markup(screen))


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------

OWNER_SETTING = "admin_chat_id"


def _is_admin(update: Update, config: Config) -> bool:
    user = user_of(update)
    return user is not None and config.admin_chat_id is not None and user.id == config.admin_chat_id


# Set by versions before 1.40.0: the chat still has a row of buttons under the
# input field, and only a message can take it away.
KEYBOARD_SETTING = "reply_keyboard"
KEYBOARD_GONE = ("Кнопок под полем ввода больше нет: всё — на главном экране. Открыть его можно из ☰ Меню слева от "
                 "поля ввода или кнопкой «🏠 Главная» под моими сообщениями.")


async def take_keyboard_away(bot, config: Config, db: Database) -> bool:
    """At startup, once: the old row goes. Only a message can take it, so one is sent and deleted at once."""
    if config.admin_chat_id is None or not await db.get_setting(KEYBOARD_SETTING):
        return False
    await notifier.remove_keyboard(bot, config, t(KEYBOARD_GONE))
    await db.set_setting(KEYBOARD_SETTING, "")
    return True


# The chats that have the ☰ menu, comma-separated: the owner's, and a former
# owner's until Telegram has taken it away.
MENU_SETTING = "menu_chat_id"
# «<owner>:<language>» of the menu that is out with nothing left to clear.
MENU_DONE_SETTING = "menu_done"


def _menu_wanted(config: Config) -> str:
    return f"{config.admin_chat_id}:{config.lang}"


async def menu_due(config: Config, db: Database) -> bool:
    """Something of the ☰ menu or of the old row did not get through."""
    return config.admin_chat_id is not None and (
        await db.get_setting(MENU_DONE_SETTING) != _menu_wanted(config) or bool(await db.get_setting(KEYBOARD_SETTING)))


async def _clear_menu(bot, scope) -> bool:
    """False: Telegram did not answer — to be tried again."""
    try:
        await bot.delete_my_commands(scope=scope)
    except (TelegramBadRequest, TelegramForbiddenError):     # no such chat any more: nothing to clear
        return True
    except AiogramError as e:          # an old list left behind must not cost the owner the new one
        logger.warning("Could not clear an old ☰ menu: %s", type(e).__name__)
        return False
    return True


async def publish_menu(bot, config: Config, db: Database) -> None:
    """Telegram's ☰ menu, in the owner's chat alone — a stranger who finds the
    bot is offered nothing, nor is a former owner. Sent again when the
    language changes."""
    await db.set_setting(MENU_DONE_SETTING, "")
    owner = str(config.admin_chat_id)
    former = [c for c in (await db.get_setting(MENU_SETTING) or "").split(",") if c and c != owner]
    cleared = await _clear_menu(bot, BotCommandScopeDefault())
    left = [c for c in former if not await _clear_menu(bot, BotCommandScopeChat(chat_id=int(c)))]
    if config.admin_chat_id is None:
        await db.set_setting(MENU_SETTING, ",".join(left))
        return
    await db.set_setting(MENU_SETTING, ",".join([owner, *left]))
    await bot.set_my_commands(
        [BotCommand(command="menu", description=t(ui.HOME_BUTTON_TEXT)), BotCommand(command="how", description=t(ui.ABOUT_BUTTON_TEXT))],
        scope=BotCommandScopeChat(chat_id=config.admin_chat_id))
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    if cleared and not left:
        await db.set_setting(MENU_DONE_SETTING, _menu_wanted(config))


async def try_publish_menu(bot, config: Config, db: Database) -> bool:
    """The ☰ menu is a convenience: Telegram refusing it must not break a tap."""
    try:
        await publish_menu(bot, config, db)
    except AiogramError as e:
        logger.warning("Could not publish the ☰ menu: %s", type(e).__name__)
        return False
    return True


async def move_to_menu(bot, config: Config, db: Database) -> bool:
    """At startup, and while menu_due(): the ☰ menu, and only then the old row of buttons goes —
    its note sends the owner to that menu. False: to be tried again."""
    if not await try_publish_menu(bot, config, db):
        return False
    try:
        await take_keyboard_away(bot, config, db)
    except AiogramError as e:
        logger.warning("Could not take the old buttons away: %s", type(e).__name__)
        return False
    return True


async def restore_owner(config: Config, db: Database) -> None:
    """At startup: the owner from the DB unless ADMIN_CHAT_ID pins one. With
    neither, the bot waits for its first /start and sends nothing until then."""
    if config.admin_chat_id is not None:
        return
    stored = await db.get_setting(OWNER_SETTING)
    if stored:
        config.set_owner(int(stored))
        logger.info("Owner restored from the database")
    else:
        logger.warning("No owner yet: the first /start claims the bot")


# The chat language once it was chosen at runtime — in ⚙️ Настройки, or by the
# owner's Telegram at the first /start. It wins over BOT_LANG (chat beats .env).
LANG_SETTING = "bot_lang"


async def restore_language(config: Config, db: Database) -> None:
    """At startup: the language kept in the database, when there is one."""
    stored = await db.get_setting(LANG_SETTING)
    if stored in LANGUAGES and stored != config.lang:
        config.set_lang(stored)
        set_language(stored)


async def _switch_language(config: Config, db: Database, lang: str) -> None:
    await db.set_setting(LANG_SETTING, lang)
    config.set_lang(lang)
    set_language(lang)


# Telegram languages whose speakers read Russian far more often than English
# (until the bot speaks them): the bot stays Russian, and a schedule nobody set
# moves to the country's zone instead of Moscow's.
RUSSIAN_READERS = {
    "uz": "Asia/Tashkent",
    "kk": "Asia/Almaty",
    "ky": "Asia/Bishkek",
    "tg": "Asia/Dushanbe",
    "be": "Europe/Minsk",
}


async def adopt_owner_language(code: str | None, config: Config, db: Database) -> tuple[bool, bool]:
    """The bot was just claimed and nobody chose a language — BOT_LANG is empty
    and the chat never set one: the owner's Telegram decides. Russian stays
    Russian; Uzbek, Kazakh, Kyrgyz, Tajik and Belarusian stay Russian too and
    a schedule nobody set moves to that country's zone (RUSSIAN_READERS); any
    other language becomes English, and a schedule nobody set moves to the
    English default zone (UTC). Returns (the language switched, the zone was set)."""
    if (os.getenv("BOT_LANG") or "").strip() or await db.get_setting(LANG_SETTING):
        return False, False
    base = (code or "ru").lower().split("-")[0]
    if base == "ru":
        return False, False
    if base in RUSSIAN_READERS:
        if await zone_chosen(db):
            return False, False
        await db.set_setting("report_tz", RUSSIAN_READERS[base])
        await db.set_setting(AUTO_TZ_KEY, "1")
        return False, True
    await _switch_language(config, db, "en")
    if await zone_chosen(db):
        return True, False
    await db.set_setting("report_tz", DEFAULT_TZ["en"])
    await db.set_setting(AUTO_TZ_KEY, "1")
    return True, True


async def _answer(query, text: str | None = None, show_alert: bool = False) -> None:
    """query.answer() that survives a press made while the bot was restarting:
    Telegram refuses to answer an old query, but the action itself still runs."""
    try:
        await query.answer(text, show_alert=show_alert)
    except TelegramBadRequest as e:
        reason = str(e).lower()
        if "query is too old" not in reason and "query id is invalid" not in reason:
            raise
        logger.info("Late callback answer skipped: %s", e)


async def _deny(update: Update) -> None:
    if update.callback_query:
        await _answer(update.callback_query, t("⛔ Доступ запрещён."), show_alert=True)
    elif update.message:
        await update.message.answer(t("⛔ Доступ запрещён."))


def _admin_only(handler):
    @functools.wraps(handler)
    async def wrapper(update: Update, context: Context):
        if not _is_admin(update, context.bot_data["config"]):
            await _deny(update)
            return None
        return await handler(update, context)

    return wrapper


async def drop_stale_messages(update: Update, context: Context) -> None:
    """Runs before every handler. A message queued during a deploy restart is
    handled; one older than PENDING_MAX_AGE is dropped, so a message from hours
    ago doesn't fire. Button presses carry no send time and always pass."""
    message = update.message
    if message is None or message.date is None or utcnow() - message.date <= PENDING_MAX_AGE:
        return
    logger.info("Dropping a message queued for %s", utcnow() - message.date)
    raise Stop


def _watch(context: Context) -> comments.Watch:
    return context.bot_data.setdefault("comments_watch", comments.Watch())


async def on_group_update(update: Update, context: Context) -> None:
    """Runs first, before every other handler. Nothing from a group or a
    channel reaches the owner-only handlers (they would answer «⛔ Доступ
    запрещён» to every comment). A new message in the channel's discussion
    group is reviewed in the background, so a slow classifier never holds up
    the owner's chat; a join, a leave, a post or a reaction in the channel is
    recorded (bot/monitors/channel.py)."""
    chat = chat_of(update)
    edited = getattr(update, "edited_message", None)
    if chat is None or chat.type == ChatType.PRIVATE:
        if edited is not None:
            # The owner fixed a typo in an old message: not a new command.
            raise Stop
        return
    config, db = _deps(context)
    message = update.message or edited
    if message is not None and chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        context.app.spawn(
            comments.review(context.bot, config, db, _watch(context), message, edited=edited is not None),
            update,
        )
        if edited is None:
            context.app.spawn(
                replies.on_group_message(context.bot, config, db, _watch(context), message), update,
            )
    elif (reaction := getattr(update, "message_reaction", None)) is not None:
        await replies.on_reaction(context.bot, config, db, _watch(context), reaction)
    elif chat.type == ChatType.CHANNEL:
        if (promoted := getattr(update, "my_chat_member", None)) is not None:
            await _offer_channel(context, promoted)
        await channel.record(db, config, update)
    raise Stop


_ADMIN_STATUSES = (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)


async def _offer_channel(context: Context, change) -> None:
    """The owner has just made the bot an admin of a channel, and no channel
    is connected: one message with a button that connects it (ui.channel_offer).
    A change of rights, someone else's doing or a second channel says nothing."""
    config, db = _deps(context)
    promoted = (change.new_chat_member.status in _ADMIN_STATUSES
                and change.old_chat_member.status not in _ADMIN_STATUSES)
    by_owner = change.from_user is not None and change.from_user.id == config.admin_chat_id
    if promoted and by_owner and not config.telegram_channel_id:
        screen = ui.channel_offer(change.chat.title or str(change.chat.id), change.chat.id)
        await notifier.send(context.bot, config, db, screen.text, reply_markup=screen.keyboard)


async def on_error(update: object, context: Context) -> None:
    """Log every unhandled error; tell the admin when their own action failed."""
    logger.error("Unhandled error", exc_info=context.error)
    config: Config = context.bot_data["config"]
    if isinstance(update, Update) and _is_admin(update, config):
        try:
            await context.bot.send_message(
                chat_id=config.admin_chat_id,
                text=t(
                    "⚠️ Что-то пошло не так ({error}). Попробуй ещё раз; подробности — в логах бота."
                ).format(error=type(context.error).__name__),
                # The menu the error interrupted may be far up the chat.
                reply_markup=cb.actions_markup((cb.HOME,)),
            )
        except Exception:
            logger.exception("Error notice send failed")


# ---------------------------------------------------------------------------
# Shared actions
# ---------------------------------------------------------------------------

def collect_lock(bot_data: dict) -> asyncio.Lock:
    """The one lock around a collection: the 🔄 button and the scheduler's
    daily run (bot/scheduler.py) share it, so two collections never overlap."""
    return bot_data.setdefault("collect_lock", asyncio.Lock())


def _collect_lock(context: Context) -> asyncio.Lock:
    return collect_lock(context.bot_data)


async def _collect_now(
    context: Context, show: Callable[[ui.Screen], Awaitable[None]]
) -> bool:
    """Collect, showing the progress and then the fresh home screen; False
    while another collection runs — a double tap, or the scheduler's daily
    run — so nothing is collected twice."""
    config, db = _deps(context)
    lock = _collect_lock(context)
    if lock.locked():
        return False
    async with lock:
        await show(ui.loading())
        try:
            outcome = await collect_and_report(context.bot, config, db)
        except Exception:
            logger.exception("Manual collection failed")
            await show((await ui.home(db, config)).noted(
                t("⚠️ Собрать данные не получилось — подробности в логах. Ниже последние сохранённые.")
            ))
            return True
        await show(await ui.home(db, config))
        await send_alerts(context.bot, config, db, outcome)
    return True


async def _apply_schedule(context: Context) -> None:
    """Move the running daily job to the stored report time and zone."""
    config, db = _deps(context)
    scheduler = context.bot_data.get("scheduler")
    if scheduler is not None:
        await reschedule(scheduler, db, config)


async def _set_report_time(context: Context, hour: int, minute: int) -> None:
    config, db = _deps(context)
    await save_schedule(db, config, time=(hour, minute))
    await _apply_schedule(context)


async def _set_report_tz(context: Context, tz: ZoneInfo) -> str:
    """Switch the zone. A schedule the owner set keeps its moment: its time,
    and its days when that crosses midnight, are told in the new zone. A
    schedule nobody set — the default, Saturday 08:00 — is the time on the
    owner's clock, so it simply moves to the new zone: the greeting and the
    guide promise the report in the owner's morning, and keeping the moment
    of 08:00 UTC put it at 13:00 in Tashkent and 03:00 in New York (1.20.2).
    Returns the note."""
    config, db = _deps(context)
    old = await get_report_tz(db, config)
    if await db.get_setting("report_time") or await db.get_setting("report_dow"):
        dow, hour, minute = ui.shift_schedule(*await get_report_schedule(db, config), old, tz)
        await db.set_setting("report_dow", dow)
        await db.set_setting("report_time", f"{hour:02d}:{minute:02d}")
        moved = True
    else:
        moved = False
    await db.set_setting("report_tz", tz.key)
    await db.set_setting(AUTO_TZ_KEY, "")        # the owner chose it now
    await _apply_schedule(context)
    if tz.key == old.key or not moved:
        return t("✅ Часовой пояс: {tz}").format(tz=ui.tz_name(tz))
    return t(
        "✅ Часовой пояс: {tz}. Отчёт придёт в тот же момент, что и раньше, — ниже его время по этому поясу"
    ).format(tz=ui.tz_name(tz))


def _parse_count(text: str) -> int | None:
    """A follower count as people type it: «4520», «4 520», «4,520», «4.520»."""
    digits = re.sub(r"[\s,.  ]", "", text.strip())
    return int(digits) if digits.isdigit() else None


async def _save_linkedin(db: Database, config: Config, count: int) -> ui.Screen:
    await db.upsert("linkedin", count, source="manual")
    return (await ui.home(db, config)).noted(t("✅ LinkedIn: {count} — сохранено").format(count=_fmt(count)))


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

# Every screen that needs only the database and the config, by its id. A
# button shows it in place of the menu it sits on, a bottom button as a reply,
# an alert's button (open:<id>) as a new message below the alert.
_SCREENS = {
    cb.HOME: ui.home,
    cb.STATUS: ui.checks_screen,
    cb.DYNAMICS: ui.dynamics,
    cb.SECURITY: ui.security,
    cb.CHANNEL: ui.channel_screen,
    cb.COMMENTS: ui.comments_screen,
    cb.REPLIES: ui.replies_screen,
    cb.INBOX: ui.inbox_screen,
    cb.CONNECTIONS: ui.connections,
    cb.WATCHDOG: ui.watchdog_screen,
    cb.REPUTATION: ui.reputation_screen,
    cb.MAIL: ui.mail_screen,
    cb.LEAKS: ui.leaks_screen,
    cb.LINKCHECK: ui.linkcheck_screen,
    cb.SETTINGS: ui.settings,
    cb.MONITORS: ui.checks_screen,           # «🧩 Мониторинги» until 1.35.0
    cb.LINKEDIN: ui.linkedin,
    cb.INSTAGRAM: ui.instagram,
    cb.ABOUT: lambda db, config: ui.how_screen(),        # «📖 Как я работаю»
    cb.ICONS: lambda db, config: ui.how_screen(),        # «❓ Значки» until 1.35.0
    cb.OPEN_TIME: ui.report_time,
    cb.OPEN_TZ: ui.timezone,
    cb.OPEN_WHEN: ui.when_to_write,
}


async def _screen(context, screen_id: str) -> ui.Screen | None:
    builder = _SCREENS.get(screen_id)
    if builder is None:
        return None
    config, db = _deps(context)
    screen = builder(db, config)
    return await screen if inspect.isawaitable(screen) else screen


async def _reply_screen(update: Update, context: Context, screen_id: str) -> None:
    await _reply(update, await _screen(context, screen_id))


def _cb_screen(screen_id: str):
    """A button that only shows a screen, whatever follows its id."""
    async def route(press, context, args: list[str]) -> None:
        await _show(press.query, await _screen(context, screen_id))

    return route


async def cmd_start(update: Update, context: Context) -> None:
    config, db = _deps(context)
    claimed = adopted = False
    user = user_of(update)
    if config.admin_chat_id is None and user is not None:
        # The first person to say /start owns the bot (BOT_PRINCIPLES §5);
        # ADMIN_CHAT_ID in the environment pins or changes the owner.
        config.set_owner(user.id)
        await db.set_setting(OWNER_SETTING, str(user.id))
        logger.info("Owner claimed by the first /start")
        claimed = True
        adopted, zone_set = await adopt_owner_language(
            getattr(user, "language_code", None), config, db
        )
        if adopted or zone_set:
            await _apply_schedule(context)
    if not _is_admin(update, config):
        await update.message.answer(t("Это личный бот: он отвечает только своему владельцу."))
        return
    await try_publish_menu(context.bot, config, db)
    # A bot without a network says where to start and opens 🔌 Подключения
    # instead of an empty report — also when ADMIN_CHAT_ID made the claim needless.
    fresh = not platforms.enabled(config)
    await update.message.answer(ui.welcome(claimed, fresh))
    if adopted:
        await _reply(update, ui.language_note())
    if fresh:
        await _reply(update, (await ui.connections(db, config)).noted(t(ui.FIRST_NETWORK)))
    else:
        await _reply(update, await ui.home(db, config))
    await start.tell_wrong_settings(context.bot, config, db)


async def _send_summary(context: Context) -> None:
    """«🧾 Итоги недели»: the weekly report now, as messages of
    their own below the home screen — the same as on the report days."""
    config, db = _deps(context)
    await send_report(context.bot, config, db, asked=True)


async def _unmute(context: Context) -> None:
    """Lift the mute and deliver what it held back right away, not in a minute."""
    config, db = _deps(context)
    await notifier.set_mute(db, None)
    await notifier.flush_queue(context.bot, config, db)


@_admin_only
async def _reply_button(update: Update, context: Context) -> None:
    """A button of the row that is gone: it answers as before, and goes."""
    text = update.message.text or ""
    await update.message.answer(t(KEYBOARD_GONE), reply_markup=ReplyKeyboardRemove())
    screen_id = cb.HOME if text in HOME_LABELS else cb.ABOUT
    await _reply_screen(update, context, screen_id)


@_admin_only
async def cmd_menu(update: Update, context: Context) -> None:
    """/menu and /how — the two lines of the ☰ menu."""
    how = (update.message.text or "").lower().startswith("/how")
    await _reply_screen(update, context, cb.ABOUT if how else cb.HOME)


async def _store_cookie(update: Update, context: Context, cookie: str) -> None:
    """The message after «🔑 Прислать cookie»."""
    config, db = _deps(context)
    # Don't leave the secret sitting in chat history — delete it before any
    # check can bail out early. Replies go to the chat: the message is gone.
    message = update.message
    note = await _out_of_chat(update, "🟠 Удалить сообщение с cookie не получилось — удали его из чата вручную.")

    if len(cookie) < 50:
        await message.answer(t("❌ Это не похоже на cookie: значение слишком короткое.") + note)
        return

    if not config.linkedin_profile_url:
        await message.answer(t("❌ Не задан LINKEDIN_PROFILE_URL — не на чем проверить cookie.") + note)
        return

    await message.answer(t("⏳ Проверяю cookie…"))

    prev_row = await db.get_latest("linkedin")
    prev = prev_row["count"] if prev_row else None
    async with aiohttp.ClientSession() as session:
        count, source = await collect_linkedin(
            session,
            profile_url=config.linkedin_profile_url,
            li_at=cookie,
            prev=prev,
        )

    if count is None:
        reason = (
            t("LinkedIn отклонил cookie")
            if source == "cookie_expired"
            else t("не удалось получить число подписчиков (подробности в логах)")
        )
        await message.answer(
            t(
                "❌ Cookie не сохранён: {reason}.\n"
                "Проверь, что значение скопировано целиком, без лишних символов."
            ).format(reason=reason) + note
        )
        return

    await db.set_setting("linkedin_li_at", cookie)
    await db.set_setting("linkedin_li_at_set_at", utcnow().isoformat())
    await db.set_setting("cookie_expired_alerted", "0")  # fresh cookie — re-arm the alert

    # Same guards as the daily collect: the page carries other profiles'
    # counters too, so the first number is confirmed by the owner, and a value
    # far from the stored one must not become the new baseline.
    if prev is None:
        fetched = t(
            "Проверка вернула {count}. Это первое значение — сверь его со страницей профиля и введи сам: «🔢 Ввести число вручную» ниже."
        ).format(count=_fmt(count), raw=count)
    elif plausible_count(prev, count):
        await db.upsert("linkedin", count, source="cookie")
        fetched = t("Проверка прошла: {count} подписчиков.").format(count=_fmt(count))
    else:
        fetched = t(
            "Проверка вернула {count} — слишком далеко от прошлого {prev}, число не записано. "
            "Если оно верное, введи его: «🔢 Ввести число вручную» ниже."
        ).format(count=_fmt(count), prev=_fmt(prev), raw=count)
    screen = (await ui.linkedin(db, config)).noted(t("✅ Cookie сохранён. {fetched}").format(fetched=fetched) + note)
    await _send(message, screen)


async def _store_token(update: Update, context: Context, token: str) -> None:
    """The message after «🔑 Прислать токен»."""
    config, db = _deps(context)
    # The token is a secret: out of the chat history before any check can bail out.
    message = update.message
    note = await _out_of_chat(update, "🟠 Удалить сообщение с токеном не получилось — удали его из чата вручную.")

    if len(token) < 50:
        await message.answer(t("❌ Это не похоже на токен: значение слишком короткое.") + note)
        return

    if not config.instagram_username:
        await message.answer(t("❌ Сначала подключи Instagram: ⚙️ → 🔌 Подключения → «➕ Instagram».") + note)
        return

    await message.answer(t("⏳ Проверяю токен…"))

    expiry = None
    async with aiohttp.ClientSession() as session:
        try:
            user_id = await ig.resolve_account(session, token, config.instagram_username)
            user = await ig.fetch_user(session, token, user_id) if user_id else None
            # How long it lives, for the screen below; never raises, None when Meta won't say.
            expiry = await ig.token_expiry(session, token) if user else None
        except ig.InstagramAuthError:
            user_id = user = None
            reason = t("Instagram отклонил токен")
        except Exception:
            logger.exception("Instagram token check failed")
            user_id = user = None
            reason = t("не удалось связаться с Instagram (подробности в логах)")
        else:
            reason = (
                t(
                    "токен выдан не для @{username} — проверь @username в «🔌 Подключения» "
                    "и какой аккаунт добавлен в приложение Meta"
                ).format(username=config.instagram_username)
                if user_id is None
                else t("Instagram не ответил (подробности в логах)")
            )

    if user_id is None or user is None:
        await message.answer(
            t(
                "❌ Токен не сохранён: {reason}.\n"
                "Проверь, что значение скопировано целиком, без лишних символов."
            ).format(reason=reason) + note
        )
        return

    username = str(user.get("username") or config.instagram_username)
    await ig.store_token(db, token, user_id, config.instagram_username)
    await db.set_setting(ig.EXPIRES_KEY, expiry or "")
    await db.set_setting("instagram_token_alerted", "0")  # a fresh token re-arms the alerts
    await db.set_setting(ig.EXPIRY_ALERTED_KEY, "0")
    try:
        count = int(user["followers_count"])
    except (KeyError, TypeError, ValueError):
        count = None
    if count is not None:
        await db.upsert("instagram", count, source="api")
        fetched = t("Проверка прошла: @{username}, {count} подписчиков.").format(username=username, count=_fmt(count))
    else:
        fetched = t("Проверка прошла: @{username}, но число подписчиков API не вернул.").format(username=username)
    screen = (await ui.instagram(db, config)).noted(t("✅ Токен сохранён. {fetched}").format(fetched=fetched) + note)
    await _send(message, screen)


async def _store_watchdog(update: Update, context: Context, text: str) -> bool:
    """The message after «🔗 Прислать ссылку»: a live test ping, and the
    address is kept only when the watchdog took it. False keeps the step
    open — the next paste is answered, not left in the chat."""
    config, db = _deps(context)
    # The address is a secret: out of the chat history before any check.
    message = update.message
    note = await _out_of_chat(update, "🟠 Удалить сообщение со ссылкой не получилось — удали его из чата вручную.")
    address = watchdog.parse(text)
    if address is None:
        screen = ui.input_retry(
            t("❌ Нужна ссылка https://…, например https://hc-ping.com/… из healthchecks.io. "
              "Пришли её ещё раз или нажми «✖️ Отмена».") + note
        )
        await _ask_again(message, context, screen)
        return False
    await message.answer(t("⏳ Отмечаюсь у сторожа…"))
    error = await watchdog.probe(address)
    if error is not None:
        screen = ui.input_retry(
            t("❌ Сторож не на связи: {reason}. Проверь, что ссылка скопирована целиком и check не удалён, "
              "и пришли её ещё раз — или нажми «✖️ Отмена».").format(reason=watchdog.reason(error)) + note
        )
        await _ask_again(message, context, screen)
        return False
    await watchdog.save(db, address)
    screen = (await ui.watchdog_screen(db, config)).noted(
        t("✅ Сторож подключён и на связи ({who}). Дальше отмечаюсь после каждого ежедневного сбора.").format(
            who=watchdog.name(address)
        ) + note
    )
    await _send(message, screen)
    return True


async def _store_rep_key(update: Update, context: Context, monitor_id: str, value: str) -> bool:
    """A reputation source's read-only key (🔎 Репутация → 🔑): out of the
    chat first, then a live test call, kept only when the source answered.
    False keeps the step open."""
    config, db = _deps(context)
    message = update.message
    note = await _out_of_chat(update)
    source = reputation.BY_MONITOR[monitor_id]
    await message.answer(t("⏳ Проверяю ключ…"))
    async with aiohttp.ClientSession() as session:
        error, seen = await source.module.check(session, value.strip())
    if error is not None:
        screen = ui.input_retry(
            t("❌ {source} не принял ключ: {reason}. Пришли его ещё раз или нажми «✖️ Отмена».").format(
                source=t(source.label), reason=reputation.reason(error, seen)) + note
        )
        await _ask_again(message, context, screen)
        return False
    await db.set_setting(monitors.BY_ID[monitor_id].secret, value.strip())
    await reputation.forget_failure(db, monitor_id)
    screen = (await ui.reputation_screen(db, config)).noted(
        t("✅ {source} подключён: {seen}").format(source=t(source.label), seen=seen) + note
    )
    await _send(message, screen)
    return True


async def _store_leak_key(update: Update, context: Context, value: str) -> bool:
    """Have I Been Pwned's key (🔓 Утечки почты → 🔑): out of the chat first,
    then a request on HIBP's test address, kept only when HIBP took it.
    False keeps the step open."""
    config, db = _deps(context)
    message = update.message
    note = await _out_of_chat(update)
    await message.answer(t("⏳ Проверяю ключ…"))
    async with aiohttp.ClientSession() as session:
        error = await leaks.check_key(session, value)
    if error is not None:
        screen = ui.input_retry(
            t("❌ HIBP не принял ключ: {reason}. Пришли его ещё раз или нажми «✖️ Отмена».").format(
                reason=leaks.reason(error)) + note
        )
        await _ask_again(message, context, screen)
        return False
    await db.set_setting(leaks.KEY, value.strip())
    await leaks.forget_failure(db)
    tail = "" if await leaks.emails(db) else " " + t("Теперь пришли почты: «📧 Почты».")
    screen = (await ui.leaks_screen(db, config)).noted(t("✅ Ключ HIBP принят.") + tail + note)
    await _send(message, screen)
    return True


async def _store_lc_key(update: Update, context: Context, source: str, value: str) -> bool:
    """A link-check database's key (🔗 Проверка ссылок → 🔑): out of the chat
    first, then a test request, kept only when the database took it. False
    keeps the step open."""
    config, db = _deps(context)
    message = update.message
    note = await _out_of_chat(update)
    label = t(linkcheck.LABELS[source])
    await message.answer(t("⏳ Проверяю ключ…"))
    async with aiohttp.ClientSession() as session:
        error = await linkcheck.sources.try_key(session, source, value)
    if error is not None:
        screen = ui.input_retry(
            t("❌ {source} не принял ключ: {reason}. Пришли его ещё раз или нажми «✖️ Отмена».").format(
                source=label, reason=linkcheck.reason(error)) + note
        )
        await _ask_again(message, context, screen)
        return False
    await db.set_setting(linkcheck.KEYS[source], value.strip())
    screen = (await ui.linkcheck_screen(db, config)).noted(
        t("✅ {source} подключён: проверяю ссылки и по нему.").format(source=label) + note)
    await _send(message, screen)
    return True


async def _restore_document(context: Context, document) -> str:
    """Merge a backup file into the live DB; returns the note to show."""
    config, db = _deps(context)
    if document.file_size and document.file_size > RESTORE_MAX_BYTES:
        return t("❌ Файл больше 20 МБ — Telegram не даст боту его скачать.")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "backup.db")
        await context.bot.download(document, path)
        try:
            result = await db.restore_from(path)
            await connections.restore(config, db)   # networks the backup connected from the chat
        except ValueError as e:
            return t("❌ Не похоже на бэкап этого бота: {error}.").format(error=e)
    # The backup may carry another report time: apply it to the running job.
    await _apply_schedule(context)
    period = f"{result['first']} — {result['last']}" if result["first"] else t("пусто")
    return t(
        "✅ Восстановлено, добавлено записей: {added}. Всего: {total} ({period})."
    ).format(added=_fmt(result["added"]), total=_fmt(result["total"]), period=period)


@_admin_only
async def cmd_restore(update: Update, context: Context) -> None:
    """Merge a backup back in: reply /restore to the backup message,
    send the .db file with the caption /restore — or just send the file and
    confirm with the button (on_document)."""
    config, db = _deps(context)

    message = update.message
    replied = message.reply_to_message
    document = message.document or (replied.document if replied else None)
    if document is None:
        await message.answer(
            t(
                "Чтобы вернуть историю, пришли файл бэкапа (его даёт «📦 Бэкап сейчас») и подтверди кнопкой, "
                "или ответь на него командой /restore.\n\n"
                "Данные из бэкапа добавятся к текущим: уже собранное не перезапишется."
            )
        )
        return
    if document.file_size and document.file_size > RESTORE_MAX_BYTES:
        await message.answer(t("❌ Файл больше 20 МБ — Telegram не даст боту его скачать."))
        return
    await message.answer(t("⏳ Восстанавливаю…"))
    note = await _restore_document(context, document)
    if note.startswith("❌"):
        await message.answer(note)
        return
    await _reply(update, (await ui.home(db, config)).noted(note))


def _looks_like_backup(document) -> bool:
    name = (getattr(document, "file_name", None) or "").lower()
    mime = (getattr(document, "mime_type", None) or "").lower()
    return name.endswith((".db", ".sqlite", ".sqlite3")) or mime in ("application/x-sqlite3", "application/vnd.sqlite3")


@_admin_only
async def on_document(update: Update, context: Context) -> None:
    """A file without a caption: a database file is offered for a restore
    with one button (the file used to be ignored in silence); anything else
    gets a hint."""
    if _may_be_a_key(update.message):
        # The Search Console key comes as a file from Google Cloud: taken as
        # if it was pasted into «🔑 Google».
        before = _dialogs(context)
        asked = context.user_data.get("awaiting") == "rep_google" and await _in_dialog(AWAITING_INPUT)(update, context)
        raw = (await context.bot.download(update.message.document)).read().decode("utf-8", errors="replace")
        if reputation.google.parse_key(raw) is not None:
            await _google_key_file(update, context, raw, before, asked)
            return
    if _looks_like_backup(update.message.document):
        await update.message.reply(
            t("Это бэкап базы? Могу вернуть из него историю — уже собранное не перезапишется."),
            reply_markup=ui.restore_prompt(),
        )
        return
    await update.message.answer(
        t("Не знаю, что делать с этим файлом. Бэкап базы (.db) я восстановлю — пришли его и подтверди кнопкой.")
    )


def _may_be_a_key(message: Message) -> bool:
    document = message.document
    name = (getattr(document, "file_name", None) or "").lower()
    return name.endswith(".json") and (document.file_size or 0) <= KEY_FILE_MAX_BYTES


async def _google_key_file(update: Update, context: Context, raw: str, before: tuple[_Dialog | None, int],
                           asked: bool) -> None:
    """The file is the value «🔑 Google» waits for, taken like any other. Sent
    without the button, it is the button and the value at once. `before` is how
    the dialogs stood when the file came, and `asked` — the open one waited for
    it: another button may have been pressed while it was read, and then the
    file is for nobody, also when that input is over by now."""
    dialog = before[0]
    if not asked:
        if _dialogs(context) == before:
            dialog = _open_dialog(context, AWAITING_INPUT)
            context.user_data["awaiting"] = "rep_google"
        else:
            dialog = _Dialog(state=AWAITING_INPUT, over=True)

    async def store(update: Update, context: Context) -> int:
        return END if await _store_rep_key(update, context, "rep_google", raw) else AWAITING_INPUT
    await _take(update, context, store, dialog, "rep_google")


async def _not_understood(update: Update, context: Context) -> None:
    """The hint, and the home screen it speaks of."""
    await update.message.answer(t(NOT_UNDERSTOOD))
    await _reply_screen(update, context, cb.HOME)


@_admin_only
async def on_unknown_command(update: Update, context: Context) -> None:
    """Anything but /start, /restore and the two lines of the ☰ menu."""
    await _not_understood(update, context)


@_admin_only
async def on_unknown_text(update: Update, context: Context) -> None:
    """Anything typed or forwarded outside a step: a message with a link is
    a link to check (🔗 Проверка ссылок); other text is not understood."""
    if await _answer_inbox(update, context):
        return
    if await _check_links(update, context):
        return
    if update.message.text is None:     # a photo or a file without a link: nothing to say, as before
        return
    await _not_understood(update, context)


# ---------------------------------------------------------------------------
# 📥 Входящие (bot/inbox.py): the cards' buttons and the owner's answers
# ---------------------------------------------------------------------------

async def _answer_inbox(update: Update, context: Context) -> bool:
    """The owner's reply to a 📥 card (or to its «✍️ Ответить» prompt, a
    follow-up, a draft): the words go to the visitor from the contact bot and
    the item stops waiting. False when the message answers nothing of 📥."""
    config, db = _deps(context)
    message = update.message
    original = getattr(message, "reply_to_message", None)
    if original is None or not message.text or not _is_admin(update, config):
        return False
    item = await db.inbox_by_message(original.message_id)
    if item is None:
        return False
    if await db.inbox_blocked(item["source"], item["sender"]):   # any of their items blocked: all are
        await message.answer(t("🚫 Этот отправитель в спаме — ответ не отправлен."))
        return True
    if item["source"] != inbox.TG:
        await message.answer(t("На письмо отвечай из почты, потом нажми на карточке «✅ Ответил»."))
        return True
    result = await inbox_bot.send(context.bot_data, item, message.text)
    if result == inbox_bot.SENT:
        await inbox.remember_answer(db, item, message.text)
        closed = await inbox.close(context.bot, config, db, item["id"], inbox.ANSWERED, seen=item["updated_at"])
        note = t("✅ Отправил: {who}.").format(who=inbox.who(item))
        if closed and closed["status"] == inbox.WAITING:     # they wrote again while it was sending
            note += " " + t("Пока отправлял, человек дописал — карточка ждёт ответа.")
    elif result == inbox_bot.BLOCKED:
        await inbox.close(context.bot, config, db, item["id"], inbox.DONE)
        note = t("❌ Не доставлено: человек остановил бота. Карточка закрыта.")
    elif result == inbox_bot.OFF:
        note = t("❌ Не отправил: бот для сайтов не запущен — «📥 Входящие».")
    else:
        note = t("⚠️ Не отправил: Telegram не ответил. Ответь на карточку ещё раз через минуту.")
    await message.answer(note)
    return True


async def _cb_inbox(press: _Press, context, args: list[str]) -> None:
    """ib — the screen; under a card: ib:r (✍️ Ответить), ib:d (💬 Черновик),
    ib:i (🤝 Позвать в личку), ib:k (✅ Готово / ✅ Ответил), ib:s → ib:S (🚫 Спам,
    asked first) or ib:b (back); ib:o — the card again, below."""
    config, db = _deps(context)
    if not args:
        await _show(press.query, await ui.inbox_screen(db, config))
        return
    action = args[0]
    item = await db.inbox_item(int(args[1])) if len(args) > 1 and args[1].isdigit() else None
    if item is None:
        await press.answer(t("Этого обращения больше нет."))
        return
    if action == "o":
        await press.answer(t("Карточка — ниже"))
        await inbox.deliver(context.bot, config, db, item["id"], force=True)
        return
    waiting = item["status"] == inbox.WAITING
    if not waiting and action in ("r", "d", "i", "k", "s", "S"):
        await press.answer(t("Уже закрыто: {status}").format(status=t(inbox.STATUS_LABELS.get(item["status"], ""))))
        await inbox.redraw(context.bot, config, item)
        return
    message = getattr(press.query, "message", None)
    if action == "r" and item["source"] == inbox.TG:
        await press.answer()
        prompt = await context.bot.send_message(
            config.admin_chat_id, t("✍️ Ответ для {who} — следующим сообщением.").format(who=inbox.who(item)),
            reply_markup=ForceReply(selective=True, input_field_placeholder=t("Ответ")),
        )
        await db.link_inbox_message(prompt.message_id, item["id"])
    elif action == "d" and config.anthropic_api_key:
        await press.answer(t("✍️ Пишу черновик…"))
        try:
            draft = await inbox.draft(config, db, item)
        except Exception as e:
            logger.warning("Inbox draft failed: %s", type(e).__name__)
            await context.bot.send_message(config.admin_chat_id, t("⚠️ Черновик не получился — попробуй ещё раз."))
            return
        if not draft:
            text = t("Похоже на спам — черновика нет.")
        else:
            text = t("💬 Черновик — нажми, чтобы скопировать, поправь и ответь на это сообщение:") + \
                f"\n\n<code>{esc(draft)}</code>"
        sent = await context.bot.send_message(
            config.admin_chat_id, text, parse_mode=ParseMode.HTML,
            reply_parameters=ReplyParameters(message_id=item["card_id"], allow_sending_without_reply=True))
        await db.link_inbox_message(sent.message_id, item["id"])
    elif action == "i" and item["source"] == inbox.TG:
        owner = await context.bot.get_chat(config.admin_chat_id)
        if not getattr(owner, "username", None):
            await press.answer(t("У тебя в Telegram нет @username — позвать в личку не выйдет."), )
            return
        result = await inbox_bot.invite(context.bot_data, item, owner.username)
        if result != inbox_bot.SENT:
            await press.answer(t("Не отправил: человек остановил бота или бот для сайтов не запущен."))
            return
        await press.answer(t("🤝 Позвал в личку"))
        await inbox.close(context.bot, config, db, item["id"], inbox.DM)
    elif action == "k":
        status = inbox.DONE if item["source"] == inbox.TG else inbox.ANSWERED
        await press.answer(t("✅ Закрыто"))
        await inbox.close(context.bot, config, db, item["id"], status)
    elif action == "s" and message is not None:
        await press.answer()
        await context.bot.edit_message_reply_markup(chat_id=message.chat.id, message_id=message.message_id, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=t("🚫 Да, спам — больше не показывать"), callback_data=f"{cb.INBOX}:S:{item['id']}"),
            InlineKeyboardButton(text=t("← Назад"), callback_data=f"{cb.INBOX}:b:{item['id']}"),
        ]]))
    elif action == "S":
        await press.answer(t("🚫 Спам: от этого отправителя больше ничего не покажу"))
        await inbox.close(context.bot, config, db, item["id"], inbox.BLOCKED)
    elif action == "b" and message is not None:
        await press.answer()
        await context.bot.edit_message_reply_markup(chat_id=message.chat.id, message_id=message.message_id,
                                                    reply_markup=inbox.buttons(item, bool(config.anthropic_api_key)))
    else:
        await press.answer(t(STALE_BUTTON))


async def _store_inbox_token(update: Update, context: Context, value: str) -> bool:
    """The message after «🔑 Подключить бота» on 📥 Входящие: out of the chat,
    a token by its shape, not SocialTracker's own; the contact bot starts with
    it at once — Telegram's answer is the live check. «-» stops the bot set
    here (one in the hosting settings starts again). False — ask again."""
    config, db = _deps(context)
    message = update.message

    async def done(note: str) -> bool:
        await _reply(update, (await ui.inbox_screen(db, config)).noted(note))
        return True

    if value.strip() == connections.REMOVE:
        await connections.remove(config, db, "inbox_bot_token")
        await inbox_bot.start(context.app)
        return await done(t("Отключил бота, заданного в чате. Если токен задан в настройках хостинга — работает он."))
    note = await _out_of_chat(update)
    token = connections.bot_token(value)
    if token is None or token == config.bot_token:
        await _ask_again(message, context, ui.input_retry(
            (t("❌ Это токен самого SocialTracker — нужен токен другого, нового бота.") if token
             else t("❌ Это не похоже на токен бота: он выглядит как 123456:AA… — его даёт @BotFather."))
            + note + "\n" + t("Пришли токен ещё раз или нажми «✖️ Отмена».")))
        return False
    previous = await db.get_setting(connections.KEYS["inbox_bot_token"])   # the chat's own, not .env's
    await connections.save(config, db, inbox_bot_token=token)
    username = await inbox_bot.start(context.app)
    if username is None:
        if previous:
            await connections.save(config, db, inbox_bot_token=previous)
        else:
            await connections.remove(config, db, "inbox_bot_token")
        await inbox_bot.start(context.app)
        await _ask_again(message, context, ui.input_retry(t("❌ Telegram не принял токен: проверь, что он скопирован целиком и не "
                                           "отозван.") + note + "\n" + t("Пришли токен ещё раз или нажми «✖️ Отмена».")))
        return False
    return await done(t("✅ Бот @{name} работает. Ссылка для сайтов: t.me/{name}").format(name=username) + note)


async def _check_links(update: Update, context: Context) -> bool:
    """The answer for each link in the message — never opening one; False
    when it holds none."""
    config, db = _deps(context)
    message = update.message
    links = linkcheck.links_of(message)
    if not links and message.text and _BARE_SITE.match(message.text.strip()):
        links = [(message.text.strip(), None)]          # a bare «пример.рф» Telegram did not mark as a link
    if not links:
        return False
    sent = await message.answer(t("⏳ Проверяю — по самому адресу и по базам, без перехода по ссылке…"))
    answers = await linkcheck.check_links(db, links)
    text = "\n\n— — —\n\n".join(answers) if answers else t("Это не похоже на ссылку.")
    await sent.edit_text(text, link_preview_options=NO_PREVIEW)
    return True


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------

class _Press:
    """A button press, answered exactly once: with a short confirmation
    where a route gives one, otherwise silently when the route is done."""

    def __init__(self, query):
        self.query = query
        self.answered = False

    async def answer(self, text: str | None = None) -> None:
        if not self.answered:
            self.answered = True
            await _answer(self.query, text)


Route = Callable[[_Press, Context, list[str]], Awaitable[None]]


async def _cb_now(press: _Press, context, args: list[str]) -> None:
    if _collect_lock(context).locked():
        await press.answer(t("Уже собираю данные — подожди несколько секунд"))
        return
    await press.answer()  # before the collection: it takes seconds

    async def show(screen: ui.Screen) -> None:
        await _show(press.query, screen)

    await _collect_now(context, show)


async def _cb_summary(press: _Press, context, args: list[str]) -> None:
    await press.answer(t("🧾 Итоги недели — ниже"))
    await _send_summary(context)


async def _cb_chart(press: _Press, context, args: list[str]) -> None:
    config, db = _deps(context)
    chart = await _build_chart_png(db)
    if chart is None:
        await press.answer(t("Для графика пока мало данных: нужно хотя бы два дня"))
        return
    await press.answer(t("График — ниже"))
    await context.bot.send_photo(chat_id=config.admin_chat_id, photo=BufferedInputFile(chart, "chart.png"), caption=t(CHART_CAPTION))


async def _cb_table(press: _Press, context, args: list[str]) -> None:
    """tbl[:<platform>[:<days>]]; anything off falls back to all platforms, 7 days."""
    config, db = _deps(context)
    platform = args[0] if args and args[0] in ("all", *PLATFORM_IDS) else "all"
    days = int(args[1]) if len(args) > 1 and args[1].isdigit() else 7
    if not 1 <= days <= HISTORY_MAX_DAYS:
        days = 7
    await _show(press.query, await ui.table(db, config, platform, days))


async def _cb_security(press: _Press, context, args: list[str]) -> None:
    """sec — the screen. The security checklist's buttons (sec:edit, sec:ask,
    sec:set, sec:pwd, until 1.35.0) in old messages open it too."""
    config, db = _deps(context)
    await _show(press.query, await ui.security(db, config))


async def _cb_settings(press: _Press, context, args: list[str]) -> None:
    """set | set:quiet | set:days[:<preset>] | set:day:<day> | set:time | set:hour:<h> | set:tz[:<zone>]
    | set:lang[:<ru|en>] | set:when | set:qh:<preset|off>."""
    config, db = _deps(context)
    action = args[0] if args else ""
    value = args[1] if len(args) == 2 else None
    if not args:
        screen = await ui.settings(db, config)
    elif action == "quiet" and len(args) == 1:
        quiet = not await is_quiet_mode(db, config)
        await db.set_setting("quiet_if_no_change", "1" if quiet else "0")
        await press.answer(t("Тихая неделя — одной строкой: включено") if quiet
                           else t("Тихая неделя — одной строкой: выключено"))
        screen = await ui.when_to_write(db, config)
    elif action == "lang" and len(args) == 1:
        screen = ui.language_screen(config)
    elif action == "lang" and value in ui.LANG_NAMES:
        if value == config.lang:                 # the language it already speaks: nothing to change
            screen = ui.language_screen(config)
        else:
            await _switch_language(config, db, value)
            await try_publish_menu(context.bot, config, db)     # its two lines speak the new language too
            await press.answer(t("Сохранено"))
            screen = await ui.settings(db, config)
    elif action == "when" and len(args) == 1:
        screen = await ui.when_to_write(db, config)
    elif action == "qh" and (value == "off" or value in notifier.QUIET_PRESETS):
        # Only what the screen offers: a forged «qh:25-3» must not reach the settings.
        await notifier.set_quiet_hours(db, None if value == "off" else value)
        await press.answer(t("Сохранено"))
        screen = await ui.when_to_write(db, config)
        if value == "off":
            await notifier.flush_queue(context.bot, config, db)
    elif action == "days" and len(args) == 1:
        screen = await ui.report_days(db, config)
    elif action == "days" and value is not None:
        try:
            await save_schedule(db, config, dow=normalize_dow(value))
        except ValueError:
            return
        screen = await ui.report_days(db, config)
    elif action == "day" and value in DOW_ORDER:
        dow, _, _ = await get_report_schedule(db, config)
        days = set(ui.dow_days(dow)) ^ {value}
        if not days:
            await press.answer(t("Нужен хотя бы один день"))
            return
        await save_schedule(db, config, dow=ui.dow_expr(days))
        screen = await ui.report_days(db, config)
    elif action == "time" and len(args) == 1:
        screen = await ui.report_time(db, config)
    elif action == "hour" and value is not None and value.isdigit() and int(value) <= 23:
        _, _, minute = await get_report_schedule(db, config)
        await _set_report_time(context, int(value), minute)
        tz = await get_report_tz(db, config)
        await press.answer(t("Отчёт будет приходить в {time}").format(time=ui.clock(int(value), minute, tz)))
        screen = await ui.report_time(db, config)
    elif action == "minute" and value is not None and value.isdigit() and int(value) in ui.MINUTE_CHOICES:
        _, hour, _ = await get_report_schedule(db, config)
        await _set_report_time(context, hour, int(value))
        tz = await get_report_tz(db, config)
        await press.answer(t("Отчёт будет приходить в {time}").format(time=ui.clock(hour, int(value), tz)))
        screen = await ui.report_time(db, config)
    elif action == "tz" and len(args) == 1:
        screen = await ui.timezone(db, config)
    elif action == "tz" and value is not None:
        try:
            tz = ZoneInfo(normalize_tz(value))
        except ValueError:
            return
        note = await _set_report_tz(context, tz)
        screen = (await ui.when_to_write(db, config)).noted(note)
    else:
        return
    await _show(press.query, screen)


async def _cb_monitors(press: _Press, context, args: list[str]) -> None:
    """mod — the screen; mod:<id> — toggle and back to the screen;
    mod:<id>:off — «⚙️ Не присылать такие» under an alert: a toast, the alert stays."""
    config, db = _deps(context)
    if not args:
        await _show(press.query, await ui.checks_screen(db, config))
        return
    if args[0] not in monitors.BY_ID or len(args) > 2:
        return
    label = t(monitors.BY_ID[args[0]].label)
    if len(args) == 2 and args[1] == "off":
        await monitors.set_switch(db, args[0], False)
        await press.answer(
            t("{label}: выключено. Включить снова — ⚙️ Настройки → 🩺 Проверки").format(label=label)
        )
        return
    if len(args) == 2:
        return
    on = await monitors.toggle(db, args[0])
    await press.answer(f"{label}: {t('включено') if on else t('выключено')}")
    await _show(press.query, await ui.checks_screen(db, config))


async def _cb_comments(press: _Press, context, args: list[str]) -> None:
    """cm — the screen; cm:<del|ban|ok|unban|yes>:<review id> — a card button.
    The card is re-rendered in place from the record, so a second tap or an
    old card shows the current state."""
    config, db = _deps(context)
    if not args:
        await _show(press.query, await ui.comments_screen(db, config))
        return
    if args[0] == "lim":                  # cm:lim:<n> — the daily limit; 0 — none
        if len(args) == 2 and args[1].isdigit() and int(args[1]) in comments.LIMIT_CHOICES:
            limit = int(args[1])
            await db.set_setting(comments.LIMIT_KEY, str(limit))
            await press.answer(t("Лимит: {n} в сутки").format(n=limit) if limit else t("Лимит снят"))
            await _show(press.query, await ui.comments_screen(db, config))
        return
    if args[0] == "auto":                 # cm:auto[:fraud]:<n> — remove a clear danger without asking; 0 — never
        key, choices = (comments.FRAUD_KEY, comments.FRAUD_CHOICES) if args[1:2] == ["fraud"] \
            else (comments.AUTO_KEY, comments.AUTO_CHOICES)
        if len(args) == (3 if key == comments.FRAUD_KEY else 2) and args[-1] in map(str, choices):
            await db.set_setting(key, args[-1])
            await press.answer(t("Удаляю сразу: от {n}%").format(n=args[-1]) if int(args[-1])
                               else t("Только карточка, сам не удаляю"))
            await _show(press.query, await ui.comments_screen(db, config))
        return
    if args[0] == "done":                 # 🧹 Удалил сам, and the buttons of its lines
        page: dict[str, int] = {}
        if len(args) == 3 and args[1] in ("ok", "ban", "unban") and args[2].isdigit():
            await press.answer((await comments.act(context.bot, db, int(args[2]), args[1]))[1])
            page = {"review_id": int(args[2])}
        elif len(args) == 3 and args[1] == "o" and args[2].isdigit():
            page = {"offset": int(args[2])}
        elif len(args) != 1:
            return
        await _show(press.query, await ui.removed_screen(db, config, **page))
        return
    if len(args) != 2 or not args[1].isdigit():
        return
    review, note = await comments.act(context.bot, db, int(args[1]), args[0])
    if review is None:
        await press.answer(note)
        return
    await press.answer(note)
    text, markup = comments.card(review, _watch(context).group_title)
    await _safe_edit(press.query, text, reply_markup=markup, link_preview_options=NO_PREVIEW)
    if review["unreported_since"] and review["action"]:
        await db.review_reported(review)      # the card now says how the removal ended, whether or not its first copy came


async def _cb_connections(press: _Press, context, args: list[str]) -> None:
    """conn — the screen; conn:pick:<id> — «✅ Подключить канал» under the
    offer of a channel the owner has just made the bot an admin of."""
    config, db = _deps(context)
    note = None
    if len(args) == 2 and args[0] == "pick" and connections.telegram_channel(args[1]):
        note = await _connect_channel(context, args[1])
        if note is None:
            await press.answer(t("❌ Не вижу этот канал — я всё ещё его администратор?"))
            return
    screen = await ui.connections(db, config)
    await _show(press.query, screen.noted(note) if note else screen)
    if note:
        await _offer_watchdog_now(context)


async def _cb_linkedin(press: _Press, context, args: list[str]) -> None:
    """li | li:save:<count> (confirmed after the typo check) | li:cancel of a timed-out prompt."""
    config, db = _deps(context)
    if not args:
        screen = await ui.linkedin(db, config)
    elif len(args) == 2 and args[0] == "save" and args[1].isdigit():
        screen = await _save_linkedin(db, config, int(args[1]))
        await press.answer(t("Сохранено"))
    elif args == ["cancel"]:
        screen = await ui.home(db, config)
    else:
        return
    await _show(press.query, screen)


def _report_lock(context: Context) -> asyncio.Lock:
    return context.bot_data.setdefault("reputation_lock", asyncio.Lock())


async def _cb_reputation(press: _Press, context, args: list[str]) -> None:
    """rep — the screen; rep:now — «🔄 Обновить»: the sources asked
    again and the screen redrawn with what they said (until 1.32.0 a report
    of its own came as a message). Cloudflare answers one query a second
    (bot/reputation/cloudflare.py, PAUSE), about two minutes a zone: the press
    says so in a message of its own, since a toast is gone in a second and the
    owner saw «nothing happened» (1.20.4); the message goes once the screen
    shows the numbers."""
    config, db = _deps(context)
    if args == ["now"]:
        lock = _report_lock(context)
        if lock.locked():
            await press.answer(t("⏳ Уже обновляю цифры — экран обновится сам"))
            return
        async with lock:
            await press.answer()
            slow = await monitors.is_on(db, config, "rep_ai")
            wait = await context.bot.send_message(chat_id=config.admin_chat_id, text=t(
                "⏳ Обновляю цифры репутации. Cloudflare отдаёт данные по запросу в секунду, так что это около "
                "двух минут на каждый сайт в нём; экран выше обновится сам."
            ) if slow else t("⏳ Обновляю цифры репутации — несколько секунд."))
            try:
                await reputation.update(db, config)
            finally:
                with contextlib.suppress(AiogramError):
                    await context.bot.delete_message(chat_id=config.admin_chat_id, message_id=wait.message_id)
    await _show(press.query, await ui.reputation_screen(db, config))


async def _cb_watchdog(press: _Press, context, args: list[str]) -> None:
    """wd — the screen; wd:test — a live ping now; wd:off — asked first; wd:off:yes — off."""
    config, db = _deps(context)
    if args == ["test"]:
        address = await watchdog.url(db, config)
        if not address:
            return
        error = await watchdog.probe(address)
        await watchdog.record(db, error)
        await press.answer(t("✅ Сторож на связи") if error is None else watchdog.reason(error))
        screen = await ui.watchdog_screen(db, config)
    elif args == ["off"]:
        screen = ui.watchdog_off_confirm(fallback=bool(config.healthcheck_url))
    elif args == ["off", "yes"]:
        await watchdog.forget(db)
        await press.answer(t("Сторож отключён"))
        screen = await ui.watchdog_screen(db, config)
    elif not args:
        screen = await ui.watchdog_screen(db, config)
    else:
        return
    await _show(press.query, screen)


async def _cb_leaks(press: _Press, context, args: list[str]) -> None:
    """leak — the screen; leak:now — the check now, not waiting for the week."""
    config, db = _deps(context)
    if args == ["now"]:
        if not await db.get_setting(leaks.KEY) or not await leaks.emails(db):
            # A button of an older screen: say why nothing runs, and show the screen as it is now.
            await press.answer(t("Для проверки нужны ключ HIBP и почты"))
        else:
            await press.answer(t("⏳ Проверяю — по несколько секунд на почту"))
            await leaks.run(context.bot, config, db, force=True)
    elif args:
        return
    await _show(press.query, await ui.leaks_screen(db, config))


async def _cb_replies(press: _Press, context, args: list[str]) -> None:
    """rp — the screen; rp:draft — drafts for the oldest waiting comments;
    rp:scan — the past of YouTube, Instagram and GitHub read now;
    rp:clear — asks, rp:clear:yes:<id> — the waiting comments it counted (id ≤ <id>) marked answered;
    rp:o:<n> — the list from its n-th comment."""
    config, db = _deps(context)
    note = ""
    if args == ["draft"]:
        if not config.anthropic_api_key or not await db.awaiting():
            await press.answer(t("Для черновиков нужны ключ Claude и комментарии без ответа"))
        else:
            await press.answer(t("✍️ Пишу черновики — несколько секунд"))
            try:
                written = await replies.make_drafts(config, db)
            except Exception as e:   # the API, a malformed answer: say so, keep the screen
                logger.warning("Reply drafts failed: %s", type(e).__name__)
                note = t("Черновики не получились ({error}) — попробуй ещё раз.").format(error=type(e).__name__)
            else:
                first, *more = ui.drafts_screens(written)
                await _show(press.query, first)
                for screen in more:
                    await context.bot.send_message(config.admin_chat_id, screen.text, **_markup(screen))
                return
    elif args == ["scan"]:
        if not await monitors.is_on(db, config, replies.MONITOR_ID):
            await press.answer(t("Сначала включи «Комментарии без ответа» в 🧩 Мониторингах"))
        else:
            await press.answer(t("🔎 Собираю — до пары минут"))
            note = ui.scan_note(config, await replies.poll(config, db, deep=True))
    elif args == ["voice"]:
        await _show(press.query, ui.voice_clear_confirm())
        return
    elif args in (["voice", "off"], ["voice", "on"]):
        enabled = args[1] == "on"
        await replies.set_voice_enabled(db, enabled)
        note = t("Сбор примеров включён.") if enabled else t("Примеры удалены. Сбор остановлен.")
    elif args == ["clear"]:
        await _show(press.query, await ui.replies_clear_confirm(db))
        return
    elif len(args) == 3 and args[:2] == ["clear", "yes"] and args[2].isdigit():
        done = await db.resolve_all_awaiting(upto=int(args[2]))
        note = t("Отметил отвеченными: {n}.").format(n=done)
    elif len(args) == 2 and args[0] == "o" and args[1].isdigit():
        await _show(press.query, await ui.replies_screen(db, config, int(args[1])))
        return
    elif args:
        return
    screen = await ui.replies_screen(db, config)
    await _show(press.query, screen.noted(note) if note else screen)


async def _cb_linkcheck(press: _Press, context, args: list[str]) -> None:
    """lc — the screen; lc:off:<source> — that database's key removed."""
    config, db = _deps(context)
    note = ""
    if len(args) == 2 and args[0] == "off" and args[1] in linkcheck.KEYS:
        await db.set_setting(linkcheck.KEYS[args[1]], "")
        note = t("Ключ {source} убран.").format(source=t(linkcheck.LABELS[args[1]]))
    elif args:
        return
    screen = await ui.linkcheck_screen(db, config)
    await _show(press.query, screen.noted(note) if note else screen)


async def _cb_mail(press: _Press, context, args: list[str]) -> None:
    """mail — the screen; mail:off:<box|wk> — asked first; mail:off:<box|wk>:yes — off."""
    config, db = _deps(context)
    if not args:
        screen = await ui.mail_screen(db, config)
    elif len(args) == 2 and args[0] == "off" and args[1] in ("box", "wk"):
        screen = ui.mail_off_confirm(args[1])
    elif args == ["off", "box", "yes"]:
        await mailbox.disconnect(config, db)
        await press.answer(t("Ящик отключён"))
        screen = await ui.mail_screen(db, config)
    elif args == ["off", "wk", "yes"]:
        await connections.remove(config, db, "security_mail_url", "security_mail_token")
        await press.answer(t("Воркер отключён"))
        screen = await ui.mail_screen(db, config)
    else:
        return
    await _show(press.query, screen)


async def _cb_open(press: _Press, context, args: list[str]) -> None:
    """open:<screen> — the screen as a new message, so the alert it was
    pressed on stays in the chat as it is."""
    config, db = _deps(context)
    screen = await _screen(context, args[0]) if args else None
    if screen is None:
        await press.answer(t(STALE_BUTTON))
        screen = await ui.home(db, config)
    await context.bot.send_message(chat_id=config.admin_chat_id, text=screen.text, **_markup(screen))


async def _cb_digest(press: _Press, context, args: list[str]) -> None:
    """dg:<id> — «ℹ️ N» under a digest: that message whole, below the digest,
    with its time and its own buttons; the digest stays as it is."""
    config, db = _deps(context)
    came = await notifier.open_line(context.bot, config, db, int(args[0])) if args and args[0].isdigit() else None
    if came is None:
        await press.answer(
            t("Полного текста уже нет: я храню его {days} дн. после сводки.").format(days=HELD_KEEP_DAYS)
        )
    elif not came:
        await press.answer(t("Telegram не принял сообщение — нажми ещё раз."))


async def _cb_more(press: _Press, context, args: list[str]) -> None:
    """more:<id>:<tag> — «ℹ️ Подробнее» under a short 🟠 (BOT_PRINCIPLES §3):
    the same message grows to the whole alert, the button goes, the others
    stay; a message Telegram no longer lets edit gets the whole below it."""
    config, db = _deps(context)
    text = await db.alert_details(int(args[0])) if len(args) == 2 and args[0].isdigit() else None
    if text is not None and notifier.details_tag(text) != args[1]:
        text = None             # the number was given out again after a restore: not this alert's
    if text is None:
        await press.answer(t("Подробностей уже нет: я храню их для последних {n} тревог.").format(n=DETAILS_MAX))
        return
    message = getattr(press.query, "message", None)
    if isinstance(message, Message) and len(text) <= notifier.TELEGRAM_LIMIT:
        rows = [[b for b in row if b.callback_data != press.query.data]
                for row in (message.reply_markup.inline_keyboard if message.reply_markup else [])]
        rows = [row for row in rows if row]
        try:
            await _safe_edit(press.query, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None,
                             link_preview_options=NO_PREVIEW)
            return
        except TelegramBadRequest:
            pass                # no longer editable: below it
    # Gone, too old (InaccessibleMessage) or longer than one message: below it, in parts that fit.
    for part in chunks(text, notifier.TELEGRAM_LIMIT):
        await context.bot.send_message(chat_id=config.admin_chat_id, text=part, link_preview_options=NO_PREVIEW)


async def _cb_mine(press: _Press, context, args: list[str]) -> None:
    """me:<signal id> — «✅ Это я» under a security 🔴: the sign is the owner's.
    The alert says so under its text and loses the button; the same sign of
    the account comes silent for a day (bot/hijack.py)."""
    _, db = _deps(context)
    row = await hijack.label_mine(db, int(args[0])) if args and args[0].isdigit() else None
    if row is None:
        await press.answer(t("Этого события уже нет в журнале"))
        return
    await press.answer(t("✅ Отмечено: это ты"))
    message = getattr(press.query, "message", None)
    if not isinstance(message, Message):        # gone, or too old for Telegram to show what it says
        return
    markup = message.reply_markup
    if markup is not None:
        rows = [r for r in markup.inline_keyboard if not any((b.callback_data or "").startswith(f"{cb.MINE}:") for b in r)]
        markup = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    note = t("✅ Отмечено: это ты. Такое же событие этого аккаунта ближайшие сутки пришлю без звука.")
    text = message.text
    with contextlib.suppress(AiogramError):
        if text and len(text) + len(note) + 2 <= 4096:
            await _safe_edit(press.query, f"{text}\n\n{note}", reply_markup=markup, link_preview_options=NO_PREVIEW)
        else:
            await message.edit_reply_markup(reply_markup=markup)


async def _cb_mute(press: _Press, context, args: list[str]) -> None:
    """mute — the «🔕 Помолчать…» picker; mute:<1h|4h|8h|1d> | mute:off — a
    toast; under an alert the alert stays; with :home — pressed on the home
    screen or the picker — the home screen follows, and its own line says
    until when (until 1.27.0 a note above it said so a second time)."""
    config, db = _deps(context)
    if not args:
        await _show(press.query, ui.mute_picker())
        return
    if args[0] not in ("off", *ui.MUTE_CHOICES) or len(args) > 2:
        return
    if args[0] == "off":
        await _unmute(context)
        note = t("🔔 Снова пишу обо всём.")
    else:
        await notifier.set_mute(db, notifier.parse_duration(args[0]))
        note = t("🔕 Молчу до {until}.").format(until=await notifier.mute_until_local(db, config))
    await press.answer(note)
    if len(args) == 2 and args[1] == cb.HOME:
        await _show(press.query, await ui.home(db, config))


async def _cb_restore(press: _Press, context, args: list[str]) -> None:
    """restore:yes | restore:no under a .db file: the file is the message the
    prompt replied to."""
    config, db = _deps(context)
    if args == ["no"]:
        await _show(press.query, (await ui.home(db, config)).noted(t("Отменено.")))
        return
    if args != ["yes"]:
        return
    original = getattr(getattr(press.query, "message", None), "reply_to_message", None)
    document = getattr(original, "document", None)
    if document is None:
        await press.answer(t("Файл не нашёл — пришли его заново или ответь на него командой /restore"))
        return
    await press.answer(t("⏳ Восстанавливаю…"))
    note = await _restore_document(context, document)
    await _show(press.query, (await ui.home(db, config)).noted(note))


async def _cb_backup(press: _Press, context, args: list[str]) -> None:
    """The database file now — before a migration or an experiment."""
    config, db = _deps(context)
    await press.answer(t("📦 Отправляю бэкап…"))
    await _send_backup(context.bot, config, db)
    # On its own, not in the file's caption: the file may be forwarded, the address is a key.
    if address := backup_link.url(config.bot_token):
        screen = ui.backup_address(address)
        await context.bot.send_message(chat_id=config.admin_chat_id, text=screen.text, **_markup(screen))


_ROUTES: dict[str, Route] = {
    ui.HOME: _cb_screen(cb.HOME),
    ui.NOW: _cb_now,
    ui.DYNAMICS: _cb_screen(cb.DYNAMICS),
    ui.CHART: _cb_chart,
    ui.TABLE: _cb_table,
    ui.SECURITY: _cb_security,
    ui.SETTINGS: _cb_settings,
    ui.MONITORS: _cb_monitors,
    ui.LINKEDIN: _cb_linkedin,
    ui.INSTAGRAM: _cb_screen(cb.INSTAGRAM),
    cb.ABOUT: _cb_screen(cb.ABOUT),
    cb.ICONS: _cb_screen(cb.ICONS),
    ui.COMMENTS: _cb_comments,
    ui.CHANNEL: _cb_screen(cb.CHANNEL),
    cb.CONNECTIONS: _cb_connections,
    cb.WATCHDOG: _cb_watchdog,
    cb.REPUTATION: _cb_reputation,
    cb.LEAKS: _cb_leaks,
    cb.REPLIES: _cb_replies,
    cb.LINKCHECK: _cb_linkcheck,
    cb.SUMMARY: _cb_summary,
    cb.STATUS: _cb_screen(cb.STATUS),
    cb.MAIL: _cb_mail,
    cb.INBOX: _cb_inbox,
    cb.OPEN: _cb_open,
    cb.DIGEST: _cb_digest,
    cb.MORE: _cb_more,
    cb.MINE: _cb_mine,
    cb.MUTE: _cb_mute,
    cb.BACKUP: _cb_backup,
    cb.RESTORE: _cb_restore,
}


async def on_callback(update: Update, context: Context) -> None:
    query = update.callback_query
    config, db = _deps(context)

    # Check before answering: _deny answers with an alert, and a query can be answered only once.
    if not _is_admin(update, config):
        await _deny(update)
        return

    press = _Press(query)
    head, *args = (query.data or "").split(":")
    route = _ROUTES.get(head)
    try:
        if route is None:
            await press.answer(t(STALE_BUTTON))
            await _show(query, await ui.home(db, config))
        else:
            await route(press, context, args)
    finally:
        await press.answer()


# ---------------------------------------------------------------------------
# LinkedIn inline-input conversation
# ---------------------------------------------------------------------------

async def li_conv_start(update: Update, context: Context) -> int:
    config, db = _deps(context)
    if not _is_admin(update, config):
        await _deny(update)
        return END

    query = update.callback_query
    await _answer(query)
    await _show(query, await ui.linkedin_prompt(db))
    return LI_AWAITING_NUMBER


async def li_conv_number(update: Update, context: Context) -> int:
    config, db = _deps(context)
    if not _is_admin(update, config):
        await _deny(update)
        return END

    count = _parse_count(update.message.text or "")
    if count is None:
        await _ask_again(update.message, context, ui.linkedin_retry())
        return LI_AWAITING_NUMBER

    prev_row = await db.get_latest("linkedin")
    if prev_row is not None and not plausible_count(prev_row["count"], count):
        await _reply(update, ui.linkedin_confirm(prev_row["count"], count))
        return END

    await _reply(update, await _save_linkedin(db, config, count))
    return END


async def li_conv_cancel(update: Update, context: Context) -> int:
    config, db = _deps(context)
    screen = await ui.home(db, config)
    if update.callback_query:
        await _answer(update.callback_query, t("Отменено"))
        await _show(update.callback_query, screen)
    elif update.message:
        await _reply(update, screen.noted(t("Отменено.")))
    return END


async def li_conv_menu(update: Update, context: Context) -> int:
    """An old reply button pressed mid-conversation — abandon the input and do what it says."""
    await _reply_button(update, context)
    return END


async def li_conv_command(update: Update, context: Context) -> int:
    """/menu or /how mid-conversation: the same."""
    await cmd_menu(update, context)
    return END


async def li_conv_other_button(update: Update, context: Context) -> int:
    """Another button pressed mid-conversation: it wins, the input is abandoned."""
    await on_callback(update, context)
    return END


# ---------------------------------------------------------------------------
# Text-input conversations: a cookie, a token, a time zone — by button
# ---------------------------------------------------------------------------

async def input_conv_start(update: Update, context: Context) -> int:
    """«🔑 Прислать cookie», «🔑 Прислать токен», «✏️ Другой пояс…»: ask for
    the value as the next message, the way the LinkedIn number is asked for."""
    config, db = _deps(context)
    if not _is_admin(update, config):
        await _deny(update)
        return END
    query = update.callback_query
    kind = INPUT_KINDS.get(query.data or "")
    context.user_data["awaiting"] = kind        # before anything is sent: the prompt may arrive and its answer be lost
    await _answer(query)
    if kind is None:
        return END
    # «✏️ <network>»: what the next message would replace.
    platform = BY_ID.get(kind.removeprefix("conn_")) if kind.startswith("conn_") else None
    current = platform.target(config) if platform and platform.enabled(config) else None
    await _show(query, ui.input_prompt(kind, current))
    return AWAITING_INPUT


async def input_conv_value(update: Update, context: Context) -> int:
    config, db = _deps(context)
    if not _is_admin(update, config):
        await _deny(update)
        return END
    kind = context.user_data.get("awaiting")
    value = (update.message.text or "").strip()
    origin = getattr(update.message, "forward_origin", None)
    if kind == "conn_telegram" and getattr(origin, "type", None) == MessageOriginType.CHANNEL:
        value = str(origin.chat.id)            # a post forwarded from the channel names it, private or not
    if kind == "cookie":
        await _store_cookie(update, context, value)
    elif kind == "token":
        await _store_token(update, context, value)
    elif kind == "tz":
        name = ui.zone_from_text(value)
        if name is None:
            await _ask_again(update.message, context, ui.input_retry_tz())
            return AWAITING_INPUT
        note = await _set_report_tz(context, ZoneInfo(name))
        await _reply(update, (await ui.when_to_write(db, config)).noted(note))
    elif kind == "watchdog" and not await _store_watchdog(update, context, value):
        return AWAITING_INPUT
    elif kind == "rep_words":
        sent = reputation.parse_words(value, limit=None)
        words = sent[:reputation.MAX_WORDS]
        await db.set_setting(reputation.WORDS_KEY, ", ".join(words))
        note = t("✅ Брендовые слова: {words}").format(words=", ".join(words)) if words else t("Брендовые слова убраны")
        if len(sent) > len(words):          # until 1.23.0 the rest was dropped without a word
            note += "\n" + t("Не вошли — больше {n} слов не беру: {rest}").format(
                n=reputation.MAX_WORDS, rest=", ".join(sent[len(words):]))
        await _reply(update, (await ui.reputation_screen(db, config)).noted(note))
    elif kind == "leak_emails":
        found = leaks.parse_emails(value)
        await db.set_setting(leaks.EMAILS_KEY, ", ".join(found))
        await leaks.forget_removed(db, found)
        note = t("✅ Почты для проверки: {emails}").format(emails=", ".join(found)) if found else t("Почты убраны")
        await _reply(update, (await ui.leaks_screen(db, config)).noted(note))
    elif kind == "lc_url":
        if not await _check_links(update, context):
            await _ask_again(update.message, context, ui.input_retry(t("В этом сообщении нет ссылки. Пришли ссылку или перешли "
                                                   "сообщение с ней — или нажми «✖️ Отмена».")))
            return AWAITING_INPUT
    elif kind in LC_KEY_KINDS and not await _store_lc_key(update, context, LC_KEY_KINDS[kind], value):
        return AWAITING_INPUT
    elif kind == "leak_key" and not await _store_leak_key(update, context, value):
        return AWAITING_INPUT
    elif kind in reputation.BY_MONITOR and not await _store_rep_key(update, context, kind, value):
        return AWAITING_INPUT
    elif kind is not None and kind.startswith("conn_"):
        if await _store_connection(update, context, kind, value):
            return AWAITING_INPUT
    elif kind == "inbox_token" and not await _store_inbox_token(update, context, value):
        return AWAITING_INPUT
    elif kind is not None and kind.startswith("mail_"):
        if await _store_mail(update, context, kind, value):
            return AWAITING_INPUT
    return END


# What «-» forgets for each network, and what its first collection needs next.
_CONN_ATTRS = {
    "conn_telegram": ("telegram_channel_id",),
    "conn_youtube": ("youtube_channel_id", "youtube_api_key"),
    "conn_youtube_key": ("youtube_channel_id", "youtube_api_key"),
    "conn_instagram": ("instagram_username",),
    "conn_linkedin": ("linkedin_profile_url",),
    "conn_github": ("github_username",),
}


async def _keep_first_count(db: Database, platform: str, count: int) -> None:
    """A network connected from the chat has just been counted: while it has
    no value yet, that count is today's. Otherwise 🔌 Подключения said «первый
    сбор ещё не был» right under «сейчас N», and the home screen had no data
    until the next daily collection."""
    if await db.get_latest(platform) is None:
        await db.upsert(platform, count)


async def _offer_watchdog_now(context: Context) -> None:
    """After a network is connected from the chat, below the screen that says
    so: the watchdog, once ever (scheduler.offer_watchdog_once)."""
    config, db = _deps(context)
    try:
        await offer_watchdog_once(context.bot, config, db)
    except Exception:
        logger.exception("Watchdog offer failed")


async def _connect_channel(context: Context, channel: str) -> str | None:
    """Count the channel's subscribers and connect it: the line that says so,
    by the channel's title, or None when Telegram doesn't show the bot the channel."""
    config, db = _deps(context)
    count = await collect_telegram(context.bot, channel)
    if count is None:
        return None
    title, admin = await channel_info(context.bot, channel)
    await connections.save(config, db, telegram_channel_id=channel)
    await connections.remember_title(db, channel, title)
    await _keep_first_count(db, "telegram", count)
    note = t("✅ Telegram-канал {channel} подключён: сейчас {count}.").format(
        channel=f"«{title}»" if title else channel, count=_fmt(count))
    if not admin:
        note += " " + t("Чтобы видеть вступления, посты и реакции, добавь меня в администраторы канала.")
    return note + _tip("telegram")


def _tip(platform_id: str) -> str:
    """The once-only advice under «✅ … подключён» (1.35.0, instead of the
    security checklist): where the network's 2FA is turned on. Not tracked."""
    return "\n\n" + t(BY_ID[platform_id].security_tip)


async def _store_connection(update: Update, context: Context, kind: str, value: str) -> str | None:
    """The message after «➕ <network>» on 🔌 Подключения: the value is
    checked — with a live request where there is one — kept in the database
    and put to work at once. Returns the kind to keep asking for (a value
    that was not taken, or YouTube's second step), None when the step is over."""
    config, db = _deps(context)
    message = update.message

    async def again(note: str, step: str = kind) -> str:
        screen = ui.input_retry(note)
        context.user_data["awaiting"] = step        # before it is asked for: the answer to the request may be lost
        await _ask_again(message, context, screen)
        return step

    async def done(note: str) -> None:
        await _reply(update, (await ui.connections(db, config)).noted(note))

    if kind == "conn_anthropic":
        return await _store_claude_key(update, context, value)
    if value == connections.REMOVE and kind != "conn_youtube_key":
        await connections.remove(config, db, *_CONN_ATTRS[kind])
        context.user_data.pop("conn_youtube_channel", None)
        await done(t("Убрал то, что было задано в чате. Если сеть задана в настройках хостинга — действует она."))
        return None

    if kind == "conn_telegram":
        channel = connections.telegram_channel(value)
        if channel is None and connections.invite_link(value):
            return await again(t(
                "❌ По ссылке-приглашению я не узнаю, какой это канал. Перешли сюда любой пост из канала "
                "— или нажми «✖️ Отмена»."
            ))
        if channel is None:
            return await again(t(
                "❌ Нужен @username канала или ссылка t.me/…, а у закрытого канала — любой его пост, "
                "пересланный сюда. Пришли ещё раз или нажми «✖️ Отмена»."
            ))
        note = await _connect_channel(context, channel)
        if note is None:
            return await again(t(
                "❌ Не вижу канал {channel}. Проверь имя и добавь меня в администраторы канала, "
                "потом пришли его ещё раз — или нажми «✖️ Отмена»."
            ).format(channel=channel))
        await done(note)
        await _offer_watchdog_now(context)
    elif kind == "conn_youtube":
        channel = connections.youtube_channel(value)
        if channel is None:
            return await again(t("❌ Нужен id канала — 24 знака, начинается с UC (YouTube → Настройки → Расширенные настройки), или ссылка youtube.com/channel/UC…. Пришли ещё раз или нажми «✖️ Отмена»."))
        context.user_data["conn_youtube_channel"] = channel
        if config.youtube_api_key:        # the key is already there (.env or an earlier step): check the pair now
            return await _store_connection(update, context, "conn_youtube_key", config.youtube_api_key)
        return await again(ui.prompt_text("conn_youtube_key"), "conn_youtube_key")
    elif kind == "conn_youtube_key":
        channel = context.user_data.get("conn_youtube_channel") or config.youtube_channel_id
        typed = value != config.youtube_api_key
        # A secret: out of the chat history before any check.
        note = await _out_of_chat(update) if typed else ""
        key = connections.youtube_key(value)
        if key is None or not channel:
            return await again(t("❌ Это не похоже на ключ YouTube Data API. Пришли его ещё раз или нажми «✖️ Отмена».") + note)
        async with aiohttp.ClientSession() as session:
            count = await collect_youtube(session, key, channel)
        if count is None:
            return await again(t(
                "❌ YouTube не отдал число подписчиков канала {channel} с этим ключом. Проверь, что в проекте включён "
                "YouTube Data API v3 и id канала верный, и пришли ключ ещё раз — или нажми «✖️ Отмена»."
            ).format(channel=channel) + note)
        context.user_data.pop("conn_youtube_channel", None)
        await connections.save(config, db, youtube_channel_id=channel, youtube_api_key=key)
        await _keep_first_count(db, "youtube", count)
        await done(t("✅ YouTube подключён: сейчас {count}.").format(count=_fmt(count)) + note + _tip("youtube"))
        await _offer_watchdog_now(context)
    elif kind == "conn_instagram":
        username = connections.instagram_username(value)
        if username is None:
            return await again(t("❌ Нужен @username Instagram или ссылка на профиль. Пришли ещё раз или нажми «✖️ Отмена»."))
        await connections.save(config, db, instagram_username=username)
        await done(t("✅ Instagram @{username} записан. Остался токен: кнопка «🟠 Instagram» ниже.").format(username=username)
                   + _tip("instagram"))
    elif kind == "conn_linkedin":
        url = connections.linkedin_url(value)
        if url is None:
            return await again(t("❌ Нужна ссылка на профиль вида linkedin.com/in/…. Пришли ещё раз или нажми «✖️ Отмена»."))
        await connections.save(config, db, linkedin_profile_url=url)
        await done(t("✅ Профиль LinkedIn записан. Дальше — cookie или число вручную: кнопка «💼 LinkedIn» ниже.")
                   + _tip("linkedin"))
    elif kind == "conn_github":
        login = connections.github_username(value)
        if login is None:
            return await again(t("❌ Нужен логин GitHub или ссылка github.com/…. Пришли ещё раз или нажми «✖️ Отмена»."))
        async with aiohttp.ClientSession() as session:
            found = await github.user(session, config, login)
            if found is None:
                return await again(t("❌ GitHub не нашёл профиль {login} или не ответил. Проверь логин и пришли ещё "
                                     "раз или нажми «✖️ Отмена».").format(login=login))
            login = found.get("login") or login       # as GitHub spells it
            await connections.save(config, db, github_username=login)
            await github_news.collect(session, config, db)      # today's stars: the baseline
        await _keep_first_count(db, "github", found["followers"])
        await done(t("✅ GitHub {login} подключён: сейчас {count}. Звёзды и форки начну сравнивать со "
                     "следующего сбора.").format(login=login, count=_fmt(found["followers"])) + _tip("github"))
        await _offer_watchdog_now(context)
    return None


# What a failed live check of a Claude key says (classifier.check_key).
_CLAUDE_KEY_ANSWERS = {
    classifier.KEY_REFUSED: "❌ Ключ не принят: проверь, что он скопирован целиком и не отозван.",
    classifier.KEY_NO_ACCESS: "❌ У ключа нет доступа к API: проверь его рабочее пространство на console.anthropic.com.",
    classifier.KEY_NO_MODEL: "❌ Ключ работает, но модель {model} ему недоступна.",
    classifier.KEY_UNCHECKED: "⚠️ Не смог проверить ключ: Anthropic сейчас не отвечает. Попробуй через пару минут.",
}


async def _store_claude_key(update: Update, context: Context, value: str) -> str | None:
    """The message after «🔑 Прислать ключ Claude» on 💬 Комментарии: out of
    the chat at once, checked live (reading the model is free), kept as a
    secret (db._SECRET_SETTINGS) and laid over the config — the next comment
    is checked with it and the log redactor masks it. «-» forgets the key set
    here; one in the hosting settings is in force again."""
    config, db = _deps(context)
    message = update.message

    async def again(note: str) -> str:
        screen = ui.input_retry(note + "\n" + t("Пришли ключ ещё раз или нажми «✖️ Отмена»."))
        await _ask_again(message, context, screen)
        return "conn_anthropic"

    async def done(note: str) -> None:
        await _reply(update, (await ui.comments_screen(db, config)).noted(note))

    if value.strip() == connections.REMOVE:
        await connections.remove(config, db, "anthropic_api_key")
        await done(t("Убрал ключ, заданный в чате. Если ключ задан в настройках хостинга — действует он."))
        return None
    note = await _out_of_chat(update)     # a secret: out of the chat history before any check
    key = connections.anthropic_key(value)
    if key is None:
        return await again(t("❌ Это не похоже на ключ Claude API: он начинается с sk-ant-.") + note)
    answer = await classifier.check_key(key, config.comments_model)
    if answer != classifier.KEY_OK:
        return await again(t(_CLAUDE_KEY_ANSWERS[answer]).format(model=config.comments_model) + note)
    await connections.save(config, db, anthropic_api_key=key)
    await done(t("✅ Ключ Claude принят: модель {model} ему доступна. Проверяю комментарии со следующего.").format(
        model=config.comments_model) + note)
    return None


async def _worker_answers(url: str, token: str) -> str:
    """A live check of a mail-worker: «ok», «token» (401) or «unreachable»."""
    try:
        async with aiohttp.ClientSession() as session, session.get(
            f"{url}/events", headers={"Authorization": f"Bearer {token}"}, timeout=aiohttp.ClientTimeout(total=20)
        ) as resp:
            if resp.status == 200:
                return "ok"
            return "token" if resp.status in (401, 403) else "unreachable"
    except Exception as e:
        logger.warning("Mail worker check failed: %s", type(e).__name__)
        return "unreachable"


async def _store_mail(update: Update, context: Context, kind: str, value: str) -> str | None:
    """The steps after «📮 Отдельный ящик» (address, then the app password)
    and «☁️ Свой воркер» (address, then the token) on ✉️ Письма безопасности.
    The secret's message leaves the chat first; each pair is checked live —
    an IMAP sign-in, a request to the worker — before it is kept and laid over
    the config. Returns the step to keep asking for, None when it is over."""
    config, db = _deps(context)
    message = update.message
    step = context.user_data

    async def again(note: str, next_kind: str = kind) -> str:
        screen = ui.input_retry(note) if next_kind == kind else ui.input_prompt(next_kind)
        if next_kind != kind and note:
            screen = screen.noted(note)
        step["awaiting"] = next_kind        # before it is asked for, as in _store_connection
        await _ask_again(message, context, screen)
        return next_kind

    async def done(note: str) -> None:
        await _reply(update, (await ui.mail_screen(db, config)).noted(note))

    if kind == "mail_box":
        if value.strip() == connections.REMOVE:
            await mailbox.disconnect(config, db)
            await done(t("Убрал ящик, заданный в чате."))
            return None
        address = mailbox.address(value)
        if address is None:
            return await again(t("❌ Это не похоже на адрес почты. Пришли его ещё раз или нажми «✖️ Отмена»."))
        if mailbox.servers_for(address) is None:
            return await again(t(
                "❌ Пока я умею только Gmail и Яндекс: адрес на gmail.com, yandex.ru, ya.ru или yandex.com. "
                "Заведи такой ящик для бота и пришли его адрес — или нажми «✖️ Отмена»."))
        step["mailbox_address"] = address
        return await again("", "mail_box_pw")
    if kind == "mail_box_pw":
        address = step.get("mailbox_address") or config.mailbox_address
        note = await _out_of_chat(update, "🟠 Удалить сообщение не получилось — удали его из чата вручную.")
        if not address:
            return await again(t("❌ Сначала адрес ящика: нажми «📮 Отдельный ящик» ещё раз.") + note)
        password = mailbox.app_password(value)
        try:
            validity, top = await asyncio.to_thread(mailbox.probe, address, password)
        except mailbox.MailboxError as e:
            if e.kind == mailbox.AUTH:
                why = t("❌ Ящик {address} не принял пароль. Нужен пароль приложения, а не пароль от почты.").format(
                    address=address)
                if mailbox.is_yandex(address):
                    why += " " + t("Яндекс: проверь, что почтовые программы (IMAP) разрешены, и учти, что новый "
                                   "пароль приложения может заработать не сразу — тогда пришли его чуть позже.")
            else:
                why = t("⚠️ Не смог достучаться до почтового сервера. Попробуй через пару минут.")
            return await again(why + " " + t("Пришли пароль ещё раз или нажми «✖️ Отмена».") + note)
        step.pop("mailbox_address", None)
        await connections.save(config, db, mailbox_address=address, mailbox_password=password)
        await mailbox.start_at(db, validity, top)
        for key in (mailbox.ERROR_KEY, mailbox.AUTH_STREAK, mailbox.NET_STREAK, mailbox.AUTH_ALERTED,
                    mailbox.NET_ALERTED):
            await db.set_setting(key, "")
        await done(t("✅ Ящик {address} подключён: читаю новые письма раз в 5 минут; то, что уже лежит в ящике, "
                     "не трогаю.").format(address=address) + note)
        return None
    if kind == "mail_worker":
        if value.strip() == connections.REMOVE:
            await connections.remove(config, db, "security_mail_url", "security_mail_token")
            await done(t("Убрал воркер, заданный в чате. Если он задан в настройках хостинга — действует он."))
            return None
        url = connections.worker_url(value)
        if url is None:
            return await again(t("❌ Нужен адрес вида https://socialbot-mail.<аккаунт>.workers.dev. Пришли ещё раз "
                                 "или нажми «✖️ Отмена»."))
        step["mail_worker_url"] = url
        return await again("", "mail_worker_token")
    if kind == "mail_worker_token":
        url = step.get("mail_worker_url") or config.security_mail_url
        note = await _out_of_chat(update, "🟠 Удалить сообщение не получилось — удали его из чата вручную.")
        token = value.strip()
        if not url or not token:
            return await again(t("❌ Сначала адрес воркера: нажми «☁️ Свой воркер» ещё раз.") + note)
        answer = await _worker_answers(url, token)
        if answer == "token":
            return await again(t("❌ Воркер не принял токен. Пришли тот, что задан у воркера, или нажми «✖️ Отмена».")
                               + note)
        if answer != "ok":
            return await again(t("⚠️ Воркер не ответил. Проверь адрес и пришли токен ещё раз — или нажми «✖️ Отмена».")
                               + note)
        step.pop("mail_worker_url", None)
        await connections.save(config, db, security_mail_url=url, security_mail_token=token)
        await done(t("✅ Воркер подключён: забираю у него письма раз в 5 минут.") + note)
        return None
    return None


async def input_conv_cancel(update: Update, context: Context) -> int:
    context.user_data.pop("awaiting", None)
    context.user_data.pop("conn_youtube_channel", None)
    context.user_data.pop("mailbox_address", None)
    context.user_data.pop("mail_worker_url", None)
    return await li_conv_cancel(update, context)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

async def note_reaction(update: Update, context: Context) -> None:
    """The owner pressed a button under a message of the bot or replied to it: it was of use (bot/noise.py)."""
    config, db = _deps(context)
    if not _is_admin(update, config) or getattr(chat_of(update), "id", None) != config.admin_chat_id:
        return
    query = update.callback_query
    if query is not None:
        if query.message is not None:
            await noise.pressed(db, query.message.message_id, query.data or "")
    elif update.message is not None and update.message.reply_to_message is not None:
        await noise.pressed(db, update.message.reply_to_message.message_id)


async def _words(message: Message) -> bool:
    return message.text is not None and not is_command(message)


async def _said(message: Message) -> bool:
    """Text, or a forwarded message that may carry none (a post for «➕ Telegram»); a file with a key is on_document's."""
    return (message.text is not None or message.forward_origin is not None) and not (is_command(message) or _may_be_a_key(message))


async def _command(message: Message) -> bool:
    return is_command(message)


DIALOG = "dialog"           # in user_data: the _Dialog that is open
# What the next message of an input is when it is no secret, nor is one asked for after it: it stays in the chat.
_NO_SECRETS = frozenset({"tz", "rep_words", "leak_emails", "lc_url",
                         "conn_telegram", "conn_instagram", "conn_linkedin", "conn_github"})


@dataclasses.dataclass(eq=False)
class _Dialog:
    """One press of a button that asks for a value, until the value is taken,
    the owner leaves it or is silent too long. Asking again is the same dialog."""
    state: int = END
    until: float = 0.0
    over: bool = False
    opened: ClassVar[int] = 0       # how many so far: only the owner has them
    at_work: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)     # its values are taken one at a time

    def wait_for(self, state: int) -> None:
        self.state, self.until = state, time.monotonic() + LI_CONV_TIMEOUT


def _dialogs(context: Context) -> tuple[_Dialog | None, int]:
    """The dialog that is open and how many there have been: the same pair
    later means that none was opened or ended since."""
    return context.user_data.get(DIALOG), _Dialog.opened


def _in_dialog(*states: int):
    async def check(_event, context: Context) -> bool:
        dialog = context.user_data.get(DIALOG)
        # While its value is being checked it is the bot that is silent, not the owner.
        return dialog is not None and dialog.state in states and (
            dialog.at_work.locked() or time.monotonic() < dialog.until)
    return check


def _end_dialog(context: Context) -> None:
    context.user_data.pop("awaiting", None)
    dialog = context.user_data.pop(DIALOG, None)
    if dialog is not None:
        dialog.over = True


def _open_dialog(context: Context, state: int) -> _Dialog:
    """In place of the one that is open."""
    _end_dialog(context)
    dialog = context.user_data[DIALOG] = _Dialog()
    _Dialog.opened += 1
    dialog.wait_for(state)
    return dialog


def _opens(handler, state: int):
    """A button that opens a dialog, and at once: the owner may answer the
    prompt before Telegram's reply to it comes, and it stays open if that
    reply never does."""
    async def step(update: Update, context: Context) -> None:
        dialog = _open_dialog(context, state)
        if await handler(update, context) == END and not dialog.over:
            _end_dialog(context)
    return step


def _leaves(handler):
    """Whatever takes the owner out of a dialog: it is over before the work begins, which may take minutes."""
    async def step(update: Update, context: Context) -> None:
        _end_dialog(context)
        await handler(update, context)
    return step


async def _take(update: Update, context: Context, handler, dialog: _Dialog, kind: str | None) -> None:
    """A message that is the value the dialog waits for; the handler
    returns the next state. It works on a copy of what the dialog remembers,
    kept only if the dialog is still open afterwards. A second value waits for
    the check of the first; if the dialog is over by then, a secret goes to
    nobody and leaves the chat, and the rest is a message like any other."""
    kept = context.user_data
    async with dialog.at_work:
        if dialog.over:
            if dialog.state == AWAITING_INPUT and kind not in _NO_SECRETS:
                note = await _out_of_chat(update)
                await update.message.answer(t("Это сообщение я не взял: ввод уже закончен.") + note)
                return
            raise SkipHandler       # to the handlers after this one
        own, state = dict(kept), dialog.state
        try:
            state = await handler(update, dataclasses.replace(context, user_data=own))
        finally:                    # a handler that failed leaves the dialog open, at the step it had come to
            if not dialog.over:
                kept.clear()
                kept.update(own)
                if state == END:
                    _end_dialog(context)
                else:
                    dialog.wait_for(state)


def _value(number, other):
    """One handler for both kinds of dialogs: what one of them does not take must not fall to the other."""
    async def value(update: Update, context: Context) -> None:
        dialog, kind = context.user_data[DIALOG], context.user_data.get("awaiting")
        if dialog.state == AWAITING_INPUT:
            await _take(update, context, other, dialog, kind)
        elif await _words(update.message):
            await _take(update, context, number, dialog, kind)
        else:
            raise SkipHandler
    return value


def _on(observer, handler, *filters) -> None:
    """Every handler takes the whole update and the context, whatever it is for."""
    async def call(_event, event_update: Update, context: Context) -> None:
        await handler(event_update, context)
    observer.register(call, *filters)


def register_handlers(app: App, config: Config, db: Database) -> None:
    app.bot_data["config"] = config
    app.bot_data["db"] = db

    def context_of(update: object) -> Context:
        user = user_of(update)
        # Only the owner has dialogs: nothing is remembered about a stranger who writes to the bot.
        owner = user is not None and user.id == config.admin_chat_id
        return Context(app, user_data=app.user_data.setdefault(user.id, {}) if owner else {})

    async def failed(update: object, error: Exception) -> None:
        context = context_of(update)
        context.error = error
        await on_error(update, context)

    async def before(handler, update: Update, data: dict):
        """Before every handler: group and channel traffic goes to its monitors
        and stops there; messages that waited through a long outage are dropped.
        One of these failing does not cost the owner the answer."""
        context = data["context"] = context_of(update)
        for look in (note_reaction, on_group_update, drop_stale_messages):
            try:
                await look(update, context)
            except Stop:
                return None
            except Exception as e:
                await failed(update, e)
        return await handler(update, data)

    async def on_failure(event: ErrorEvent) -> None:
        await failed(event.update, event.exception)

    dp = app.dp
    app.on_error = failed
    dp.errors.register(on_failure)
    dp.update.outer_middleware(before)

    reply_button = F.text.in_(REPLY_LABELS)
    menu = Command(*MENU_COMMANDS, ignore_case=True)
    either = _in_dialog(LI_AWAITING_NUMBER, AWAITING_INPUT)
    # The first match wins. The dialogs come first, and in a dialog the old reply buttons win
    # over the number parser, or it swallows them with «not a number».
    _on(dp.message, _leaves(li_conv_menu), reply_button, either)
    _on(dp.message, _leaves(li_conv_command), F.text, menu, either)
    _on(dp.message, _value(li_conv_number, input_conv_value), _said, either)
    _on(dp.message, cmd_start, F.text, Command("start", ignore_case=True))
    _on(dp.message, cmd_menu, F.text, menu)
    _on(dp.message, cmd_restore, F.text, Command("restore", ignore_case=True))
    _on(dp.message, cmd_restore, F.document, F.caption.regexp(r"^/restore\b"))
    # Any other file: a backup is offered for a restore, the rest gets a hint.
    _on(dp.message, on_document, F.document)
    _on(dp.message, _reply_button, reply_button)
    # Last: whatever nothing above understood gets a hint instead of silence.
    _on(dp.message, on_unknown_command, _command)
    # Text, and a forwarded message or a captioned photo: a link in it is checked (🔗 Проверка ссылок).
    _on(dp.message, on_unknown_text, F.text | F.caption | F.forward_origin)

    _on(dp.callback_query, _opens(li_conv_start, LI_AWAITING_NUMBER), F.data == cb.LI_ENTER)
    _on(dp.callback_query, _opens(input_conv_start, AWAITING_INPUT), F.data.in_(INPUT_KINDS))
    _on(dp.callback_query, _leaves(li_conv_cancel), F.data == cb.LI_CANCEL, _in_dialog(LI_AWAITING_NUMBER))
    _on(dp.callback_query, _leaves(input_conv_cancel), F.data == cb.INPUT_CANCEL, _in_dialog(AWAITING_INPUT))
    _on(dp.callback_query, _leaves(li_conv_other_button), either)
    _on(dp.callback_query, on_callback)
