"""GitHub: followers and the profile, the repositories, and the news they turn into."""

import dataclasses

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot import connections
from bot.monitors import github as news
from bot.platforms import github
from bot.platforms.base import Context


def _repo(name: str, stars: int, forks: int = 0, fork: bool = False) -> dict:
    return {"name": name, "stargazers_count": stars, "forks_count": forks, "fork": fork}


@pytest.mark.parametrize(("raw", "expected"), [
    ("octocat", "octocat"), ("@octo-cat", "octo-cat"), ("https://github.com/Octo/", "Octo"),
    ("github.com/octo?tab=repositories", "octo"), ("github.com/orgs/octo", None), ("not a login", None), ("-octo", None),
])
def test_a_login_or_a_link(raw, expected):
    assert connections.github_username(raw) == expected


@pytest.fixture
async def gh(monkeypatch, config):
    """A local GitHub API; a None value answers 404."""
    state = {"user": {"login": "octo", "followers": 1200, "name": None, "bio": "hi", "blog": "https://x.dev",
                      "public_repos": 7},
             "repos": [_repo("a", 5, 1), _repo("b", 0)], "pages": []}

    def answer(value):
        return web.Response(status=404) if value is None else web.json_response(value)

    async def user(request):
        return answer(state["user"])

    async def repos(request):
        page = int(request.query["page"])
        state["pages"].append(page)
        listed = state["repos"]
        return answer(None if listed is None else listed[100 * (page - 1):100 * page])

    app = web.Application()
    app.router.add_get("/users/{login}", user)
    app.router.add_get("/users/{login}/repos", repos)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(github, "API", str(server.make_url("")).rstrip("/"))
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


async def test_the_first_look_is_quiet_then_stars_and_forks_are_news(gh, db):
    config = gh["config"]
    assert await news.collect(gh["session"], config, db) == []           # the baseline
    assert (await db.get_latest(news.stars_key("Octo")))["count"] == 5
    gh["repos"] = [_repo("a", 8, 2), _repo("b", 1), _repo("c", 10)]      # «c» is new to the account: not a gain
    assert await news.collect(gh["session"], config, db) == [
        "⭐ GitHub: +4 звезды — a +3 (8), b +1 (1)",
        "🍴 GitHub: +1 форк — a +1 (2)",
    ]
    gh["repos"] = [_repo("a", 7, 2), _repo("b", 1), _repo("c", 10)]      # a star taken back is not news
    assert await news.collect(gh["session"], config, db) == []
    other = dataclasses.replace(config, github_username="someone")
    assert await news.collect(gh["session"], other, db) == []            # another account starts over


def test_more_repositories_than_one_line_names():
    old = {f"r{i}": [0, 0] for i in range(7)}
    line, = news.repo_news(old, {name: (1, 0) for name in old})
    assert line.startswith("⭐ GitHub: +7 звёзд — r0 +1 (1), r1 +1 (1)") and line.endswith("r4 +1 (1) и ещё 2")
