"""GitHub news: new stars and forks of the owner's repositories and new
achievements — what the owner used to open the profile for. Facts, not
problems: one message with the collection when something was added, and a
line under GitHub in «🧾 Итоги недели».

Detection runs on every collection (the next pass compares against what is
stored); the monitor switch only decides whether the message is sent — like
the follower alerts (bot/monitors/followers.py). A star taken back is not
news; the first look at an account only stores the baseline.
"""

from __future__ import annotations

import json
from datetime import datetime

import aiohttp

from bot.config import Config
from bot.db import Database, utcnow
from bot.i18n import plural, t
from bot.platforms import github
from bot.reporter import WEEK_BASELINE_SLACK_DAYS, _fmt, _signed

# {"login": …, "repos": {name: [stars, forks]}}
REPOS_KEY = "github_repos"
# {"login": …, "badges": {slug: [name, tier, the day it was first seen as new, or ""]}}
BADGES_KEY = "github_achievements"
# The daily total of stars, kept next to the follower counts: the weekly ⭐ line's «+N».
# One series per account: another login must not read as −95 stars.
STARS = "github_stars"
# Repositories named in one line; the rest is «и ещё N».
SHOWN = 5


def _stored(raw: str | None, login: str, part: str) -> dict | None:
    """What was kept for this account; None for another account or nothing:
    the first look at it."""
    try:
        kept = json.loads(raw or "null")
    except ValueError:
        return None
    if not isinstance(kept, dict) or kept.get("login") != login or not isinstance(kept.get(part), dict):
        return None
    return kept[part]


def stars_key(login: str) -> str:
    return f"{STARS}:{login.lower()}"


def badge(name: str, tier: int) -> str:
    return f"{name} ×{tier}" if tier > 1 else name


def _gains(old: dict, new: dict[str, tuple[int, int]], i: int) -> list[tuple[int, str, int]]:
    """(gain, repository, now) of the repositories kept last time that grew,
    the most grown first; a repository new to the account is not a gain."""
    found = [(now[i] - old[name][i], name, now[i]) for name, now in new.items()
             if name in old and now[i] > old[name][i]]
    return sorted(found, key=lambda g: (-g[0], g[1]))


def _line(head: str, gains: list[tuple[int, str, int]]) -> str:
    named = ", ".join(f"{name} +{gain} ({_fmt(now)})" for gain, name, now in gains[:SHOWN])
    more = t(" и ещё {n}").format(n=len(gains) - SHOWN) if len(gains) > SHOWN else ""
    return f"{head} — {named}{more}"


def repo_news(old: dict, new: dict[str, tuple[int, int]]) -> list[str]:
    lines = []
    if stars := _gains(old, new, 0):
        n = sum(g[0] for g in stars)
        lines.append(_line(t("⭐ GitHub: +{n} {stars}").format(n=n, stars=plural(n, "звезда", "звезды", "звёзд")),
                           stars))
    if forks := _gains(old, new, 1):
        n = sum(g[0] for g in forks)
        lines.append(_line(t("🍴 GitHub: +{n} {forks}").format(n=n, forks=plural(n, "форк", "форка", "форков")),
                           forks))
    return lines


async def collect(session: aiohttp.ClientSession, config: Config, db: Database) -> list[str]:
    """Read the repositories and the badges, keep them, and return the news
    in the chat language. Runs with every collection while GitHub is connected."""
    login = config.github_username
    lines: list[str] = []
    current = await github.repos(session, config, login)
    if current is not None:
        old = _stored(await db.get_setting(REPOS_KEY), login, "repos")
        if old is not None:
            lines += repo_news(old, current)
        await db.set_setting(REPOS_KEY, json.dumps({"login": login, "repos": current}, ensure_ascii=False))
        await db.upsert(stars_key(login), sum(stars for stars, _ in current.values()))
    badges = await github.achievements(session, login)
    if badges is not None:
        old = _stored(await db.get_setting(BADGES_KEY), login, "badges")
        today = utcnow().date().isoformat()
        # A badge missing from this read is kept: GitHub does not take them back, a page drawn differently might.
        kept = dict(old or {})
        for slug, (name, tier) in badges.items():
            was = kept.get(slug)
            if old is not None and (was is None or tier > was[1]):
                lines.append(t("🏅 GitHub: новое достижение — {badge}").format(badge=badge(name, tier)))
                kept[slug] = [name, tier, today]
            else:
                kept[slug] = [name, max(tier, was[1]) if was else tier, was[2] if was else ""]
        await db.set_setting(BADGES_KEY, json.dumps({"login": login, "badges": kept}, ensure_ascii=False))
    return lines


async def week_lines(db: Database, config: Config, since: datetime, until: datetime) -> list[str]:
    """Under GitHub in «🧾 Итоги недели»: the stars and their change, the
    achievements that came — over the follower line's own window (since → until)."""
    lines = []
    key = stars_key(config.github_username)
    latest = await db.get_on_or_before(key, until.date(), WEEK_BASELINE_SLACK_DAYS)
    if latest is not None:
        total = latest["count"]
        line = t("⭐ {n} {stars} в репозиториях").format(
            n=_fmt(total), stars=plural(total, "звезда", "звезды", "звёзд"))
        week = await db.get_on_or_before(key, since.date(), WEEK_BASELINE_SLACK_DAYS)
        if week is not None and total != week["count"]:
            line += f" · {_signed(total - week['count'])}"
        lines.append(line)
    badges = _stored(await db.get_setting(BADGES_KEY), config.github_username, "badges") or {}
    window = (since.date().isoformat(), until.date().isoformat())
    new = [badge(name, tier) for name, tier, seen in badges.values() if seen and window[0] < seen <= window[1]]
    if new:
        lines.append(t("🏅 новые достижения: {badges}").format(badges=", ".join(new)))
    return lines
