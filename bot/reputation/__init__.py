"""Reputation: how the owner and their products are found.

Metrics, not incidents (BOT_PRINCIPLES, «Кто за что отвечает»). Once a week,
on the report days, the connected sources are asked (refresh) and their
numbers become the «🔎 Репутация» of «🧾 Итоги недели» (bot/summary.py) —
one weekly report, not a message of its own beside it. «📨 Отчёт сейчас» on
🔎 Репутация sends the detailed report on demand:

    🔎 Репутация за неделю · 24–30 ноя
    🔍 Google: 120 показов, 8 кликов по брендовым запросам (+30%) · «good pass» 40, «foundyou» 30
    🔍 Яндекс: 15 показов, 2 клика · «foundyou» 10
    🤖 ИИ-ассистенты открывали страницы 343 раза (+351%) · ChatGPT-User 200, Perplexity-User 100
       подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели
    Поиски — за 21–27 ноя: поисковики отдают данные с задержкой в 3 дня
    👥 Подписчики: 16 860, +120 за неделю

Each source has its week: Cloudflare's is the weekly report's (the seven
whole days that ended yesterday), the search engines' ends three days
earlier, since they fill a day in two or three. Each source is a monitor of
its own (bot/monitors/__init__.py: rep_google, rep_yandex, rep_ai), on once
the owner sent its key in the chat (🔌 Подключения → 🔎 Репутация) and
switched off in /modules. The keys never reach a screen, a log line or the
Sunday backup.

While no source is connected the numbers are invisible, so the bot says
once that they exist (offer_once): a week after the first collection, never
to someone who already sent a key.

What is not here on purpose: the sites' clicks and impressions as a whole,
indexing, robots, sitemaps, canonical copies — TofsDevOps watches those as
signs of breakage.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import ModuleType

import aiohttp
from telegram import Bot

from bot import callbacks, monitors, notifier, platforms
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.notifier import Priority
from bot.reporter import _fmt as grouped
from bot.reporter import period
from bot.reputation import cloudflare, google, yandex
from bot.reputation.base import Failure, Week

logger = logging.getLogger(__name__)

WORDS_KEY = "rep_brand_words"
SENT_KEY = "rep_sent_at"
OFFERED_KEY = "rep_offered"  # the report was offered once (offer_once)
# The last numbers, for the home screen (bot/attention.py, bot/ui.py) and
# «🧾 Итоги недели» (bot/summary.py): {"windows": {monitor: [start, end]} —
# each source's week (1.21 kept one "start"/"end" for all) —, "totals":
# {monitor: n}, "before": {monitor: n} — the week before, when the source
# still had it —, "failed": {monitor: code}}. Codes and numbers, never
# finished text, so it reads in the chat language of the day.
LAST_KEY = "rep_last"
# The offer waits this long after the first collection: a fresh install
# already hears about the networks and the watchdog first.
OFFER_AFTER = timedelta(days=7)
# Search Console and Webmaster fill a day in two or three days: their week
# ends this many days before today, so both weeks compared are complete.
LAG_DAYS = 3
# Cloudflare counts as it goes: its week is the weekly report's — the seven
# whole days that ended yesterday. A week with today in it would be a part
# of a day short of the one it is compared with.
AI_LAG_DAYS = 1


@dataclass(frozen=True)
class Source:
    monitor: str      # its monitor id, which also names the input step
    label: str        # «Google», as the report and the screens say it
    module: ModuleType
    needs_words: bool  # a search source needs the brand words
    lag: int = LAG_DAYS  # its week ends this many days before today


SOURCES: tuple[Source, ...] = (
    Source("rep_google", "Google", google, True),
    Source("rep_yandex", "Яндекс", yandex, True),
    Source("rep_ai", "Cloudflare", cloudflare, False, AI_LAG_DAYS),
)
BY_MONITOR = {s.monitor: s for s in SOURCES}


# How many brand words are kept: the sources are asked about each.
MAX_WORDS = 20


def parse_words(text: str, limit: int | None = MAX_WORDS) -> list[str]:
    """«Семён Моргунов, FoundYou, good pass» → the brand words, lower case, no
    repeats. Matching counts ё and е as one letter, so «семен моргунов» after
    «семён моргунов» is a repeat (until 1.23.0 it took a place of the twenty)."""
    seen: dict[str, str] = {}
    for part in text.replace("\n", ",").replace(";", ",").split(","):
        word = " ".join(part.split()).lower()
        if 2 <= len(word) <= 60:
            seen.setdefault(word.replace("ё", "е"), word)
    words = list(seen.values())
    return words if limit is None else words[:limit]


async def words(db: Database) -> list[str]:
    return parse_words(await db.get_setting(WORDS_KEY) or "")


def window(today: date, lag: int = LAG_DAYS) -> tuple[date, date, date, date]:
    """(start, end, previous start, previous end): two whole weeks, ending `lag` days ago."""
    end = today - timedelta(days=lag)
    start = end - timedelta(days=6)
    return start, end, start - timedelta(days=7), start - timedelta(days=1)


def _pct(now: int, before: int | None) -> str:
    if not before:
        return ""
    change = round((now - before) / before * 100)
    return f" ({'+' if change >= 0 else '−'}{abs(change)}%)"


def _quoted(pairs: list[tuple[str, int]]) -> str:
    return ", ".join(f"«{name}» {grouped(count)}" for name, count in pairs)


def _plain(pairs: list[tuple[str, int]]) -> str:
    return ", ".join(f"{name} {grouped(count)}" for name, count in pairs)


def search_line(label: str, now: Week, before: Week | None) -> str:
    head = t("🔍 {source}: {shows} {shows_word}, {clicks} {clicks_word} по брендовым запросам{change}").format(
        source=t(label), shows=grouped(now.total), shows_word=plural(now.total, "показ", "показа", "показов"),
        clicks=grouped(now.clicks), clicks_word=plural(now.clicks, "клик", "клика", "кликов"),
        change=_pct(now.total, before.total if before else None),
    )
    return head + (f" · {_quoted(now.top())}" if now.by else "")


def ai_line(now: Week, before: Week | None) -> str:
    """Said for what it is: requests by the user agents Cloudflare files under
    «AI Assistant», not the dashboard's «AI Answer retrievals», which the API
    does not give."""
    head = t("🤖 ИИ-ассистенты открывали твои страницы {n} {times}{change}").format(
        n=grouped(now.total), times=plural(now.total, "раз", "раза", "раз"),
        change=_pct(now.total, before.total if before else None),
    )
    parts = [_plain(now.top())] if now.by else []
    if now.where:
        parts.append(t("чаще всего — {host}").format(host=now.top(1, "where")[0][0]))
    note = t("подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели")
    return head + "".join(f" · {p}" for p in parts) + f"\n   {note}"



async def followers_line(db: Database, config: Config, today: date) -> str:
    now_total, before_total = 0, 0
    for platform in platforms.enabled(config):
        latest = await db.get_latest(platform.id)
        if latest is None:
            continue
        before = await db.get_on_or_before(platform.id, today - timedelta(days=7), 3)
        now_total += latest["count"]
        before_total += before["count"] if before else latest["count"]
    if not now_total:
        return ""
    delta = now_total - before_total
    return t("👥 Подписчики: {total}, {delta} за неделю").format(
        total=grouped(now_total), delta=f"{'+' if delta >= 0 else '−'}{grouped(abs(delta))}")


def reason(code: str, seen: str = "") -> str:
    """Why a source did not answer, in the chat language. seen — for
    'no_sites', the account to add (a service account's e-mail)."""
    from bot import watchdog

    reasons = {
        "key": t("это не тот ключ или он не читается"),
        "no_sites": t("у ключа нет доступа ни к одному сайту"),
        "no_words": t("не заданы брендовые слова"),
        "not_available": t("на этом тарифе API этих данных не отдаёт"),
        "token": t("токен не принимается — истёк или отозван, выпусти новый"),
        "yandex_rights": t("у токена нет права на запросы — в приложении на oauth.yandex.ru нужны "
                           "webmaster:hostinfo и webmaster:verify, потом выпусти токен заново"),
    }
    if code == "no_sites" and seen:
        return t("у ключа нет доступа ни к одному сайту — добавь {who} в пользователи ресурса").format(who=seen)
    return reasons.get(code) or watchdog.reason(code)


def failure_line(label: str, code: str) -> str:
    return t("⚠️ {source}: не смог получить данные — {reason}").format(source=t(label), reason=reason(code))


async def build(db: Database, config: Config, session: aiohttp.ClientSession, today: date | None = None,
                ) -> tuple[str, dict]:
    """The report's text ('' when there is nothing to say) and what to keep
    for the next one."""
    today = today or utcnow().date()
    brand = await words(db)
    windows: dict[str, tuple[date, date]] = {}
    lines: list[str] = []
    totals: dict[str, int] = {}
    previous: dict[str, int] = {}
    failed: dict[str, str] = {}
    said = False
    zero: list[str] = []
    for source in SOURCES:
        if not await monitors.is_on(db, config, source.monitor):
            continue
        secret = await db.get_setting(monitors.BY_ID[source.monitor].secret) or ""
        start, end, prev_start, prev_end = window(today, source.lag)
        windows[source.monitor] = (start, end)
        try:
            if source.needs_words and not brand:
                raise Failure("no_words")
            now = await source.module.week(session, secret, brand, start, end)
            try:
                before = await source.module.week(session, secret, brand, prev_start, prev_end)
            except Failure:
                before = None     # the previous week out of reach (a short retention): no change said
        except Failure as e:
            failed[source.monitor] = e.code
            lines.append(failure_line(source.label, e.code))
            said = True
            continue
        except (aiohttp.ClientError, TimeoutError) as e:
            failed[source.monitor] = "timeout" if isinstance(e, TimeoutError) else "connect"
            lines.append(failure_line(source.label, failed[source.monitor]))
            said = True
            continue
        totals[source.monitor] = now.total
        if before is not None:
            previous[source.monitor] = before.total
        if not now.total:
            zero.append(t(source.label))
            continue
        said = True
        lines.append(ai_line(now, before) if source.monitor == "rep_ai" else search_line(source.label, now, before))
    if said and zero:
        # A zero is said once the report says anything: until 1.23.0 «Поиски — за …» stood over nothing.
        lines.append(t("🔍 {sources}: 0 показов по брендовым запросам").format(sources=", ".join(zero)))
    keep = {LAST_KEY: json.dumps({
        "windows": {m: [a.isoformat(), b.isoformat()] for m, (a, b) in windows.items()},
        "totals": totals, "before": previous, "failed": failed})}
    if not said:
        return "", keep
    followers = await followers_line(db, config, today)
    # Plain text like every proactive message: a tag here reached the chat as
    # «<b>…</b>» in the first live report. Each source's week is said: the
    # search engines' ends three days earlier than Cloudflare's.
    ai = windows.get("rep_ai")
    searches = next((w for m, w in windows.items() if m != "rep_ai"), None)
    head = t("🔎 Репутация за неделю · {period}").format(period=period(*(ai or searches)))
    note = [t("Поиски — за {period}: поисковики отдают данные с задержкой в {n} дня").format(
        period=period(*searches), n=LAG_DAYS)] if ai and searches and searches != ai else []
    return "\n".join([head, "", *lines, *note, *([followers] if followers else [])]), keep


async def _fetch(db: Database, config: Config, session: aiohttp.ClientSession | None,
                 today: date | None, at: datetime | None = None) -> str:
    """Ask the sources, keep the numbers (LAST_KEY) and when (SENT_KEY); the report's text."""
    own = session is None
    session = session or aiohttp.ClientSession()
    try:
        text, keep = await build(db, config, session, today)
    finally:
        if own:
            await session.close()
    await db.set_setting(SENT_KEY, (at or utcnow()).isoformat())
    for key, value in keep.items():
        await db.set_setting(key, value)
    return text


async def send(bot: Bot, config: Config, db: Database, session: aiohttp.ClientSession | None = None,
               asked: bool = False) -> bool:
    """«📨 Отчёт сейчас» on 🔎 Репутация: the detailed report — the queries,
    the assistants, the site — now; True when one went out. An answer to a
    press, so it comes even during /mute."""
    text = await _fetch(db, config, session, await _local_today(db, config))
    if not text:
        logger.info("Reputation report: nothing to say this week")
        return False
    return await notifier.send(bot, config, db, text, Priority.DIGEST, actions=(callbacks.REPUTATION,), asked=asked)


async def _local_today(db: Database, config: Config) -> date:
    return utcnow().astimezone(await notifier.owner_tz(db, config)).date()


async def refresh(config: Config, db: Database, session: aiohttp.ClientSession | None = None,
                  now: datetime | None = None) -> bool:
    """Before the weekly report, on its days: the sources asked again, once a
    day at most, so the report's «🔎 Репутация» is of its own week. Nothing is
    sent — the numbers are the report's (summary.py); the detailed report is
    «📨 Отчёт сейчас». True when the sources were asked."""
    if not any([await monitors.is_on(db, config, s.monitor) for s in SOURCES]):
        return False
    tz = await notifier.owner_tz(db, config)
    now = now or utcnow()
    today = now.astimezone(tz).date()
    last = await db.get_setting(SENT_KEY)
    try:
        if last and parse_utc(last).astimezone(tz).date() == today:
            return False
    except ValueError:
        pass
    await _fetch(db, config, session, today, now)
    return True


# Said once ever, while no source is connected: without a key the report is
# never seen, so it is offered once like the watchdog (BOT_PRINCIPLES §5, «ещё
# два шага»). The facts are docs/connect/reputation.md's.
OFFER = (
    "🔎 Есть ещё репутация, и она пока не подключена. Раз в неделю в «🧾 Итоги недели»: "
    "сколько раз тебя и твои продукты искали в Google и Яндексе и сколько раз ChatGPT, Perplexity и другие "
    "ИИ-ассистенты открывали твои страницы. Нужен свой сайт в Google Search Console, Яндекс.Вебмастере "
    "или Cloudflare: брендовые слова и ключ доступа к источнику, 5–10 минут на источник — кнопка ниже. "
    "Сайта нет — пропусти, больше не напомню."
)


async def offer_once(bot: Bot, config: Config, db: Database, now: datetime | None = None) -> bool:
    """From the daily job: the report, once ever, a week after the first
    collection, unless a source is connected — then it is never offered, even
    after its key is removed. The mark is set only once the message went out
    (BOT_PRINCIPLES §4); True when it did."""
    if await db.get_setting(OFFERED_KEY) == "1":
        return False
    if any([await monitors.is_connected(db, s.monitor) for s in SOURCES]):
        await db.set_setting(OFFERED_KEY, "1")
        return False
    first = await db.first_collected_at()
    if first is None or (now or utcnow()) - first < OFFER_AFTER:
        return False
    if await notifier.send(bot, config, db, t(OFFER), Priority.DIGEST, actions=(callbacks.REPUTATION,)):
        await db.set_setting(OFFERED_KEY, "1")
        return True
    return False



async def last(db: Database) -> dict | None:
    """The last report's numbers (LAST_KEY), None before the first one."""
    try:
        data = json.loads(await db.get_setting(LAST_KEY) or "null")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@dataclass(frozen=True)
class Figure:
    """One number of the last report: the AI assistants, or the brand searches."""

    name: str      # in the chat language: «ИИ-ассистенты», «поиски по бренду»
    search: bool   # a search engine's: its week ends LAG_DAYS ago
    total: int
    change: str    # « (+12%)» against the week before, or ''
    start: date
    end: date


def _window(data: dict, monitor: str) -> tuple[date, date] | None:
    """A source's week in the stored report; a report of 1.21 kept one for all."""
    pair = (data.get("windows") or {}).get(monitor) or [data.get("start"), data.get("end")]
    try:
        return date.fromisoformat(pair[0]), date.fromisoformat(pair[1])
    except (TypeError, ValueError, IndexError):
        return None


async def figures(db: Database, config: Config) -> list[Figure]:
    """The last report's numbers while a source is on, each with its week and
    its change against the week before when it was kept; [] before the first
    report. Nothing is asked of the sources again."""
    if not any([await monitors.is_on(db, config, s.monitor) for s in SOURCES]):
        return []
    data = await last(db) or {}
    totals = data.get("totals") or {}
    before = data.get("before") or {}
    found = []
    if "rep_ai" in totals and (week := _window(data, "rep_ai")):
        found.append(Figure(t("ИИ-ассистенты"), False, totals["rep_ai"], _pct(totals["rep_ai"], before.get("rep_ai")),
                            *week))
    searches = [m for m in ("rep_google", "rep_yandex") if m in totals]
    if searches and (week := _window(data, searches[0])):
        now = sum(totals[m] for m in searches)
        was = sum(before[m] for m in searches) if all(m in before for m in searches) else None
        found.append(Figure(t("поиски по бренду"), True, now, _pct(now, was), *week))
    return found


async def line(db: Database, config: Config) -> str | None:
    """«🔎 Репутация 24–30 ноя: ИИ-ассистенты — 223 (+12%) · поиски по бренду — 0»:
    the home screen's line; None before the first report."""
    found = await figures(db, config)
    if not found:
        return None
    parts = " · ".join(f"{f.name} — {grouped(f.total)}{f.change}" for f in found)
    return t("🔎 Репутация {period}: {parts}").format(period=period(found[0].start, found[0].end), parts=parts)


async def forget_failure(db: Database, monitor_id: str) -> None:
    """A source's key was sent again and passed its check: its failure in the
    last report no longer stands (the home screen stops showing it)."""
    data = await last(db)
    if data and monitor_id in (data.get("failed") or {}):
        data["failed"].pop(monitor_id)
        await db.set_setting(LAST_KEY, json.dumps(data))
