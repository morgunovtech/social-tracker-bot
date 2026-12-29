"""Callback data of the buttons, in one place.

The screens (bot/ui.py), the handlers and the notifier all need the ids: an
alert carries a button that opens a screen, and the notifier cannot import
the screens (ui imports the notifier). Ids are short — Telegram allows 64
bytes of callback data — and never change, since menus of older versions
stay in the chat.
"""

from __future__ import annotations

from collections.abc import Iterable

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.i18n import t

# Screens.
HOME = "home"
NOW = "now"
DYNAMICS = "dyn"
CHART = "chart"
TABLE = "tbl"
SECURITY = "sec"
SETTINGS = "set"
MONITORS = "mod"
LINKEDIN = "li"
INSTAGRAM = "ig"
ABOUT = "about"          # «📖 Как я работаю»
ICONS = "icons"          # «❓ Значки» until 1.35.0: opens «📖 Как я работаю»
CONNECTIONS = "conn"     # 🔌 Подключения: conn | conn:pick:<channel id> under the offer of a channel
CHANNEL_PICK = f"{CONNECTIONS}:pick"
COMMENTS = "cm"
CHANNEL = "ch"
WATCHDOG = "wd"          # ⏱ Сторож: wd | wd:test | wd:off[:yes]
REPUTATION = "rep"       # 🔎 Репутация: rep | rep:now («🔄 Обновить»)
LEAKS = "leak"           # 🔓 Утечки почты (bot/monitors/leaks.py): leak | leak:now
LINKCHECK = "lc"        # 🔗 Проверка ссылок (bot/linkcheck/): lc | lc:off:<source>
SUMMARY = "sum"          # 🧾 Итоги недели: the weekly report now, below the home screen
STATUS = "st"            # 🩺 Проверки: every network, check and delivery, the green ones too, and the switches
MAIL = "mail"            # ✉️ Письма безопасности: mail | mail:off:<box|wk>[:yes]
REPLIES = "rp"            # 💬 Комментарии (💭 Без ответа until 1.35.0): rp | rp:o:<n> | rp:draft | rp:scan | rp:clear[:yes:<id>] | rp:voice[:off|on]
INBOX = "ib"              # 📥 Входящие (bot/inbox.py): ib | ib:<action>:<item id> under a card
INBOX_TOKEN = "ib:tok"    # the contact bot's token, sent on 📥 Входящие
# Settings screens an alert may open (open:<id>); inside the menu they are set:time, set:tz, set:when.
OPEN_TIME = "rtime"      # 🕗 Время отчёта
OPEN_TZ = "rtz"          # 🌍 Часовой пояс
OPEN_WHEN = "when"       # 🔔 Когда писать

# Actions.
OPEN = "open"            # open:<screen> — the screen as a new message; the alert it sits on stays
MUTE = "mute"            # mute — the picker; mute:<1h|4h|8h|1d|off>, with :home when pressed on the home screen
MUTE_QUICK = f"{MUTE}:8h"
MUTE_OFF = f"{MUTE}:off"
BACKUP = "backup"        # the database file
RESTORE = "restore"      # restore:yes | restore:no under a .db file sent without a caption
DIGEST = "dg"            # dg:<id> — «ℹ️ N» under a digest: the held message in full, below it
MORE = "more"            # more:<alert_details id>:<tag> — «ℹ️ Подробнее» under a short 🟠: the same message, whole
MINE = "me"              # me:<signal id> — «✅ Это я» under a security 🔴 (bot/hijack.py)

# Entry points of the text-input conversations (bot/handlers.py); a handler
# that walks every button skips them, since the answer is the next message.
LI_ENTER = "li:enter"
LI_CANCEL = "li:cancel"
LI_COOKIE = "li:cookie"
IG_TOKEN = "ig:token"
TZ_OTHER = "set:tz:other"
WD_URL = "wd:url"
# The reputation report's inputs: the brand words and one read-only key per source.
REP_WORDS = "rep:words"
REP_KEYS = {"rep_google": "rep:k:g", "rep_yandex": "rep:k:y", "rep_ai": "rep:k:c"}
# A network connected from the chat (bot/connections.py): platform id → entry.
CONN_ADD = {"telegram": "conn:tg", "youtube": "conn:yt", "instagram": "conn:ig", "linkedin": "conn:li", "github": "conn:gh"}
# The comment check's Claude key, sent on 💬 Комментарии; cm:lim:<n> picks the daily limit there.
CLAUDE_KEY = "cm:key"
COMMENTS_LIMIT = "cm:lim"
# cm:auto:<n> — from which confidence what endangers children is removed without asking; 0 — never.
# cm:auto:fraud:<n> — the same for fraud in an author's first message.
COMMENTS_AUTO = "cm:auto"
# 🧹 Удалил сам: cm:done | cm:done:<ok|ban|unban>:<review id>
COMMENTS_DONE = "cm:done"   # cm:done | cm:done:o:<n> | cm:done:ok|ban|unban:<id>
# Security emails (bot/mailbox.py): a separate mailbox, or one's own mail-worker.
MAIL_BOX = "mail:box"
MAIL_WORKER = "mail:wk"
# Have I Been Pwned: its API key and the addresses to look up.
LEAK_KEY = "leak:key"
LEAK_EMAILS = "leak:emails"
# 🔗 Проверка ссылок: a link to check, and each database's key.
LC_URL = "lc:url"
LC_KEYS = {source: f"lc:key:{source}" for source in ("google", "yandex", "urlhaus", "virustotal")}
INPUT_CANCEL = "input:cancel"
CONVERSATION_ENTRIES = frozenset({LI_ENTER, LI_COOKIE, IG_TOKEN, TZ_OTHER, WD_URL, REP_WORDS, *REP_KEYS.values(),
                                  *CONN_ADD.values(), CLAUDE_KEY, MAIL_BOX, MAIL_WORKER, LEAK_KEY, LEAK_EMAILS, LC_URL,
                                  *LC_KEYS.values(), INBOX_TOKEN})

# The screens an alert or a report may open, with their labels (translated when built).
SCREEN_LABELS = {
    HOME: "🏠 Главная",
    STATUS: "🩺 Проверки",
    DYNAMICS: "📈 За 30 дней",
    SECURITY: "🛡 Безопасность",
    CHANNEL: "📣 Канал",
    COMMENTS: "🛡 Проверка на опасные",
    CONNECTIONS: "🔌 Подключения",
    WATCHDOG: "⏱ Сторож",
    REPUTATION: "🔎 Репутация",
    MAIL: "✉️ Письма безопасности",
    REPLIES: "💬 Комментарии",
    INBOX: "📥 Входящие",
    LEAKS: "🔓 Утечки почты",
    LINKCHECK: "🔗 Проверка ссылок",
    SETTINGS: "⚙️ Настройки",
    MONITORS: "🩺 Проверки",
    OPEN_TIME: "🕗 Время отчёта",
    OPEN_TZ: "🌍 Часовой пояс",
    OPEN_WHEN: "🔔 Когда писать",
}


def more_button(data: str) -> InlineKeyboardButton:
    """«ℹ️ Подробнее» under a short 🟠 alert; data — MORE with the row of the
    whole text and a few hex digits of it (botkit.delivery)."""
    return InlineKeyboardButton(text=t("ℹ️ Подробнее"), callback_data=data)


# «🏠 Главная» under a message the bot sent by itself: the home screen below it.
HOME_BELOW = f"{OPEN}:{HOME}"
# The most buttons one row under a message holds.
PER_ROW = 3


def as_json(markup: InlineKeyboardMarkup) -> str:
    """The keyboard as a letter keeps it (botkit.tg.keyboard reads it back)."""
    return markup.model_dump_json(exclude_none=True)


def with_home(markup: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """The message's own buttons, with «🏠 Главная» under them."""
    return InlineKeyboardMarkup(inline_keyboard=[*markup.inline_keyboard,
                                 [InlineKeyboardButton(text=t(SCREEN_LABELS[HOME]), callback_data=HOME_BELOW)]])


def actions_markup(
    screens: Iterable[str] = (), *, mute: bool = False, monitor: str | None = None, mine: int | None = None
) -> InlineKeyboardMarkup:
    """The rows under a message the bot sent by itself, «🏠 Главная» last (it opens below,
    the message stays): the screens it leads to, «🔕 Помолчать 8 ч» for one
    that may wait, and «⚙️ Не присылать такие» for the monitor that sent it;
    «✅ Это я» first, on a row of its own, under a security 🔴 (mine: the sign's id).
    More than three buttons go two a row: four in one are cut on a phone."""
    row = [
        InlineKeyboardButton(text=t(SCREEN_LABELS[screen]), callback_data=f"{OPEN}:{screen}")
        for screen in screens
        if screen in SCREEN_LABELS and screen != HOME
    ]
    if mute:
        row.append(InlineKeyboardButton(text=t("🔕 Помолчать 8 ч"), callback_data=MUTE_QUICK))
    rows = [row[i:i + 2] for i in range(0, len(row), 2)] if len(row) > PER_ROW else [row] if row else []
    if mine is not None:
        rows.insert(0, [InlineKeyboardButton(text=t("✅ Это я"), callback_data=f"{MINE}:{mine}")])
    if monitor:
        rows.append([InlineKeyboardButton(text=t("⚙️ Не присылать такие"), callback_data=f"{MONITORS}:{monitor}:off")])
    rows.append([InlineKeyboardButton(text=t(SCREEN_LABELS[HOME]), callback_data=HOME_BELOW)])
    return InlineKeyboardMarkup(inline_keyboard=rows)
