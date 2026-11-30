"""Security hygiene: a checklist per connected account, filled from the
evidence there is, and rare reminders.

No network shows a third-party app the 2FA state or the password age, and
Telegram's Bot API shows none of its own list. The evidence is the security
mails the bot already reads — bot/monitors/mail.py marks what a mail says
plainly: 2FA turned on, a recovery email or phone changed, the password
changed — and the owner's own marks. Each mark keeps its source and date.
An item with neither is «не проверено»: unknown, not a failure, so the
report line says how much is known and the worst known problem instead of a
score. What no network and no mail can ever show — a unique password,
backup codes outside Google — is advice given once, not an item that would
stay unknown for ever. The bot never asks for a password.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from bot import platforms
from bot.config import Config
from bot.db import Database, utcnow
from bot.i18n import t
from bot.monitors import OK, UNMARKED, WARNING, is_on
from bot.platforms import BY_ID
from bot.platforms.base import Platform

# Past this age the password line turns into a recommendation. Not a forced
# rotation (NIST advises changing on compromise, not on a timer): a nudge
# to check the password is unique and still the user's own.
PASSWORD_MAX_AGE_DAYS = 365
# The owner's own marks are worth re-checking after this long; a mail's
# mark is as fresh as the last mail.
REVIEW_EVERY_DAYS = 90
# At most one reminder per this many days.
NUDGE_EVERY_DAYS = 30
# How many problems a reminder lists.
NUDGE_TOP = 3
PASSWORD_WEIGHT = 1

# Where a mark came from.
BY_MAIL, BY_YOU = "mail", "you"


@dataclass(frozen=True)
class Choice:
    value: str
    button: str
    weight: int  # the item's best answer has the highest; anything less is a known problem
    tap: bool = True  # a button on the question; False: only a security mail sets it


@dataclass(frozen=True)
class Item:
    key: str
    label: str  # short: fits a button together with the answer
    question: str  # asked one at a time, with the choices as buttons
    choices: tuple[Choice, ...]
    advice: str  # why it matters; listed while the answer is not the best choice

    @property
    def best(self) -> int:
        return max(c.weight for c in self.choices)

    @property
    def taps(self) -> tuple[Choice, ...]:
        return tuple(c for c in self.choices if c.tap)


@dataclass(frozen=True)
class Mark:
    value: str
    by: str  # BY_MAIL or BY_YOU
    on: date | None  # None: marked before the date was kept (1.19.0)


@dataclass(frozen=True)
class Problem:
    weight: int  # how much it matters: the most important first
    todo: str  # what to do, with the network's name
    short: str  # what is wrong, for the report line


@dataclass(frozen=True)
class Summary:
    known: int  # items with a mark
    total: int  # items a mail or the owner can answer
    problems: tuple[Problem, ...]  # known problems, the most important first


def _yes_no(weight: int) -> tuple[Choice, ...]:
    return Choice("yes", "да", weight), Choice("no", "нет", 0)


GENERIC = (
    Item(
        "2fa",
        "2FA",
        "Как включена двухфакторная защита?",
        (
            Choice("app", "приложение/ключ", 4),
            Choice("sms", "SMS", 2),
            Choice("off", "нет", 0),
            # A mail that says 2FA was turned on but not how (Google's does).
            Choice("on", "включена, способ не назван", 4, tap=False),
        ),
        "включи 2FA через приложение-аутентификатор или ключ доступа — SMS перехватывают перевыпуском SIM",
    ),
    Item(
        "backup",
        "Резервные коды",
        "Резервные коды 2FA сохранены?",
        _yes_no(2),
        "сохрани резервные коды 2FA в менеджере паролей — без них потеря телефона = потеря аккаунта",
    ),
    Item(
        "recovery",
        "Почта и телефон актуальны",
        "Почта и телефон для восстановления актуальны?",
        _yes_no(2),
        "проверь почту и телефон для восстановления — через них аккаунт возвращают после взлома",
    ),
    Item(
        "unique",
        "Уникальный пароль",
        "Пароль уникальный и хранится в менеджере паролей?",
        _yes_no(1),
        "поставь уникальный пароль из менеджера паролей — повторённый пароль утекает вместе с чужим сайтом",
    ),
)

TELEGRAM = (
    Item(
        "2fa",
        "Облачный пароль",
        "Облачный пароль включён? Настройки → Конфиденциальность → Облачный пароль",
        (Choice("on", "включён", 4), Choice("off", "нет", 0)),
        "включи облачный пароль (Настройки → Конфиденциальность) — без него для входа хватает одного кода",
    ),
    Item(
        "backup",
        "Почта восстановления",
        "К облачному паролю привязана почта для восстановления?",
        _yes_no(2),
        "укажи почту для восстановления облачного пароля — без неё забытый пароль не вернуть",
    ),
    Item(
        "sessions",
        "Только свои сеансы",
        "Все сеансы в Настройки → Устройства — твои?",
        _yes_no(2),
        "открой Настройки → Устройства и заверши незнакомые сеансы — через них читают чаты и управляют каналом",
    ),
    Item(
        "unique",
        "Уникальный пароль",
        "Облачный пароль уникальный, больше нигде не используется?",
        _yes_no(1),
        "сделай облачный пароль уникальным, из менеджера паролей",
    ),
)

CHECKLISTS: dict[str, tuple[Item, ...]] = {"generic": GENERIC, "telegram": TELEGRAM}

# What no network and no security mail can ever show: advice given once, not
# an item — such an item would stay «не проверено» for ever. Google is the one
# network said to mail about new backup codes (no sample of that mail yet, so
# no rule in mail.py reads it): backup codes stay an item for YouTube, marked
# by hand meanwhile.
ADVICE_ONLY = frozenset({"unique"})
BACKUP_BY_MAIL = frozenset({"youtube"})

# The last checklist step: when the password was changed. Stored as a date
# under the "pwd" key; the buttons set it to about that many days ago.
PASSWORD_KEY = "pwd"
PASSWORD_LABEL = "Смена пароля"
PASSWORD_QUESTION = "Когда пароль менялся последний раз?"
PASSWORD_ADVICE = "уникальный пароль не нужно менять по расписанию, но если он старше года или мог утечь — смени"
PASSWORD_AGES = {
    "сегодня": 0,
    "около месяца назад": 30,
    "около полугода назад": 180,
    "больше года / не помню": PASSWORD_MAX_AGE_DAYS + 1,
}
UNKNOWN = "не проверено"


def _advice_only(platform: Platform, item: Item) -> bool:
    if item.key in ADVICE_ONLY:
        return True
    return platform.checklist == "generic" and item.key == "backup" and platform.id not in BACKUP_BY_MAIL


def items(platform: Platform) -> tuple[Item, ...]:
    """The account's checklist: what a mail or the owner can answer."""
    return tuple(i for i in CHECKLISTS[platform.checklist] if not _advice_only(platform, i))


def advice(platform: Platform) -> tuple[Item, ...]:
    """What nothing can check for this account: said once, never counted."""
    return tuple(i for i in CHECKLISTS[platform.checklist] if _advice_only(platform, i))


def _key(platform_id: str, item: str) -> str:
    return f"hygiene_{platform_id}_{item}"


def _source(raw: str | None) -> tuple[str, date | None]:
    """«mail:2026-11-30» → (BY_MAIL, that day). A mark made before 1.19.0 has
    no source: it was the owner's, and its date is not known."""
    by, _, on = (raw or "").partition(":")
    try:
        when = date.fromisoformat(on)
    except ValueError:
        when = None
    return (by if by in (BY_MAIL, BY_YOU) else BY_YOU), when


async def marks(db: Database, platform: Platform) -> dict[str, Mark]:
    """The account's marks by item key, plus "pwd" — the ISO date of the last password change."""
    result: dict[str, Mark] = {}
    for key in [i.key for i in items(platform)] + [PASSWORD_KEY]:
        value = await db.get_setting(_key(platform.id, key))
        if value:
            by, on = _source(await db.get_setting(_key(platform.id, key) + "_by"))
            result[key] = Mark(value, by, on)
    return result


async def _store(db: Database, platform_id: str, key: str, value: str, by: str, on: date) -> None:
    await db.set_setting(_key(platform_id, key), value)
    await db.set_setting(_key(platform_id, key) + "_by", f"{by}:{on.isoformat()}")


async def set_answer(db: Database, platform_id: str, item: str, value: str) -> None:
    """The owner's own mark, from the checklist's buttons."""
    today = utcnow().date()
    await _store(db, platform_id, item, value, BY_YOU, today)
    await db.set_setting("hygiene_reviewed_at", today.isoformat())


def accepts(platform_id: str | None, key: str, value: str | None) -> Item | None:
    """The item a security mail's mark fits in this account's checklist, or
    None. A value of None (drop the mark) fits any item the checklist has;
    the password item is returned as None too — check PASSWORD_KEY first."""
    platform = BY_ID.get(platform_id or "")
    if platform is None:
        return None
    item = next((i for i in items(platform) if i.key == key), None)
    if item is None or (value is not None and value not in {c.value for c in item.choices}):
        return None
    return item


async def mark_from_mail(db: Database, platform_id: str, key: str, value: str | None, when: date) -> None:
    """A mark a security mail set — no review of the checklist by the owner.
    For "pwd" the value is the change's ISO date; None drops the item's mark:
    the mail said it changed but not how, so the old answer no longer holds."""
    if value is None:
        await db.set_setting(_key(platform_id, key), "")
        await db.set_setting(_key(platform_id, key) + "_by", "")
        return
    await _store(db, platform_id, key, value, BY_MAIL, when)


def password_age(ans: dict[str, Mark], today: date) -> int | None:
    try:
        return (today - date.fromisoformat(ans[PASSWORD_KEY].value)).days
    except (KeyError, ValueError):
        return None


def chosen(item: Item, ans: dict[str, Mark]) -> Choice | None:
    mark = ans.get(item.key)
    return next((c for c in item.choices if mark and c.value == mark.value), None)


def source(mark: Mark | None) -> str:
    """Where a mark came from, as the screens show it."""
    if mark is None:
        return ""
    if mark.by == BY_MAIL:
        return t("из письма от {day}").format(day=f"{mark.on:%d.%m}") if mark.on else t("из письма")
    return t("отмечено тобой {day}").format(day=f"{mark.on:%d.%m}") if mark.on else t("отмечено тобой")


def item_status(item: Item, ans: dict[str, Mark]) -> tuple[str, str]:
    """(icon, answer) of one item: ✅ best answer, 🟠 a known problem, ❓ not checked."""
    choice = chosen(item, ans)
    if choice is None:
        return UNMARKED, t(UNKNOWN)
    return (OK if choice.weight == item.best else WARNING), t(choice.button)


def password_status(ans: dict[str, Mark], today: date) -> tuple[str, str]:
    age = password_age(ans, today)
    if age is None:
        return UNMARKED, t(UNKNOWN)
    when = t("сегодня") if age == 0 else t("{age} дн. назад").format(age=age)
    return (WARNING if age > PASSWORD_MAX_AGE_DAYS else OK), when


def account(platform: Platform, ans: dict[str, Mark], today: date) -> Summary:
    """What is known about one account and its known problems."""
    known = 0
    problems: list[Problem] = []
    for item in items(platform):
        choice = chosen(item, ans)
        if choice is None:
            continue
        known += 1
        if choice.weight < item.best:
            problems.append(Problem(
                item.best,
                f"{platform.label}: {t(item.advice)}",
                f"{platform.label} · {t(item.label)}: {t(choice.button)}",
            ))
    age = password_age(ans, today)
    if age is not None:
        known += 1
        if age > PASSWORD_MAX_AGE_DAYS:
            problems.append(Problem(
                PASSWORD_WEIGHT,
                t("{label}: пароль не менялся {age} дн. — смени, если он не уникальный или где-то светился").format(
                    label=platform.label, age=age
                ),
                t("{label} · пароль не менялся {age} дн.").format(label=platform.label, age=age),
            ))
    return Summary(known, len(items(platform)) + 1, _ranked(problems))


def _ranked(problems: Iterable[Problem]) -> tuple[Problem, ...]:
    return tuple(sorted(problems, key=lambda p: -p.weight))


def recommendations(platform: Platform, ans: dict[str, Mark], today: date) -> list[str]:
    """What to fix on this account, the most important first. Nothing for what is not checked."""
    return [p.todo for p in account(platform, ans, today).problems]


async def overall(db: Database, config: Config) -> Summary | None:
    """What is known across the enabled accounts; None without platforms."""
    enabled = platforms.enabled(config)
    if not enabled:
        return None
    today = utcnow().date()
    known = total = 0
    problems: list[Problem] = []
    for platform in enabled:
        summary = account(platform, await marks(db, platform), today)
        known += summary.known
        total += summary.total
        problems += summary.problems
    return Summary(known, total, _ranked(problems))


def score_line(summary: Summary) -> str:
    """«🛡 Безопасность: проверено 4 из 14» — how much is known, no problem in
    it: the home screen lists the problems above (bot/attention.py)."""
    if summary.known == 0:
        return t("🛡 Безопасность: пока ничего не проверено")
    return t("🛡 Безопасность: проверено {known} из {total}").format(known=summary.known, total=summary.total)


def worst(summary: Summary) -> str | None:
    """«Telegram · пароль не менялся 393 дн. и ещё 2», None without a known problem."""
    if not summary.problems:
        return None
    line = summary.problems[0].short
    if len(summary.problems) > 1:
        line += t(" и ещё {n}").format(n=len(summary.problems) - 1)
    return line


def headline(summary: Summary) -> str:
    """«🛡 Безопасность: проверено 4 из 14, проблем нет», or the worst known problem."""
    if summary.known == 0:
        return score_line(summary)
    line = score_line(summary)
    if not summary.problems:
        return line + t(", проблем нет")
    return line + f", {WARNING} {worst(summary)}"


async def report_line(db: Database, config: Config) -> str | None:
    summary = await overall(db, config)
    if summary is None:
        return None
    return f"{headline(summary)} — /security"


def advice_lines(enabled: Iterable[Platform]) -> list[str]:
    """The once-only advice, one line per piece of advice with the accounts it is for."""
    by_text: dict[str, list[str]] = {}
    for platform in enabled:
        for item in advice(platform):
            by_text.setdefault(t(item.advice), []).append(platform.label)
    return [f"{', '.join(labels)}: {text}" for text, labels in by_text.items()]


async def nudge(db: Database, config: Config) -> str | None:
    """A reminder at most every NUDGE_EVERY_DAYS, only when there is something
    to say: a known problem, the advice not given yet, or the owner's own
    marks unreviewed for REVIEW_EVERY_DAYS. Unchecked items alone are no
    reason — the mails fill them, and a monthly «fill in the checklist» is
    the reminder nobody acts on."""
    summary = await overall(db, config)
    if summary is None:
        return None
    today = utcnow().date()
    last = await db.get_setting("hygiene_nudged_at")
    if last and today - date.fromisoformat(last) < timedelta(days=NUDGE_EVERY_DAYS):
        return None
    advised = await db.get_setting("hygiene_advised_at")
    reviewed = await db.get_setting("hygiene_reviewed_at")
    review_age = (today - date.fromisoformat(reviewed)).days if reviewed else None
    review_due = review_age is not None and review_age >= REVIEW_EVERY_DAYS
    if not summary.problems and advised and not review_due:
        return None

    await db.set_setting("hygiene_nudged_at", today.isoformat())
    sections = [[headline(summary)], [f"• {p.todo}" for p in summary.problems[:NUDGE_TOP]]]
    if not advised:
        await db.set_setting("hygiene_advised_at", today.isoformat())
        tips = advice_lines(platforms.enabled(config))
        if tips:
            sections.append([t("Этого не покажет ни сеть, ни письмо — совет один раз:")] + [f"• {tip}" for tip in tips])
        if summary.known < summary.total and not await is_on(db, config, "mail"):
            sections.append([t(
                "Остальное я отмечу сам по письмам безопасности — подключи их: 🔌 Подключения → "
                "✉️ Письма безопасности."
            )])
    if review_due:
        sections.append([
            t("Твои отметки не пересматривались {age} дн. — проверь, всё ли ещё так.").format(age=review_age)
        ])
    sections.append([t("Открыть чек-лист: /security")])
    return "\n\n".join("\n".join(section) for section in sections if section)
