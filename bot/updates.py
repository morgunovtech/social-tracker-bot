"""Knowing about its own updates.

The bot does not upgrade itself inside its container: a change made there
would vanish with the next deploy, and nothing would have tested it. Updates
arrive as Dependabot pull requests (.github/dependabot.yml) that CI tests and
auto-merges; Railway redeploys from main. The bot adds what that pipeline
cannot say on its own:

  * on startup: the new version («🔄 Бот обновился: 1.26.0 → 1.27.0») and,
    for whoever owns the code, the build, Python and packages that changed;
  * hourly: the newest commit on main failed to deploy while the bot still
    runs an older build — then every next update fails the same way;
  * weekly: known vulnerabilities (OSV) in the running packages, and
    Dependabot PRs that wait for a human (major bumps, or a red CI).

The hourly and the weekly ones are for whoever owns the code — a bot
deployed from someone else's repository can do nothing about them — so they
go through the monitor «Для разработчика» (monitors.DEV_NOTICES): off for a
new install, on for a bot that ran before 1.13.0 (adopt_dev_notices). The
startup notice's version line is about the bot itself and always comes.

A newer version on PyPI is not news: Dependabot brings it on Saturday.
"""

from __future__ import annotations

import json
import logging
import platform
import re
from datetime import UTC, datetime, timedelta
from importlib import metadata

import aiohttp
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

from bot import __version__, monitors, notifier
from bot.config import Config
from bot.db import Database
from bot.i18n import t
from bot.notifier import Priority

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
OSV_BATCH = "https://api.osv.dev/v1/querybatch"
DEPENDABOT_LOGIN = "dependabot[bot]"
# A minor/patch PR still open after this long did not auto-merge: CI is red.
STUCK_AFTER = timedelta(days=2)
_TIMEOUT = aiohttp.ClientTimeout(total=30)

SNAPSHOT_KEY = "deps_snapshot"
DEPLOY_ALERTED_KEY = "deploy_failed_alerted"
VULNS_ALERTED_KEY = "vulns_alerted"


async def adopt_dev_notices(db: Database) -> bool:
    """At startup, before anything writes SNAPSHOT_KEY: a bot that ran before
    1.13.0 — it has a snapshot — keeps the deploy watch and the weekly list
    it always had; a new one starts without them (the monitor's default).
    True when the switch was written."""
    key = monitors.switch_key(monitors.DEV_NOTICES)
    if await db.get_setting(key) is not None or await db.get_setting(SNAPSHOT_KEY) is None:
        return False
    await db.set_setting(key, "on")
    return True


class _Unknown(Exception):
    """GitHub did not answer (rate limit on a shared IP, network)."""


def installed_versions() -> dict[str, str]:
    """Every installed distribution, name → version. The image holds exactly
    the hashed lock, transitive packages included, so this is what OSV should
    be asked about and what «🔄 Бот обновился» compares; a hand-kept list of
    direct dependencies used to leave out anthropic and everything it brought."""
    out: dict[str, str] = {}
    for dist in metadata.distributions():
        name = (dist.metadata["Name"] or "").strip()
        if name and name not in out:
            out[name] = dist.version
    return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))


# --- Startup: "what changed since the last boot?" ---------------------------

async def report_startup_changes(bot: Bot, config: Config, db: Database) -> list[str]:
    """Tell the owner the bot runs a new version: one line, «🔄 Бот обновился:
    1.26.0 → 1.27.0». The build, Python and the packages are for whoever
    keeps the code: listed, and told on their own, only while «Для
    разработчика» is on (until 1.27.0 every owner got the commit hashes after
    every merge). The first boot only takes the snapshot. Returns the lines sent."""
    current = {
        "version": __version__,
        "commit": config.app_commit,
        "python": platform.python_version(),
        "packages": installed_versions(),
    }
    prev_raw = await db.get_setting(SNAPSHOT_KEY)
    snapshot = json.dumps(current)
    if not prev_raw:
        await db.set_setting(SNAPSHOT_KEY, snapshot)
        return []
    try:
        prev = json.loads(prev_raw)
    except ValueError:
        await db.set_setting(SNAPSHOT_KEY, snapshot)
        return []

    lines: list[str] = []
    if await monitors.is_on(db, config, monitors.DEV_NOTICES):
        if current["commit"] and prev.get("commit") != current["commit"]:
            old = (prev.get("commit") or "?")[:7]
            lines.append(t("  • сборка {old} → {new}").format(old=old, new=current["commit"][:7]))
        if prev.get("python") != current["python"]:
            lines.append(f"  • Python {prev.get('python')} → {current['python']}")
        old_packages = prev.get("packages") or {}
        for name, version in current["packages"].items():
            if old_packages.get(name) and old_packages[name] != version:
                lines.append(f"  • {name} {old_packages[name]} → {version}")
    if prev.get("version") != __version__:
        was = f"{prev['version']} → " if prev.get("version") else ""
        lines.insert(0, t("🔄 Бот обновился: {versions}").format(versions=was + __version__))
    elif lines:
        lines.insert(0, t("🔄 Бот обновился:"))
    if lines:
        # The snapshot is kept only once the notice went out: a send that
        # failed (Telegram unreachable right after a deploy) is retried at the
        # next start instead of the change being forgotten.
        await notifier.send(bot, config, db, "\n".join(lines))
    await db.set_setting(SNAPSHOT_KEY, snapshot)
    return lines


# --- GitHub ------------------------------------------------------------------

async def _github(session: aiohttp.ClientSession, config: Config, path: str, **params):
    """GitHub REST: JSON, or None when it did not answer. A token is optional
    for a public repository (it only lifts the rate limit)."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "social-tracker-bot"}
    if config.github_token:
        headers["Authorization"] = f"Bearer {config.github_token}"
    try:
        async with session.get(GITHUB_API + path, params=params or None, headers=headers) as resp:
            return await resp.json() if resp.status == 200 else None
    except Exception as e:
        logger.debug("GitHub %s: %s", path, e)
        return None


_BUMP = re.compile(r"bump (\S+) from (\d+)(\S*) to (\d+)(\S*)", re.I)


def is_major_bump(title: str) -> bool:
    """Dependabot title «Bump aiohttp from 3.14.4 to 4.0.0» → major changed."""
    m = _BUMP.search(title)
    return bool(m) and m.group(2) != m.group(4)


def short_bump(title: str) -> str:
    m = _BUMP.search(title)
    return f"{m.group(1)} {m.group(2)}{m.group(3)}→{m.group(4)}{m.group(5)}" if m else title[:60]


# --- Hourly: did the newest version deploy? ---------------------------------

async def failed_deploy(session: aiohttp.ClientSession, config: Config) -> dict | None:
    """{sha, title, url, log} of the newest commit on main when its deploy
    failed while this bot still runs an older build. Raises _Unknown when
    GitHub did not answer."""
    slug, running = config.repo_slug, config.app_commit
    if not slug or not running:
        return None
    head = await _github(session, config, f"/repos/{slug}/commits/main")
    if head is None:
        raise _Unknown
    sha = str(head.get("sha") or "")
    if not sha or sha.startswith(running):
        return None
    deployments = await _github(session, config, f"/repos/{slug}/deployments", sha=sha, per_page="5")
    if deployments is None:
        raise _Unknown
    for deployment in deployments:
        statuses = await _github(
            session, config, f"/repos/{slug}/deployments/{deployment['id']}/statuses", per_page="1"
        )
        if statuses is None:
            raise _Unknown
        if statuses and statuses[0].get("state") in ("failure", "error"):
            title = str((head.get("commit") or {}).get("message") or "").splitlines()[0][:80]
            return {
                "sha": sha[:7],
                "title": title,
                "url": head.get("html_url") or "",
                "log": statuses[0].get("log_url") or statuses[0].get("target_url") or "",
            }
    return None   # deployed, still deploying, or not picked up yet


async def run_deploy_watch(bot: Bot, config: Config, db: Database) -> None:
    """Say once per commit that the newest version did not deploy: the bot
    keeps working on the old build, so nothing else would ever show it."""
    if not await monitors.is_on(db, config, monitors.DEV_NOTICES):
        return
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            failed = await failed_deploy(session, config)
    except _Unknown:
        return   # could not check — say nothing rather than guess
    if not failed or failed["sha"] == await db.get_setting(DEPLOY_ALERTED_KEY):
        return

    rows = []
    if failed["log"].startswith("https://"):
        rows.append([InlineKeyboardButton(t("📄 Лог сборки"), url=failed["log"])])
    if failed["url"].startswith("https://"):
        rows.append([InlineKeyboardButton(t("🔗 Что в этой версии"), url=failed["url"])])
    try:
        await notifier.send(
            bot, config, db,
            t(
                "🟠 Новая версия бота не запустилась\n"
                "Railway не смог выкатить «{title}» ({sha}). Я работаю на прежней "
                "версии ({running}), но и следующие обновления не встанут, пока сборка падает.\n\n"
                "Что делать: открой лог сборки — обычно там видно, какой пакет не поставился. "
                "Быстрый выход — откатить этот коммит в GitHub (Revert)."
            ).format(title=failed["title"], sha=failed["sha"], running=config.app_commit[:7]),
            reply_markup=InlineKeyboardMarkup(rows) if rows else None,
        )
    except Exception:
        logger.exception("Deploy alert send failed")
        return
    await db.set_setting(DEPLOY_ALERTED_KEY, failed["sha"])


# --- Weekly: vulnerabilities and PRs waiting for a human --------------------

async def vulnerabilities(session: aiohttp.ClientSession, versions: dict[str, str]) -> dict[str, list[str]] | None:
    """{package: [ids]}; None when OSV could not be asked — «unknown» must not
    read as «no vulnerabilities»."""
    names = list(versions)
    body = {"queries": [{"package": {"name": n, "ecosystem": "PyPI"}, "version": versions[n]} for n in names]}
    try:
        async with session.post(OSV_BATCH, json=body) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
    except Exception as e:
        logger.debug("OSV query failed: %s", e)
        return None
    out: dict[str, list[str]] = {}
    for name, result in zip(names, data.get("results", []), strict=False):
        ids = sorted(v["id"] for v in (result or {}).get("vulns", []) if v.get("id"))
        if ids:
            out[name] = ids
    return out


def _is_dependabot(author) -> bool:
    """The PR was opened by GitHub's Dependabot app itself. The login is exact:
    «dependabot[bot]» cannot be registered by a person (no brackets in a
    login), while «dependabot-preview» or «dependabotx» can — and on a public
    repository anyone may open a PR whose title this module then reads and
    shows in the chat. GitHub marks the app's account as «Bot»."""
    return (isinstance(author, dict) and author.get("login") == DEPENDABOT_LOGIN
            and author.get("type") == "Bot")


async def waiting_prs(session: aiohttp.ClientSession, config: Config) -> list[dict] | None:
    """Dependabot PRs that wait for a human: major bumps (never auto-merged)
    and minor ones still open after STUCK_AFTER (auto-merge waits for a green
    CI, so the tests failed). None when GitHub did not answer."""
    if not config.repo_slug:
        return []
    data = await _github(session, config, f"/repos/{config.repo_slug}/pulls", state="open", per_page="50")
    if not isinstance(data, list):
        return None
    now = datetime.now(UTC)
    out = []
    for pr in data:
        if not _is_dependabot((pr or {}).get("user")):
            continue
        title = str(pr.get("title") or "")
        major = is_major_bump(title)
        try:
            opened = datetime.fromisoformat(str(pr.get("created_at")).replace("Z", "+00:00"))
        except ValueError:
            opened = now
        if major or now - opened > STUCK_AFTER:
            out.append({"number": pr.get("number"), "title": title, "url": pr.get("html_url") or "", "major": major})
    return out


async def run_dependency_watch(bot: Bot, config: Config, db: Database) -> None:
    """Weekly: alert once when vulnerable packages appear (and once when they
    are gone); remind about PRs that wait for a human while they wait."""
    if not await monitors.is_on(db, config, monitors.DEV_NOTICES):
        return
    versions = installed_versions()
    async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
        vulns = await vulnerabilities(session, versions)
        prs = await waiting_prs(session, config)

    parts: list[str] = []
    new_signature = None   # stored only once the message went out
    if vulns is not None:
        signature = ",".join(sorted(i for ids in vulns.values() for i in ids))
        previous = await db.get_setting(VULNS_ALERTED_KEY) or ""
        if signature != previous:
            new_signature = signature
            if vulns:
                listed = "\n".join(
                    f"  • {name} {versions.get(name, '?')}: {', '.join(ids[:3])}{'…' if len(ids) > 3 else ''}"
                    for name, ids in vulns.items()
                )
                parts.append(
                    t(
                        "🛡 В пакетах бота нашлись известные уязвимости:\n{listed}\n"
                        "Dependabot откроет PR с исправлением; после мержа я напишу, что обновился."
                    ).format(listed=listed)
                )
            else:
                parts.append(t("✅ Уязвимых зависимостей больше нет."))

    for pr in prs or []:
        if pr["major"]:
            parts.append(
                t(
                    "🔀 Ждёт твоего решения: {bump} — крупное обновление, само не вливается. "
                    "Прочитай «что поменялось» и нажми Merge: {url}"
                ).format(bump=short_bump(pr["title"]), url=pr["url"])
            )
        else:
            parts.append(
                t("🟠 Обновление не встало само — тесты не прошли: {bump} {url}").format(
                    bump=short_bump(pr["title"]), url=pr["url"]
                )
            )

    if not parts:
        return
    try:
        await notifier.send(bot, config, db, "\n\n".join(parts), Priority.DIGEST)
    except Exception:
        logger.exception("Dependency watch send failed")
        return
    if new_signature is not None:
        await db.set_setting(VULNS_ALERTED_KEY, new_signature)
