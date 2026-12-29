"""GitHub news: new stars and forks of the owner's repositories — what the
owner used to open the profile for. Facts, not problems: one message with the
collection when something was added. (Profile achievements were read too until
1.47.0: nobody needed to hear of a badge.)

Detection runs on every collection (the next pass compares against what is
stored); the monitor switch only decides whether the message is sent — like
the follower alerts (bot/monitors/followers.py). A star taken back is not
news; the first look at an account only stores the baseline.
"""

from __future__ import annotations

import json

import aiohttp

from bot.config import Config
from bot.db import Database
from bot.i18n import plural, t
from bot.platforms import github
from bot.reporter import _fmt

# {"login": …, "repos": {name: [stars, forks]}}
REPOS_KEY = "github_repos"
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
    """Read the repositories, keep them, and return the news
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
    return lines
