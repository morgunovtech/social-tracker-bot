"""The bot's menu: every screen as text and buttons, without Telegram I/O.

Navigation is a tree rooted at the home screen. Every other screen has a
«← <parent>» button; the only typed commands are /start and /restore.
Texts are Telegram HTML, so every dynamic value goes through esc(), which
also strips invisible direction and format characters (monitors.clean).

Callback data is "<screen>[:<args>]". Menus sent by older versions stay in
the chat, so the handlers send an id they no longer know to the home screen.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, available_timezones

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from botkit.text import esc

from bot import (
    __version__,
    attention,
    hijack,
    inbox,
    inbox_bot,
    linkcheck,
    mailbox,
    monitors,
    notifier,
    platforms,
    reputation,
    status,
    summary,
    tofs_status,
    watchdog,
)
from bot import connections as chat_connections
from bot.callbacks import (
    BACKUP,
    CHANNEL,
    CHANNEL_PICK,
    CHART,
    CLAUDE_KEY,
    COMMENTS,
    COMMENTS_AUTO,
    COMMENTS_DONE,
    COMMENTS_LIMIT,
    CONN_ADD,
    CONNECTIONS,
    DYNAMICS,
    HOME,
    IG_TOKEN,
    INBOX,
    INBOX_TOKEN,
    INPUT_CANCEL,
    INSTAGRAM,
    LC_KEYS,
    LC_URL,
    LEAK_EMAILS,
    LEAK_KEY,
    LEAKS,
    LI_CANCEL,
    LI_COOKIE,
    LI_ENTER,
    LINKCHECK,
    LINKEDIN,
    MAIL,
    MAIL_BOX,
    MAIL_WORKER,
    MONITORS,
    MUTE,
    MUTE_OFF,
    NOW,
    REP_KEYS,
    REP_WORDS,
    REPLIES,
    REPUTATION,
    RESTORE,
    SCREEN_LABELS,
    SECURITY,
    SETTINGS,
    STATUS,
    SUMMARY,
    TABLE,
    TZ_OTHER,
    WATCHDOG,
    WD_URL,
)
from bot.config import DOW_ORDER, Config, normalize_tz
from bot.db import Database, parse_utc, utcnow
from bot.i18n import language, plural, t
from bot.monitors import channel, comments, leaks, outgoing, replies
from bot.monitors import mail as mail_monitor
from bot.platforms import BY_ID, PLATFORMS
from bot.platforms import instagram as ig
from bot.platforms.linkedin import COOKIE_AGING_DAYS, get_active_cookie, get_cookie_age_days
from bot.reporter import (
    _fmt,
    build_history_all,
    build_history_table,
    day_month,
    home_lines,
    stamp,
    usd,
)
from bot.scheduler import get_report_schedule, get_report_tz, is_quiet_mode, zone_chosen

# Callback data of the screens and actions: bot/callbacks.py, re-exported here
# for the handlers (ui.HOME …); the two monitors name theirs the same way.
assert COMMENTS == comments.CALLBACK and CHANNEL == channel.CALLBACK

# The two constant doors (BOT_PRINCIPLES §2), one tap from anywhere: they are
# in Telegram's ☰ menu, as /menu and /how, since 1.40.0 — there is no row of
# buttons under the input field. Russian is the key; the menu shows t(…).
HOME_BUTTON_TEXT = "🏠 Главная"
ABOUT_BUTTON_TEXT = "📖 Как я работаю"
# The two above and these were buttons under the input field until 1.40.0; a
# phone may still show them. These two open «📖 Как я работаю».
OLD_REPLY_TEXTS = ("📖 Что я умею", "❓ Значки")
# The labels every screen shares (§2): the way home, the way out of a step.
HOME_LABEL, CANCEL_LABEL = "🏠 Главная", "✖️ Отмена"

TABLE_PERIODS = (7, 14, 30, 90)
# The minutes a report may start at.
MINUTE_CHOICES = (0, 15, 30, 45)
# «🔕 Помолчать» presets.
MUTE_CHOICES = ("1h", "4h", "8h", "1d")

# One meaning per icon across the bot (the dictionary: bot/monitors/__init__.py):
# on / chosen, off, not connected.
ON, OFF, UNAVAILABLE = monitors.OK, monitors.OFF, monitors.NOT_CONNECTED

# Russian names, translated with t() where they are shown (see bot/i18n.py).
_DOW_SHORT = {"mon": "Пн", "tue": "Вт", "wed": "Ср", "thu": "Чт", "fri": "Пт", "sat": "Сб", "sun": "Вс"}
_DOW_EVERY = {
    "mon": "по понедельникам", "tue": "по вторникам", "wed": "по средам", "thu": "по четвергам",
    "fri": "по пятницам", "sat": "по субботам", "sun": "по воскресеньям",
}
_DAY_PRESETS = (("Каждый день", "*"), ("Будни", "mon-fri"), ("Выходные", "sat,sun"))

# The zone picker, west to east; any other zone is typed after «✏️ Другой пояс…».
COMMON_ZONES = (
    ("America/New_York", "Нью-Йорк"),
    ("UTC", "UTC"),
    ("Europe/London", "Лондон"),
    ("Europe/Berlin", "Берлин"),
    ("Europe/Kaliningrad", "Калининград"),
    ("Europe/Moscow", "Москва"),
    ("Europe/Samara", "Самара"),
    ("Asia/Tbilisi", "Тбилиси"),
    ("Asia/Yekaterinburg", "Екатеринбург"),
    ("Asia/Tashkent", "Ташкент"),
    ("Asia/Almaty", "Алматы"),
    ("Asia/Novosibirsk", "Новосибирск"),
    ("Asia/Vladivostok", "Владивосток"),
)
_ZONE_NAMES = dict(COMMON_ZONES)
# Where two zones share a city, the one under a continent is the current
# name; US/…, Canada/… and the bare names are older aliases of the same clock.
_REGIONS = ("Europe", "Asia", "America", "Africa", "Australia", "Pacific", "Atlantic", "Indian", "Antarctica", "Arctic")


@functools.cache
def _cities() -> dict[str, str]:
    """A city as the zone's last part spells it, lower case → the zone."""
    found: dict[str, list[str]] = {}
    for zone in available_timezones():
        found.setdefault(zone.rsplit("/", 1)[-1].lower(), []).append(zone)
    return {
        city: min(zones, key=lambda z: (z.split("/", 1)[0] not in _REGIONS, len(z), z))
        for city, zones in found.items()
    }


def zone_from_text(text: str) -> str | None:
    """The zone the owner means by what they typed in the chat: a zone name
    (Asia/Tashkent), a city of the picker as the chat shows it (Ташкент) or
    any zone's city in English (tashkent, New York). None when nothing fits.
    The strict normalize_tz stays for .env, where a typo should stop the bot."""
    value = " ".join(text.split())
    if not value:
        return None
    try:
        return normalize_tz(value)
    except ValueError:
        pass
    folded = value.casefold()
    for key, name in COMMON_ZONES:
        if folded in (name.casefold(), t(name).casefold()):
            return key
    return _cities().get(folded.replace(" ", "_"))


# The step-by-step pages the screens point to, one per connection.
DOCS_URL = "https://github.com/morgunovtech/social-tracker-bot/blob/main/docs"


def guide(name: str) -> str:
    """docs/connect/<name>.md, or its English twin <name>.en.md."""
    return f"{DOCS_URL}/connect/{name}{'.en' if language() == 'en' else ''}.md"


def welcome(claimed: bool = False, fresh: bool = False) -> str:
    """The /start greeting in the chat language; claimed — this /start just
    made the sender the owner; fresh — no network is connected yet, so the
    greeting says where to start. The watchdog is offered by itself after
    the first collection (BOT_PRINCIPLES §6); step 3 only says so."""
    head = t("✅ Теперь этот бот твой: он отвечает только тебе.") + "\n\n" if claimed else ""
    text = head + t(
        "👋 Привет! Я слежу за подписчиками и безопасностью твоих аккаунтов.\n\n"
        "Пока всё в порядке, я молчу. О падении подписчиков, накрутке, смене названия, ссылок "
        "или админов и о письмах про новые входы пишу сразу, а по расписанию присылаю «🧾 Итоги недели».\n\n"
        "Главный экран — «{home}» под моими сообщениями и в меню ☰ слева от поля ввода; там же «{about}» — "
        "что звонит, что я делаю и что значат значки."
    ).format(home=t(HOME_BUTTON_TEXT), about=t(ABOUT_BUTTON_TEXT))
    if fresh:
        text += "\n\n" + t(
            "С чего начать:\n"
            "1. ⚙️ → 🔌 Подключения → кнопка своей сети.\n"
            "2. ⚙️ Настройки → 🔔 Когда писать → 🌍 Часовой пояс — чтобы отчёт приходил в твоё утро.\n"
            "3. ⏱ Сторож — после первой сети я предложу его сам: он скажет, если я остановлюсь."
        )
    return text


# The first line of 🔌 Подключения after the first /start of a fresh bot.
FIRST_NETWORK = (
    "Начнём: выбери сеть, которую подключить первой. Проще всего — Telegram-канал: "
    "достаточно сделать меня его админом."
)


LANG_NAMES = {"ru": "русский", "en": "английский"}


@dataclass(frozen=True)
class Screen:
    text: str
    keyboard: InlineKeyboardMarkup | None = None

    def noted(self, note: str) -> Screen:
        """The same screen under a line about what was just done."""
        return Screen(f"{esc(note)}\n\n{self.text}", self.keyboard)


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _back(data: str, label: str) -> list[InlineKeyboardButton]:
    return [_button(f"← {label}", data)]


def _home() -> list[InlineKeyboardButton]:
    """The way back to the dashboard, named the same everywhere (§2)."""
    return [_button(t(HOME_LABEL), HOME)]


def _cancel(data: str) -> InlineKeyboardButton:
    return _button(t(CANCEL_LABEL), data)


def _rows(buttons: list[InlineKeyboardButton], per_row: int = 2) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + per_row] for i in range(0, len(buttons), per_row)]


def _check(on: bool) -> str:
    return ON if on else OFF


def _picked(selected: bool, label: str) -> str:
    return f"{ON} {label}" if selected else label


def _days(n: int) -> str:
    """The unit after a number of days: 'дн.' in Russian, day/days in English."""
    return plural(n, "дн.", "дн.", "дн.")


# ---------------------------------------------------------------------------
# Report schedule in words
# ---------------------------------------------------------------------------

def dow_days(dow: str) -> list[str]:
    """Days of a stored day-of-week expression ('*', 'sat', 'mon,thu', 'mon-fri'), in week order."""
    if dow == "*":
        return list(DOW_ORDER)
    if "-" in dow and "," not in dow:
        a, _, b = dow.partition("-")
        if a not in DOW_ORDER or b not in DOW_ORDER:
            return []
        i, j = DOW_ORDER.index(a), DOW_ORDER.index(b)
        span = DOW_ORDER[i : j + 1] if i <= j else DOW_ORDER[i:] + DOW_ORDER[: j + 1]
        return [d for d in DOW_ORDER if d in span]
    picked = set(dow.split(","))
    return [d for d in DOW_ORDER if d in picked]


def dow_expr(days: set[str]) -> str:
    """The stored expression for a set of days: '*' for all of them."""
    ordered = [d for d in DOW_ORDER if d in days]
    return "*" if len(ordered) == len(DOW_ORDER) else ",".join(ordered)


def dow_pretty(dow: str) -> str:
    """'каждый день', 'по будням', 'по субботам', 'Пн–Ср, Пт'."""
    days = dow_days(dow)
    if len(days) == len(DOW_ORDER):
        return t("каждый день")
    if days == DOW_ORDER[:5]:
        return t("по будням")
    if days == DOW_ORDER[5:]:
        return t("по выходным")
    if len(days) == 1:
        return t(_DOW_EVERY[days[0]])
    runs: list[list[str]] = []
    for day in days:
        if runs and DOW_ORDER.index(runs[-1][-1]) == DOW_ORDER.index(day) - 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    parts: list[str] = []
    for run in runs:
        if len(run) > 2:
            parts.append(f"{t(_DOW_SHORT[run[0]])}–{t(_DOW_SHORT[run[-1]])}")
        else:
            parts += [t(_DOW_SHORT[d]) for d in run]
    return ", ".join(parts) or t("ни в один день")


def utc_offset(tz: ZoneInfo, now: datetime | None = None) -> str:
    """The zone's offset at the moment: 'UTC+3', 'UTC−4', 'UTC+5:30', 'UTC+0'."""
    offset = (now or utcnow()).astimezone(tz).utcoffset()
    minutes = round(offset.total_seconds() / 60) if offset else 0
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{'−' if minutes < 0 else '+'}{hours}" + (f":{rest:02d}" if rest else "")


def tz_name(tz: ZoneInfo, now: datetime | None = None) -> str:
    """'Москва (UTC+3)', 'Asia/Kolkata (UTC+5:30)', 'UTC'."""
    if tz.key == "UTC":
        return "UTC"
    name = t(_ZONE_NAMES[tz.key]) if tz.key in _ZONE_NAMES else tz.key
    return f"{name} ({utc_offset(tz, now)})"


def clock(hour: int, minute: int, tz: ZoneInfo) -> str:
    """A report time in the owner's zone: '11:00'; '08:00 UTC' while the zone is UTC."""
    return f"{hour:02d}:{minute:02d}" + (" UTC" if tz.key == "UTC" else "")


def next_report(dow: str, hour: int, minute: int, tz: ZoneInfo, now: datetime | None = None) -> str:
    """When the next report goes out, in its zone: 'сегодня в 11:00', 'сб 08.11 в 08:00 UTC'."""
    now = (now or utcnow()).astimezone(tz)
    days = set(dow_days(dow))
    for offset in range(8):
        day = (now + timedelta(days=offset)).date()
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
        code = DOW_ORDER[day.weekday()]
        if at <= now or code not in days:
            continue
        if offset == 0:
            when = t("сегодня")
        elif offset == 1:
            when = t("завтра")
        else:
            # Russian writes the weekday in lower case mid-sentence; English keeps 'Sat'.
            short = t(_DOW_SHORT[code])
            when = f"{short.lower() if language() == 'ru' else short} {day_month(day)}"
        return t("{when} в {time}").format(when=when, time=clock(hour, minute, tz))
    return t("не запланирован")


def shift_schedule(
    dow: str, hour: int, minute: int, old: ZoneInfo, new: ZoneInfo, now: datetime | None = None
) -> tuple[str, int, int]:
    """The same report moment told in another zone: its time and, when it crosses
    midnight, its days. Offsets are today's, so across a DST change the moment
    is kept as it is today."""
    today = (now or utcnow()).astimezone(old).date()
    at = datetime(today.year, today.month, today.day, hour, minute, tzinfo=old)
    moved = at.astimezone(new)
    shift = (moved.date() - at.date()).days
    if shift:
        dow = dow_expr({DOW_ORDER[(DOW_ORDER.index(d) + shift) % 7] for d in dow_days(dow)})
    return dow, moved.hour, moved.minute


async def _schedule(db: Database, config: Config) -> tuple[str, int, int, ZoneInfo]:
    dow, hour, minute = await get_report_schedule(db, config)
    return dow, hour, minute, await get_report_tz(db, config)


# ---------------------------------------------------------------------------
# Home and followers
# ---------------------------------------------------------------------------

async def last_collected(db: Database, config: Config, tz: ZoneInfo) -> str | None:
    """«сегодня 08:00» / «21 ноя 08:00» — when the newest row of an enabled
    platform was collected; None before the first collection."""
    newest: datetime | None = None
    for platform in platforms.enabled(config):
        latest = await db.get_latest(platform.id)
        if latest is None:
            continue
        try:
            at = parse_utc(latest["collected_at"])
        except (ValueError, TypeError):
            continue
        if newest is None or at > newest:
            newest = at
    if newest is None:
        return None
    return _when(newest.astimezone(tz), tz)


async def setup_todo(db: Database, config: Config) -> list[tuple[str, str, str]]:
    """What a fresh install still needs, as (callback, line, button): a
    network while none is connected, the time zone while none was chosen —
    in the chat or by TIMEZONE on the host (the report would come at the
    default zone's 08:00), the Instagram token,
    the first LinkedIn number. Every line has its own button on the home
    screen. Empty once everything is set."""
    todo: list[tuple[str, str, str]] = []
    if not platforms.enabled(config):
        todo.append((CONNECTIONS, t("сеть — пока ни одна не подключена"), t("🔌 Подключить сеть")))
    if not await zone_chosen(db):
        tz = await get_report_tz(db, config)
        todo.append((
            f"{SETTINGS}:tz",
            t("часовой пояс — пока {tz}, выбери свой").format(tz=tz_name(tz)),
            t("🌍 Выбрать часовой пояс"),
        ))
    if BY_ID["instagram"].enabled(config) and not await ig.get_active_token(db, config):
        todo.append((INSTAGRAM, t("токен Instagram — без него число не собирается"), t("📸 Токен Instagram")))
    if BY_ID["linkedin"].enabled(config) and await db.get_latest("linkedin") is None:
        todo.append((
            LINKEDIN, t("LinkedIn — cookie для автосбора или первое число вручную"), t("💼 Первое число LinkedIn")
        ))
    return todo


# A problem on the home screen gets a button to the screen that fixes it,
# unless one of the home screen's own buttons already opens that screen.
_HOME_OWN_SCREENS = frozenset({SECURITY, CHANNEL, REPLIES, STATUS, SETTINGS})
_NETWORK_LABELS = {INSTAGRAM: "📸 Instagram", LINKEDIN: "💼 LinkedIn"}
_NETWORK_SCREENS = {"instagram": INSTAGRAM, "linkedin": LINKEDIN}


def _screen_label(screen: str) -> str:
    return _NETWORK_LABELS.get(screen) or t(SCREEN_LABELS[screen])


async def home(db: Database, config: Config) -> Screen:
    """The dashboard: what needs the owner first (bot/attention.py), then the
    networks a line each, the channel, the reputation report and the security
    score, then when the data was collected and the report comes — and the way
    to everything else. The home screen is the state of things; the week with
    everything every check saw is «🧾 Итоги недели» (bot/summary.py)."""
    enabled = platforms.enabled(config)
    lines = [f"<b>📊 {esc(await tofs_status.title(db, enabled))}</b>", ""]
    problems = await attention.items(db, config)
    shown = problems[:attention.SHOWN]
    lines += [esc(item.line) for item in shown]
    if len(problems) > len(shown):
        lines.append(t("…и ещё {n}").format(n=len(problems) - len(shown)))
    # «Всё в порядке» only once something was checked: before the first
    # collection nothing was, and the line would say what is not known.
    collected_any = any([await db.get_latest(p.id) for p in enabled])
    if collected_any:
        lines.append(t("{icon} Остальное в порядке").format(icon=monitors.OK) if problems
                     else t("{icon} Всё в порядке").format(icon=monitors.OK))
        lines += ["", *(esc(line) for line in await home_lines(
            db, config.enabled_platforms, config.linkedin_stale_days,
            lambda since, until, delta: channel.home_moves(db, config, since, until, delta)))]
    else:
        if problems:
            lines.append("")
        lines.append(t("Данных пока нет: сначала подключи сеть — кнопка ниже.") if not enabled
                     else t("Данных пока нет — нажми «🔄 Обновить»."))
    # The reputation lines left the home screen in 1.35.0 (🧾 Итоги недели has
    # them; a source that needs the owner is in the attention block), and so
    # did the security checklist's score.
    if channel_line := await channel.report_line(db, config):
        lines += ["", esc(channel_line)]
    dow, hour, minute, tz = await _schedule(db, config)
    lines.append("")
    collected = await last_collected(db, config, tz)
    if collected:
        lines.append(t("🕒 Последний сбор: {when}").format(when=esc(collected)))
    lines.append(t("⏭ Следующий отчёт: {next}").format(next=next_report(dow, hour, minute, tz)))
    silence = await notifier.silence_status(db, config)
    if silence:
        lines.append(esc(silence))
    todo = await setup_todo(db, config)
    if todo:
        lines += ["", t("🧭 Осталось настроить:")] + [f"• {esc(line)}" for _, line, _ in todo]
    # Without a network a refresh has nothing to collect: the first row is
    # then the way to connect one, from the list below.
    rows = [[_button(t("🔄 Обновить"), NOW)]] if enabled else []
    # The weekly report now — 📈 За 30 дней and 🔎 Репутация hang under it
    # since 1.35.0 — and 🛡 Безопасность.
    if collected_any:
        rows.append([_button(t("🧾 Итоги недели"), SUMMARY), _button(t("🛡 Безопасность"), SECURITY)])
    else:
        rows.append([_button(t("🛡 Безопасность"), SECURITY)])
    # The most urgent problem's screen, when no button below opens it.
    if shown and shown[0].screen not in _HOME_OWN_SCREENS:
        rows.insert(0, [_button(f"{attention.ICONS[shown[0].level]} {_screen_label(shown[0].screen)}",
                                shown[0].screen)])
    # 🔌 Подключения is in ⚙️ Настройки since 1.35.0; while no network is
    # connected «🔌 Подключить сеть» below is the way.
    middle = [_button(t("📣 Канал"), CHANNEL)] if BY_ID["telegram"].enabled(config) else []
    if monitors.BY_ID[replies.MONITOR_ID].requires(config) or monitors.BY_ID[comments.MONITOR_ID].requires(config):
        middle.append(_button(t("💬 Комментарии"), REPLIES))
    middle.append(_button(t("🩺 Проверки"), STATUS))
    rows.append(middle)
    if config.inbox_bot_token or await db.inbox():
        waiting = len(await db.inbox())
        rows.append([_button(t("📥 Входящие · {n}").format(n=waiting) if waiting else t("📥 Входящие"), INBOX)])
    rows += [[_button(label, callback)] for callback, _, label in todo]
    # A refresh is the first row; silence and the settings the last — one tap
    # from the dashboard, as the buttons under the input field of 1.4.0 were.
    if await notifier.mute_until(db) is not None:
        silence_button = _button(t("🔔 Снова писать"), f"{MUTE_OFF}:{HOME}")
    else:
        silence_button = _button(t("🔕 Помолчать…"), MUTE)
    rows.append([silence_button, _button(t("⚙️ Настройки"), SETTINGS)])
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def checks_screen(db: Database, config: Config) -> Screen:
    """«🩺 Проверки» (bot/status.py): the count first, then every network,
    check and delivery a line each, the green ones too, with when it last
    ran; under them a switch for every check that can run, two a row, and a
    button to where each line that is not green is looked into. Until 1.35.0
    two screens: «🩺 Все статусы» and «🧩 Мониторинги» (the switches)."""
    found = await status.sections(db, config)
    now = utcnow().astimezone(await get_report_tz(db, config))
    lines = [
        t("<b>🩺 Проверки</b> · {time}").format(time=now.strftime("%H:%M")),
        esc(status.tally(found)),
    ]
    for title, rows in found.items():
        if rows:
            lines += ["", f"<b>{esc(t(title))}</b>", *(esc(row.line) for row in rows)]
    lines += ["", t("Включить или выключить проверку — кнопкой ниже; подключить сеть — ⚙️ → 🔌 Подключения, письма, утечки и ссылки — 🛡 Безопасность.")]
    switches = []
    for m in monitors.MONITORS:
        if m.requires(config) and await monitors.is_connected(db, m.id):
            switches.append(_button(f"{_check(await monitors.is_switched_on(db, m.id))} {t(m.label)}", f"{MONITORS}:{m.id}"))
    look = [_button(t(_SCREEN_LABELS[screen]), screen) for screen in status.fixes(found) if screen in _SCREEN_LABELS]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[*_rows(switches), *_rows(look), _home()]))


# The screens a line of «🩺 Проверки» may lead to, by their buttons' words elsewhere.
_SCREEN_LABELS = {
    SECURITY: "🛡 Безопасность", MAIL: "✉️ Письма безопасности", REPUTATION: "🔎 Репутация",
    COMMENTS: "🛡 Проверка на опасные", REPLIES: "💬 Комментарии", WATCHDOG: "⏱ Сторож", CONNECTIONS: "🔌 Подключения", SETTINGS: "⚙️ Настройки",
    DYNAMICS: "📈 За 30 дней", CHANNEL: "📣 Канал", INSTAGRAM: "📸 Instagram", LINKEDIN: "💼 LinkedIn",
    LEAKS: "🔓 Утечки почты", LINKCHECK: "🔗 Проверка ссылок",
}


def mute_picker() -> Screen:
    """«🔕 Помолчать…» on the home screen: how long, and what still rings."""
    text = "\n".join([
        t("<b>🔕 Помолчать</b>"),
        "",
        esc(notifier.what_rings_through()),
        "",
        t("Тихие часы на каждую ночь — ⚙️ Настройки → 🔔 Когда писать."),
    ])
    presets = [_button(f"🔕 {_duration_label(choice)}", f"{MUTE}:{choice}:{HOME}") for choice in MUTE_CHOICES]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[*_rows(presets), _home()]))


async def connections(db: Database, config: Config) -> Screen:
    """Every network and key: whether it is connected and whether its number
    comes in by itself. The buttons are one grid of pairs with each one's
    state on it (until 1.35.0 «➕ …», «✏️ …» and plain service buttons): a
    network not connected is added from its button, a connected one changed
    or removed — Instagram and LinkedIn on their own screens. The one screen
    a fresh install needs; the per-network screens hang under it."""
    lines = [t("<b>🔌 Подключения</b>"),
             t("Сети и ключи, к которым я подключён. Включить или выключить проверку — ⚙️ Настройки → 🩺 Проверки."),
             ""]
    grid: list[InlineKeyboardButton] = []
    for platform in PLATFORMS:
        if not platform.enabled(config):
            lines.append(t("{icon} {label} — не подключено").format(icon=UNAVAILABLE, label=platform.label))
            grid.append(_button(f"{UNAVAILABLE} {platform.label}", CONN_ADD[platform.id]))
            continue
        target = esc(platform.target(config))
        if platform.id == "linkedin":            # the address without its scheme: the line fits a phone
            target = target.removeprefix("https://").removeprefix("www.").rstrip("/")
        if platform.id == "telegram" and (title := await chat_connections.telegram_title(db, config)):
            target = f"«{esc(title)}»"
        latest = await db.get_latest(platform.id)
        state = ""
        if platform.id == "instagram":
            if not await ig.get_active_token(db, config):
                state = t("🟠 нужен токен")
            elif await db.get_setting("instagram_token_alerted") == "1":
                state = t("🟠 токен отклонён")
            elif isinstance(expiry := await ig.get_expiry(db), datetime) and ig.days_left(expiry) <= ig.EXPIRY_WARN_DAYS:
                state = t("🟠 токен истекает {date}").format(
                    date=day_month(expiry.astimezone(await get_report_tz(db, config)).date()))
        elif platform.id == "linkedin":
            if await db.get_setting("cookie_expired_alerted") == "1":
                state = t("🟠 cookie отклонён, число вручную")
            elif not await get_active_cookie(db, config):
                state = t("🔢 число вручную")
            elif latest is None:
                state = t("🟠 подтверди первое число")
        if not state:
            state = t("✅ собирается") if latest is not None else t("⏳ первый сбор ещё не был")
        lines.append(f"{platform.label} — {target} · {state}")
        icon = state.split(" ", 1)[0]
        grid.append(_button(f"{icon} {platform.label}", _NETWORK_SCREENS.get(platform.id) or CONN_ADD[platform.id]))
    watch = await watchdog_line(db, config)
    lines += ["", watch]
    if config.anthropic_api_key:
        lines.append(t("{icon} 💬 Комментарии — ключ Claude задан").format(icon=ON))
    else:
        lines.append(t("{icon} 💬 Комментарии — нужен ключ Claude (платный)").format(icon=UNAVAILABLE))
    rep = any([await monitors.is_connected(db, source.monitor) for source in reputation.SOURCES])

    def state(on: bool) -> str:
        return ON if on else UNAVAILABLE

    grid += [
        _button(f"{watch.split(' ', 1)[0]} {t('⏱ Сторож')}", WATCHDOG),
        _button(f"{state(rep)} {t('🔎 Репутация')}", REPUTATION),
        _button(f"{state(bool(config.anthropic_api_key))} {t('💬 Комментарии')}", COMMENTS),
    ]
    lines += ["", t("Кнопка сети с ➖ подключает её, с другим значком — меняет или убирает."),
              t("Письма безопасности, утечки и проверка ссылок — в 🛡 Безопасность.")]
    rows = _rows(grid) + [_back(SETTINGS, t("Настройки")), _home()]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


def _when(at: datetime, tz: ZoneInfo) -> str:
    """«сегодня 08:00» / «21 ноя 08:00» for a moment already in the owner's zone."""
    today = utcnow().astimezone(tz).date()
    return t("сегодня {time}").format(time=stamp(at, today)) if at.date() == today else stamp(at)


def _local(iso: str | None, tz: ZoneInfo) -> str:
    """_when() of a stored moment; '' when unknown."""
    try:
        return _when(parse_utc(iso).astimezone(tz), tz) if iso else ""
    except ValueError:
        return ""


def _day(iso: str, tz: ZoneInfo | None = None) -> str:
    """«30 ноя» of a stored moment."""
    at = parse_utc(iso)
    return day_month((at.astimezone(tz) if tz else at).date())


def _dated(at: datetime) -> str:
    """«5 дек 2026»: a date far enough to need its year."""
    return f"{day_month(at.date())} {at.year}"


async def watchdog_line(db: Database, config: Config) -> str:
    """One line for 🔌 Подключения: whether a watchdog hears from the bot."""
    address = await watchdog.url(db, config)
    if not address:
        return t("{icon} ⏱ Сторож — не подключён: если я остановлюсь, никто не скажет").format(icon=UNAVAILABLE)
    who = esc(watchdog.name(address))
    rec = await watchdog.last(db)
    error = rec.get("error")
    when = _local(rec.get("at"), await get_report_tz(db, config))
    if error:
        icon = monitors.UNCHECKED if error.partition(":")[0] in watchdog.UNCHECKED else monitors.WARNING
        return t("{icon} ⏱ Сторож — {who}: {reason}").format(icon=icon, who=who, reason=esc(watchdog.reason(error)))
    if when:
        return t("{icon} ⏱ Сторож — {who}, отметка {when}").format(icon=ON, who=who, when=esc(when))
    return t("{icon} ⏱ Сторож — {who}, первая отметка после ежедневного сбора").format(icon=monitors.PENDING, who=who)


async def watchdog_screen(db: Database, config: Config) -> Screen:
    """⏱ Сторож: who watches the bot itself, and how to connect one from the chat."""
    where = await watchdog.source(db, config)
    lines = [t("<b>⏱ Сторож</b>"), "", await watchdog_line(db, config)]
    if where == "chat":
        lines.append(t("Ссылка задана здесь, в чате; адрес я не показываю — по нему можно отмечаться за меня."))
    elif where == "env":
        lines.append(t("Ссылка задана в настройках хостинга (HEALTHCHECK_URL). Пришли другую — она её заменит."))
    lines += [
        "",
        t("Сторож — сервис, у которого я отмечаюсь после каждого ежедневного сбора; не отметился вовремя — "
          "он пишет тебе сам."),
    ]
    if where:
        # Set: the how-to of a first connection would only push the state off the screen (until 1.23.0 it stayed).
        lines += ["", t("Пошагово: {guide}").format(guide=guide("watchdog"))]
    else:
        lines += [
            "",
            t("<b>Как подключить</b> (бесплатно, 2 минуты):"),
            t("1. Зарегистрируйся на healthchecks.io и нажми «Add Check»."),
            t("2. В «Period» поставь 1 day, в «Grace Time» — 3 hours: сторож подождёт 3 часа после пропущенной "
              "отметки и только потом напишет тебе."),
            t("3. Скопируй ссылку вида https://hc-ping.com/… и нажми «🔗 Прислать ссылку» — я сразу отмечусь по ней "
              "и скажу, дошло ли."),
            t("Ссылка из TofsDevOps (задача «раз в сутки») тоже подходит — тогда на его главном экране появятся "
              "строки по сетям."),
            t("Пошагово: {guide}").format(guide=guide("watchdog")),
        ]
    rows = [[_button(t("🔗 Прислать ссылку"), WD_URL)]]
    if where:
        rows.append([_button(t("📡 Проверить связь"), f"{WATCHDOG}:test")])
    if where == "chat":
        rows.append([_button(t("⏏ Отключить"), f"{WATCHDOG}:off")])
    rows.append(_back(CONNECTIONS, t("Подключения")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


# Where each source's numbers come from, as the 🔎 Репутация screen says it.
_REP_FROM = {
    "rep_google": "Search Console — брендовые запросы",
    "rep_yandex": "Вебмастер — брендовые запросы",
    "rep_ai": "Cloudflare — сколько раз ChatGPT, Claude, Perplexity и другие ассистенты открывали твои страницы",
}


async def reputation_screen(db: Database, config: Config) -> Screen:
    """🔎 Репутация: the last report in detail (reputation.details()), then
    its sources, the brand words and the keys. The home screen and «🧾 Итоги
    недели» open it while they show the reputation line; «🔄 Обновить»
    asks the sources again and redraws it (handlers._cb_reputation)."""
    shown = {s.monitor for s in reputation.SOURCES if await monitors.is_on(db, config, s.monitor)}
    data = await reputation.last(db) or {}
    found = reputation.details(data, shown) if shown else []
    when = _local(await db.get_setting(reputation.SENT_KEY), await get_report_tz(db, config))
    title = t("<b>🔎 Репутация</b>")
    if found and (week := reputation.week_of(data, shown)):
        title += f" · {esc(week)}"
    lines = [title, ""]
    if found:
        lines += [esc(line) for line in found]
        if when:
            lines.append(t("Обновлено: {when}").format(when=esc(when)))
        lines.append("")
    elif shown:
        # «Nothing found» only of a source the last report asked: one switched on since has no numbers yet.
        asked = shown & {m for part in ("windows", "totals", "failed") for m in data.get(part) or {}}
        lines += [t("За неделю подключённые источники ничего не нашли.") if asked
                  else t("Цифр ещё нет — нажми «🔄 Обновить»."), ""]
    words = await reputation.words(db)
    lines.append(
        t("🏷 Брендовые слова: {words}").format(words=esc(", ".join(words))) if words
        else t("{icon} Брендовые слова не заданы — без них поиски не считаются").format(icon=monitors.WARNING))
    rows = [[_button(t("🏷 Брендовые слова"), REP_WORDS)]]
    keys = []
    for source in reputation.SOURCES:
        m = monitors.BY_ID[source.monitor]
        if not await monitors.is_connected(db, m.id):
            icon = UNAVAILABLE
        elif await monitors.is_switched_on(db, m.id):
            icon = ON
        else:
            icon = OFF
        lines.append(f"{icon} {esc(t(m.label))} — {esc(t(_REP_FROM[m.id]))}")
        keys.append(_button(f"🔑 {t(source.label)}", REP_KEYS[m.id]))
    rows += _rows(keys)
    lines += [
        "",
        t("Сколько раз тебя и твои продукты искали и сколько раз ИИ-ассистенты открывали твои страницы. Раз в "
          "неделю цифры приходят в «🧾 Итоги недели», подробно — здесь. Нужен свой сайт в Google Search Console, "
          "Яндекс.Вебмастере или Cloudflare: без сайта этот раздел можно пропустить."),
        t("Поиски — за неделю, закончившуюся три дня назад: поисковики отдают данные с задержкой, а редкие "
          "запросы Google не показывает — поиски по личному имени часто дают 0."),
        t("Я только читаю; ключи не показываю и в бэкап не кладу."),
    ]
    if shown:
        rows.append([_button(t("🔄 Обновить"), f"{REPUTATION}:now")])
    rows.append(_back(CONNECTIONS, t("Подключения")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def _mailbox_state(db: Database, config: Config) -> str:
    error = await db.get_setting(mailbox.ERROR_KEY)
    when = _local(await db.get_setting(mailbox.CHECKED_KEY), await get_report_tz(db, config))
    if error == mailbox.AUTH:
        return t("{icon} не принимает пароль приложения").format(icon=monitors.WARNING)
    if error == mailbox.NETWORK:
        return t("{icon} не смог проверить ({when})").format(icon=monitors.UNCHECKED, when=when or "—")
    if when:
        return t("{icon} проверен {when}").format(icon=ON, when=when)
    return t("{icon} первая проверка — в течение 5 минут").format(icon=monitors.PENDING)


async def _worker_state(db: Database) -> str:
    fails = int(await db.get_setting("mail_fail_streak") or "0")
    if fails >= mail_monitor.UNREACHABLE_AFTER:
        return t("{icon} не отвечает").format(icon=monitors.CRITICAL)
    if fails:
        return t("{icon} не ответил на последний опрос").format(icon=monitors.UNCHECKED)
    return t("{icon} отвечает").format(icon=ON)


# The senders whose mails speak of a connected network's account (bot/monitors/mail.py
# SENDERS). Telegram mails nothing about the account's protection.
MAIL_SENDERS = {"youtube": ("Google", "YouTube"), "instagram": ("Instagram",), "linkedin": ("LinkedIn",),
                "github": ("GitHub",)}


async def _mail_senders(db: Database, config: Config) -> list[str]:
    """Whose mails have reached the bot, and which connected network's never
    did — the forwarding filter not set on the mailbox that network writes to
    shows nowhere else (the owner's Instagram writes to another mailbox)."""
    last = await db.last_mail_by_sender()
    tz = await get_report_tz(db, config)
    lines = [""]
    if last:
        newest = sorted(last.items(), key=lambda kv: kv[1], reverse=True)[:6]
        lines.append(t("Последние письма: {senders}").format(senders=" · ".join(
            f"{esc(sender)} {_day(at, tz)}" for sender, at in newest)))
    silent = [p.label for p in platforms.enabled(config)
              if p.id in MAIL_SENDERS and not any(s in last for s in MAIL_SENDERS[p.id])]
    if silent:
        lines.append(t("Ни одного письма: {networks} — если они пишут на другой ящик, перешли и его.").format(
            networks=", ".join(silent)))
    return lines if len(lines) > 1 else []


async def leaks_screen(db: Database, config: Config) -> Screen:
    """🔓 Утечки почты (bot/monitors/leaks.py): the two ways in, the key and the
    addresses, what the last check found — and why passwords are not here."""
    found = await leaks.state(db)
    addresses = await leaks.emails(db)
    key = await db.get_setting(leaks.KEY)
    lines = [
        t("<b>🔓 Утечки почты</b>"),
        "",
        t("Есть ли твои почты в базах, слитых со взломанных сайтов, — по Have I Been Pwned."),
        "",
        t("🔑 Ключ: {state}").format(state=t("задан") if key else t("не задан")),
        t("📧 Почты: {addresses}").format(addresses=esc(", ".join(addresses)) if addresses else t("не заданы")),
    ]
    if found.get("error"):
        lines.append(t("🟠 Последняя проверка не удалась: {reason}").format(reason=esc(leaks.reason(found["error"]))))
    checked = found.get("checked_at")
    if checked:
        when = _day(checked, await get_report_tz(db, config))
        info = found.get("info") or {}
        hits = [(email, name) for email, names in (found.get("breaches") or {}).items() for name in names]
        if hits:
            lines += ["", t("<b>В утечках</b> · проверено {when}").format(when=when)]
            lines += [esc(leaks.breach_line(email, info.get(name, {"title": name}))) for email, name in hits]
        else:
            lines += ["", t("✅ Ни одной почты нет в известных утечках · проверено {when}").format(when=when)]
    lines += [
        "",
        t("<b>Бесплатно</b>: подпиши почты на уведомления HIBP (haveibeenpwned.com/NotifyMe) и добавь отправителя "
          "noreply@haveibeenpwned.com в фильтр, который пересылает мне письма безопасности, — о новой утечке "
          "скажу, как о любом таком письме."),
        t("<b>С ключом</b> API HIBP (тариф Core 1 — от $4,39 в месяц): раз в неделю проверяю почты из списка и "
          "говорю о новых утечках, а старые — здесь."),
        "",
        t("Пароли я не проверяю и не спрашиваю: их сверяет с утечками менеджер паролей — у Google это "
          "passwords.google.com → «Проверка паролей»."),
        t("<i>Наружу уходят только адреса — на haveibeenpwned.com.</i> Пошагово: {guide}").format(guide=guide("leaks")),
    ]
    rows = [[_button(t("🔑 Ключ HIBP"), LEAK_KEY), _button(t("📧 Почты"), LEAK_EMAILS)]]
    if key and addresses:
        rows.append([_button(t("🔄 Обновить"), f"{LEAKS}:now")])
    rows.append(_back(SECURITY, t("Безопасность")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


_LC_LEAVES = {
    "google": "уходит не ссылка, а 4 байта её хеша",
    "yandex": "адрес без части после «?», где бывают токены и почта",
    "urlhaus": "только имя сайта",
    "virustotal": "только домен: VirusTotal сохраняет всё, о чём его спросили",
}
LC_SHORT = {"google": "Google", "yandex": "Яндекс", "urlhaus": "URLhaus", "virustotal": "VirusTotal"}


async def linkcheck_screen(db: Database, config: Config) -> Screen:
    """🔗 Проверка ссылок (bot/linkcheck/): how to check a link, and the
    databases with what each one gets."""
    have = await linkcheck.keys(db)
    lines = [
        t("<b>🔗 Проверка ссылок</b>"),
        "",
        t("Пришли мне ссылку или перешли сообщение с ней — скажу, можно ли по ней переходить. Саму ссылку я не "
          "открываю."),
        "",
        t("Без ключей проверяю сам адрес: не выдаёт ли он себя за известный сервис, давно ли зарегистрирован "
          "домен. С ключами — ещё и по базам опасных сайтов; все бесплатные:"),
    ]
    for source in linkcheck.KEYS:
        icon = ON if source in have else UNAVAILABLE
        lines.append(f"{icon} {esc(t(linkcheck.LABELS[source]))} — {esc(t(_LC_LEAVES[source]))}")
    lines += [
        "",
        t("<i>Telegram сам открывает ссылку, чтобы показать её превью, когда ты её отправляешь. Чтобы не "
          "открывал — убери превью перед отправкой или перешли сообщение.</i>"),
        t("Пошагово: {guide}").format(guide=guide("linkcheck")),
    ]
    rows = [[_button(t("🔗 Проверить ссылку"), LC_URL)]]
    keys = [_button(t("🔑 {source}").format(source=t(LC_SHORT[s])), LC_KEYS[s]) for s in linkcheck.KEYS]
    rows += [keys[:2], keys[2:]]
    off = [_button(t("⏏ {source}").format(source=t(LC_SHORT[s])), f"{LINKCHECK}:off:{s}") for s in linkcheck.KEYS
           if s in have]
    if off:
        rows.append(off)
    rows.append(_back(SECURITY, t("Безопасность")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def mail_screen(db: Database, config: Config) -> Screen:
    """✉️ Письма безопасности: a separate mailbox (the simple way) or one's own
    mail-worker on Cloudflare (for the advanced), each with its state."""
    lines = [
        t("<b>✉️ Письма безопасности</b>"),
        "",
        t("Письма «новый вход», «пароль изменён», «добавлен ключ» от соцсетей, GitHub, Microsoft и Яндекса — "
          "сюда, в течение 5 минут. Тревожные звонят даже ночью."),
        "",
    ]
    rows: list[list[InlineKeyboardButton]] = []
    if mailbox.connected(config):
        lines.append(t("📮 Ящик: {address} — {state}").format(
            address=esc(config.mailbox_address), state=await _mailbox_state(db, config)))
        rows.append([_button(t("✏️ Ящик"), MAIL_BOX)])
    else:
        lines.append(t("{icon} 📮 Отдельный ящик — не подключён").format(icon=UNAVAILABLE))
        rows.append([_button(t("📮 Отдельный ящик (просто)"), MAIL_BOX)])
    if config.security_mail_url and config.security_mail_token:
        lines.append(t("☁️ Воркер: {host} — {state}").format(
            host=esc(urlparse(config.security_mail_url).hostname or "?"), state=await _worker_state(db)))
        rows.append([_button(t("✏️ Воркер"), MAIL_WORKER)])
    else:
        lines.append(t("{icon} ☁️ Свой воркер на Cloudflare — не подключён").format(icon=UNAVAILABLE))
        rows.append([_button(t("☁️ Свой воркер на Cloudflare (для продвинутых)"), MAIL_WORKER)])
    if monitors.BY_ID["mail"].requires(config) and not await monitors.is_switched_on(db, "mail"):
        lines += ["", t("⬜ Проверка писем выключена: ⚙️ Настройки → 🩺 Проверки.")]
    if monitors.BY_ID["mail"].requires(config):
        lines += await _mail_senders(db, config)
    lines += [
        "",
        t("Как это устроено: заведи отдельный ящик только для бота, в основном ящике настрой фильтр, который "
          "пересылает туда уведомления безопасности, а мне дай пароль приложения от отдельного ящика. "
          "Пошагово: {guide}").format(guide=guide("mail")),
    ]
    off = []
    if await chat_connections.from_chat(db, "mailbox_address"):
        off.append(_button(t("⏏ Отключить ящик"), f"{MAIL}:off:box"))
    if await chat_connections.from_chat(db, "security_mail_url"):
        off.append(_button(t("⏏ Отключить воркер"), f"{MAIL}:off:wk"))
    if off:
        rows.append(off)
    rows.append(_back(SECURITY, t("Безопасность")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


def mail_off_confirm(which: str) -> Screen:
    """Removing is asked first (BOT_PRINCIPLES §5): the mailbox or the worker set in the chat."""
    if which == "box":
        text = t(
            "<b>⏏ Отключить ящик?</b>\n\nЯ перестану читать отдельный ящик и забуду пароль приложения. Сам пароль "
            "удали в настройках аккаунта (Gmail: myaccount.google.com/apppasswords; Яндекс: id.yandex.ru → "
            "Безопасность → Пароли приложений), а фильтр пересылки — в основном ящике."
        )
    else:
        text = t(
            "<b>⏏ Отключить воркер?</b>\n\nЯ перестану забирать письма у воркера, заданного в чате. Если воркер "
            "задан в настройках хостинга — буду забирать у него."
        )
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[[_button(t("✅ Да, отключить"), f"{MAIL}:off:{which}:yes"), _cancel(MAIL)]]))


def watchdog_off_confirm(fallback: bool = False) -> Screen:
    """Removing is asked first (BOT_PRINCIPLES §5); fallback — HEALTHCHECK_URL
    is set, and the pings go there once the chat's link is gone."""
    text = t(
        "<b>⏏ Отключить сторожа?</b>\n\nЯ перестану отмечаться по ссылке из чата. Саму проверку на "
        "healthchecks.io поставь на паузу, иначе она напишет, что я пропал."
    )
    if fallback:
        text += " " + t("Буду отмечаться по ссылке из настроек хостинга.")
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[[_button(t("✅ Да, отключить"), f"{WATCHDOG}:off:yes"), _cancel(WATCHDOG)]]))


def channel_offer(title: str, chat_id: int) -> Screen:
    """The owner has just made the bot an admin of a channel, and none is
    connected: a private channel has no @username and its -100… id is shown
    nowhere in Telegram's apps, so the bot offers the channel by its name."""
    text = t(
        "📣 Ты сделал меня администратором канала «{title}». Подключить его? Я буду считать подписчиков "
        "и записывать вступления, посты и реакции."
    ).format(title=esc(title))
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[[_button(t("✅ Подключить канал"), f"{CHANNEL_PICK}:{chat_id}")], _home()]))


def loading() -> Screen:
    return Screen(t("⏳ Собираю свежие данные — это займёт несколько секунд…"))


async def dynamics(db: Database, config: Config) -> Screen:
    """«📈 За 30 дней», under the weekly report (1.35.0): the chart and the
    table by day. The week by network it showed until then is the report's."""
    rows = [
        [_button(t("🖼 График за 30 дней"), CHART), _button(t("📋 По дням"), f"{TABLE}:all:30")],
        _home(),
    ]
    return Screen(t("<b>📈 За 30 дней</b>\n\nГрафик и таблица по дням — кнопками ниже."), InlineKeyboardMarkup(inline_keyboard=rows))


async def channel_screen(db: Database, config: Config) -> Screen:
    """Life of the Telegram channel: joins and leaves, where they came from,
    posts and their reactions — what an admin bot sees without TGStat."""
    target = esc(config.telegram_channel_id or "")
    lines = [t("<b>📣 Канал {channel}</b>").format(channel=target), ""]
    monitor = monitors.BY_ID[channel.MONITOR_ID]
    if not monitor.requires(config):
        lines.append(t("Не подключено — нужно: {needs}.").format(needs=esc(t(monitor.needs))))
        return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[_home()]))
    on = await monitors.is_switched_on(db, channel.MONITOR_ID)
    if not on:
        lines.append(t("⬜ Выключено — события не записываются. Включить: ⚙️ Настройки → 🩺 Проверки."))
        lines.append("")
    lines += await channel.overview(db, config, await get_report_tz(db, config))
    lines += [
        "",
        t("Просмотры, пересылки и цитирование Telegram боту не сообщает — они в статистике канала "
          "(в канале: ⋮ → Статистика)."),
    ]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[_home()]))


async def table(db: Database, config: Config, platform_id: str = "all", days: int = 7) -> Screen:
    """Day-by-day table; platform and period are switched on the same screen."""
    if platform_id == "all":
        text = await build_history_all(db, days)
    else:
        text = await build_history_table(db, platform_id, days)
    choices = [("all", t("Все"))] + [(p.id, p.label) for p in platforms.enabled(config)]
    if platform_id not in dict(choices):  # a disconnected platform: a button of an older screen
        choices.append((platform_id, BY_ID[platform_id].label))
    which = [_button(_picked(pid == platform_id, label), f"{TABLE}:{pid}:{days}") for pid, label in choices]
    period = [
        _button(_picked(d == days, f"{d} {_days(d)}"), f"{TABLE}:{platform_id}:{d}") for d in TABLE_PERIODS
    ]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=_rows(which) + [period, _back(DYNAMICS, t("За 30 дней"))]))


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

SECURITY_DAYS = 7          # 🛡 Безопасность: the events of this many days
SECURITY_LINES_MAX = 40    # a kind and network a line: forty fit one Telegram message


async def _security_sources(db: Database, config: Config) -> tuple[list[str], list[InlineKeyboardButton]]:
    """Where 🛡 Безопасность learns from — the security mails, the breach check,
    the link check — a line and a button each (on 🔌 Подключения until 1.35.0)."""
    mail = monitors.BY_ID["mail"].requires(config)
    leak_key = bool(await db.get_setting(leaks.KEY))
    bases = len(await linkcheck.keys(db))

    def state(on: bool) -> str:
        return ON if on else UNAVAILABLE

    lines = [
        t("{icon} ✉️ Письма безопасности — подключены").format(icon=ON) if mail
        else t("{icon} ✉️ Письма безопасности — не подключены").format(icon=UNAVAILABLE),
        t("{icon} 🔓 Утечки почты — ключ HIBP задан").format(icon=ON) if leak_key
        else t("{icon} 🔓 Утечки почты — ключа HIBP нет (платный)").format(icon=UNAVAILABLE),
        t("{icon} 🔗 Проверка ссылок — баз подключено: {n} из {total}").format(
            icon=state(bool(bases)), n=bases, total=len(linkcheck.KEYS)),
    ]
    buttons = [
        _button(f"{state(mail)} {t('✉️ Письма')}", MAIL),
        _button(f"{state(leak_key)} {t('🔓 Утечки')}", LEAKS),
        _button(f"{state(bool(bases))} {t('🔗 Ссылки')}", LINKCHECK),
    ]
    return lines, buttons


async def security(db: Database, config: Config) -> Screen:
    """The week's security events — the security mails and profile changes, a
    line per kind and network with a count, 🔴 first, as in the report — and
    where they come from, with a button each. Opening it takes the events off
    the home screen (bot/attention.py). Until 1.35.0 the security checklist
    was here: an account's 2FA and passwords as the owner and the mails
    marked them; now a network gets one piece of advice when it is connected."""
    await attention.mark_security_seen(db)
    events = await db.events_since(utcnow() - timedelta(days=SECURITY_DAYS))
    lines = [t("<b>🛡 Безопасность</b>"), ""]
    if events:
        n = len(events)
        lines.append(t("За {days} дней: {n} {events}").format(
            days=SECURITY_DAYS, n=n, events=plural(n, "событие", "события", "событий")))
        lines += [esc(line) for line in summary.event_lines(events, limit=SECURITY_LINES_MAX)]
    else:
        lines.append(t("За {days} дней событий не было").format(days=SECURITY_DAYS))
    # How often a 🔴 was the owner after all: the false-alarm rate of bot/hijack.py.
    stats = hijack.stats_line(*await hijack.false_alarms(db))
    if stats:
        lines += ["", esc(stats)]
    sources, buttons = await _security_sources(db, config)
    lines += ["", t("<b>Откуда узнаю</b>"), *sources]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=_rows([*buttons, _home()[0]])))


COMMENTS_STATS_DAYS = 30
SPENDING_DAYS = 7      # 💬 Комментарии: what the check cost over a week


async def _spending(db: Database, config: Config) -> list[str]:
    """What the comment check cost over the last days, or what one comment
    costs while nothing was checked yet (comments.classifier prices)."""
    price = comments.classifier
    lines = [t("Платно: каждый комментарий — запрос к Claude по твоему ключу.")]
    rows = await db.api_usage(SPENDING_DAYS)
    if not rows:
        each = price.cost(config.comments_model, price.TYPICAL_INPUT_TOKENS, price.TYPICAL_OUTPUT_TOKENS)
        if each is None:
            lines.append(t("Цену модели {model} я не знаю — после первых проверок покажу израсходованные токены.")
                         .format(model=esc(config.comments_model)))
        else:
            lines.append(t("Около {usd} за комментарий на {model}.").format(
                usd=usd(each), model=esc(price.model_name(config.comments_model))))
        return lines
    calls = sum(row["calls"] for row in rows)
    known = [row for row in rows if row["model"] in price.PRICES]
    # Requests to Claude, not comments: one request may carry several (until 1.23.0 «7 проверок» next to «14 комментариев»).
    checks = f"{calls} {plural(calls, 'запрос', 'запроса', 'запросов')}"
    if known:
        total = price.spent(rows)
        lines.append(t("За {days} дней: {checks}, ≈ {usd} ({models}).").format(
            days=SPENDING_DAYS, checks=checks, usd=usd(total),
            models=esc(", ".join(price.model_name(row["model"]) for row in known))))
    else:
        lines.append(t("За {days} дней: {checks}.").format(days=SPENDING_DAYS, checks=checks))
    for row in rows:
        if row["model"] not in price.PRICES:
            lines.append(t("{model}: {tokens_in} токенов на входе, {tokens_out} на выходе — цену этой модели я не знаю.")
                         .format(model=esc(row["model"]), tokens_in=_fmt(row["input_tokens"]),
                                 tokens_out=_fmt(row["output_tokens"])))
    lines.append(t("<i>По ценам Anthropic на {date}; точный счёт — на console.anthropic.com.</i>").format(
        date=_dated(datetime.fromisoformat(price.PRICES_AS_OF))))
    return lines


REMOVED_SHOWN = 5


async def removed_screen(db: Database, config: Config, offset: int = 0, review_id: int | None = None) -> Screen:
    """«🧹 Удалил сам», under «💬 Комментарии»: what the bot deleted without
    asking (no card is sent about those), a mistake and a ban a button each, a
    page at a time — from the offset-th, or the page with review_id, where a button was pressed;
    and what was gone before the bot — whether the group still needs its
    other antispam bot."""
    tz = await notifier.owner_tz(db, config)
    removed = await db.removed_reviews(COMMENTS_STATS_DAYS)
    lines = [t("<b>🧹 Удалил сам</b>"), "",
             t("За {days} дней: {n}").format(days=COMMENTS_STATS_DAYS, n=len(removed))]
    rows: list[list[InlineKeyboardButton]] = []
    if review_id is not None:
        offset = next((at for at, review in enumerate(removed) if review["id"] == review_id), 0)
    offset = min(offset, max(len(removed) - 1, 0)) // REMOVED_SHOWN * REMOVED_SHOWN
    for number, review in enumerate(removed[offset:offset + REMOVED_SHOWN], offset + 1):
        head = [t(comments.LABELS.get(review["category"], review["category"])) + f" {review['confidence']}%",
                _local(review["reviewed_at"], tz), comments.defang(review["user_name"])]
        lines += ["", f"<b>{number}.</b> " + esc(" · ".join(part for part in head if part))]
        if review["text"]:
            lines.append(esc(f"«{comments.excerpt(review['text'])}»"))
        if review["label"] == "false_positive":
            lines.append(t("❌ Отмечено: ошибка"))
        if review["action"] == "banned":
            lines.append(t("🔨 Автор забанен"))
        row = []
        if review["label"] != "false_positive":
            row.append(_button(t("❌ {n} — ошибка").format(n=number), f"{COMMENTS_DONE}:ok:{review['id']}"))
        if review["action"] == "banned":
            row.append(_button(t("↩️ {n} — разбанить").format(n=number), f"{COMMENTS_DONE}:unban:{review['id']}"))
        elif review["label"] != "false_positive":
            row.append(_button(t("🔨 {n} — забанить").format(n=number), f"{COMMENTS_DONE}:ban:{review['id']}"))
        if row:
            rows.append(row)
    paging = []
    if offset:
        paging.append(_button(t("← Предыдущие"), f"{COMMENTS_DONE}:o:{offset - REMOVED_SHOWN}"))
    if len(removed) > offset + REMOVED_SHOWN:
        paging.append(_button(t("Следующие →"), f"{COMMENTS_DONE}:o:{offset + REMOVED_SHOWN}"))
    if paging:
        rows.append(paging)
    stats = await db.review_stats(COMMENTS_STATS_DAYS)
    lines += ["", t("<b>Удалили без меня</b>"),
              t("Опасные, которых не стало раньше карточки: {n}").format(n=stats["gone"]),
              t("Обычные, по мнению модели: {n}").format(n=stats["gone_ok"]),
              t("<i>Это другой бот группы или сам автор: кто удалил, Telegram не говорит. Смотрю один раз, через "
                "2 минуты после комментария.</i>")]
    rows.append(_back(REPLIES, t("Комментарии")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def comments_screen(db: Database, config: Config) -> Screen:
    """«🛡 Проверка на опасные» (until 1.35.0 «💬 Комментарии канала»), under
    «💬 Комментарии»: what the comment monitor does, what it costs, the daily
    limit, the Claude key (sent here) and the accuracy table its cards built."""
    monitor = monitors.BY_ID[comments.MONITOR_ID]
    lines = [t("<b>🛡 Проверка на опасные</b>"), ""]
    rows: list[list[InlineKeyboardButton]] = []
    configured = monitor.requires(config)
    if not config.anthropic_api_key:
        lines.append(t("Не подключено: нужен ключ Claude API и Telegram-канал с группой обсуждения. Тогда я буду "
                       "смотреть каждый комментарий в группе обсуждения и присылать карточку с кнопками на "
                       "запрещённый контент."))
    elif not configured:
        lines.append(t("Ключ Claude есть; осталось подключить Telegram-канал с группой обсуждения: "
                       "⚙️ → 🔌 Подключения → «➖ Telegram»."))
    if configured:
        on = await monitors.is_switched_on(db, comments.MONITOR_ID)
        lines.append(
            t("Режим: сообщаю. Каждый комментарий в группе обсуждения смотрит модель; на запрещённый контент "
              "через 2 минуты приходит карточка, если за это время его не удалил другой бот. Удалить или забанить — "
              "кнопкой под ней.")
        )
        auto, fraud = await comments.auto_threshold(db), await comments.fraud_threshold(db)
        if auto:
            lines.append(t("🧒 Опасность для детей (сексуализация, вербовка подростков) от {n}%: удаляю сразу, без "
                           "вопросов и без карточки.").format(n=auto))
        if fraud:
            lines.append(t("💸 Мошенничество от {n}% в первом сообщении автора: удаляю сразу, без карточки.").format(n=fraud))
            if ready := await comments.fraud_waits_until(db):
                lines.append(t("Начну {date}: сначала месяц запоминаю, кто здесь пишет, чтобы не принять давнего "
                               "участника за новичка.").format(date=_dated(ready.astimezone(await notifier.owner_tz(db, config)))))
        if auto or fraud:
            lines.append(t("Удалённое — на экране 🧹 Удалил сам. Остальное сам не удаляю и никого сам не баню."))
        else:
            lines.append(t("Сам я ничего не удаляю. Кнопками ниже можно включить удаление сразу, без вопросов: 🧒 того, "
                           "что опасно для детей, и 💸 мошенничества в первом сообщении автора."))
        rows.append([_button(_picked(not auto, t("🧒 не удалять")), f"{COMMENTS_AUTO}:0")])
        rows.append([
            _button(_picked(choice == auto, t("🧒 от {n}%").format(n=choice)), f"{COMMENTS_AUTO}:{choice}")
            for choice in comments.AUTO_CHOICES if choice
        ])
        rows.append([
            _button(_picked(choice == fraud, t("💸 от {n}%").format(n=choice) if choice else t("💸 не удалять")),
                    f"{COMMENTS_AUTO}:fraud:{choice}")
            for choice in comments.FRAUD_CHOICES
        ])
        if config.comments_chat_id is None:
            lines.append(t("Группа: группа обсуждения канала {channel}, бот должен быть в ней админом с правом удалять "
                           "сообщения и блокировать участников.").format(channel=esc(config.telegram_channel_id)))
        else:
            lines.append(t("Группа: {chat}, бот должен быть в ней админом с правом удалять сообщения и блокировать "
                           "участников.").format(chat=esc(config.comments_chat_id)))
        lines.append(t("Модель: {model}").format(model=esc(config.comments_model)))
        if not on:
            lines.append(t("⬜ Выключено — комментарии не проверяются. Включить: ⚙️ Настройки → 🩺 Проверки."))

    # The key, the money, the limit: what makes the check safe to leave on.
    if config.anthropic_api_key:
        source = t("задан в чате") if await chat_connections.from_chat(db, "anthropic_api_key") \
            else t("из настроек хостинга")
        lines += ["", t("🔑 Ключ Claude: {source}").format(source=source)]
        rows.append([_button(t("✏️ Ключ Claude"), CLAUDE_KEY)])
    else:
        rows.append([_button(t("🔑 Прислать ключ Claude"), CLAUDE_KEY)])
    lines += ["", *await _spending(db, config)]
    limit = await comments.daily_limit(db, config)
    if limit:
        lines.append(t("Лимит: {n} {checks} в сутки — волна спама не станет счётом.").format(
            n=limit, checks=plural(limit, "проверка", "проверки", "проверок")))
    else:
        lines.append(t("Лимит: нет — каждая проверка оплачивается, сколько бы их ни было."))
    rows.append([
        _button(_picked(choice == limit, str(choice) if choice else t("без лимита")), f"{COMMENTS_LIMIT}:{choice}")
        for choice in comments.LIMIT_CHOICES
    ])

    if configured:
        stats = await db.review_stats(COMMENTS_STATS_DAYS)
        lines += ["", t("<b>За {days} дней</b>").format(days=COMMENTS_STATS_DAYS)]
        lines.append(t("Проверено комментариев: {n}").format(n=stats["checked"]))
        by_category = stats["categories"]
        if not by_category:
            lines.append(t("Помеченных пока нет."))
        else:
            lines.append(t("Помечено · подтверждено · ложных:"))
            confirmed = false_positive = 0
            for category, row in sorted(by_category.items(), key=lambda kv: -kv[1]["flagged"]):
                icon = "🔴" if category in comments.classifier.DANGEROUS else "🟠"
                label = esc(t(comments.LABELS.get(category, category)))
                lines.append(f"{icon} {label} — {row['flagged']} · {row['confirmed'] or 0} · {row['false_positive'] or 0}")
                if category in comments.UNRATED:
                    continue   # «ok, not sure» or an advertising name: neither mark says the model was right or wrong
                confirmed += row["confirmed"] or 0
                false_positive += row["false_positive"] or 0
            judged = confirmed + false_positive
            if judged:
                lines.append(
                    t("Точность по твоим отметкам: {pct}% ({confirmed} из {judged})").format(
                        pct=round(100 * confirmed / judged), confirmed=confirmed, judged=judged
                    )
                )
            else:
                lines.append(t("Отмечай карточки кнопками — из отметок складывается точность."))
    rows.append(_back(REPLIES, t("Комментарии")))
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


# «💬 Комментарии»: the comments waiting for an answer listed on one page, as many as fit in a message; «Следующие →» pages on.
REPLIES_SHOWN = 15
# Why a network could not be read, as the screen says it (replies.FAILED, NO_ACCESS, NO_TOKEN).
_REPLY_ERRORS = {
    replies.FAILED: "не смог прочитать комментарии — попробую через час",
    replies.NO_ACCESS: "нет доступа к комментариям",
    replies.NO_TOKEN: "нет токена — 📸 Instagram → «🔑 Прислать токен»",
}
# What a network's comments need, when access was refused.
_REPLY_ACCESS = {
    replies.YOUTUBE: "ключ YouTube API отклонён или кончилась квота на сутки",
    replies.INSTAGRAM: "токену нужно разрешение instagram_manage_comments: добавь его в конфигурацию входа "
                       "приложения Meta и пришли новый токен (📸 Instagram)",
}


async def _reply_sources(db: Database, config: Config) -> list[str]:
    """A line per network: whether its comments are read, how, and what is wrong."""
    found = await replies.state(db)
    tz = await get_report_tz(db, config)
    connected = monitors.reply_networks(config)
    lines = []
    for network, label in replies.LABELS.items():
        if network not in connected:
            lines.append(t("{icon} {network} — не подключён").format(icon=UNAVAILABLE, network=label))
        elif network == replies.TELEGRAM and not replies.telegram_heard(found, config):
            lines.append(t("{icon} Telegram — из группы обсуждения ещё ничего не пришло: бот должен быть в ней админом")
                         .format(icon=monitors.PENDING))
        elif network == replies.TELEGRAM:
            lines.append(t("{icon} Telegram — ответы и реакции в группе обсуждения вижу сразу, если бот в ней админ")
                         .format(icon=ON))
        elif (last := found.get(network)) is None:
            lines.append(t("{icon} {network} — ещё не читал: читаю раз в час").format(icon=monitors.PENDING, network=label))
        elif error := last.get("error"):
            reason = t(_REPLY_ACCESS[network]) if error == replies.NO_ACCESS and network in _REPLY_ACCESS \
                else t(_REPLY_ERRORS.get(error, _REPLY_ERRORS[replies.FAILED]))
            lines.append(t("{icon} {network} — {reason}").format(icon=monitors.UNCHECKED, network=label,
                                                                  reason=esc(reason)))
        else:
            what = t("issues и PR, обсуждения") if network == replies.GITHUB and config.github_token \
                else t("issues и PR; обсуждения — с GITHUB_TOKEN") if network == replies.GITHUB \
                else t("раз в час")
            lines.append(t("{icon} {network} — {what}, прочитан {when}").format(
                icon=ON, network=label, what=what, when=esc(_local(last.get("at"), tz))))
    return lines


async def _danger_line(db: Database, config: Config) -> str:
    """One line of «💬 Комментарии» on the check for dangerous ones: «Проверка
    на опасные (группа обсуждения канала): за 30 дн. проверено 40, отмечено 0
    · точность 95%» — or what it needs, or that it is off."""
    monitor = monitors.BY_ID[comments.MONITOR_ID]
    if not config.anthropic_api_key:
        return t("Проверка на опасные — с ключом Claude: кнопка ниже.")
    if not monitor.requires(config):
        return t("Проверка на опасные — ключ Claude есть, нужен Telegram-канал с группой обсуждения.")
    if not await monitors.is_switched_on(db, comments.MONITOR_ID):
        return t("⬜ Проверка на опасные выключена: ⚙️ Настройки → 🩺 Проверки.")
    stats = await db.review_stats(COMMENTS_STATS_DAYS)
    rows = stats["categories"].values()
    flagged = sum(row["flagged"] for row in rows)
    # An unsure ok and an advertising name say nothing about the model, as on 🛡.
    rated = [row for category, row in stats["categories"].items() if category not in comments.UNRATED]
    confirmed = sum(row["confirmed"] or 0 for row in rated)
    judged = confirmed + sum(row["false_positive"] or 0 for row in rated)
    line = t("Проверка на опасные (группа обсуждения канала): за {days} дн. проверено {checked}, отмечено {flagged}").format(
        days=COMMENTS_STATS_DAYS, checked=stats["checked"], flagged=flagged)
    if judged:
        line += " · " + t("точность {pct}%").format(pct=round(100 * confirmed / judged))
    return line


async def replies_screen(db: Database, config: Config, offset: int = 0) -> Screen:
    """«💬 Комментарии» (bot/monitors/replies.py): the comments that wait for
    the owner's answer, oldest first, a page from offset — REPLIES_SHOWN at
    most and no more than fit in one message; where each network is read
    from; drafts in his voice, the scan of the past, «all answered»; a line
    on the check for dangerous ones and its button. Until 1.35.0 two screens:
    «💭 Без ответа» and «💬 Комментарии» (now «🛡 Проверка на опасные»)."""
    monitor = monitors.BY_ID[replies.MONITOR_ID]
    configured = monitor.requires(config)
    lines = [t("<b>💬 Комментарии</b>"), ""]
    if not configured:
        lines.append(t("Комментарии без ответа: нужен Telegram-канал с группой обсуждения, YouTube, Instagram или "
                       "GitHub — 🔌 Подключения."))
    elif not await monitors.is_switched_on(db, replies.MONITOR_ID):
        lines.append(t("⬜ Выключено — новые комментарии не записываются. Включить: ⚙️ Настройки → 🩺 Проверки."))
    waiting = await db.awaiting()
    offset = min(max(offset, 0), max(len(waiting) - 1, 0))
    rows: list[list[InlineKeyboardButton]] = []
    tail: list[str] = []
    if configured:
        tail.append(t("Ответишь или поставишь реакцию — уйдут отсюда сами. Раз в день напомню о тех, что ждут "
                      "дольше 8 ч."))
    if waiting:
        lines.append(t("<b>Ждут твоего ответа: {n}</b>, дольше 8 ч — {late}").format(
            n=len(waiting), late=len(replies.overdue(waiting))))
        if config.anthropic_api_key:
            rows.append([_button(t("✍️ Черновики ответов"), f"{REPLIES}:draft")])
        else:
            tail.append(t("<i>Черновики ответов в твоём стиле — с ключом Claude: ⚙️ → 🔌 Подключения → 💬 Комментарии.</i>"))
    elif configured:
        lines.append(t("✅ Все комментарии отвечены."))
    tail += ["", esc(await _danger_line(db, config))]
    if configured:
        tail += ["", t("<b>Откуда читаю</b>"), *await _reply_sources(db, config),
                 t("<i>Лайк или ♥ API YouTube и Instagram не показывают: ответил так — отметь кнопкой ниже.</i>")]
    if waiting:
        # Whole lines only, as many as fit beside the fixed parts and the «…и ещё» line.
        room = notifier.SAFE_LIMIT - len("\n".join([*lines, *tail])) - 100
        shown: list[str] = []
        for row in waiting[offset:offset + REPLIES_SHOWN]:
            line = replies.row_line(row)
            if shown and len(line) + 1 > room:
                break
            shown.append(line)
            room -= len(line) + 1
        lines += shown
        rest = len(waiting) - offset - len(shown)
        if rest > 0:
            lines.append(t("…и ещё {n}").format(n=rest))
        paging = []
        if offset:
            paging.append(_button(t("← К первым"), REPLIES))
        if rest > 0:
            paging.append(_button(t("Следующие →"), f"{REPLIES}:o:{offset + len(shown)}"))
        if paging:
            rows.append(paging)
    if tail and tail[0]:
        tail.insert(0, "")
    last = []
    if waiting:
        last.append(_button(t("✅ Все отвечены"), f"{REPLIES}:clear"))
    if configured:
        last.append(_button(t("🔎 Собрать прошлые"), f"{REPLIES}:scan"))
    if last:
        rows.append(last)
    rows.append([_button(t("🛡 Проверка на опасные"), COMMENTS)])
    if monitors.BY_ID[comments.MONITOR_ID].requires(config):
        rows[-1].append(_button(t("🧹 Удалил сам"), COMMENTS_DONE))
    if await replies.voice_paused(db):
        rows.append([_button(t("Снова сохранять примеры"), f"{REPLIES}:voice:on")])
    else:
        rows.append([_button(t("Удалить примеры ответов"), f"{REPLIES}:voice")])
    rows.append(_home())
    return Screen("\n".join([*lines, *tail]), InlineKeyboardMarkup(inline_keyboard=rows))


INBOX_SHOWN = 10            # items listed on 📥 Входящие, a button each
INBOX_QUIET_DAYS = 30       # spam and service mail counted on the screen


async def inbox_screen(db: Database, config: Config) -> Screen:
    """«📥 Входящие» (bot/inbox.py): the contact bot and its link, what waits
    for the owner's answer — urgent first — a button each that brings its
    card, and how much was filed as spam and service mail."""
    lines = [t("<b>📥 Входящие</b>"), ""]
    username = await db.get_setting(inbox_bot.USERNAME_KEY)
    if not config.inbox_bot_token:
        lines.append(t("🤖 Бот для сайтов не подключён: создай его у @BotFather и пришли токен — кнопка ниже. "
                       "Пошагово: {guide}").format(guide=guide("inbox")))
    elif error := await inbox_bot.down(db, config):
        lines.append(t("{icon} Бот для сайтов не работает: Telegram не принимает его токен. Возьми действующий у "
                       "@BotFather и пришли — кнопка ниже.").format(icon=monitors.WARNING)
                     if error == inbox_bot.REFUSED else
                     t("{icon} Бот для сайтов не работает: его токен использует другая программа. Перевыпусти токен у "
                       "@BotFather и пришли — кнопка ниже.").format(icon=monitors.WARNING)
                     if error == inbox_bot.TAKEN else
                     t("{icon} Бот для сайтов не работает: не получается связаться с Telegram. Пробую снова каждые "
                       "5 минут.").format(icon=monitors.WARNING))
    elif username:
        lines.append(t("🤖 Бот для сайтов: @{name} — ссылка t.me/{name}").format(name=esc(username)))
    else:
        lines.append(t("{icon} Бот для сайтов не запустился: Telegram не принял токен. Пришли его ещё раз.").format(
            icon=monitors.UNCHECKED))
    if not config.anthropic_api_key:
        lines.append(t("<i>Без ключа Claude всё приходит сразу и без категорий. Ключ — на экране «💬 Комментарии».</i>"))
    waiting = await db.inbox()
    lines.append("")
    rows: list[list[InlineKeyboardButton]] = []
    if waiting:
        lines.append(t("<b>Ждут ответа: {n}</b>").format(n=len(waiting)))
        shown = waiting[:INBOX_SHOWN]
        lines += [f"{n}. {inbox.row_line(item).removeprefix('• ')}" for n, item in enumerate(shown, 1)]
        if len(waiting) > len(shown):
            lines.append(t("…и ещё {n}").format(n=len(waiting) - len(shown)))
        lines += ["", t("<i>Номер ниже присылает карточку: ответь на неё — ответ уйдёт человеку.</i>")]
        rows += _rows([_button(str(n), f"{INBOX}:o:{item['id']}") for n, item in enumerate(shown, 1)], 5)
    else:
        lines.append(t("✅ Всё отвечено."))
    quiet = await db.inbox((inbox.SPAM, inbox.BLOCKED, inbox.SERVICE), since=utcnow() - timedelta(days=INBOX_QUIET_DAYS))
    if quiet:
        spam = sum(1 for item in quiet if item["status"] != inbox.SERVICE)
        lines += ["", t("За {days} дней отложено: спам — {spam}, служебные письма — {service}.").format(
            days=INBOX_QUIET_DAYS, spam=spam, service=len(quiet) - spam)]
    rows.append([_button(t("🔑 Сменить токен бота") if config.inbox_bot_token else t("🔑 Подключить бота"),
                         INBOX_TOKEN)])
    rows.append(_home())
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


def voice_clear_confirm() -> Screen:
    return Screen(t("Удалить все примеры для черновиков и остановить их сбор? "
                    "Комментарии в очереди и ранее отправленные копии останутся. "
                    "Сбор можно снова включить здесь."), InlineKeyboardMarkup(inline_keyboard=[
        [_button(t("Удалить и остановить сбор"), f"{REPLIES}:voice:off")],
        _back(REPLIES, t("Комментарии")),
    ]))


async def replies_clear_confirm(db: Database) -> Screen:
    """«✅ Все отвечены» asks first: the list cannot be brought back."""
    waiting = await db.awaiting()
    n = len(waiting)
    text = t("Отметить все {n} {comments} отвеченными? Они уйдут из списка и из напоминаний, вернуть их нельзя.").format(
        n=n, comments=plural(n, "комментарий", "комментария", "комментариев"))
    # «Yes» covers the comments counted here: one that comes while the owner reads stays on the list.
    upto = max((row["id"] for row in waiting), default=0)
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[
        [_button(t("✅ Да, все отвечены"), f"{REPLIES}:clear:yes:{upto}")],
        _back(REPLIES, t("Комментарии")),
    ]))


def scan_note(config: Config, added: dict[str, int]) -> str:
    """What «🔎 Собрать прошлые» found, network by network (plain text, for Screen.noted)."""
    found = ", ".join(f"{replies.LABELS[network]} — {n}" for network, n in added.items())
    lines = [t("Нашёл старых без ответа: {found}.").format(found=found) if found
             else t("Прочитать прошлое не удалось — причина ниже, в «Откуда читаю».")]
    if replies.TELEGRAM in monitors.reply_networks(config):
        lines.append(t("Прошлое Telegram бот не видит — для него скрипт scripts/unanswered_history.py "
                       "(docs/connect/replies.md)."))
    return " ".join(lines)


def drafts_screens(written: list[tuple[dict, str]]) -> list[Screen]:
    """The drafts: each comment's excerpt, its draft as <code> (a tap copies
    it) and the link to answer — in as many messages as they need (a draft
    is paid for: none is left out); the buttons under the last one. Nothing
    is posted by the bot."""
    pages: list[list[str]] = [[t("<b>✍️ Черновики ответов</b>"),
                               t("<i>Нажми на черновик — он скопируется; поправь и ответь сам. Я ничего не публикую.</i>")]]
    for n, (row, draft) in enumerate(written, 1):
        excerpt = replies.row_line(row).removeprefix("• ")
        body = f"<code>{esc(draft)}</code>" if draft else t("<i>без черновика: похоже на спам — реакция или удаление</i>")
        block = ["", f"{n}. {excerpt}", body]
        if len("\n".join([*pages[-1], *block])) > notifier.SAFE_LIMIT:
            pages.append(block[1:])
        else:
            pages[-1] += block
    keyboard = InlineKeyboardMarkup(inline_keyboard=[_back(REPLIES, t("Комментарии")), _home()])
    return [Screen("\n".join(page), keyboard if n == len(pages) else None) for n, page in enumerate(pages, 1)]


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def language_note() -> Screen:
    """Once, right after a claim that switched the bot to English."""
    return Screen(t("🗣 Говорю по-английски, как твой Telegram. Перейти на русский — кнопка ниже."),
                  InlineKeyboardMarkup(inline_keyboard=[[_button(t("🗣 Язык / Language"), f"{SETTINGS}:lang")]]))


# Each language by its own name, so it can be found in either.
LANG_CHOICES = (("ru", "Русский"), ("en", "English"))


def language_screen(config: Config) -> Screen:
    """«🗣 Язык / Language»: the two languages to pick from, the current one
    marked. A choice, not a switch: until 1.23.0 one tap on the button turned
    the whole chat to the other language, and a stray tap did."""
    text = "\n".join([
        t("<b>🗣 Язык / Language</b>"),
        "",
        t("Сейчас: {current}").format(current=t(LANG_NAMES[config.lang])),
        t("На этом языке — кнопки, отчёты и тревоги."),
    ])
    rows = [
        [_button(_picked(code == config.lang, name), f"{SETTINGS}:lang:{code}") for code, name in LANG_CHOICES],
        _back(SETTINGS, t("Настройки")),
    ]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=rows))


async def settings(db: Database, config: Config) -> Screen:
    """⚙️ Настройки: when I write and the language in a line each, what I send
    out by myself, the version. The report's days, time and zone, the quiet
    week and the quiet hours are one screen since 1.35.0, «🔔 Когда писать»;
    the checks' switches are on «🩺 Проверки»; 🔌 Подключения moved here
    from the home screen in 1.35.0."""
    build = t(" · сборка {commit}").format(commit=esc(config.app_commit[:7])) if config.app_commit else ""
    text = "\n".join([
        t("<b>⚙️ Настройки</b>"),
        "",
        t("🔔 Когда писать: {when}").format(when=esc(await _when_summary(db, config))),
        t("🗣 Язык: {lang}").format(lang=t(LANG_NAMES[config.lang])),
        *await _outgoing_lines(db, config),
        "",
        "<i>" + t("Версия {version}").format(version=__version__) + build + "</i>",
    ])
    rows = [
        [_button(t("🔔 Когда писать"), f"{SETTINGS}:when"), _button(t("🗣 Язык / Language"), f"{SETTINGS}:lang")],
        [_button(t("🔌 Подключения"), CONNECTIONS), _button(t("🩺 Проверки"), STATUS)],
        [_button(t("📥 Входящие"), INBOX), _button(t("📦 Бэкап сейчас"), BACKUP)],
        _home(),
    ]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=rows))


def backup_address(address: str) -> Screen:
    """Under «📦 Бэкап сейчас» when the bot has a public domain: where a server takes the copy by itself."""
    return Screen(t(
        "🖥 <b>Копия на твой сервер</b>\n\nПо этому адресу сервер может сам забирать свежую базу, например каждую ночь:\n"
        "<code>{url}</code>\n\nКлючей и токенов в копии нет, но адрес сам как ключ: кто его знает, скачает базу. "
        "Сменить его — выпустить новый токен бота в @BotFather."
    ).format(url=esc(address)), InlineKeyboardMarkup(inline_keyboard=[_home()]))


async def _outgoing_lines(db: Database, config: Config) -> list[str]:
    """📤 What the bot sends out by itself and when it last landed (BOT_PRINCIPLES §4)."""
    lines = []
    if config.site_ingest_url and config.site_ingest_token:
        lines.append(await outgoing.line(db, config, outgoing.SITE, outgoing.host(config.site_ingest_url)))
        receipt = (await outgoing.state(db, outgoing.SITE, config)).get("receipt", {})
        if receipt.get("legacy"):
            lines.append(t("Сайт подтвердил доставку без разбивки по сетям."))
        for key, label in (("accepted", t("Приняты")), ("deferred", t("Ждут подтверждения")),
                           ("skipped", t("Сайт пропустил")), ("missing", t("Нет замера"))):
            names = [BY_ID[ch].label for ch in receipt.get(key, []) if ch in BY_ID]
            if names:
                lines.append(label + " — " + ", ".join(names))
    address = await watchdog.url(db, config)
    if address and tofs_status.is_tofs_url(address):
        lines.append(await outgoing.line(db, config, outgoing.TOFS))
    elif address:
        lines.append(await outgoing.line(db, config, outgoing.WATCHDOG, watchdog.name(address)))
    return ["", t("📤 <b>Отправки</b>"), *(esc(line) for line in lines)] if lines else []


def _zone_short(tz: ZoneInfo) -> str:
    """«Москва» of a named zone, its key otherwise; '' for UTC (clock() says it)."""
    if tz.key == "UTC":
        return ""
    return t(_ZONE_NAMES[tz.key]) if tz.key in _ZONE_NAMES else tz.key


async def _when_summary(db: Database, config: Config) -> str:
    """One line for the settings screen: «отчёт по субботам в 08:00 (Москва),
    тихие часы 23–8», and a running mute."""
    dow, hour, minute, tz = await _schedule(db, config)
    zone = _zone_short(tz)
    text = t("отчёт {days} в {time}").format(days=dow_pretty(dow), time=clock(hour, minute, tz))
    if zone:
        text += f" ({zone})"
    hours = await notifier.quiet_hours(db)
    text += ", " + (t("тихие часы {start}–{end}").format(start=hours[0], end=hours[1]) if hours
                    else t("тихих часов нет"))
    until = await notifier.mute_until_local(db, config)
    if until:
        text += " · " + t("молчу до {until}").format(until=until)
    return text


async def when_to_write(db: Database, config: Config) -> Screen:
    """«🔔 Когда писать»: the report's days, time and zone, the quiet week and
    the quiet hours — until 1.35.0 four buttons of ⚙️ Настройки and this
    screen. «🔕 Помолчать…» for a few hours is on the home screen."""
    dow, hour, minute, tz = await _schedule(db, config)
    quiet = await is_quiet_mode(db, config)
    hours = await notifier.quiet_hours(db)
    lines = [
        t("<b>🔔 Когда писать</b>"),
        "",
        t("Отчёт — {days} в {time}, {tz}. В это же время каждый день собираю данные.").format(
            days=dow_pretty(dow), time=f"{hour:02d}:{minute:02d}", tz=esc(tz_name(tz))),
        t("Тихая неделя — одной строкой: если за неделю ничего не изменилось, вместо отчёта пришлю «всё стабильно»."),
        t("Ночью с {start} до {end} некритичное ждёт до утра и приходит одной сводкой; 🔴 звонит всегда.").format(
            start=hours[0], end=hours[1]) if hours
        else t("Тихих часов нет: некритичное приходит сразу; 🔴 звонит всегда."),
    ]
    if until := await notifier.mute_until_local(db, config):
        lines.append(t("🔕 Молчу до {until} — снять на главной.").format(until=esc(until)))
    current = f"{hours[0]}-{hours[1]}" if hours else None
    quiet_row = [
        _button(_picked(preset == current, f"🌙 {notifier.quiet_hours_pretty(notifier.parse_quiet_hours(preset))}"), f"{SETTINGS}:qh:{preset}")
        for preset in notifier.QUIET_PRESETS
    ] + [_button(_picked(hours is None, t("🌙 выкл")), f"{SETTINGS}:qh:off")]
    rows = [
        [_button(t("📅 Дни отчёта"), f"{SETTINGS}:days"), _button(t("🕗 Время отчёта"), f"{SETTINGS}:time")],
        [_button(t("🌍 Часовой пояс"), f"{SETTINGS}:tz"),
         _button(f"{_check(quiet)} {t('Тихая неделя — одной строкой')}", f"{SETTINGS}:quiet")],
        quiet_row,
        _back(SETTINGS, t("Настройки")),
    ]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


def _duration_label(choice: str) -> str:
    """'1h' → '1 ч', '1d' → '1 д' — a mute button's label."""
    n, unit = int(choice[:-1]), choice[-1]
    if unit == "d":
        return f"{n} {plural(n, 'день', 'дня', 'дней')}"
    if unit == "h":
        return f"{n} {plural(n, 'час', 'часа', 'часов')}"
    return f"{n} {plural(n, 'минута', 'минуты', 'минут')}"


async def report_days(db: Database, config: Config) -> Screen:
    dow, hour, minute, tz = await _schedule(db, config)
    days = dow_days(dow)
    text = t(
        "<b>📅 Дни отчёта</b>\n\n"
        "Сейчас: {days}, в {time}\n\n"
        "Отметь дни, когда присылать отчёт. Данные собираются каждый день, "
        "а о проблемах я пишу сразу, в любой день."
    ).format(days=dow_pretty(dow), time=clock(hour, minute, tz))
    toggles = [_button(f"{_check(d in days)} {t(_DOW_SHORT[d])}", f"{SETTINGS}:day:{d}") for d in DOW_ORDER]
    presets = [
        _button(_picked(dow_days(expr) == days, t(label)), f"{SETTINGS}:days:{expr}") for label, expr in _DAY_PRESETS
    ]
    rows = [toggles[:4], toggles[4:], presets, _back(f"{SETTINGS}:when", t("Когда писать"))]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=rows))


async def report_time(db: Database, config: Config) -> Screen:
    _, hour, minute, tz = await _schedule(db, config)
    if tz.key == "UTC":
        zone = t("Часы ниже — по UTC. Чтобы выбирать по своим часам, укажи пояс: 🔔 Когда писать → 🌍 Часовой пояс.")
    else:
        zone = t("Часы ниже — по поясу {tz}.").format(tz=esc(tz_name(tz)))
    text = t(
        "<b>🕗 Время отчёта</b>\n\n"
        "Сейчас: {time}\n\n"
        "{zone} Час — в сетке, минуты — в ряду под ней."
    ).format(time=clock(hour, minute, tz), zone=zone)
    hours = [_button(_picked(h == hour, f"{h:02d}:00"), f"{SETTINGS}:hour:{h}") for h in range(24)]
    minutes = [_button(_picked(m == minute, f":{m:02d}"), f"{SETTINGS}:minute:{m}") for m in MINUTE_CHOICES]
    rows = _rows(hours, 4) + [minutes, _back(f"{SETTINGS}:when", t("Когда писать"))]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=rows))


async def timezone(db: Database, config: Config) -> Screen:
    tz = await get_report_tz(db, config)
    text = t(
        "<b>🌍 Часовой пояс</b>\n\n"
        "Сейчас: {tz}, там {now:%H:%M}\n\n"
        "По этому поясу считаются время и дни отчёта. Выбери свой — или нажми «✏️ Другой пояс…» и пришли его название, "
        "например Asia/Kolkata"
    ).format(tz=esc(tz_name(tz)), now=utcnow().astimezone(tz))
    picks = []
    for key, name in COMMON_ZONES:
        label = name if key == "UTC" else f"{t(name)} {utc_offset(ZoneInfo(key)).removeprefix('UTC')}"
        picks.append(_button(_picked(key == tz.key, label), f"{SETTINGS}:tz:{key}"))
    rows = _rows(picks) + [[_button(t("✏️ Другой пояс…"), TZ_OTHER)], _back(f"{SETTINGS}:when", t("Когда писать"))]
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=rows))


async def linkedin(db: Database, config: Config) -> Screen:
    """How the LinkedIn number is collected, the cookie's age, the manual input."""
    lines = [
        "<b>💼 LinkedIn</b>",
        "",
        t("Профиль: {url}").format(url=esc(config.linkedin_profile_url or t("не задан"))),
    ]
    latest = await db.get_latest("linkedin")
    if latest:
        how = t("введено вручную") if latest["source"] == "manual" else t("собрано по cookie")
        lines.append(t("Последнее значение: {count} — {how} {when}").format(
            count=_fmt(latest["count"]), how=how, when=_day(latest["collected_at"])))
    else:
        lines.append(t("Последнее значение: пока нет"))
    lines.append("")

    age = await get_cookie_age_days(db)
    if await db.get_setting("cookie_expired_alerted") == "1":
        lines.append(t("🟠 LinkedIn отклонил cookie: пришли новый — «🔑 Прислать cookie» ниже — или вводи число вручную."))
    elif age is not None and age >= COOKIE_AGING_DAYS:
        lines.append(
            t("🟠 Cookie установлен {age} {d} назад и скоро истечёт — пора обновить.").format(age=age, d=_days(age))
        )
    elif age is not None:
        left = COOKIE_AGING_DAYS - age
        lines.append(
            t(
                "✅ Число собирается само по cookie. Он установлен {age} {d} назад, "
                "напомню обновить через ~{left} {ld}."
            ).format(age=age, d=_days(age), left=left, ld=_days(left))
        )
    elif await db.get_setting("linkedin_li_at") or config.linkedin_li_at:
        lines.append(
            t(
                "✅ Число собирается само по cookie, но срок его жизни я не вижу. "
                "Пришли cookie заново — «🔑 Прислать cookie» ниже — и я напомню, когда его обновить."
            )
        )
    else:
        lines.append(t("🔢 Число вводится вручную: cookie не задан."))
    lines += [
        "",
        t(
            "<b>Автосбор</b>: нажми «🔑 Прислать cookie» и пришли cookie li_at — строку, по которой LinkedIn "
            "узнаёт, что ты вошёл. Я проверю её и сразу удалю сообщение."
        ),
        t("Пошагово: {guide}").format(guide=guide("linkedin")),
        t("<i>LinkedIn запрещает автоматический доступ, так что автосбор — на твой риск.</i>"),
    ]
    rows = [
        [_button(t("🔑 Прислать cookie"), LI_COOKIE), _button(t("🔢 Ввести число вручную"), LI_ENTER)],
        [_button(t("✏️ Сменить профиль"), CONN_ADD["linkedin"])],
        _back(CONNECTIONS, t("Подключения")),
    ]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def instagram(db: Database, config: Config) -> Screen:
    """How the Instagram number is collected and how long the token lives."""
    lines = [
        "<b>📸 Instagram</b>",
        "",
        t("Нужно: профессиональный аккаунт (Автор или Бизнес) и около 15 минут в кабинете Meta для разработчиков. "
          "Пошагово: {guide}").format(guide=guide("instagram")),
        "",
        t("Аккаунт: {account}").format(account=esc(BY_ID["instagram"].target(config) or t("не задан"))),
    ]
    latest = await db.get_latest("instagram")
    if latest:
        lines.append(t("Последнее значение: {count} — собрано {when}").format(
            count=_fmt(latest["count"]), when=_day(latest["collected_at"])))
    else:
        lines.append(t("Последнее значение: пока нет"))
    lines.append("")

    token = await ig.get_active_token(db, config)
    age = await ig.get_token_age_days(db)
    expiry = await ig.get_expiry(db)
    working = False
    if not token:
        lines.append(t("🟠 Токена нет: без него число не собирается."))
    elif await db.get_setting("instagram_token_alerted") == "1":
        lines.append(t("🟠 Instagram отклонил токен: отозван или истёк — пришли новый: «🔑 Прислать токен» ниже."))
    elif isinstance(expiry, datetime) and ig.days_left(expiry) <= ig.EXPIRY_WARN_DAYS:
        date = _dated(expiry.astimezone(await get_report_tz(db, config)))
        lines.append(
            t(
                "🟠 Токен истекает {date}: продлить его сам я не могу. Нажми «Generate token» в кабинете Meta "
                "и пришли новый через «🔑 Прислать токен»."
            ).format(date=date)
        )
    else:
        working = True
        lines.append(
            t("✅ Число собирается само по токену из настроек хостинга.")
            if age is None
            else t("✅ Число собирается само по токену. Он задан {age} {d} назад.").format(age=age, d=_days(age))
        )
        if expiry == ig.NEVER:
            lines.append(t("По данным Meta, срока у токена нет: если Meta его отзовёт, я скажу."))
        elif isinstance(expiry, datetime):
            date = _dated(expiry.astimezone(await get_report_tz(db, config)))
            lines.append(
                t(
                    "Действует до {date}: срок задан в настройках приложения Meta, продлить токен сам я не могу. "
                    "За неделю до срока напомню."
                ).format(date=date)
            )
        else:
            lines.append(
                t(
                    "Срок токена Meta мне не сообщила: он задаётся в настройках приложения, по умолчанию токен "
                    "бессрочный. Если Meta его отклонит, я скажу."
                )
            )
    lines += [
        "",
        # A working token is replaced, not «ready» (until 1.23.0 the screen asked for it all the same).
        t(
            "Заменить токен — «🔑 Прислать токен» и новый одним сообщением. "
            "Я проверю его и сразу удалю сообщение."
        ) if working else t(
            "Когда токен готов, нажми «🔑 Прислать токен» и пришли его одним сообщением. "
            "Я проверю его и сразу удалю сообщение."
        ),
        t("<i>Это официальный API: бот читает только публичные данные своего аккаунта.</i>"),
    ]
    rows = [[_button(t("🔑 Прислать токен"), IG_TOKEN), _button(t("✏️ Сменить аккаунт"), CONN_ADD["instagram"])],
            _back(CONNECTIONS, t("Подключения"))]
    return Screen("\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def linkedin_prompt(db: Database) -> Screen:
    latest = await db.get_latest("linkedin")
    current = t("\nСейчас: {count}").format(count=_fmt(latest["count"])) if latest else ""
    return Screen(
        t("<b>🔢 LinkedIn вручную</b>\n\nПришли число подписчиков одним сообщением, например 4520.{current}").format(
            current=current
        ),
        InlineKeyboardMarkup(inline_keyboard=[[_cancel(LI_CANCEL)]]),
    )


# The text-input conversations (bot/handlers.py): what is asked for, by kind.
INPUT_PROMPTS = {
    "leak_key": (
        "🔑 Ключ API Have I Been Pwned: haveibeenpwned.com/API/Key, хватает тарифа Core 1 (от $4,39 в месяц). "
        "Пошагово: {guide}\n"
        "Пришли ключ одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "lc_url": "🔗 Пришли ссылку или перешли сообщение с ней — до трёх ссылок за раз. Открывать её я не буду.",
    "lc_google": (
        "🔑 Ключ API Google: console.cloud.google.com → APIs & Services → включи «Safe Browsing API» → "
        "Credentials → «Create credentials» → «API key». Бесплатно, для некоммерческого использования. "
        "Пошагово: {guide}\n"
        "Пришли ключ одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "lc_yandex": (
        "🔑 Ключ Яндекс Safe Browsing API: developer.tech.yandex.ru → «Подключить API» → «Safe Browsing API». "
        "Пошагово: {guide}\n"
        "Пришли ключ одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "lc_urlhaus": (
        "🔑 Auth-Key URLhaus: войди на auth.abuse.ch и скопируй ключ — он бесплатный. Пошагово: {guide}\n"
        "Пришли ключ одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "lc_virustotal": (
        "🔑 Ключ API VirusTotal: virustotal.com → войди → меню профиля → «API key». Бесплатный ключ — 4 запроса "
        "в минуту и 500 в сутки. Пошагово: {guide}\n"
        "Пришли ключ одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "leak_emails": (
        "📧 Пришли через запятую почты, которые проверять, — до 10. Наружу они уйдут только на haveibeenpwned.com."
    ),
    "rep_words": (
        "🏷 Пришли через запятую, как тебя и твои продукты ищут: имя и фамилию (обоими алфавитами, если так ищут), "
        "названия продуктов и сайтов — например: Семён Моргунов, Semyon Morgunov, FoundYou, Fingerprint. "
        "Регистр не важен; пробел внутри слова находит и слитное написание."
    ),
    "rep_google": (
        "🔑 Ключ Google для Search Console, только на чтение: в Google Cloud заводится служебный аккаунт с файлом "
        "ключа, а в Search Console ему открывают доступ к сайту. Пошагово: {guide}\n"
        "Пришли файл или его текст одним сообщением — я проверю ключ и сразу удалю сообщение."
    ),
    "rep_yandex": (
        "🔑 Токен Яндекс.Вебмастера: приложение на oauth.yandex.ru с правами webmaster:hostinfo и webmaster:verify — "
        "так велит Яндекс; второе умеет ещё добавлять сайты, я только читаю. Токен живёт полгода — "
        "когда истечёт, отчёт скажет. Пошагово: {guide}\n"
        "Пришли его одним сообщением — я проверю и сразу удалю."
    ),
    "rep_ai": (
        "🔑 Токен Cloudflare, только на чтение: dash.cloudflare.com → My Profile → API Tokens → Create Token, "
        "права «Zone Read» и «Analytics Read». Пошагово: {guide}\n"
        "Пришли токен одним сообщением — я проверю его и сразу удалю сообщение."
    ),
    "conn_telegram": (
        "📣 Пришли @username канала или ссылку t.me/…, а если канал закрытый — перешли сюда любой его пост. "
        "Сначала добавь меня в администраторы канала: так я увижу и подписчиков, и вступления с постами. "
        "Убрать канал, заданный здесь, — пришли «-»."
    ),
    "conn_youtube": (
        "▶️ Шаг 1 из 2. Пришли id канала YouTube — 24 знака, начинается с UC "
        "(studio.youtube.com → Настройки → Канал → Расширенные настройки), или ссылку youtube.com/channel/UC…. "
        "Убрать канал, заданный здесь, — пришли «-»."
    ),
    "conn_youtube_key": (
        "🔑 Шаг 2 из 2. Ключ YouTube бесплатный, делается за 5 минут в Google Cloud: {guide}\n"
        "Пришли его одним сообщением — я проверю его на твоём канале и сразу удалю сообщение."
    ),
    "conn_instagram": (
        "📸 Пришли @username Instagram (аккаунт должен быть профессиональным: Creator или Business). "
        "Токен попрошу следующим шагом. Убрать аккаунт, заданный здесь, — пришли «-»."
    ),
    "conn_linkedin": (
        "💼 Пришли ссылку на свой профиль LinkedIn вида https://www.linkedin.com/in/имя/. "
        "Убрать профиль, заданный здесь, — пришли «-»."
    ),
    "conn_github": (
        "🐙 Пришли логин GitHub или ссылку github.com/логин. Ключ не нужен: подписчики и звёзды "
        "открыты всем. Убрать профиль, заданный здесь, — пришли «-»."
    ),
    "cookie": (
        "🔑 Пришли cookie li_at одним сообщением. Это длинная строка, по которой LinkedIn узнаёт, что ты вошёл. "
        "На компьютере в Chrome: linkedin.com → правый клик → «Просмотреть код» → Application → Cookies → "
        "linkedin.com → li_at → Value. Пошагово: {guide}\n"
        "Я проверю его и сразу удалю сообщение."
    ),
    "token": (
        "🔑 Пришли токен Instagram одним сообщением: его выдаёт кабинет Meta для разработчиков, кнопка "
        "«Generate token». Пошагово: {guide}\n"
        "Я проверю его и сразу удалю сообщение."
    ),
    "tz": "🌍 Пришли город или название пояса одним сообщением: Ташкент, Berlin, Asia/Tashkent.",
    "mail_box": (
        "📮 Шаг 1 из 2. Пришли адрес отдельного ящика для бота — Gmail или Яндекс, например my.alerts.bot@gmail.com. "
        "Заведи новый, не основной: пароль приложения даёт доступ ко всему ящику. Пошагово: {guide}\n"
        "Убрать ящик, заданный здесь, — пришли «-»."
    ),
    "mail_box_pw": (
        "📮 Шаг 2 из 2. Пришли пароль приложения от этого ящика одним сообщением.\n"
        "Gmail: включи двухэтапную проверку → myaccount.google.com/apppasswords → создай пароль.\n"
        "Яндекс: id.yandex.ru → Безопасность → Пароли приложений → Почта, и в настройках почты разреши почтовые "
        "программы (IMAP).\n"
        "Я проверю вход и сразу удалю сообщение."
    ),
    "mail_worker": (
        "☁️ Шаг 1 из 2. Пришли адрес своего почтового воркера на Cloudflare, вида "
        "https://socialbot-mail.<аккаунт>.workers.dev. Это путь для продвинутых: нужен свой домен в Cloudflare. "
        "Пошагово: {guide}\n"
        "Убрать воркер, заданный здесь, — пришли «-»."
    ),
    "mail_worker_token": (
        "🔑 Шаг 2 из 2. Пришли токен, который ты задал воркеру при установке, одним сообщением — я проверю его "
        "запросом к воркеру и сразу удалю сообщение."
    ),
    "conn_anthropic": (
        "🔑 Пришли ключ Claude API одним сообщением. Где взять: console.anthropic.com → API Keys → Create Key. "
        "Совет: заведи для бота отдельное рабочее пространство (Workspace) с лимитом расходов — тогда волна спама "
        "не станет счётом. Пошагово: {guide}\n"
        "Я проверю ключ и сразу удалю сообщение. Убрать ключ, заданный здесь, — пришли «-»."
    ),
    "inbox_token": (
        "🤖 Пришли токен бота для сайтов одним сообщением. Где взять: @BotFather → /newbot → имя и адрес бота → "
        "токен вида 123456:AA…. Пошагово: {guide}\n"
        "Я проверю токен и сразу удалю сообщение. Отключить бота, заданного здесь, — пришли «-»."
    ),
    "watchdog": (
        "🔗 Пришли ссылку сторожа одним сообщением: https://hc-ping.com/… из healthchecks.io или ссылку из "
        "TofsDevOps. Я сразу отмечусь по ней, скажу, дошло ли, и удалю сообщение."
    ),
}
# The page of docs/connect/ a prompt points to as {guide}.
_PROMPT_GUIDES = {
    "cookie": "linkedin", "token": "instagram", "conn_youtube_key": "youtube",
    "rep_google": "reputation", "rep_yandex": "reputation", "rep_ai": "reputation",
    "conn_anthropic": "comments",
    "leak_key": "leaks",
    "lc_google": "linkcheck", "lc_yandex": "linkcheck", "lc_urlhaus": "linkcheck", "lc_virustotal": "linkcheck",
    "mail_box": "mail", "mail_worker": "mail",
    "inbox_token": "inbox",
}


def prompt_text(kind: str) -> str:
    """What a step asks for, in the chat language, with its guide's link."""
    text = t(INPUT_PROMPTS[kind])
    return text.format(guide=guide(_PROMPT_GUIDES[kind])) if kind in _PROMPT_GUIDES else text


def input_prompt(kind: str, current: str | None = None) -> Screen:
    """«Send it in one message» with a cancel button; the answer is the next
    message. current: what is set now — «✏️ Telegram» asks for a new channel,
    so it says first which one the next message would replace."""
    text = esc(prompt_text(kind))
    if current:
        text = esc(t("Сейчас: {current}").format(current=current)) + "\n\n" + text
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[[_cancel(INPUT_CANCEL)]]))


def input_retry(note: str) -> Screen:
    """A step's value was not taken: why, and the way out; the step stays open."""
    return Screen(esc(note), InlineKeyboardMarkup(inline_keyboard=[[_cancel(INPUT_CANCEL)]]))


def input_retry_tz() -> Screen:
    return Screen(
        t("Не знаю такой пояс. Пришли город по-английски (Berlin) или название вида Europe/Berlin — "
          "или нажми «✖️ Отмена»."),
        InlineKeyboardMarkup(inline_keyboard=[[_cancel(INPUT_CANCEL)]]),
    )


def restore_prompt() -> InlineKeyboardMarkup:
    """Under a .db file sent without a caption: restore, or not."""
    return InlineKeyboardMarkup(inline_keyboard=[[
        _button(t("✅ Восстановить"), f"{RESTORE}:yes"), _cancel(f"{RESTORE}:no"),
    ]])


def linkedin_retry() -> Screen:
    return Screen(
        t("Это не похоже на число. Пришли только цифры, например 4520, или нажми «✖️ Отмена»."),
        InlineKeyboardMarkup(inline_keyboard=[[_cancel(LI_CANCEL)]]),
    )


def linkedin_confirm(prev: int, count: int) -> Screen:
    """A number far from the last one is likely a typo: ask before it becomes the baseline."""
    return Screen(
        t(
            "<b>🔢 Проверь число</b>\n\n{count} сильно отличается от прошлого значения "
            "{prev}. Возможно, это опечатка."
        ).format(count=_fmt(count), prev=_fmt(prev)),
        InlineKeyboardMarkup(inline_keyboard=[
            [_button(t("Сохранить {count}").format(count=_fmt(count)), f"{LINKEDIN}:save:{count}")],
            [_button(t("🔢 Ввести заново"), LI_ENTER)],
            [_cancel(HOME)],
        ]),
    )


# ---------------------------------------------------------------------------
# «📖 Как я работаю» (until 1.35.0 two screens: «📖 Что я умею» and «❓ Значки»)
# ---------------------------------------------------------------------------


def icon_legend() -> list[str]:
    """The icon dictionary as lines: icon — what it means — what I do with it.
    What is 🔴 for this bot (BOT_PRINCIPLES §1 leaves it to each bot) is said
    once, in «Что звонит, а что ждёт» on the same screen."""
    lines = []
    for icon, meaning, does in monitors.ICON_LEGEND:
        line = f"{icon} {t(meaning)}"
        if does:
            line += f" — {t(does)}"
        lines.append(esc(line))
    return lines


def how_screen() -> Screen:
    """«📖 Как я работаю» (in the ☰ menu): what rings and
    what waits, what the bot does by itself, and the icons."""
    text = "\n".join([
        t("<b>📖 Как я работаю</b>"),
        "",
        t("Пока всё в порядке — молчу. О проблеме пишу сразу, по расписанию присылаю «🧾 Итоги недели». "
          "Всё настраивается кнопками."),
        "",
        t("<b>Что звонит, а что ждёт</b>"),
        t("🔴 звонит сразу, даже ночью и в «🔕 Помолчать»: похоже на взлом — два признака угона одного аккаунта "
          "за 6 ч или новый владелец канала; «это ты?» с кнопкой «✅ Это я» — новый админ, ссылка в описании, "
          "смена пароля, почты, телефона или 2FA, новый ключ, токен или приложение, новый владелец сайта в "
          "Search Console; пропали видео или публикации; профиль не читается; проверка писем "
          "молчит; комментарий, за который блокируют группу."),
        t("🟠 без звука, ночью ждёт сводки: новый вход в аккаунт, запрос сброса пароля, смена названия, описания без ссылки или "
          "аватарки, удалён админ, стало меньше репозиториев, падение подписчиков, истёкший cookie или токен, сбои сбора, комментарии без "
          "ответа дольше 8 ч."),
        t("Тихие часы — ⚙️ Настройки → 🔔 Когда писать; «⚙️ Не присылать такие» под тревогой выключает такие "
          "уведомления."),
        "",
        t("<b>Подписчики</b>"),
        t("• Каждый день собираю подписчиков подключённых сетей; «📈 За 30 дней» под итогами недели — график и таблица."),
        t("• GitHub: новые звёзды и форки — одним сообщением в день сбора."),
        t("• 📣 Канал — кто пришёл, ушёл и откуда, посты и реакции."),
        t("• «🧾 Итоги недели» — по расписанию и кнопкой на главной; первые после конца месяца — и за месяц."),
        "",
        t("<b>Безопасность</b>"),
        t("• Каждые 30 минут сверяю профили: название, описание, ссылки, аватарку, админов и владельца, число "
          "видео, публикаций и репозиториев. Раз в неделю проверяю, что ссылки в описаниях открываются."),
        t("• ✉️ Письма безопасности: новые входы, смена пароля, почты, телефона или 2FA, новый ключ или "
          "приложение, новый владелец сайта в Search Console, коды входа."),
        t("• При подключении сети — один совет про 2FA и резервные коды; паролей не спрашиваю."),
        t("• 🔓 Утечки почты — по Have I Been Pwned. 🔗 Пришли ссылку — скажу, можно ли по ней переходить; "
          "саму не открываю."),
        t("• Для разработчика: упавший деплой, PR от Dependabot, уязвимости в пакетах."),
        "",
        t("<b>Комментарии и репутация</b>"),
        t("• 💬 Комментарии — те, что ждут твоего ответа: раз в день напоминаю о тех, что ждут дольше 8 ч, и по "
          "кнопке пишу черновики ответов."),
        t("• Проверка на опасные (с ключом Claude): карточка с кнопками на то, за что блокируют группу. Сам "
          "ничего не удаляю; сразу убирать опасное для детей и мошенничество новичков можно включить."),
        t("• 🔎 Репутация — сколько раз тебя искали в Google и Яндексе и сколько раз ИИ-ассистенты открывали "
          "твои страницы."),
        "",
        t("<b>Сам за собой</b>"),
        t("• ⏱ Сторож скажет, если я остановлюсь. Копия базы — по кнопке «📦 Бэкап сейчас»."),
        t("• 🩺 Проверки — каждая проверка, когда она шла, и выключатель к ней."),
        "",
        t("<b>Значки</b>"),
        *icon_legend(),
    ])
    return Screen(text, InlineKeyboardMarkup(inline_keyboard=[_home()]))
