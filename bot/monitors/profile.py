"""Profile integrity: alert when a watched public profile field changes.

A hijacked account is usually renamed, gets a scam link in its description,
a new admin or loses its videos within minutes, long before the follower
count moves. The first look at a profile only stores the baseline.

The changes of one check are one alert in the one shape (bot/humanize.py),
the worst line first; «unreadable» is alerted once, and «readable again»
says how long it was not, from the first failed check of the series. Each
change also goes to the security log, as its line before translation.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from datetime import datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import aiohttp
from telegram import Bot

from bot import hijack, humanize, notifier, platforms
from bot.callbacks import SECURITY
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.monitors import CRITICAL, HIJACK, WARNING, defang
from bot.notifier import Priority
from bot.platforms.base import (
    ADMINS,
    COUNT,
    EMAILS,
    IMAGE,
    KEYS,
    STATE,
    TEXT,
    TIDY_COUNT,
    TWO_FA,
    Context,
    Platform,
)

logger = logging.getLogger(__name__)

CHECK_INTERVAL = timedelta(minutes=30)
# Consecutive failed fetches before "profile unreachable" is alerted (~1.5 h).
UNREACHABLE_AFTER = 3
# A drop in posts/videos is alerted when it reaches both bounds. 🔴: a ransom
# note in place of deleted repositories is a real hijack; but the owner hides
# and deletes their own, so the line asks instead of saying «похоже на взлом».
COUNT_DROP = "🔴 {platform}: {field} — было {was}, стало {now} (−{drop}), это ты?"
# A drop in what the owner tidies up himself (TIDY_COUNT): silent, and no question (1.47.0).
COUNT_FELL = "🟠 {platform}: {field} — было {was}, стало {now} (−{drop})"
TIDIED = "tidied"        # …and no sign of a hijack: nothing for bot/hijack.py to add to a later one
# A link added to a text field: a scam link is the classic hijack payload, but
# the owner adds links too — so it asks, and only a second sign makes it a hijack.
LINK_ADDED = "{icon} {platform}: {field} — «{before}» → «{after}», {ask}"
# The facts of hijack detection (bot/hijack.py) a profile check reports: the
# changes of one check are one sign («profile»), except a change of owner
# (a hijack alone) and the account facts read with the token.
PROFILE = "profile"
OWNER_CHANGED = "owner_changed"
COUNT_DROP_MIN_ABS = 3
COUNT_DROP_MIN_PCT = 10.0
SNIPPET_LEN = 120
# A description stuffed with links must not push the alert past Telegram's
# 4096-character limit: the send would fail and the alert be lost.
MAX_LINKS = 5
MESSAGE_LIMIT = 4000
_UTC = ZoneInfo("UTC")

_LINK = re.compile(r"(?:https?://|www\.|t\.me/)[^\s<>\"«»]+", re.IGNORECASE)


def _quote(text: str) -> humanize.Phrase | str:
    """A text field's value as an alert quotes it: someone's text, shortened
    and defanged — or the bot's own «(пусто)», translated where it is shown."""
    text = " ".join(text.split())
    if not text:
        return humanize.phrase("(пусто)")
    return defang(text if len(text) <= SNIPPET_LEN else text[: SNIPPET_LEN - 1] + "…")


class Change(NamedTuple):
    """One watched change: the line before translation (what the security
    log keeps, bot/security_log.py), what the alert adds under it (the new
    links of a text field), the fact it is for hijack detection
    (bot/hijack.py) and whether it is a strong sign."""

    line: humanize.Phrase
    more: str = ""
    fact: str = PROFILE
    strong: bool = False


def _ask() -> humanize.Phrase:
    return humanize.phrase(hijack.ASK_WORDS)


def _admin_changes(label: str, before: str, after: str) -> list[Change]:
    old = {a["id"]: a for a in json.loads(before)}
    new = {a["id"]: a for a in json.loads(after)}
    # A display name is other people's text: a domain in it must not be a link.
    found = [
        Change(humanize.phrase("🔴 {label}: новый админ {name}, {ask}", label=label, name=defang(new[uid]["name"]),
                               ask=_ask()), strong=True)
        for uid in new.keys() - old.keys()
    ]
    found += [
        Change(humanize.phrase("🟠 {label}: админ удалён — {name}", label=label, name=defang(old[uid]["name"])))
        for uid in old.keys() - new.keys()
    ]
    owner_before = next((a for a in old.values() if a["status"] == "creator"), None)
    owner_after = next((a for a in new.values() if a["status"] == "creator"), None)
    if owner_before and owner_after and owner_before["id"] != owner_after["id"]:
        # The one sign that is a hijack alone (bot/hijack.py, ALONE).
        found.append(Change(
            humanize.phrase("🔴 {label}: {hijack} — сменился владелец: {before} → {after}", label=label,
                            hijack=humanize.phrase(HIJACK), before=defang(owner_before["name"]),
                            after=defang(owner_after["name"])),
            fact=OWNER_CHANGED, strong=True,
        ))
    return found


def _loads(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _account_changes(label: str, kind: str, before: str, after: str) -> list[Change]:
    """The account read with the owner's token: a key or an address added,
    the primary address changed, two-factor turned off. Each is a fact of its
    own — the same one a security mail reports (bot/monitors/mail.py)."""
    if kind == TWO_FA:
        if before == "on" and after == "off":
            return [Change(humanize.phrase("🔴 {platform}: двухфакторная защита выключена, {ask}", platform=label,
                                           ask=_ask()), fact="2fa_changed", strong=True)]
        return []
    old, new = _loads(before), _loads(after)
    if kind == KEYS:
        return [Change(humanize.phrase("🔴 {platform}: новый SSH-ключ «{title}», {ask}", platform=label,
                                       title=defang(str(new[key])[:SNIPPET_LEN]), ask=_ask()),
                       fact="new_key", strong=True)
                for key in sorted(new.keys() - old.keys())]
    found = [Change(humanize.phrase("🔴 {platform}: новая почта в аккаунте {email}, {ask}", platform=label,
                                    email=defang(address), ask=_ask()), fact="email_changed", strong=True)
             for address in sorted(new.keys() - old.keys())]
    was = next((a for a, primary in old.items() if primary), None)
    now = next((a for a, primary in new.items() if primary), None)
    if was and now and was != now:
        found.append(Change(humanize.phrase("🔴 {platform}: основная почта сменилась: {before} → {after}, {ask}",
                                            platform=label, before=defang(was), after=defang(now), ask=_ask()),
                            fact="email_changed", strong=True))
    return found


def changes(platform: Platform, old: dict[str, str], new: dict[str, str]) -> list[Change]:
    """The watched fields that changed. A field missing on either side (new
    to the connector, not returned, or not readable without the token) is
    not a change."""
    found: list[Change] = []
    for name, (label, kind) in platform.profile_fields.items():
        before, after = old.get(name), new.get(name)
        if before is None or after is None or before == after:
            continue
        field = humanize.phrase(label)
        if kind == TEXT:
            # A link that wasn't there before is the classic hijack payload.
            added = sorted(set(_LINK.findall(after)) - set(_LINK.findall(before)))
            quoted = {"platform": platform.label, "field": field, "before": _quote(before), "after": _quote(after)}
            if not added:
                found.append(Change(humanize.phrase("{icon} {platform}: {field} — «{before}» → «{after}»",
                                                    icon=WARNING, **quoted)))
                continue
            more = t(" и ещё {n}").format(n=len(added) - MAX_LINKS) if len(added) > MAX_LINKS else ""
            links = "\n    " + t("новые ссылки: {links}{more}").format(
                links=defang(", ".join(added[:MAX_LINKS])), more=more
            )
            found.append(Change(humanize.phrase(LINK_ADDED, icon=CRITICAL, ask=_ask(), **quoted), links,
                                strong=True))
        elif kind == STATE:
            found.append(Change(humanize.phrase("{icon} {platform}: {field} — «{before}» → «{after}»", icon=WARNING,
                                                platform=platform.label, field=field, before=humanize.phrase(before),
                                                after=humanize.phrase(after))))
        elif kind == IMAGE:
            found.append(Change(humanize.phrase("🟠 {platform}: новая {field}", platform=platform.label,
                                                field=field)))
        elif kind == ADMINS:
            found += _admin_changes(platform.label, before, after)
        elif kind in (KEYS, EMAILS, TWO_FA):
            found += _account_changes(platform.label, kind, before, after)
        elif kind in (COUNT, TIDY_COUNT):
            try:
                was, now = int(before), int(after)
            except ValueError:
                continue
            drop = was - now
            if drop >= COUNT_DROP_MIN_ABS and drop >= math.ceil(was * COUNT_DROP_MIN_PCT / 100):
                strong = kind == COUNT or now == 0
                found.append(Change(humanize.phrase(
                    COUNT_DROP if strong else COUNT_FELL, platform=platform.label, field=field, was=was, now=now,
                    drop=drop,
                ), fact=PROFILE if strong else TIDIED, strong=strong))
    return found


def diff(platform: Platform, old: dict[str, str], new: dict[str, str]) -> list[str]:
    """The alert lines for the watched fields that changed, in the chat language."""
    return [humanize.render(c.line) + c.more for c in changes(platform, old, new)]


def _reachability(
    platform: Platform, fails: int, reachable: bool,
    since: datetime | None = None, last: datetime | None = None, now: datetime | None = None,
    tz: ZoneInfo = _UTC,
) -> tuple[list[str], int]:
    """(messages, new count of consecutive failed fetches). since and last —
    the first and the latest failed check of the series, for how long the
    profile was unreadable once it is back; tz — the owner's zone."""
    if reachable:
        if fails >= UNREACHABLE_AFTER:
            head = t("✅ {label}: профиль снова доступен").format(label=platform.label)
            how_long = humanize.lasted(since, last, now or utcnow(), tz, CHECK_INTERVAL)
            return [humanize.recovery(head, how_long, "Не читался")], 0
        return [], 0
    fails += 1
    if fails == UNREACHABLE_AFTER:
        head = t(
            "🔴 {label}: профиль не читается {n} {checks} подряд — "
            "канал удалён или скрыт, или у бота отобрали права?"
        ).format(label=platform.label, n=fails, checks=plural(fails, "проверку", "проверки", "проверок"))
        return [humanize.alert(head, "profile_unreachable", _every())], fails
    return [], fails


def _every() -> str:
    return t("проверка профиля раз в {minutes} мин").format(minutes=int(CHECK_INTERVAL.total_seconds() // 60))


def change_alert(changes: list[str], *, account: str = "", ask: bool = False,
                 head: str = "", hijacked: humanize.Explanation | None = None, note: str = "") -> str:
    """The changes of one check as one alert, the 🔴 lines first. A strong
    sign (ask) says what to do if it was not the owner — the account's
    recovery steps; a hijack (head and its explanation from bot/hijack.py)
    has its own headline above the lines; note — a line under the changes
    (a sign quieted by «✅ Это я»): the technical line stays last."""
    ordered = sorted(changes, key=lambda line: not line.startswith(CRITICAL))
    if hijacked is not None:
        text = humanize.alert([head, *ordered], hijacked, _every(), todo=t("Что делать сейчас:"))
    elif ask:
        e = humanize.explanation("profile_hijack")
        text = humanize.alert(ordered, humanize.Explanation(e.meaning, e.cause, hijack.recovery(account)), _every(),
                              todo=hijack.todo_header())
    else:
        text = humanize.alert([*ordered, note] if note else ordered, "profile_change", _every())
    return text


# What a profile sign is called in a hijack's headline («…, через 25 мин изменён профиль»).
FACT_TITLES = {
    PROFILE: "изменён профиль",
    OWNER_CHANGED: "сменился владелец канала",
    "new_key": "добавлен SSH-ключ",
    "email_changed": "изменена почта аккаунта",
    "2fa_changed": "двухфакторная защита выключена",
}


def signals(platform: Platform, found: list[Change], generation: int = 0) -> list[tuple[hijack.Signal, str]]:
    """The signs of one check, each with its uid: the changes of the profile
    are one sign, each account fact its own. The uid is made of the lines and
    the generation — the number of checks with changes so far, moved on once
    the baseline is saved —, so a send retried after a failure keeps the same
    sign, and the same change made again later (2FA off, on, off) is a new one."""
    groups: dict[str, list[Change]] = {}
    for change in found:
        if change.fact != TIDIED:
            groups.setdefault(change.fact, []).append(change)
    result = []
    for fact, items in groups.items():
        digest = hashlib.sha1(
            "\n".join(humanize.dump(c.line) for c in items).encode(), usedforsecurity=False).hexdigest()[:12]
        signal = hijack.Signal(platform.id, platform.label, fact, any(c.strong for c in items),
                               humanize.phrase(FACT_TITLES[fact]))
        result.append((signal, f"profile:{platform.id}:{generation}:{fact}:{digest}"))
    return result


async def _verdicts(db: Database, platform: Platform, found: list[Change], now: datetime, generation: int = 0
                    ) -> list[tuple[hijack.Signal, hijack.Verdict, dict]]:
    """Decide and keep each sign of the check in turn: a key and an address
    added in one check add up like two mails do."""
    result = []
    for signal, uid in signals(platform, found, generation):
        verdict = await hijack.decide(db, signal, uid, now)
        row = await hijack.record(db, uid, signal, verdict, now)
        result.append((signal, verdict, row))
    return result


_RANK = {hijack.HIJACK: 2, hijack.ASK: 1, hijack.WARNING: 0}
# A 🔴 line the owner's «✅ Это я» quieted, as the log keeps it: the security
# log draws it 🟠 (bot/security_log.py), as the alert did.
QUIETED = "{line}"


def _quiet(line: str, quiet: bool) -> str:
    return WARNING + line[len(CRITICAL):] if quiet and line.startswith(CRITICAL) else line


def generation_key(platform_id: str) -> str:
    return f"profile_signal_gen_{platform_id}"


def checked_key(platform_id: str) -> str:
    """When the profile was last read: «🩺 Проверки» tells a quiet check from a dead one by it."""
    return f"profile_checked_{platform_id}"


def _when(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except ValueError:
        return None


async def _send(bot: Bot, config: Config, db: Database, text: str, priority: Priority, mine: int | None = None) -> bool:
    if len(text) > MESSAGE_LIMIT:
        text = text[: MESSAGE_LIMIT - 1] + "…"
    try:
        # A 🔴 line rings through quiet hours and a mute; 🟠 changes wait for the digest.
        await notifier.send(bot, config, db, text, priority, no_preview=True, actions=(SECURITY,), monitor="profile",
                            mine=mine)
        return True
    except Exception:
        logger.exception("Profile alert send failed — will retry on the next check")
        return False


async def check(bot: Bot, config: Config, db: Database, session: aiohttp.ClientSession) -> int:
    """Fetch every watched profile and alert on changes, one message per
    platform; returns the number of messages sent.

    The new baseline, the failure counter and the log entries are saved only
    after the alert went out: a failed send leaves everything as it was, so
    the next check finds the same change and retries.
    """
    sent = 0
    tz = await notifier.owner_tz(db, config)
    for platform in platforms.enabled(config):
        if not platform.profile_fields:
            continue
        current = await platform.fetch_profile(Context(bot, session, config, db))
        fail_key, key = f"profile_fail_{platform.id}", f"profile_{platform.id}"
        since_key, last_key = f"profile_fail_since_{platform.id}", f"profile_fail_last_{platform.id}"
        fails = int(await db.get_setting(fail_key) or "0")
        stored = await db.get_setting(key)
        baseline = json.loads(stored) if stored is not None else None
        now = utcnow()

        parts, new_fails = _reachability(
            platform, fails, current is not None,
            _when(await db.get_setting(since_key)), _when(await db.get_setting(last_key)), now, tz,
        )
        # «Unreadable» rings, and so does «readable again» after it (BOT_PRINCIPLES §1).
        priority = Priority.CRITICAL if parts else Priority.NORMAL
        found = changes(platform, baseline, current) if current is not None and baseline is not None else []
        mine, logged, quiet_facts = None, None, set()
        generation = int(await db.get_setting(generation_key(platform.id)) or "0")
        if found:
            decided = await _verdicts(db, platform, found, now, generation)
            # Each fact by its own verdict: a weak sign, or a strong one the owner
            # marked «✅ Это я» a moment ago, is 🟠 even beside a 🔴 one.
            quiet_facts = {signal.kind for signal, verdict, _ in decided if verdict.level == hijack.WARNING}
            lines = [_quiet(humanize.render(c.line), c.fact in quiet_facts) + c.more for c in found]
            if not decided:                                  # only what the owner tidies up himself
                parts.append(change_alert(lines))
        if found and decided:
            # The last of the worst: a later sign of the check sees the earlier ones as partners.
            signal, verdict, row = max(reversed(decided), key=lambda d: _RANK[d[1].level])
            if verdict.level == hijack.HIJACK:
                # «✅ Это я» marks every sign the alert shows, not only the pair it was decided on.
                shown = [r["uid"] for _, _, r in decided if r["id"] != row["id"]]
                if extra := [uid for uid in shown if uid not in hijack.partner_uids(row)]:
                    await db.set_signal_partners(row["id"], hijack.partner_uids(row) + extra)
                parts.append(change_alert(lines, head=humanize.render(hijack.hijack_headline(signal, verdict, now)),
                                          hijacked=hijack.hijack_explanation(signal, verdict)))
                logged = (f"hijack:{row['uid']}", humanize.dump(hijack.hijack_headline(signal, verdict, now)))
            elif verdict.level == hijack.ASK:
                parts.append(change_alert(lines, account=platform.id, ask=True))
            else:
                parts.append(change_alert(lines, note=hijack.mine_note(verdict.mine) if verdict.mine else ""))
            if verdict.level != hijack.WARNING:
                priority = Priority.CRITICAL
                mine = row["id"]
        if parts:
            # One part goes as it is: a 🟠 change keeps its short form (humanize.Brief).
            if not await _send(bot, config, db, parts[0] if len(parts) == 1 else "\n\n".join(parts), priority, mine):
                continue
            sent += 1
            if mine is not None:
                await db.mark_signal_shown(mine)

        if current is None:
            if fails == 0:
                await db.set_setting(since_key, now.isoformat())
            await db.set_setting(last_key, now.isoformat())
        if new_fails != fails:
            await db.set_setting(fail_key, str(new_fails))
        if current is not None:
            await db.set_setting(checked_key(platform.id), now.isoformat())
            # Merged: a field missing from this fetch keeps its last known value.
            merged = {**(baseline or {}), **current}
            if merged != baseline:
                await db.set_setting(key, json.dumps(merged, ensure_ascii=False))
            if found:
                await db.raise_setting(generation_key(platform.id), generation + 1)
        # The log keeps the line before translation: 🛡 Безопасность shows it in
        # the chat language of the day it is read.
        stamp = utcnow().isoformat()
        if logged:
            await db.add_event(logged[0], platform.label, "hijack", logged[1])
        for i, change in enumerate(found):
            line = change.line
            if change.fact in quiet_facts and humanize.render(line).startswith(CRITICAL):
                line = humanize.phrase(QUIETED, line=line)
            await db.add_event(f"profile:{platform.id}:{stamp}:{i}", platform.label, "profile", humanize.dump(line))
    return sent
