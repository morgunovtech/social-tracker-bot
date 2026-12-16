"""GitHub: followers as the audience number, the public profile as the
watched fields, and what the owner used to open the profile for — the stars
and forks of their repositories and the achievements (bot/monitors/github.py
turns those into news).

Everything here is public: the REST API answers without a token, 60 requests
an hour per address (GITHUB_TOKEN lifts it to 5000; the bot asks about a
dozen an hour together with bot/updates.py). The achievements have no API:
they are read from the profile page, once a day.
"""

from __future__ import annotations

import html
import logging
import re

import aiohttp

from bot.platforms.base import COUNT, TEXT, Context, Platform, Snapshot

logger = logging.getLogger(__name__)

API = "https://api.github.com"
WEB = "https://github.com"
# aiohttp's own default is five minutes: a hung request held the whole daily collect that long.
_TIMEOUT = aiohttp.ClientTimeout(total=20)
# Repositories read in pages of 100; an account with more than this many pages is not read.
MAX_PAGES = 5

# A badge on the profile page: <a href="/login?achievement=pull-shark&amp;tab=achievements" …>
# <img … alt="Achievement: Pull Shark" …><span … achievement-tier-label …>x3</span></a>.
_BADGE = re.compile(r'<a href="/[^"?]+\?achievement=([a-z0-9-]+)&amp;tab=achievements"[^>]*>(.*?)</a>', re.S)
_BADGE_NAME = re.compile(r'alt="Achievement: ([^"]+)"')
_BADGE_TIER = re.compile(r"achievement-tier-label[^>]*>\s*x(\d+)\s*<")


async def api(session: aiohttp.ClientSession, config, path: str, **params):
    """GitHub REST: the JSON, or None when it did not answer. A token is
    optional for public data (it only lifts the rate limit)."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "social-tracker-bot"}
    if config.github_token:
        headers["Authorization"] = f"Bearer {config.github_token}"
    try:
        async with session.get(API + path, params=params or None, headers=headers, timeout=_TIMEOUT) as resp:
            if resp.status == 200:
                return await resp.json()
            logger.warning("GitHub %s: HTTP %d", path, resp.status)
    except Exception as e:
        logger.warning("GitHub %s: %s", path, type(e).__name__)
    return None


async def user(session: aiohttp.ClientSession, config, login: str) -> dict | None:
    data = await api(session, config, f"/users/{login}")
    return data if isinstance(data, dict) and isinstance(data.get("followers"), int) else None


async def repos(session: aiohttp.ClientSession, config, login: str) -> dict[str, tuple[int, int]] | None:
    """The account's own public repositories, forks left out: name → (stars,
    forks). None when GitHub did not answer or the list is longer than
    MAX_PAGES: an unknown, not an empty or smaller account."""
    found: dict[str, tuple[int, int]] = {}
    for page in range(1, MAX_PAGES + 1):
        data = await api(session, config, f"/users/{login}/repos", type="owner", per_page="100", page=str(page))
        if not isinstance(data, list):
            return None
        for repo in data:
            if isinstance(repo, dict) and not repo.get("fork") and repo.get("name"):
                found[repo["name"]] = (int(repo.get("stargazers_count") or 0), int(repo.get("forks_count") or 0))
        if len(data) < 100:
            return found
    return None     # more than MAX_PAGES pages: a part is not the account


def parse_achievements(page: str) -> dict[str, tuple[str, int]]:
    """slug → (name, tier) of the badges on a profile page; a badge without
    a tier label is tier 1. The page shows each badge twice (the sidebar and
    the list): the highest tier wins."""
    found: dict[str, tuple[str, int]] = {}
    for slug, inner in _BADGE.findall(page):
        name = _BADGE_NAME.search(inner)
        tier = _BADGE_TIER.search(inner)
        level = int(tier.group(1)) if tier else 1
        if slug not in found or level > found[slug][1]:
            found[slug] = (html.unescape(name.group(1)) if name else slug, level)
    return found


async def achievements(session: aiohttp.ClientSession, login: str) -> dict[str, tuple[str, int]] | None:
    """The badges of the profile page; None when the page did not open or
    showed none — a page GitHub redrew reads as nothing, and nothing must
    not read as «every badge is gone»."""
    try:
        async with session.get(f"{WEB}/{login}", params={"tab": "achievements"}, timeout=_TIMEOUT,
                               headers={"User-Agent": "Mozilla/5.0 (social-tracker-bot)"}) as resp:
            if resp.status != 200:
                logger.warning("GitHub profile page: HTTP %d", resp.status)
                return None
            page = await resp.text()
    except Exception as e:
        logger.warning("GitHub profile page: %s", type(e).__name__)
        return None
    return parse_achievements(page) or None


class GitHub(Platform):
    id = "github"
    label = "GitHub"
    short = "GH"
    security_tip = "🔐 Включи 2FA и сохрани резервные коды: https://github.com/settings/security"
    # A hijacked account gets a scam link in its bio or site, or loses its
    # repositories (a ransom note in their place); the avatar keeps its
    # address when it changes, so it is not watched.
    profile_fields = {
        "name": ("имя профиля", TEXT),
        "bio": ("описание профиля", TEXT),
        "blog": ("ссылка в профиле", TEXT),
        "repos": ("публичные репозитории", COUNT),
    }

    def enabled(self, config) -> bool:
        return bool(config.github_username)

    def target(self, config) -> str:
        return f"github.com/{config.github_username}" if config.github_username else ""

    async def collect(self, ctx: Context) -> Snapshot:
        found = await user(ctx.session, ctx.config, ctx.config.github_username)
        count = found["followers"] if found else None
        if count is not None:
            logger.info("GitHub followers: %d", count)
        return Snapshot(count, error=count is None)

    async def fetch_profile(self, ctx: Context) -> dict[str, str] | None:
        found = await user(ctx.session, ctx.config, ctx.config.github_username)
        if found is None:
            return None
        # GitHub sends null for an empty name or bio: that is «empty», not unknown.
        fields = {"name": found.get("name") or "", "bio": found.get("bio") or "", "blog": found.get("blog") or ""}
        if isinstance(found.get("public_repos"), int):    # left out: unknown, not «all gone»
            fields["repos"] = str(found["public_repos"])
        return fields
