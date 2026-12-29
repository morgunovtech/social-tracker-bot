"""The security log (the security_events table) as 🛡 Безопасность reads it.

The profile monitor and the security emails write one row per change or
mail; the screen lists the newest under «Последние события». A row keeps its
line before translation — the Russian template and its values
(humanize.Phrase) — so it reads in the chat language of the day it is shown.

Rows written by 1.5.0 and earlier hold the finished line in the language of
the day they were written. line() recognises the Russian lines those
versions wrote and shows them the way a new row is shown (an old 🚨 line as
today's 🔴 with «похоже на взлом»); a row it does not recognise is shown as
it is. A phrase row whose wording changed since is shown in today's
wording too (current()): a new sign-in written as «похоже на взлом» before
1.34.0 reads as today's 🟠, on 🛡 Безопасность and on the home screen; a
single sign written as «похоже на взлом» before 1.37.0 — a changed
password, a new admin, a link in a description — reads as today's «это ты?»:
since then only signs that add up are a hijack (bot/hijack.py).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from bot import hijack, humanize
from bot.humanize import Phrase, phrase
from bot.i18n import t
from bot.monitors import CRITICAL, HIJACK, WARNING, level_icon
from bot.monitors.mail import KINDS, MAIL_ABOUT, MAIL_ASK
from bot.monitors.profile import COUNT_DROP, COUNT_FELL, LINK_ADDED, QUIETED
from bot.platforms import PLATFORMS
from bot.platforms.base import STATE, TIDY_COUNT


def _quieted(stored: Phrase | None) -> Phrase | None:
    """The line inside a 🔴 change the owner's «✅ Это я» quieted (profile.QUIETED)."""
    if stored is None or stored.get("key") != QUIETED:
        return None
    params = stored.get("params")
    inner = params.get("line") if isinstance(params, dict) else None
    return inner if isinstance(inner, dict) else None


def _quiet(text: str) -> str:
    return WARNING + text[len(CRITICAL):] if text.startswith(CRITICAL) else text


def line(detail: str | None) -> str:
    """The first line of a logged event in the chat language."""
    stored = humanize.load(detail)
    if (inner := _quieted(stored)) is not None:
        return _quiet(line(humanize.dump(inner)))
    if stored is not None:
        return humanize.headline(humanize.render(current(stored)))
    first = humanize.headline(detail or "")
    old = legacy(first)
    return humanize.render(old) if old is not None else first


# The profile monitor's text changes, with the text before and after.
_CHANGE = "{icon} {platform}: {field} — «{before}» → «{after}»"
_HIJACK_CHANGE = "{icon} {platform}: {hijack} — {field}: «{before}» → «{after}»"
# The other profile lines carry a name or numbers; brief() drops them, so two
# new admins of one week are one line with a count, not two lines.
_BRIEF = {
    "🔴 {label}: новый админ {name}, {ask}": "🔴 {label}: новый админ",
    "🔴 {platform}: новый SSH-ключ «{title}», {ask}": "🔴 {platform}: новый SSH-ключ",
    "🔴 {platform}: новая почта в аккаунте {email}, {ask}": "🔴 {platform}: новая почта в аккаунте",
    "🔴 {platform}: основная почта сменилась: {before} → {after}, {ask}": "🔴 {platform}: основная почта сменилась",
    "🔴 {platform}: двухфакторная защита выключена, {ask}": "🔴 {platform}: двухфакторная защита выключена",
    "🟠 {label}: админ удалён — {name}": "🟠 {label}: админ удалён",
    "🔴 {label}: {hijack} — сменился владелец: {before} → {after}": "🔴 {label}: {hijack} — сменился владелец",
    COUNT_DROP: "🔴 {platform}: {field} — резкое падение",
    COUNT_FELL: "🟠 {platform}: {field} — стало меньше",
    MAIL_ABOUT: "{icon} {network}: {title}",
}
# What of a line brief() keeps: the account and the fact.
_NAMES = ("label", "platform", "hijack", "field", "icon", "network", "title")
# The fields whose «изменилась» is feminine; an @name is masculine.
_FEMININE = frozenset({"аватарка канала", "ссылка в профиле"})


def brief(detail: str | None) -> str:
    """An event as «🧾 Итоги недели» lists it: line() without the quoted text
    before and after — «🟠 Telegram: изменилось описание канала» —, so two
    changes of one field are one line with a count and none is cut in the
    middle. The quotes stay on 🛡 Безопасность."""
    stored = humanize.load(detail)
    if (inner := _quieted(stored)) is not None:
        return _quiet(brief(humanize.dump(inner)))
    if stored is None:
        stored = legacy(humanize.headline(detail or ""))
        if stored is None:
            return humanize.headline(detail or "")
    stored = current(stored)
    params = stored.get("params") if isinstance(stored.get("params"), dict) else {}
    if stored["key"] in (_CHANGE, _HIJACK_CHANGE, LINK_ADDED):
        field = params.get("field")
        name = field.get("key", "") if isinstance(field, dict) else str(field or "")
        changed = "изменилась" if name in _FEMININE else "изменился" if name.startswith("@") else "изменилось"
        values = dict(icon=params.get("icon", ""), platform=params.get("platform", ""), changed=t(changed),
                      field=humanize.render(field))
        if stored["key"] == _HIJACK_CHANGE:
            return t("{icon} {platform}: {hijack} — {changed} {field}").format(
                hijack=humanize.render(params.get("hijack", "")), **values)
        return t("{icon} {platform}: {changed} {field}").format(**values)
    if stored["key"] in _BRIEF:
        names = {k: humanize.render(v) for k, v in params.items() if k in _NAMES}
        return t(_BRIEF[stored["key"]]).format_map({**dict.fromkeys(_NAMES, ""), **names})
    return humanize.headline(humanize.render(stored))


# ── Rows of finished Russian text (≤ 1.5.0) ─────────────────────────────────
#
# Every first line the profile monitor and the mail monitor wrote, in each
# version: 1.0–1.4 marked a hijack sign with 🚨 and no words, 1.5.0 with 🔴
# and «похоже на взлом». Frozen: these are what old rows hold, not what the
# bot writes today.

_ASK = hijack.ASK_WORDS
_FIELDS = {label: kind for platform in PLATFORMS for label, kind in platform.profile_fields.values()}
_TITLES = {kind.title: kind for kind in KINDS}
_PLATFORM = "(?P<platform>{})".format("|".join(re.escape(p.label) for p in PLATFORMS))
_FIELD = "(?P<field>{})".format("|".join(re.escape(label) for label in sorted(_FIELDS, key=len, reverse=True)))
_TITLE = "(?P<title>{})".format("|".join(re.escape(title) for title in _TITLES))
_OLD_HIJACK = "похоже на взлом"
# The bot's own words a quoted value may be: an empty field, the bot's access.
_OWN_VALUES = ("(пусто)",)
_STATE_VALUES = ("есть", "нет")


def _value(field: str, value: str) -> Phrase | str:
    """A quoted value: translated when it is the bot's own word, as it is when
    it is someone's text (a title, a description)."""
    if value in _OWN_VALUES or (_FIELDS.get(field) == STATE and value in _STATE_VALUES):
        return phrase(value)
    return value


def _text_change(m: re.Match, hijack: bool) -> Phrase:
    params = {"platform": m["platform"], "field": phrase(m["field"]),
              "before": _value(m["field"], m["before"]), "after": _value(m["field"], m["after"])}
    if hijack:
        return _link_added(params)
    return phrase("{icon} {platform}: {field} — «{before}» → «{after}»", icon=WARNING, **params)


def _link_added(params: dict) -> Phrase:
    return phrase(LINK_ADDED, icon=CRITICAL, ask=phrase(_ASK), **params)


def _new_admin(m: re.Match) -> Phrase:
    return _admin_added(m["platform"], m["name"])


def _admin_added(label: object, name: object) -> Phrase:
    return phrase("🔴 {label}: новый админ {name}, {ask}", label=label, name=name, ask=phrase(_ASK))


def _owner(m: re.Match) -> Phrase:
    return phrase("🔴 {label}: {hijack} — сменился владелец: {before} → {after}", label=m["platform"],
                  hijack=phrase(HIJACK), before=m["before"], after=m["after"])


def _count(m: re.Match) -> Phrase:
    return _counted(m["platform"], phrase(m["field"]), m["was"], m["now"], m["drop"])


def _counted(platform: object, field: object, was: object, now: object, drop: object) -> Phrase:
    name = field.get("key") if isinstance(field, dict) else field
    tidy = _FIELDS.get(name) == TIDY_COUNT and str(now) != "0"
    return phrase(COUNT_FELL if tidy else COUNT_DROP, platform=platform, field=field, was=was, now=now, drop=drop)


def _mail_line(network: object, kind) -> Phrase:
    """A mail's first line as the mail monitor writes it today for a sign
    alone (mail.headline): a strong one asks, a weak one is 🟠."""
    if kind.level == "critical":
        return phrase(MAIL_ASK, icon=level_icon(kind.level), network=network, title=phrase(kind.title),
                      ask=phrase(_ASK))
    return phrase("{icon} {network}: {title}", icon=level_icon(kind.level), network=network,
                  title=phrase(kind.title))


def _mail(m: re.Match) -> Phrase:
    return _mail_line(m["network"], _TITLES[m["title"]])


# ── Phrase rows in an older wording ─────────────────────────────────────────
#
# Frozen like the lines above: the templates earlier versions stored.
_MAIL_HIJACK = "{icon} {network}: {hijack} — {title}"            # ≤ 1.36: every mail kind with a 🔴 level
_COUNT_HIJACK = "🔴 {platform}: {hijack} — {field}: было {was}, стало {now} (−{drop})"   # ≤ 1.33
_LINK_HIJACK = "{icon} {platform}: {hijack} — {field}: «{before}» → «{after}»"            # ≤ 1.36
_ADMIN_HIJACK = "🔴 {label}: {hijack} — новый админ {name}"                               # ≤ 1.36


def current(stored: Phrase) -> Phrase:
    """A stored phrase in today's wording: a single sign written as a hijack
    — a mail, a drop in a count, a link added, a new admin — asks «это ты?»
    (a weak mail is 🟠); anything else as it is."""
    params = stored.get("params")
    if not isinstance(params, dict):
        return stored
    if stored["key"] == _MAIL_HIJACK:
        title = params.get("title")
        kind = _TITLES.get(title.get("key")) if isinstance(title, dict) else None
        return _mail_line(params.get("network", ""), kind) if kind is not None else stored
    if stored["key"] in (_COUNT_HIJACK, COUNT_DROP):
        return _counted(*(params.get(name, "") for name in ("platform", "field", "was", "now", "drop")))
    if stored["key"] == _LINK_HIJACK:
        return _link_added({name: params.get(name, "") for name in ("platform", "field", "before", "after")})
    if stored["key"] == _ADMIN_HIJACK:
        return _admin_added(params.get("label", ""), params.get("name", ""))
    return stored


_QUOTED = "«(?P<before>.*)» → «(?P<after>.*)»"
_COUNTED = r"было (?P<was>\d+), стало (?P<now>\d+) \(−(?P<drop>\d+)\)"
_LEGACY: tuple[tuple[re.Pattern, Callable[[re.Match], Phrase]], ...] = tuple(
    (re.compile(pattern, re.S), render) for pattern, render in (
        # the profile monitor
        (f"^🔴 {_PLATFORM}: {_OLD_HIJACK} — {_FIELD}: {_QUOTED}$", lambda m: _text_change(m, hijack=True)),
        (f"^🚨 {_PLATFORM}: {_FIELD} — {_QUOTED}$", lambda m: _text_change(m, hijack=True)),
        (f"^🟠 {_PLATFORM}: {_FIELD} — {_QUOTED}$", lambda m: _text_change(m, hijack=False)),
        (f"^🟠 {_PLATFORM}: новая {_FIELD}$",
         lambda m: phrase("🟠 {platform}: новая {field}", platform=m["platform"], field=phrase(m["field"]))),
        (f"^🔴 {_PLATFORM}: {_OLD_HIJACK} — новый админ (?P<name>.+)$", _new_admin),
        (f"^🚨 {_PLATFORM}: новый админ — (?P<name>.+)$", _new_admin),
        (f"^🟠 {_PLATFORM}: админ удалён — (?P<name>.+)$",
         lambda m: phrase("🟠 {label}: админ удалён — {name}", label=m["platform"], name=m["name"])),
        (f"^🔴 {_PLATFORM}: {_OLD_HIJACK} — сменился владелец: (?P<before>.+) → (?P<after>.+)$", _owner),
        (f"^🚨 {_PLATFORM}: сменился владелец — (?P<before>.+) → (?P<after>.+)$", _owner),
        (f"^🔴 {_PLATFORM}: {_OLD_HIJACK} — {_FIELD}: {_COUNTED}$", _count),
        (f"^🚨 {_PLATFORM}: {_FIELD} — {_COUNTED}$", _count),
        # the security emails
        (f"^🔴 (?P<network>.+?): {_OLD_HIJACK} — {_TITLE}$", _mail),
        (f"^(?:🚨|🟠) (?P<network>.+?): {_TITLE}$", _mail),
    )
)


def legacy(text: str) -> Phrase | None:
    """The phrase behind a first line an older version stored as Russian
    text; None when it is not one of theirs."""
    for pattern, render in _LEGACY:
        m = pattern.match(text)
        if m:
            return render(m)
    return None
