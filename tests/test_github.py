"""GitHub: followers and the profile, the repositories and the achievements
(read from the profile page), and the news they turn into."""

import dataclasses
from datetime import timedelta

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot import connections
from bot.db import utcnow
from bot.monitors import github as news
from bot.platforms import github
from bot.platforms.base import Context


def _badge(slug: str, name: str, tier: int | None = None) -> str:
    """One badge as the profile page draws it (taken from a live page)."""
    label = f'<span class="Label achievement-tier-label achievement-tier-label--bronze px-2">x{tier}</span>' if tier else ""
    return (f'<a href="/octo?achievement={slug}&amp;tab=achievements" class="position-relative">'
            f'<img src="https://github.githubassets.com/assets/{slug}.png" width="64" alt="Achievement: {name}" '
            f'class="achievement-badge-sidebar" />{label}</a>')


# The page shows each badge twice (the sidebar and the list).
PAGE = _badge("pull-shark", "Pull Shark", 2) + _badge("yolo", "YOLO") + _badge("pull-shark", "Pull Shark", 2)


def _repo(name: str, stars: int, forks: int = 0, fork: bool = False) -> dict:
    return {"name": name, "stargazers_count": stars, "forks_count": forks, "fork": fork}


def test_achievements_are_read_from_the_profile_page():
    page = PAGE + _badge("pull-shark", "Pull Shark", 3) + _badge("pair-extraordinaire", "Pair &amp; Co")
    assert github.parse_achievements(page) == {
        "pull-shark": ("Pull Shark", 3), "yolo": ("YOLO", 1), "pair-extraordinaire": ("Pair & Co", 1)}
    assert github.parse_achievements("<html>redrawn</html>") == {}


@pytest.mark.parametrize(("raw", "expected"), [
    ("octocat", "octocat"), ("@octo-cat", "octo-cat"), ("https://github.com/Octo/", "Octo"),
    ("github.com/octo?tab=repositories", "octo"), ("github.com/orgs/octo", None), ("not a login", None), ("-octo", None),
])
def test_a_login_or_a_link(raw, expected):
    assert connections.github_username(raw) == expected


@pytest.fixture
async def gh(monkeypatch, config):
    """A local GitHub for the API and the profile page; a None value answers 404."""
    state = {"user": {"login": "octo", "followers": 1200, "name": None, "bio": "hi", "blog": "https://x.dev",
                      "public_repos": 7},
             "repos": [_repo("a", 5, 1), _repo("b", 0)], "page": PAGE, "pages": []}

    def answer(value):
        return web.Response(status=404) if value is None else web.json_response(value)

    async def user(request):
        return answer(state["user"])

    async def repos(request):
        page = int(request.query["page"])
        state["pages"].append(page)
        listed = state["repos"]
        return answer(None if listed is None else listed[100 * (page - 1):100 * page])

    async def profile(request):
        assert request.query["tab"] == "achievements"
        return web.Response(status=404) if state["page"] is None else web.Response(text=state["page"])

    app = web.Application()
    app.router.add_get("/users/{login}", user)
    app.router.add_get("/users/{login}/repos", repos)
    app.router.add_get("/{login}", profile)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(github, "API", str(server.make_url("")).rstrip("/"))
    monkeypatch.setattr(github, "WEB", str(server.make_url("")).rstrip("/"))
    state["config"] = dataclasses.replace(config, github_username="octo")
    async with aiohttp.ClientSession() as session:
        state["session"] = session
        yield state
    await server.close()


async def test_followers_and_the_profile(gh, db):
    ctx = Context(bot=None, session=gh["session"], config=gh["config"], db=db)
    platform = github.GitHub()
    assert platform.enabled(gh["config"]) and platform.target(gh["config"]) == "github.com/octo"
    assert (await platform.collect(ctx)).count == 1200
    # A null name is «empty», not unknown.
    assert await platform.fetch_profile(ctx) == {"name": "", "bio": "hi", "blog": "https://x.dev", "repos": "7"}
    gh["user"] = None
    snapshot = await platform.collect(ctx)
    assert snapshot.count is None and snapshot.error and await platform.fetch_profile(ctx) is None


async def test_repositories_come_in_pages_without_forks(gh, monkeypatch):
    gh["repos"] = [_repo("fork", 50, fork=True)] + [_repo(f"r{i}", i) for i in range(149)]
    found = await github.repos(gh["session"], gh["config"], "octo")
    assert len(found) == 149 and "fork" not in found and found["r7"] == (7, 0) and gh["pages"] == [1, 2]
    monkeypatch.setattr(github, "MAX_PAGES", 1)
    assert await github.repos(gh["session"], gh["config"], "octo") is None      # a part is not the account
    gh["repos"] = None
    assert await github.repos(gh["session"], gh["config"], "octo") is None      # unknown, not «no repositories»


async def test_a_page_that_did_not_open_or_shows_no_badges_is_unknown(gh):
    assert await github.achievements(gh["session"], "octo") == {"pull-shark": ("Pull Shark", 2), "yolo": ("YOLO", 1)}
    for page in (None, "<html>redrawn</html>"):
        gh["page"] = page
        assert await github.achievements(gh["session"], "octo") is None


async def test_the_first_look_is_quiet_then_stars_forks_and_badges_are_news(gh, db, insert):
    config = gh["config"]
    assert await news.collect(gh["session"], config, db) == []           # the baseline
    assert (await db.get_latest(news.stars_key("Octo")))["count"] == 5
    gh["repos"] = [_repo("a", 8, 2), _repo("b", 1), _repo("c", 10)]      # «c» is new to the account: not a gain
    gh["page"] = _badge("pull-shark", "Pull Shark", 3) + _badge("yolo", "YOLO") + _badge("starstruck", "Starstruck")
    assert await news.collect(gh["session"], config, db) == [
        "⭐ GitHub: +4 звезды — a +3 (8), b +1 (1)",
        "🍴 GitHub: +1 форк — a +1 (2)",
        "🏅 GitHub: новое достижение — Pull Shark ×3",
        "🏅 GitHub: новое достижение — Starstruck",
    ]
    gh["repos"] = [_repo("a", 7, 2), _repo("b", 1), _repo("c", 10)]      # a star taken back is not news
    gh["page"] = None                                                    # neither is a page that did not open
    assert await news.collect(gh["session"], config, db) == []

    insert(news.stars_key("octo"), 10, days_ago=7)
    week = (utcnow() - timedelta(days=7), utcnow())
    assert await news.week_lines(db, config, *week) == [
        "⭐ 18 звёзд в репозиториях · +8", "🏅 новые достижения: Pull Shark ×3, Starstruck"]
    last_week = await news.week_lines(db, config, week[0] - timedelta(days=7), week[0])
    assert last_week == ["⭐ 10 звёзд в репозиториях"]                   # this week's badges are not last week's
    other = dataclasses.replace(config, github_username="someone")
    assert await news.collect(gh["session"], other, db) == []            # another account starts over
    assert await news.week_lines(db, other, *week) == ["⭐ 18 звёзд в репозиториях"]    # not «+8» against octo


def test_more_repositories_than_one_line_names():
    old = {f"r{i}": [0, 0] for i in range(7)}
    line, = news.repo_news(old, {name: (1, 0) for name in old})
    assert line.startswith("⭐ GitHub: +7 звёзд — r0 +1 (1), r1 +1 (1)") and line.endswith("r4 +1 (1) и ещё 2")
