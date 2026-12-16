"""GitHub: followers as the audience number, the public profile as the
watched fields, and what the owner used to open the profile for — the stars
and forks of their repositories and the achievements (bot/monitors/github.py
turns those into news).

Everything here is public: the REST API answers without a token, 60 requests
an hour per address (GITHUB_TOKEN lifts it to 5000; the bot asks about a
dozen an hour together with bot/updates.py). The achievements have no API:
they are read from the profile page, once a day.

With the owner's own token (GITHUB_TOKEN of the watched login) the profile
check also reads the account itself — its SSH keys, its email addresses
and whether two-factor is on — the three things a hijacker changes first
to stay in. Each needs its own scope (ACCOUNT_SCOPES); what the token cannot
read is left out, never read as «nothing there». A token of another login
reads nothing of the account.
"""

from __future__ import annotations

import html
import json
import logging
import re

import aiohttp

from bot.platforms.base import COUNT, EMAILS, KEYS, TEXT, TWO_FA, Context, Platform, Snapshot

logger = logging.getLogger(__name__)

API = "https://api.github.com"
WEB = "https://github.com"
# aiohttp's own default is five minutes: a hung request held the whole daily collect that long.
_TIMEOUT = aiohttp.ClientTimeout(total=20)
# Repositories read in pages of 100; an account with more than this many pages is not read.
MAX_PAGES = 5
PER_PAGE = 100     # GitHub's largest page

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


# The account fields and the classic token scope each needs (fine-grained: the
# user permissions «Git SSH keys», «Email addresses» — read; two-factor is in
# GET /user only for a classic token with read:user, docs.github.com/rest/users).
ACCOUNT_SCOPES = {"ssh_keys": "read:public_key", "emails": "user:email", "two_factor": "read:user"}
# Which of them the last check could read: «🩺» and 🔌 say what is watched.
ACCOUNT_READ_KEY = "github_account_read"


async def _private(session: aiohttp.ClientSession, config, path: str, page: int = 1):
    """GitHub REST with the owner's token: the JSON, or None — not answered,
    or the token lacks the scope (403/404 then, every check: not worth a warning)."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "social-tracker-bot",
               "Authorization": f"Bearer {config.github_token}"}
    params = {"per_page": str(PER_PAGE), "page": str(page)}
    try:
        async with session.get(API + path, params=params, headers=headers, timeout=_TIMEOUT) as resp:
            if resp.status == 200:
                return await resp.json()
            logger.info("GitHub %s with the token: HTTP %d", path, resp.status)
    except Exception as e:
        logger.warning("GitHub %s: %s", path, type(e).__name__)
    return None


async def _private_list(session: aiohttp.ClientSession, config, path: str) -> list | None:
    """Every page of a list read with the owner's token; None when a page did
    not come or the list is longer than MAX_PAGES — an unknown, never a
    shorter list (a key past the first page is a key all the same)."""
    found: list = []
    for page in range(1, MAX_PAGES + 1):
        data = await _private(session, config, path, page)
        if not isinstance(data, list):
            return None
        found += data
        if len(data) < PER_PAGE:
            return found
    return None


async def account(session: aiohttp.ClientSession, config) -> dict[str, str]:
    """The account fields the owner's token reads (ACCOUNT_SCOPES), as the
    profile check keeps them: ssh_keys {id: title}, emails {address: primary},
    two_factor on/off. Empty without a token or for a token of another login."""
    if not config.github_token or not config.github_username:
        return {}
    me = await _private(session, config, "/user")
    if not isinstance(me, dict) or str(me.get("login", "")).lower() != config.github_username.lower():
        return {}
    fields: dict[str, str] = {}
    if isinstance(me.get("two_factor_authentication"), bool):
        fields["two_factor"] = "on" if me["two_factor_authentication"] else "off"
    keys = await _private_list(session, config, "/user/keys")
    if isinstance(keys, list):
        fields["ssh_keys"] = json.dumps(
            {str(k["id"]): str(k.get("title") or "") for k in keys if isinstance(k, dict) and "id" in k},
            ensure_ascii=False, sort_keys=True)
    emails = await _private_list(session, config, "/user/emails")
    if isinstance(emails, list):
        fields["emails"] = json.dumps(
            {str(e["email"]).lower(): bool(e.get("primary")) for e in emails if isinstance(e, dict) and e.get("email")},
            ensure_ascii=False, sort_keys=True)
    return fields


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
        # The account itself, only with the owner's token (account()).
        "ssh_keys": ("SSH-ключи", KEYS),
        "emails": ("почта аккаунта", EMAILS),
        "two_factor": ("двухфакторная защита", TWO_FA),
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
        private = await account(ctx.session, ctx.config)
        await ctx.db.set_setting(ACCOUNT_READ_KEY, ",".join(name for name in ACCOUNT_SCOPES if name in private))
        return {**fields, **private}
