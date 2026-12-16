"""Reputation: how the owner and their products are found.

Metrics, not incidents (BOT_PRINCIPLES, «Кто за что отвечает»). Once a week,
on the report days, the connected sources are asked (refresh) and their
numbers become the «🔎 Репутация» of «🧾 Итоги недели» (bot/summary.py) —
one weekly report, not a message of its own beside it. The details stay on
the 🔎 Репутация screen (bot/ui.py, details()), which the home screen and
the weekly report open; «🔄 Обновить цифры» there asks the sources again:

    🔍 Google: 120 показов, 8 кликов по брендовым запросам (+30%) · «good pass» 40, «foundyou» 30
    🔍 Яндекс: 15 показов, 2 клика · «foundyou» 10
    🤖 ИИ-ассистенты открывали страницы 343 раза (+351%) · ChatGPT-User 200, Perplexity-User 100
       подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели
    Поиски — за 21–27 ноя: поисковики отдают данные с задержкой в 3 дня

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
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import ModuleType

import aiohttp
from telegram import Bot

from bot import callbacks, monitors, notifier
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import plural, t
from bot.notifier import Priority
from bot.reporter import _fmt as grouped
from bot.reporter import period
from bot.reputation import cloudflare, google, yandex
from bot.reputation.base import Failure, Week

WORDS_KEY = "rep_brand_words"
SENT_KEY = "rep_sent_at"
OFFERED_KEY = "rep_offered"  # the report was offered once (offer_once)
# The last numbers, for the home screen (bot/attention.py, bot/ui.py),
# «🧾 Итоги недели» (bot/summary.py) and the 🔎 Репутация screen:
# {"windows": {monitor: [start, end]} — each source's week (1.21 kept one
# "start"/"end" for all) —, "totals": {monitor: n}, "before": {monitor: n} —
# the week before, when the source still had it —, "failed": {monitor: code},
# "details": {monitor: {"clicks": n, "by": [[name, n], …], "where": [[host, n]]}}
# — what the total is made of, since 1.32.0}. Codes, names and numbers, never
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


def _quoted(pairs: list[tuple[str, int]]) -> str:
    return ", ".join(f"«{name}» {grouped(count)}" for name, count in pairs)


def _plain(pairs: list[tuple[str, int]]) -> str:
    return ", ".join(f"{name} {grouped(count)}" for name, count in pairs)


def search_line(label: str, now: Week, before: Week | None, clicks: bool = True) -> str:
    """clicks=False — a record kept before 1.32.0, which has no clicks to say."""
    shows = dict(source=t(label), shows=grouped(now.total),
                 shows_word=plural(now.total, "показ", "показа", "показов"),
                 change=compared(now.total, before.total if before else None))
    if clicks:
        head = t("🔍 {source}: {shows} {shows_word}, {clicks} {clicks_word} по брендовым запросам{change}").format(
            clicks=grouped(now.clicks), clicks_word=plural(now.clicks, "клик", "клика", "кликов"), **shows)
    else:
        head = t("🔍 {source}: {shows} {shows_word} по брендовым запросам{change}").format(**shows)
    return head + (f" · {_quoted(now.top())}" if now.by else "")


def ai_line(now: Week, before: Week | None) -> str:
    """Said for what it is: requests by the user agents Cloudflare files under
    «AI Assistant», not the dashboard's «AI Answer retrievals», which the API
    does not give."""
    head = t("🤖 ИИ-ассистенты открывали твои страницы {n} {times}{change}").format(
        n=grouped(now.total), times=plural(now.total, "раз", "раза", "раз"),
        change=compared(now.total, before.total if before else None),
    )
    parts = [_plain(now.top())] if now.by else []
    if now.where:
        parts.append(t("чаще всего — {host}").format(host=now.top(1, "where")[0][0]))
    note = t("подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели")
    return head + "".join(f" · {p}" for p in parts) + f"\n   {note}"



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


async def build(db: Database, config: Config, session: aiohttp.ClientSession, today: date | None = None) -> dict:
    """Ask every source that is on: the record kept as LAST_KEY, which
    details() and figures() read."""
    today = today or utcnow().date()
    brand = await words(db)
    windows: dict[str, list[str]] = {}
    totals: dict[str, int] = {}
    previous: dict[str, int] = {}
    failed: dict[str, str] = {}
    details: dict[str, dict] = {}
    for source in SOURCES:
        if not await monitors.is_on(db, config, source.monitor):
            continue
        secret = await db.get_setting(monitors.BY_ID[source.monitor].secret) or ""
        start, end, prev_start, prev_end = window(today, source.lag)
        windows[source.monitor] = [start.isoformat(), end.isoformat()]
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
            continue
        except (aiohttp.ClientError, TimeoutError) as e:
            failed[source.monitor] = "timeout" if isinstance(e, TimeoutError) else "connect"
            continue
        totals[source.monitor] = now.total
        if before is not None:
            previous[source.monitor] = before.total
        details[source.monitor] = {"clicks": now.clicks, "by": now.top(), "where": now.top(1, "where")}
    return {"windows": windows, "totals": totals, "before": previous, "failed": failed, "details": details}


def details(data: dict, shown: set[str]) -> list[str]:
    """The last report in detail, a line a source, for the 🔎 Репутация
    screen: what each source found, why one did not answer, and whose week
    is late. shown — the sources on now; [] when none of them has a line."""
    lines: list[str] = []
    zero: list[str] = []
    stored = data.get("details") or {}
    totals = data.get("totals") or {}
    before = data.get("before") or {}
    for source in SOURCES:
        m = source.monitor
        if m not in shown:
            continue
        if m in (data.get("failed") or {}):
            lines.append(failure_line(source.label, data["failed"][m]))
            continue
        if m not in totals:
            continue
        if not totals[m]:
            zero.append(t(source.label))
            continue
        kept = stored.get(m) or {}
        now = Week(total=totals[m], clicks=kept.get("clicks", 0),
                   by=dict(kept.get("by") or []), where=dict(kept.get("where") or []))
        was = Week(total=before[m]) if m in before else None
        lines.append(ai_line(now, was) if m == "rep_ai" else search_line(source.label, now, was, "clicks" in kept))
    if zero and lines:
        # A zero is said once the report says anything: until 1.23.0 «Поиски — за …» stood over nothing.
        lines.append(t("🔍 {sources}: 0 показов по брендовым запросам").format(sources=", ".join(zero)))
    if not lines:
        return []
    # Whose week is late is said only over a search engine's numbers, not over its failure.
    ai = _window(data, "rep_ai") if "rep_ai" in shown else None
    searches = next((w for m in ("rep_google", "rep_yandex") if m in shown and m in totals and (w := _window(data, m))),
                    None)
    if ai and searches and searches != ai:
        lines.append(t("Поиски — за {period}: поисковики отдают данные с задержкой в {n} дня").format(
            period=period(*searches), n=LAG_DAYS))
    return lines


def week_of(data: dict, shown: set[str]) -> str:
    """«24–30 ноя»: the report's week, as the screen's title says it —
    Cloudflare's when it is on (the weekly report's), else the search engines'."""
    for m in ("rep_ai", "rep_google", "rep_yandex"):
        if m in shown and (w := _window(data, m)):
            return period(*w)
    return ""


async def update(db: Database, config: Config, session: aiohttp.ClientSession | None = None,
                 today: date | None = None, at: datetime | None = None) -> None:
    """Ask the sources, keep the numbers (LAST_KEY) and when (SENT_KEY):
    «🔄 Обновить цифры» on 🔎 Репутация, and refresh() on the report days."""
    own = session is None
    session = session or aiohttp.ClientSession()
    try:
        data = await build(db, config, session, today or await _local_today(db, config))
    finally:
        if own:
            await session.close()
    await db.set_setting(SENT_KEY, (at or utcnow()).isoformat())
    await db.set_setting(LAST_KEY, json.dumps(data))


async def _local_today(db: Database, config: Config) -> date:
    return utcnow().astimezone(await notifier.owner_tz(db, config)).date()


async def refresh(config: Config, db: Database, session: aiohttp.ClientSession | None = None,
                  now: datetime | None = None) -> bool:
    """Before the weekly report, on its days: the sources asked again, once a
    day at most, so the report's «🔎 Репутация» is of its own week. Nothing is
    sent — the numbers are the report's (summary.py) and the 🔎 Репутация
    screen's. True when the sources were asked."""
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
    await update(db, config, session, today, now)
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

    search: bool          # a search engine's: its week ends LAG_DAYS ago
    total: int
    before: int | None    # the week before's, when it was kept
    start: date
    end: date
    engines: tuple[str, ...] = ()   # a search figure's: «в Google», «в Яндексе»

    @property
    def sentence(self) -> str:
        """What the number means, in words: «🤖 ИИ-ассистенты открывали твои
        страницы 52 раза — в 5 раз реже, чем неделей раньше (254)». Until
        1.35.0 it was «ИИ-ассистенты — 52 (−79%)», a form label and a bare
        percent the owner could not read."""
        times = plural(self.total, "раз", "раза", "раз")
        if self.search:
            where = t(" и ").join(t(e) for e in self.engines) or t("в поиске")
            text = t("🔍 По имени и продуктам тебя искали {where} {n} {times}").format(
                where=where, n=grouped(self.total), times=times)
        else:
            text = t("🤖 ИИ-ассистенты открывали твои страницы {n} {times}").format(n=grouped(self.total), times=times)
        return text + compared(self.total, self.before)


def compared(now: int, before: int | None) -> str:
    """« — в 5 раз реже, чем неделей раньше (254)» when the week before
    differs at least twofold, else « — неделей раньше было 40»; '' without
    the week before. A ratio, not a percent: «−79%» said nothing."""
    if not before:
        return ""
    if now == before:
        return t(" — столько же, сколько неделей раньше")
    ratio = max(now, before) / max(min(now, before), 1)
    if now and ratio >= 2:
        k = round(ratio)
        template = t(" — в {k} {times} чаще, чем неделей раньше ({before})") if now > before \
            else t(" — в {k} {times} реже, чем неделей раньше ({before})")
        return template.format(k=k, times=plural(k, "раз", "раза", "раз"), before=grouped(before))
    return t(" — неделей раньше было {before}").format(before=grouped(before))


def _window(data: dict, monitor: str) -> tuple[date, date] | None:
    """A source's week in the stored report; a report of 1.21 kept one for all."""
    pair = (data.get("windows") or {}).get(monitor) or [data.get("start"), data.get("end")]
    try:
        return date.fromisoformat(pair[0]), date.fromisoformat(pair[1])
    except (TypeError, ValueError, IndexError):
        return None


_ENGINES = {"rep_google": "в Google", "rep_yandex": "в Яндексе"}


async def figures(db: Database, config: Config) -> list[Figure]:
    """The last report's numbers that are not zero while a source is on —
    a zero every week says nothing; the home screen and «🧾 Итоги недели»
    both leave it out. Each with its week and the week before's number when
    it was kept; [] before the first report. Nothing is asked of the sources again."""
    if not any([await monitors.is_on(db, config, s.monitor) for s in SOURCES]):
        return []
    data = await last(db) or {}
    totals = data.get("totals") or {}
    before = data.get("before") or {}
    found = []
    if totals.get("rep_ai") and (week := _window(data, "rep_ai")):
        found.append(Figure(False, totals["rep_ai"], before.get("rep_ai"), *week))
    searches = [m for m in ("rep_google", "rep_yandex") if m in totals]
    now = sum(totals[m] for m in searches)
    if now and (week := _window(data, searches[0])):
        was = sum(before[m] for m in searches) if all(m in before for m in searches) else None
        found.append(Figure(True, now, was, *week, engines=tuple(_ENGINES[m] for m in searches)))
    return found


async def lines(db: Database, config: Config) -> list[str]:
    """The home screen's reputation, a sentence a number (Figure.sentence);
    [] before the first report or when every number is zero."""
    return [figure.sentence for figure in await figures(db, config)]


async def forget_failure(db: Database, monitor_id: str) -> None:
    """A source's key was sent again and passed its check: its failure in the
    last report no longer stands (the home screen stops showing it)."""
    data = await last(db)
    if data and monitor_id in (data.get("failed") or {}):
        data["failed"].pop(monitor_id)
        await db.set_setting(LAST_KEY, json.dumps(data))
