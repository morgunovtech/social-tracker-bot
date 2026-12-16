"""What this bot sees, one line per network, for the TofsDevOps main screen.

The owner wants one screen that says «всё в порядке» for the sites and the
social channels alike. When the watchdog address (bot/watchdog.py: set in the
chat, or HEALTHCHECK_URL) is a TofsDevOps heartbeat address
(…/api/heartbeat/…), the daily mark is a POST that carries these lines, and
the profile check refreshes them every 30 minutes without counting as a mark.
TofsDevOps only shows them: the alerts and the detailed screens stay here.

Format: TofsDevOps docs/DEVELOPMENT.md, «Статус от другого бота».
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import timedelta

import aiohttp

from bot import monitors, platforms
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.humanize import fmt_duration
from bot.i18n import plural, t
from bot.monitors import followers, mail, profile
from bot.reporter import AUTO_STALE_DAYS, _fmt, _signed

logger = logging.getLogger(__name__)

TITLE = "Соцсети"
MAIL_NAME = "Почта безопасности"
# A missed poll or two is a blip; from the second in a row the line says so.
MAIL_WARN_AFTER = 2
# No answer recorded for this long with no failed poll either: the polling itself stalled.
MAIL_LATE = mail.POLL_INTERVAL * mail.UNREACHABLE_AFTER
# The last collection's problems (a failed platform, LinkedIn cookie age, Instagram token):
# the profile check between two collections must not forget them.
LAST_ERRORS_KEY = "tofs_last_errors"


def is_tofs_url(url: str | None) -> bool:
    return bool(url) and "/api/heartbeat/" in url


async def remember_errors(db: Database, errors: dict) -> None:
    await db.set_setting(LAST_ERRORS_KEY, json.dumps(errors))


async def last_errors(db: Database) -> dict:
    try:
        data = json.loads(await db.get_setting(LAST_ERRORS_KEY) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


async def platform_status(db: Database, config: Config, platform, errors: dict) -> dict:
    """One line: is the channel there, is it read, are people coming."""
    name = platform.label
    fails = int(await db.get_setting(f"profile_fail_{platform.id}") or "0")
    if fails >= profile.UNREACHABLE_AFTER:
        return {"name": name, "level": "critical",
                "text": t("профиль не читается — удалён, скрыт или у бота отобрали права?")}
    latest = await db.get_latest(platform.id)
    if platform.id == "linkedin" and errors.get("linkedin_cookie_expired"):
        return {"name": name, "level": "warning", "text": t("cookie истёк — пришли новый: ⚙️ → 🔌 Подключения → 💼 LinkedIn")}
    if platform.id == "instagram" and errors.get("instagram_token_expired"):
        return {"name": name, "level": "warning", "text": t("токен истёк — пришли новый: ⚙️ → 🔌 Подключения → 📸 Instagram")}
    if platform.id == "instagram" and errors.get("instagram_token_missing"):
        return {"name": name, "level": "warning", "text": t("нет токена — пришли его: ⚙️ → 🔌 Подключения → 📸 Instagram")}
    if platform.id == "linkedin" and errors.get("linkedin_baseline_needed"):
        needed = errors["linkedin_baseline_needed"]
        return {"name": name, "level": "warning",
                "text": t("по cookie получено {count} — введи его сам: ⚙️ → 🔌 Подключения → 💼 LinkedIn").format(count=_fmt(needed), raw=needed)}
    if latest is None:
        if errors.get(platform.id):
            return {"name": name, "level": "warning", "text": t("собрать не удалось")}
        return {"name": name, "level": "unknown", "text": t("пока нет данных")}

    count = latest["count"]
    yesterday = await db.get_by_date(platform.id, utcnow().date() - timedelta(days=1))
    # No change, nothing to say: «129, 0 за сутки» is a number that adds nothing.
    change = count - yesterday["count"] if yesterday else 0
    head = _fmt(count) + (t(", {delta} за сутки").format(delta=_signed(change)) if change else "")
    try:
        age_days = (utcnow() - parse_utc(latest["collected_at"])).days
    except (ValueError, TypeError):
        age_days = 0
    if latest["source"] == "manual":
        if age_days >= config.linkedin_stale_days:
            return {"name": name, "level": "warning", "text": t("{head} — введено вручную {days} дн. назад").format(head=head, days=age_days)}
    elif age_days >= AUTO_STALE_DAYS:
        return {"name": name, "level": "warning", "text": t("{head} — свежие данные собрать не удаётся").format(head=head)}
    if errors.get(platform.id):
        return {"name": name, "level": "warning", "text": t("{head} — сегодня собрать не удалось").format(head=head)}
    if platform.id == "instagram" and errors.get("instagram_token_expiring"):
        return {"name": name, "level": "warning",
                "text": t("{head} — токен истекает через {days} {d}").format(
                    head=head, days=errors["instagram_token_expiring"],
                    d=plural(errors["instagram_token_expiring"], "дн.", "дн.", "дн."))}
    if platform.id == "linkedin" and errors.get("linkedin_cookie_aging"):
        return {"name": name, "level": "warning",
                "text": t("{head} — cookie живёт {days} дн., пора обновить").format(
                    head=head, days=errors["linkedin_cookie_aging"])}
    # The same bar as this bot's own drop alert: −2 of 1 157 is daily noise.
    if yesterday and followers.is_drop(yesterday["count"], count):
        return {"name": name, "level": "warning", "text": head}
    return {"name": name, "level": "ok", "text": head}


def _since(raw: str | None):
    try:
        return utcnow() - parse_utc(raw) if raw else None
    except (ValueError, TypeError):
        return None


async def mail_status(db: Database, config: Config) -> dict | None:
    """The security mail worker: does it answer, when did the last mail come.
    None when the worker is not connected or its monitor is switched off —
    nothing is watched then, and a line would only be noise."""
    if not (config.security_mail_url and config.security_mail_token) or not await monitors.is_on(db, config, "mail"):
        return None
    name = t(MAIL_NAME)
    fails = int(await db.get_setting("mail_fail_streak") or "0")
    if fails >= mail.UNREACHABLE_AFTER:
        minutes = fails * mail.POLL_INTERVAL.total_seconds() / 60
        return {"name": name, "level": "critical",
                "text": t("воркер не отвечает {duration} — письма безопасности не доходят").format(
                    duration=fmt_duration(minutes))}
    if fails >= MAIL_WARN_AFTER:
        return {"name": name, "level": "warning",
                "text": t("воркер не ответил {n} {times} подряд, опрос раз в 5 мин").format(
                    n=fails, times=plural(fails, "раз", "раза", "раз"))}
    polled = _since(await db.get_setting(mail.POLLED_KEY))
    if polled is None:
        return {"name": name, "level": "unknown", "text": t("воркер ещё не опрошен — первый опрос через 5 мин")}
    if polled > MAIL_LATE:
        return {"name": name, "level": "warning",
                "text": t("воркер не опрашивался {duration} — письма ждут у него").format(
                    duration=fmt_duration(polled.total_seconds() / 60))}
    last = _since(await db.last_worker_mail())
    if last is None:
        text = t("воркер отвечает, писем ещё не было")
    elif last.days == 0:
        text = t("воркер отвечает, последнее письмо меньше суток назад")
    else:
        text = t("воркер отвечает, последнее письмо {days} {d} назад").format(
            days=last.days, d=plural(last.days, "дн.", "дн.", "дн."))
    return {"name": name, "level": "ok", "text": text}


async def title(db: Database, enabled) -> str:
    """«Соцсети · 16 860 подписчиков» — the sum of the last known counts:
    the one thing the lines under the title do not say (TofsDevOps puts in
    a block title only that, and shows status icons only). A network with no
    data yet adds nothing; its own line says so."""
    known = []
    for platform in enabled:
        latest = await db.get_latest(platform.id)
        if latest is not None:
            known.append(latest["count"])
    if not known:
        return t(TITLE)
    total = sum(known)
    return f"{t(TITLE)} · {_fmt(total)} {plural(total, 'подписчик', 'подписчика', 'подписчиков')}"


async def build(db: Database, config: Config, errors: dict | None = None, bot_username: str | None = None) -> dict:
    """The status payload. errors: the collection that just ran, or None to
    reuse the last one's."""
    if errors is None:
        errors = await last_errors(db)
    enabled = platforms.enabled(config)
    items = [await platform_status(db, config, p, errors) for p in enabled]
    mail_line = await mail_status(db, config)
    if mail_line:
        items.append(mail_line)
    payload: dict = {"title": await title(db, enabled), "items": items}
    if bot_username:
        payload["open_url"] = f"https://t.me/{bot_username}"
    return payload


@dataclass(frozen=True)
class Delivery:
    """What reached TofsDevOps: the mark (when one was sent) and the lines.
    lines_error — None when the lines landed, else why not as a code
    ('rejected:400', 'timeout', …) for bot/monitors/outgoing.py."""

    landed: bool
    lines_error: str | None = None

    def __bool__(self) -> bool:
        return self.landed


async def send(url: str, payload: dict, mark: bool) -> Delivery:
    """POST the lines. A status TofsDevOps refuses (400 — a format change on
    either side) must not cost the mark: then the plain GET goes out, so a
    format bug does not read as «the bot is dead» — and the refused lines
    are told by the outgoing monitor after a day, not only logged."""
    from bot.monitors.outgoing import error_code

    body = {**payload, "heartbeat": mark}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=body, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status < 300:
                    logger.info("Status sent to TofsDevOps (mark=%s)", mark)
                    return Delivery(True)
                reason = (await resp.text())[:200]
                logger.warning("TofsDevOps refused the status: HTTP %s %s", resp.status, reason)
                refused = f"rejected:{resp.status}"
                if resp.status == 403 or not mark:
                    return Delivery(False, refused)
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                return Delivery(resp.status < 300, refused)
    except Exception as e:
        logger.warning("Status to TofsDevOps failed: %s", type(e).__name__)
        return Delivery(False, error_code(e))
