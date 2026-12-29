"""What the bot sends out is watched too (BOT_PRINCIPLES §4).

Three deliveries leave the bot on their own: the subscriber counts pushed to
the owner's site (SITE_INGEST_URL), the status lines sent to TofsDevOps
(bot/tofs_status.py — the daily mark and the half-hourly refresh) and the
daily mark at any other watchdog (healthchecks.io). Each one that fails was
only a log line, and a log line is not a notification: a changed token froze
the counts on the site, and nobody would have known.

Every attempt is recorded here. A day without one that landed is one 🟠 that
says where and why; the first one that lands after it is one ✅ with how
long it did not. ⚙️ Настройки shows when each last landed. The state is kept
while the monitor is off, so switching it on does not alert a stale failure.
"""

from __future__ import annotations

import hmac
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from telegram import Bot

from bot import callbacks, humanize, monitors, notifier
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import t
from bot.notifier import Priority
from bot.reporter import stamp

logger = logging.getLogger(__name__)

MONITOR_ID = "outgoing"
# A day, less the run's own jitter: a daily push that failed twice in a row,
# or a day of half-hourly refreshes.
ALERT_AFTER = timedelta(hours=23)

SITE, TOFS, WATCHDOG = "site", "tofs", "watchdog"


@dataclass(frozen=True)
class Target:
    id: str
    what: str            # Russian, translated where shown: what does not arrive
    down: str            # the headline: «{where} не принимает …»
    back: str            # the recovery's headline
    verb: str            # how the recovery says it lasted
    explanation: str     # humanize.EXPLANATIONS key
    screen: str          # where it is fixed


TARGETS: dict[str, Target] = {
    SITE: Target(
        SITE, "Цифры на сайт", "🟠 {where} не принимает цифры подписчиков уже {how_long}: {reason}",
        "✅ {where} снова принимает цифры подписчиков", "Не принимал", "push_site", callbacks.SETTINGS,
    ),
    TOFS: Target(
        TOFS, "Строки в TofsDevOps", "🟠 TofsDevOps не принимает строки состояния уже {how_long}: {reason}",
        "✅ TofsDevOps снова принимает строки состояния", "Не принимал", "push_tofs", callbacks.WATCHDOG,
    ),
    WATCHDOG: Target(
        WATCHDOG, "Отметки сторожу", "🟠 Сторож {where} не принимает отметки уже {how_long}: {reason}",
        "✅ Сторож {where} снова принимает отметки", "Не принимал", "push_watchdog", callbacks.WATCHDOG,
    ),
}


def _key(target: str) -> str:
    return f"outgoing_{target}"


def host(url: str | None) -> str:
    """Where a delivery goes, as a screen may say it: the host, never the
    path or the query (a token may sit there)."""
    return (urlsplit(url or "").hostname or "").lower()


def reason(code: str) -> str:
    """Why a delivery did not land, in the chat language — the watchdog's words."""
    from bot import watchdog  # watchdog imports tofs_status, which imports the monitors

    if code == "receipt":
        return t("сайт не подтвердил сохранение показателей")
    return watchdog.reason(code)


def error_code(error: BaseException) -> str:
    """An exception of a delivery as a code reason() reads; never its text,
    which may carry the address."""
    import aiohttp

    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, aiohttp.ClientConnectorError):
        return "connect"
    return "error"


def _receiver(config: Config) -> str:
    # The same host can serve several sites. Never persist a URL containing a secret.
    # Older releases can still export this row on rollback. A keyed digest
    # keeps the URL opaque to a backup reader even in that case.
    value = b"site-receiver-v1:" + (config.site_ingest_url or "").encode()
    return hmac.digest(config.bot_token.encode(), value, "sha256").hex()


async def state(db: Database, target: str, config: Config | None = None) -> dict:
    try:
        data = json.loads(await db.get_setting(_key(target)) or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    if target == SITE and config is not None and data.get("receiver") != _receiver(config):
        # Keep only the obligation to close an already sent, same-host alert.
        # An old receipt or time is never evidence for the current endpoint.
        if (not data.get("receiver") and data.get("alerted") and data.get("where")
                and data["where"] == host(config.site_ingest_url)):
            # Keep the original flag readable by 1.33.0 on a shared-volume rollback.
            # The additional flag only qualifies the message for newer readers.
            return {"alerted": True, "legacy_alert": True}
        return {}
    return data


async def bind_site(db: Database, config: Config) -> None:
    """Forget the previous receiver on startup, even if this run never sends a packet."""
    previous = await state(db, SITE)
    if previous and (not config.site_ingest_token or previous.get("receiver") != _receiver(config)):
        current = await state(db, SITE, config) if config.site_ingest_url and config.site_ingest_token else {}
        if current:
            current["receiver"] = _receiver(config)
        await db.set_setting(_key(SITE), json.dumps(current))


def _when(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except ValueError:
        return None


def site_note(current: dict, now: datetime) -> str:
    """A successful handoff alone cannot certify fresh public counts."""
    if current.get("fail_since") or not current.get("ok_at"):
        return ""
    receipt = current.get("receipt") or {}
    if receipt.get("legacy") or not receipt:
        return t("Пакет доставлен, сайт не подтвердил замеры по сетям")
    if not receipt.get("accepted"):
        return t("Пакет доставлен, сайт пока не принял ни одного замера")
    if receipt.get("deferred") or receipt.get("missing"):
        return t("Сайт принял только часть замеров")
    until = _when(receipt.get("fresh_until"))
    if not until or until <= now:
        return t("Доставка прошла, свежесть показателей не подтверждена")
    return ""


async def record(bot: Bot | None, config: Config, db: Database, target: str, error: str | None, where: str = "",
                 *, receipt: dict | None = None) -> None:
    """One delivery to target: error None when it landed, else its code
    ('rejected:401', 'timeout', …); where — the host it went to. Says the
    day without a delivery once, and its end once."""
    spec = TARGETS[target]
    now = utcnow()
    current = await state(db, target, config)
    on = await monitors.is_on(db, config, MONITOR_ID)
    scope = {"receiver": _receiver(config)} if target == SITE else {}
    if error is None:
        delivered = {"ok_at": now.isoformat(), "where": where, **scope}
        if receipt:
            delivered["receipt"] = receipt
        if current.get("alerted") and on and bot is not None:
            try:
                note = site_note(delivered, now) if target == SITE else ""
                if note:
                    message = f"{monitors.UNCHECKED} {where} · {note}"
                elif current.get("legacy_alert"):
                    message = t("{where} подтвердил новую доставку. Статус прежнего адреса неизвестен.").format(where=where)
                else:
                    since = _when(current.get("fail_since"))
                    how_long = humanize.lasted(since, _when(current.get("fail_last")), now,
                                               await notifier.owner_tz(db, config))
                    message = humanize.recovery(t(spec.back).format(where=where), how_long, spec.verb)
                await notifier.send(
                    bot, config, db, message,
                    Priority.NORMAL, actions=(spec.screen,), kind=MONITOR_ID,
                )
            except Exception:
                logger.exception("Outgoing recovery notice failed")
        await db.set_setting(_key(target), json.dumps(delivered))
        return
    since = _when(current.get("fail_since")) or now
    current.update({**scope, "fail_since": since.isoformat(), "fail_last": now.isoformat(), "error": error, "where": where})
    if not current.get("alerted") and on and bot is not None and now - since >= ALERT_AFTER:
        last_ok = _when(current.get("ok_at"))
        tz = await notifier.owner_tz(db, config)
        head = t(spec.down).format(
            where=where, how_long=humanize.fmt_duration((now - since).total_seconds() / 60), reason=reason(error),
        )
        details = [
            t("последняя удачная {when}").format(when=stamp(last_ok.astimezone(tz)))
            if last_ok else t("удачных ещё не было"),
            error,
        ]
        try:
            current["alerted"] = await notifier.send(
                bot, config, db, humanize.alert(head, spec.explanation, *details), Priority.NORMAL,
                actions=(spec.screen,), monitor=MONITOR_ID,
            )
        except Exception:
            logger.exception("Outgoing alert send failed — will try with the next delivery")
    await db.set_setting(_key(target), json.dumps(current))


def _local(at: datetime, tz) -> str:
    local = at.astimezone(tz)
    today = utcnow().astimezone(tz).date()
    return t("сегодня {time}").format(time=stamp(local, today)) if local.date() == today else stamp(local)


async def line(db: Database, config: Config, target: str, where: str = "") -> str:
    """One line for ⚙️ Настройки: when it last landed, or since when it does not."""
    spec = TARGETS[target]
    current = await state(db, target, config)
    tz = await notifier.owner_tz(db, config)
    what = t(spec.what) + (f" ({where})" if where else "")
    ok_at, since = _when(current.get("ok_at")), _when(current.get("fail_since"))
    if since is not None:
        icon = monitors.WARNING if utcnow() - since >= ALERT_AFTER else monitors.UNCHECKED
        last = t(", последняя удачная {when}").format(when=_local(ok_at, tz)) if ok_at else ""
        return t("{icon} {what}: не доходят с {since} — {reason}{last}").format(
            icon=icon, what=what, since=_local(since, tz), reason=reason(current.get("error") or "error"), last=last,
        )
    if ok_at is not None:
        if target == SITE and (note := site_note(current, utcnow())):
            return f"{monitors.UNCHECKED} {what} · {_local(ok_at, tz)} · {note}"
        return t("{icon} {what}: последняя удачная {when}").format(icon=monitors.OK, what=what, when=_local(ok_at, tz))
    return t("{icon} {what}: ещё не отправлялись").format(icon=monitors.PENDING, what=what)
