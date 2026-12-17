"""Hijack detection: «похоже на взлом» only when the signs add up.

One sign alone is usually the owner: a new browser, a changed password, a
new deploy key. A hijack leaves several within minutes — a sign-in and then
a changed email, a new key and a scam link — so every sign is kept with its
time per account (the signals table), and the alert it gets is decided here:

  hijack   🔴 «похоже на взлом» — a second sign of the same account within
           WINDOW, at least one of the two strong; or one of the signs that
           are a hijack alone (ALONE: a channel got a new owner)
  ask      🔴 «это ты?» — one strong sign (a changed password, email, phone,
           2FA, a new key, a new admin, a link added to a profile, a drop in
           posts): it rings, and says it is most likely the owner
  warning  🟠 — a weak sign alone (a new sign-in, a login code, a password
           reset asked for, a renamed profile): silent, as before

The same fact reported twice (a new key by mail and by the GitHub API, two
mails about one changed password) is one sign: signs of the same kind never
add up. A sign the owner marked «✅ Это я» leaves the window, and the same
kind of the same account for MINE_QUIET after the mark comes as 🟠 — the
owner is in the middle of changing it. The labels make the false-alarm rate that
🛡 Безопасность shows.

Every 🔴 carries what to do now: the account's recovery page and three steps
(RECOVERY), instead of a generic «если это не ты».
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from bot import humanize
from bot.db import Database, parse_utc, utcnow
from bot.humanize import Explanation, Phrase, phrase
from bot.i18n import t
from bot.monitors import HIJACK as HIJACK_WORDS

WINDOW = timedelta(hours=6)
MINE_QUIET = timedelta(hours=24)
STATS_DAYS = 90

HIJACK, ASK, WARNING = "hijack", "ask", "warning"
# The level kept for a sign the owner's «✅ Это я» quieted: it is told 🟠
# like a WARNING and never pairs with a later sign, strong or weak.
QUIET = "quiet"
# Signs that are a hijack alone: the owner does not hand a channel to
# someone else by accident (the owner's decision, 2026-12-16).
ALONE = frozenset({"owner_changed"})
# The words a single strong sign carries in its headline (translated where shown).
ASK_WORDS = "это ты?"
MINE = "mine"


@dataclass(frozen=True)
class Signal:
    account: str      # connector id, or the mail's network for an account without one
    label: str        # the network as the headline names it (Google, GitHub)
    kind: str         # the fact: one id whatever source reports it
    strong: bool
    title: Phrase     # what happened, before translation: «пароль изменён»


@dataclass
class Verdict:
    level: str
    partners: list[dict] = field(default_factory=list)   # the earlier signs a hijack adds up
    mine: dict | None = None                              # the «✅ Это я» that quiets this sign
    at: datetime | None = None                            # when this sign happened (a retry keeps its first time)

    @property
    def signs(self) -> int:
        """How many signs add up, this one counted: one fact told by a mail and
        by the API (two rows of one kind) is one sign."""
        return len({r["kind"] for r in self.partners}) + 1


def _at(row: dict, column: str = "occurred_at") -> datetime | None:
    try:
        return parse_utc(row[column])
    except (ValueError, TypeError, KeyError):
        return None


async def decide(db: Database, signal: Signal, uid: str, now: datetime | None = None) -> Verdict:
    """What alert this sign gets, from the account's signs before it."""
    now = now or utcnow()
    if signal.kind in ALONE:
        return Verdict(HIJACK)
    # The quiet runs from the owner's tap, however old the sign tapped.
    marked = [r for r in await db.mine_since(signal.account, now - MINE_QUIET) if r["uid"] != uid]
    mine = next((r for r in reversed(marked) if r["kind"] == signal.kind), None)
    if mine is not None:
        return Verdict(WARNING, mine=mine)
    # A retried send keeps its first time (db.add_signal): the window is counted from it.
    kept = await db.signal_by_uid(uid)
    at = (_at(kept) or now) if kept is not None else now
    rows = [
        r for r in await db.signals_since(signal.account, at - WINDOW)
        if r["uid"] != uid and r["kind"] != signal.kind and r["label"] != MINE and r["level"] != QUIET
        and (signal.strong or r["strong"]) and (_at(r) or at) <= at + WINDOW
    ]
    # One group within the window: the signs before this one, or — only when
    # there are none, for a retry — those that came after its first attempt.
    before = [r for r in rows if (_at(r) or at) <= at]
    partners = before or rows
    if partners:
        return Verdict(HIJACK, partners, at=at)
    return Verdict(ASK if signal.strong else WARNING)


async def record(db: Database, uid: str, signal: Signal, verdict: Verdict, now: datetime | None = None) -> dict:
    """Keep the sign with the alert it got; the row's id is what «✅ Это я» carries."""
    level = QUIET if verdict.mine is not None else verdict.level
    return await db.add_signal(uid, signal.account, signal.kind, signal.strong, humanize.dump(signal.title),
                               level, [r["uid"] for r in verdict.partners], now)


def partner_uids(row: dict) -> list[str]:
    try:
        uids = json.loads(row.get("partners") or "[]")
    except (ValueError, TypeError):
        return []
    return [str(u) for u in uids] if isinstance(uids, list) else []


async def label_mine(db: Database, signal_id: int, now: datetime | None = None) -> dict | None:
    """«✅ Это я»: the sign — and the signs its hijack alert added up — are the owner's."""
    row = await db.signal(signal_id)
    if row is None:
        return None
    ids = [row["id"], *await db.signal_ids(partner_uids(row))]
    await db.label_signals(ids, MINE, now)
    return row


async def false_alarms(db: Database, now: datetime | None = None) -> tuple[int, int]:
    """(🔴 security alerts over STATS_DAYS, of them marked «✅ Это я»)."""
    return await db.alarm_counts((now or utcnow()) - timedelta(days=STATS_DAYS))


def stats_line(total: int, mine: int) -> str:
    """The line on 🛡 Безопасность; empty before the first 🔴."""
    if not total:
        return ""
    return t("Тревоги за {days} дн.: {total}, из них «✅ Это я» — {mine}").format(
        days=STATS_DAYS, total=total, mine=mine)


# ── Headlines ───────────────────────────────────────────────────────────────

def duration(minutes: float) -> Phrase:
    """humanize.fmt_duration as a phrase: it is stored in the log and read later."""
    m = max(1, round(minutes))
    if m < 60:
        return phrase("{m} мин", m=m)
    h, rest = divmod(m, 60)
    return phrase("{h} ч {m} мин", h=h, m=rest) if rest else phrase("{h} ч", h=h)


def _title(row: dict) -> Phrase | str:
    return humanize.load(row["title"]) or row["title"]


def hijack_headline(signal: Signal, verdict: Verdict, now: datetime | None = None) -> Phrase:
    """«🔴 GitHub: похоже на взлом — новый вход в аккаунт, через 25 мин пароль изменён»."""
    hijack = phrase(HIJACK_WORDS)
    if not verdict.partners:
        return phrase("🔴 {network}: {hijack} — {title}", network=signal.label, hijack=hijack, title=signal.title)
    # From the occurrence times, in their order: a retry may pair with a sign that came after it.
    this = verdict.at or now or utcnow()
    first, second = verdict.partners[-1], None
    at = _at(first)
    if at is not None and at > this:
        first, second = verdict.partners[0], first
        at = _at(first)
    gap = duration(abs(this - at).total_seconds() / 60) if at else phrase("{m} мин", m=1)
    titles = (_title(first), signal.title) if second is None else (signal.title, _title(first))
    head = phrase("🔴 {network}: {hijack} — {before}, через {gap} {title}", network=signal.label, hijack=hijack,
                  before=titles[0], gap=gap, title=titles[1])
    if verdict.signs > 2:
        head = phrase("{head} (и ещё {n})", head=head, n=verdict.signs - 2)
    return head


def hijack_explanation(signal: Signal, verdict: Verdict) -> Explanation:
    """What a hijack alert means and what to do now, in the chat language."""
    if verdict.partners:
        meaning = t("У аккаунта {n} признака угона за {hours} ч.").format(
            n=verdict.signs, hours=int(WINDOW.total_seconds() // 3600))
        cause = t("угон: поодиночке так бывает у тебя самого, вместе — так уводят аккаунт")
    else:
        meaning = t("У канала сменился владелец.")
        cause = t("угон: сам владелец канал так не отдаёт")
    return Explanation(meaning, cause, recovery(signal.account))


def mine_note(mine: dict, now: datetime | None = None) -> str:
    """The line under a 🟠 sign quieted by «✅ Это я»: how long ago the same
    sign of this account was marked (no clock time: the chat's zone is not here)."""
    at = _at(mine, "labeled_at") or _at(mine) or (now or utcnow())
    ago = humanize.render(duration(((now or utcnow()) - at).total_seconds() / 60))
    return t("Похоже на твоё: такое же событие {ago} назад ты отметил «✅ Это я», поэтому без звука.").format(ago=ago)


# ── What to do now ──────────────────────────────────────────────────────────
#
# Each 🔴 carries the account's recovery page and three steps there. The
# pages were opened on 2026-12-16; an account without a page of its own that
# opened (LinkedIn, X, TikTok, Railway) gets the steps only — never a guessed
# link. Russian, translated where shown.

_GENERIC = (
    "Смени пароль — с выходом на всех устройствах.",
    "Заверши чужие сеансы в настройках безопасности аккаунта.",
    "Проверь почту, телефон и 2FA для восстановления — верни свои.",
)
_GOOGLE = ("https://g.co/recover", (
    "Смени пароль и проверь вход: myaccount.google.com/security.",
    "Выйди на чужих устройствах: там же → «Ваши устройства».",
    "Проверь резервную почту, телефон и 2FA там же; в YouTube Studio → Настройки → Разрешения убери чужих.",
))
_MICROSOFT = ("https://account.live.com/acsr", _GENERIC)
_YANDEX = ("https://passport.yandex.ru/restoration", _GENERIC)
RECOVERY: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "telegram": ("https://telegram.org/faq#q-my-phone-was-stolen-what-do-i-do", (
        "Заверши чужие сеансы: Настройки → Устройства → «Завершить все другие сеансы».",
        "Включи или смени облачный пароль: Настройки → Конфиденциальность → Облачный пароль.",
        "Проверь админов канала и убери чужих: канал → Управление каналом → Администраторы.",
    )),
    "youtube": _GOOGLE,
    "Google": _GOOGLE,
    "Search Console": _GOOGLE,
    "instagram": ("https://www.instagram.com/hacked/", (
        "Смени пароль и выйди из чужих сеансов: Центр аккаунтов → Пароль и безопасность → Где выполнен вход.",
        "Проверь почту и телефон: Центр аккаунтов → Личная информация.",
        "Включи 2FA через приложение-аутентификатор: Центр аккаунтов → Пароль и безопасность.",
    )),
    "linkedin": (None, (
        "Смени пароль: Настройки → Вход и безопасность → Смена пароля — с выходом на всех устройствах.",
        "Заверши чужие сеансы: там же → «Где выполнен вход».",
        "Проверь адреса почты и телефон там же и включи двухэтапную проверку.",
    )),
    "github": ("https://github.com/password_reset", (
        "Заверши чужие сеансы: github.com/settings/sessions.",
        "Удали незнакомые ключи, токены и приложения: github.com/settings/keys, github.com/settings/tokens, "
        "github.com/settings/applications.",
        "Проверь журнал безопасности и почту аккаунта: github.com/settings/security-log, github.com/settings/emails.",
    )),
    "Facebook": ("https://www.facebook.com/hacked", _GENERIC),
    "Microsoft": _MICROSOFT,
    "Bing Webmaster": _MICROSOFT,
    "Yandex": _YANDEX,
    "Yandex Webmaster": _YANDEX,
    "Proton": ("https://account.proton.me/reset-password", _GENERIC),
}


def recovery(account: str) -> tuple[str, ...]:
    """The steps of a 🔴, in the chat language: the recovery page, then three steps."""
    url, steps = RECOVERY.get(account, (None, _GENERIC))
    found = [t(step) for step in steps]
    if url:
        found.insert(0, t("Восстановление доступа: {url}").format(url=url))
    return tuple(found)


def todo_header() -> str:
    """The header of the steps under a single strong sign: most likely it is the owner."""
    return t("Что делать, если это не ты:")
