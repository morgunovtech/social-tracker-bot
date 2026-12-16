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
from bot.i18n import plural, t
from bot.monitors import OK, UNMARKED, WARNING, is_on
from bot.platforms import BY_ID
from bot.platforms.base import Platform
from bot.reporter import day_month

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
    problem: str = ""  # what is wrong, as a sentence, for an answer that is not the best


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
    short: str  # what is wrong, as a sentence: «YouTube: резервные коды 2FA не сохранены»


@dataclass(frozen=True)
class Summary:
    known: int  # items with a mark
    total: int  # items a mail or the owner can answer
    problems: tuple[Problem, ...]  # known problems, the most important first


def _yes_no(weight: int, problem: str) -> tuple[Choice, ...]:
    return Choice("yes", "да", weight), Choice("no", "нет", 0, problem=problem)


GENERIC = (
    Item(
        "2fa",
        "2FA",
        "Как включена двухфакторная защита?",
        (
            Choice("app", "приложение/ключ", 4),
            Choice("sms", "SMS", 2, problem="2FA только по SMS"),
            Choice("off", "нет", 0, problem="2FA выключена"),
            # A mail that says 2FA was turned on but not how (Google's does).
            Choice("on", "включена, способ не назван", 4, tap=False),
        ),
        "включи 2FA через приложение-аутентификатор или ключ доступа — SMS перехватывают перевыпуском SIM",
    ),
    Item(
        "backup",
        "Резервные коды",
        "Резервные коды 2FA сохранены?",
        _yes_no(2, "резервные коды 2FA не сохранены"),
        "сохрани резервные коды 2FA в менеджере паролей — без них потеря телефона = потеря аккаунта",
    ),
    Item(
        "recovery",
        "Почта и телефон актуальны",
        "Почта и телефон для восстановления актуальны?",
        _yes_no(2, "почта и телефон для восстановления устарели"),
        "проверь почту и телефон для восстановления — через них аккаунт возвращают после взлома",
    ),
    Item(
        "unique",
        "Уникальный пароль",
        "Пароль уникальный и хранится в менеджере паролей?",
        _yes_no(1, "пароль не уникальный"),
        "поставь уникальный пароль из менеджера паролей — повторённый пароль утекает вместе с чужим сайтом",
    ),
)

TELEGRAM = (
    Item(
        "2fa",
        "Облачный пароль",
        "Облачный пароль включён? Настройки → Конфиденциальность → Облачный пароль",
        (Choice("on", "включён", 4), Choice("off", "нет", 0, problem="облачный пароль не включён")),
        "включи облачный пароль (Настройки → Конфиденциальность) — без него для входа хватает одного кода",
    ),
    Item(
        "backup",
        "Почта восстановления",
        "К облачному паролю привязана почта для восстановления?",
        _yes_no(2, "у облачного пароля нет почты для восстановления"),
        "укажи почту для восстановления облачного пароля — без неё забытый пароль не вернуть",
    ),
    Item(
        "sessions",
        "Только свои сеансы",
        "Все сеансы в Настройки → Устройства — твои?",
        _yes_no(2, "в Устройствах есть чужие сеансы"),
        "открой Настройки → Устройства и заверши незнакомые сеансы — через них читают чаты и управляют каналом",
    ),
    Item(
        "unique",
        "Уникальный пароль",
        "Облачный пароль уникальный, больше нигде не используется?",
        _yes_no(1, "облачный пароль используется где-то ещё"),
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

# The last checklist step: when the password was changed, under the "pwd" key.
# A security mail knows the day, and so does «сегодня»: an ISO date. The other
# answers are ranges — «около полугода» is not a day — so they are stored as
# the range's name, the mark's date is the day of the answer, and the range
# moves on from there. Until 1.22.2 a range was stored as a day too, that many
# days before the answer, and the screens said «180 дн. назад» for «около
# полугода»: such a mark is read as its range (Age.before).
PASSWORD_KEY = "pwd"
PASSWORD_LABEL = "Смена пароля"
PASSWORD_QUESTION = "Когда пароль менялся последний раз?"
PASSWORD_ADVICE = "уникальный пароль не нужно менять по расписанию, но если он старше года или мог утечь — смени"
TODAY = "today"


@dataclass(frozen=True)
class Age:
    """An answer to the password question that is a range of days, not a day."""
    value: str  # stored under "pwd"
    button: str
    shown: str  # the answer on the screens while it is fresh
    low: int  # the youngest the password can be on the day of the answer, in days
    high: int | None  # the oldest; None: no limit
    before: int  # the days before the answer 1.22.1 and earlier stored for this button


AGES = (
    Age("month", "около месяца назад", "около месяца назад", 1, 90, 30),
    Age("half", "около полугода назад", "около полугода назад", 91, PASSWORD_MAX_AGE_DAYS, 180),
    Age("year", "больше года / не помню", "больше года назад", PASSWORD_MAX_AGE_DAYS + 1, None, PASSWORD_MAX_AGE_DAYS + 1),
)
AGE_BY_VALUE = {a.value: a for a in AGES}
# The question's buttons, in order: (callback value, label).
PASSWORD_CHOICES = ((TODAY, "сегодня"),) + tuple((a.value, a.button) for a in AGES)
# A range answer shows its own words this long, then the range in months as it ages.
FRESH_DAYS = 30
# The password buttons came with the guided checklist (#16); marks keep their
# day since 1.19.0. An owner's mark without a day was tapped between the two.
BUTTONS_SINCE = date(2026, 11, 3)
DATED_SINCE = date(2026, 11, 30)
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
    """The account's marks by item key, plus "pwd" — the last password change:
    an ISO date, or the name of the owner's range (see password())."""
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


def password_answer(choice: str, today: date) -> str | None:
    """What a tap on the password question stores: «сегодня» the day, a range
    its name; None for anything else. 1.22.1's buttons carried the days before
    the answer (0, 30, 180, 366): a button left in an old message still works."""
    if choice in (TODAY, "0"):
        return today.isoformat()
    if choice in AGE_BY_VALUE:
        return choice
    old = next((a for a in AGES if str(a.before) == choice), None)
    return old.value if old else None


@dataclass(frozen=True)
class Password:
    """What the password mark says: the day of the change, or the owner's range."""
    day: date | None  # known from a mail or «сегодня»
    age: Age | None  # the range the owner gave, when the day is not known
    since: int  # days since that range was given


# How sure it is the password is over a year old.
CERTAIN, LIKELY = "certain", "likely"


def password(ans: dict[str, Mark], today: date) -> Password | None:
    mark = ans.get(PASSWORD_KEY)
    if mark is None:
        return None
    since = (today - mark.on).days if mark.on else 0
    if mark.value in AGE_BY_VALUE:
        return Password(None, AGE_BY_VALUE[mark.value], since)
    try:
        day = date.fromisoformat(mark.value)
    except ValueError:
        return None
    if mark.by == BY_YOU:  # a range stored as a day (1.22.1 and earlier)
        tapped = mark.on or _undated_tap(day)
        old = next((a for a in AGES if tapped and a.before == (tapped - day).days), None)
        if old:
            return Password(None, old, (today - tapped).days)
    return Password(day, None, 0)


def _undated_tap(day: date) -> date | None:
    """The day an undated mark was tapped, when only one button fits. Before
    1.19.0 a mark kept no day; the password buttons came on BUTTONS_SINCE and
    marks are dated since DATED_SINCE, so the tap fell between the two — fewer
    days than lie between any two buttons."""
    fits = [day + timedelta(days=a.before) for a in AGES]
    fits = [d for d in fits if BUTTONS_SINCE <= d <= DATED_SINCE]
    return fits[0] if len(fits) == 1 else None


def password_overdue(pw: Password, today: date) -> str | None:
    """CERTAIN: the password is over a year old. LIKELY: the middle of the
    owner's range is — more likely than not, and the nudge is to check, not an
    alarm. None: neither."""
    if pw.day is not None:
        return CERTAIN if (today - pw.day).days > PASSWORD_MAX_AGE_DAYS else None
    if pw.age.low + pw.since > PASSWORD_MAX_AGE_DAYS:
        return CERTAIN
    if pw.age.high is not None and (pw.age.low + pw.age.high) / 2 + pw.since > PASSWORD_MAX_AGE_DAYS:
        return LIKELY
    return None


def chosen(item: Item, ans: dict[str, Mark]) -> Choice | None:
    mark = ans.get(item.key)
    return next((c for c in item.choices if mark and c.value == mark.value), None)


def source(mark: Mark | None) -> str:
    """Where a mark came from, as the screens show it."""
    if mark is None:
        return ""
    if mark.by == BY_MAIL:
        return t("из письма от {day}").format(day=day_month(mark.on)) if mark.on else t("из письма")
    return t("отмечено тобой {day}").format(day=day_month(mark.on)) if mark.on else t("отмечено тобой")


def item_status(item: Item, ans: dict[str, Mark]) -> tuple[str, str]:
    """(icon, answer) of one item: ✅ best answer, 🟠 a known problem, ❓ not checked."""
    choice = chosen(item, ans)
    if choice is None:
        return UNMARKED, t(UNKNOWN)
    return (OK if choice.weight == item.best else WARNING), t(choice.button)


def password_status(ans: dict[str, Mark], today: date) -> tuple[str, str]:
    """(icon, when): a known day in days; the owner's range in its own words
    while fresh, then in months as it ages — never a day the owner did not give."""
    pw = password(ans, today)
    if pw is None:
        return UNMARKED, t(UNKNOWN)
    icon = WARNING if password_overdue(pw, today) else OK
    if pw.day is not None:
        days = (today - pw.day).days
        return icon, (t("сегодня") if days == 0 else t("{age} дн. назад").format(age=days))
    if pw.since < FRESH_DAYS:
        return icon, t(pw.age.shown)
    low = pw.age.low + pw.since
    if low > PASSWORD_MAX_AGE_DAYS or pw.age.high is None:
        return icon, t("больше года назад")
    high = pw.age.high + pw.since
    return icon, t("{low}–{high} мес. назад").format(low=max(1, low // 30), high=-(-high // 30))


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
                f"{platform.label}: {t(choice.problem)}",
            ))
    pw = password(ans, today)
    if pw is not None:
        known += 1
        overdue = password_overdue(pw, today)
        if overdue:
            problems.append(_password_problem(platform, pw, overdue, today))
    return Summary(known, len(items(platform)) + 1, _ranked(problems))


def _password_problem(platform: Platform, pw: Password, overdue: str, today: date) -> Problem:
    """The days when the day is known; «больше года» or «похоже, больше года» for a range."""
    label = platform.label
    if pw.day is not None:
        age = (today - pw.day).days
        return Problem(
            PASSWORD_WEIGHT,
            t("{label}: пароль не менялся {age} дн. — смени, если он не уникальный или где-то светился").format(
                label=label, age=age
            ),
            t("{label}: пароль не менялся {age} дн.").format(label=label, age=age),
        )
    if overdue == CERTAIN:
        return Problem(
            PASSWORD_WEIGHT,
            t("{label}: пароль не менялся больше года — смени, если он не уникальный или где-то светился").format(
                label=label
            ),
            t("{label}: пароль не менялся больше года").format(label=label),
        )
    return Problem(
        PASSWORD_WEIGHT,
        t("{label}: пароль, похоже, не менялся больше года — смени, если он не уникальный или где-то светился").format(
            label=label
        ),
        t("{label}: пароль, похоже, не менялся больше года").format(label=label),
    )


def _ranked(problems: Iterable[Problem]) -> tuple[Problem, ...]:
    return tuple(sorted(problems, key=lambda p: -p.weight))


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
    """«YouTube: резервные коды 2FA не сохранены — и ещё 3 пункта чек-листа»,
    None without a known problem. Until 1.35.0 «YouTube · Резервные коды: нет
    и ещё 3» — the form's label and the owner's button."""
    if not summary.problems:
        return None
    line = summary.problems[0].short
    if (n := len(summary.problems) - 1) > 0:
        line += t(" — и ещё {n} {items} чек-листа").format(n=n, items=plural(n, "пункт", "пункта", "пунктов"))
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
    return headline(summary)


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
    sections.append([t("Открыть чек-лист: 🛡 Безопасность")])
    return "\n\n".join("\n".join(section) for section in sections if section)
