"""Yandex.Webmaster: the owner's brand queries in Yandex search.

Through an OAuth token of the owner's own Yandex app with the two rights
Yandex's guide asks for (yandex.ru/dev/webmaster/doc/ru/tasks/how-to-get-oauth):
webmaster:hostinfo and webmaster:verify. With hostinfo alone the list of
sites answers and the popular queries do not (403 ACCESS_FORBIDDEN — the
owner's first live report, 2026-11-30). verify also lets the token add sites
to Webmaster; the bot only reads, and the guide and the 🔑 step say so. The
token lives six months. The API (v4) gives each site's popular queries of a
period — the top 3 000, 500 a page — with their impressions and clicks; the
bot keeps those that match the brand words. A query outside the top is not
seen: said in the README, not guessed.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import quote

import aiohttp

from bot.db import utcnow
from bot.reputation.base import Failure, Week

API = "https://api.webmaster.yandex.net/v4"
TIMEOUT = aiohttp.ClientTimeout(total=30)
PAGE = 500
TOP = 3000
# The newest complete day in Webmaster is a few days old (bot/reputation/__init__.py, LAG_DAYS).
LAG_DAYS = 3


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"OAuth {token}"}


# A site Yandex holds no queries for — not loaded into Webmaster yet, not
# indexed, or not verified for this account (404, host-search-queries-popular):
# skipped, the other sites still count.
SITE_WITHOUT_DATA = frozenset({"HOST_NOT_LOADED", "HOST_NOT_INDEXED", "HOST_NOT_VERIFIED"})
# What the token itself lacks (403, reference/errors): said in words.
TOKEN_CODES = {"ACCESS_FORBIDDEN": "yandex_rights", "INVALID_OAUTH_TOKEN": "token"}


async def _api_code(resp: aiohttp.ClientResponse) -> str:
    """The error_code of Yandex's error body, '' when there is none."""
    try:
        body = await resp.json(content_type=None)
    except (ValueError, aiohttp.ClientError):
        return ""
    if not isinstance(body, dict):
        return ""
    return str(body.get("error_code") or body.get("code") or "")


async def _get(session: aiohttp.ClientSession, token: str, path: str, params=None) -> dict:
    async with session.get(f"{API}{path}", params=params, headers=_headers(token), timeout=TIMEOUT) as resp:
        if resp.status != 200:
            api = await _api_code(resp)
            raise Failure(TOKEN_CODES.get(api, f"rejected:{resp.status}"), api)
        return await resp.json()


async def hosts(session: aiohttp.ClientSession, token: str) -> tuple[str, list[tuple[str, str]]]:
    """(user id, [(host id, site url)]) of the verified sites."""
    user = str((await _get(session, token, "/user")).get("user_id") or "")
    if not user:
        raise Failure("rejected:user")
    data = await _get(session, token, f"/user/{user}/hosts")
    found = [(h["host_id"], h.get("ascii_host_url") or h["host_id"])
             for h in data.get("hosts") or [] if h.get("host_id") and h.get("verified")]
    return user, found


def matcher(words: list[str]) -> re.Pattern:
    """The same brand match as Search Console's: a space inside a word matches a space or nothing."""
    parts = [r"\s*".join(re.escape(piece) for piece in word.split()) for word in words if word.strip()]
    return re.compile("|".join(parts), re.IGNORECASE)


async def _popular(session: aiohttp.ClientSession, token: str, user: str, host_id: str, start: date, end: date,
                   offset: int = 0, limit: int = PAGE) -> dict:
    path = f"/user/{user}/hosts/{quote(host_id, safe='')}/search-queries/popular"
    return await _get(session, token, path, [
        ("order_by", "TOTAL_SHOWS"), ("query_indicator", "TOTAL_SHOWS"), ("query_indicator", "TOTAL_CLICKS"),
        ("date_from", start.isoformat()), ("date_to", end.isoformat()),
        ("limit", str(limit)), ("offset", str(offset)),
    ])


async def week(session: aiohttp.ClientSession, secret: str, words: list[str], start: date, end: date) -> Week:
    """Brand queries of [start, end] summed over every verified site that
    has data; a site without it (SITE_WITHOUT_DATA) is left out."""
    user, sites = await hosts(session, secret)
    brand = matcher(words)
    result = Week()
    for host_id, _url in sites:
        try:
            data = await _popular(session, secret, user, host_id, start, end)
        except Failure as e:
            if e.api in SITE_WITHOUT_DATA:
                continue
            raise
        offset = 0
        while True:
            queries = data.get("queries") or []
            for q in queries:
                text = str(q.get("query_text") or "")
                if text and brand.search(text):
                    indicators = q.get("indicators") or {}
                    result.add(text.lower(), int(indicators.get("TOTAL_SHOWS") or 0),
                               int(indicators.get("TOTAL_CLICKS") or 0))
            offset += PAGE
            if len(queries) < PAGE or offset >= min(TOP, int(data.get("count") or 0)):
                break
            data = await _popular(session, secret, user, host_id, start, end, offset)
        result.places += 1
    return result


async def check(session: aiohttp.ClientSession, secret: str) -> tuple[str | None, str]:
    """A live test of a new token: (None, the sites it sees) or (why not, '')."""
    if len(secret) < 20 or " " in secret:
        return "key", ""
    try:
        user, sites = await hosts(session, secret)
        if not sites:
            return "no_sites", ""
        # The list of sites answers with either right; the queries need both
        # (module docstring): one row of one site that has data, so a token
        # without webmaster:verify is refused here, not a week later.
        end = utcnow().date() - timedelta(days=LAG_DAYS)
        for host_id, _url in sites:
            try:
                await _popular(session, secret, user, host_id, end - timedelta(days=6), end, limit=1)
                break
            except Failure as e:
                if e.api not in SITE_WITHOUT_DATA:
                    raise
    except Failure as e:
        return e.code, ""
    except aiohttp.ClientError:
        return "connect", ""
    return None, ", ".join(url for _id, url in sites)
