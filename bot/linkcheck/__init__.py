"""🔗 Проверка ссылок: the owner sends the bot a link — or forwards a message
with one — and learns whether it is safe to open (owner, 2026-12-01).

The bot never opens the link (address.py says why). It reads the address
itself — a site dressed up as a known brand, letters of two alphabets, a
fresh domain — and asks the databases the owner connected (sources.py),
each with the owner's own key. The answer never says «safe»: a database
only knows what was reported, and a new phishing page reaches it hours
later; Google's terms also ask for that hedge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import aiohttp

from bot.db import Database, utcnow
from bot.i18n import plural, t
from bot.linkcheck import sources
from bot.linkcheck.address import Address, Signal, parse, signals
from bot.monitors import defang

MAX_LINKS = 3
# The owner's keys, one setting each; secrets (bot/db.py).
KEYS = {
    "google": "lc_google_key",
    "yandex": "lc_yandex_key",
    "urlhaus": "lc_urlhaus_key",
    "virustotal": "lc_virustotal_key",
}
LABELS = {
    "google": "Google Safe Browsing",
    "yandex": "Яндекс Safe Browsing",
    "urlhaus": "URLhaus",
    "virustotal": "VirusTotal",
    "rdap": "возраст домена",
}
NEW_DOMAIN_DAYS = 30
REASONS = {
    "key": "ключ не подходит",
    "key_invalid": "Google не знает такого ключа — он скопирован не целиком, или новый ключ ещё не включился "
                   "(это до 5 минут)",
    "key_blocked": "ключу запрещён Safe Browsing API — разреши его в «API restrictions» ключа",
    "key_restricted": "у ключа ограничение по сайтам, IP или приложениям — для бота в «Application restrictions» "
                      "нужно «None»",
    "key_expired": "срок ключа истёк",
    "disabled": "в проекте Google не включён Safe Browsing API",
    "limit": "лимит запросов",
    "connect": "не отвечает",
    "format": "ответ не прочитался",
    "http": "ответил ошибкой",
}


def reason(code: str) -> str:
    return t(REASONS.get(code.split(":")[0], REASONS["http"]))


@dataclass
class Report:
    address: Address
    signals: list[Signal]
    answers: list[sources.Answer]
    level: str            # "red", "orange", "ok"; "hidden" (a shortener), "address" (no database answered), "info"
    age_days: int | None


async def keys(db: Database) -> dict[str, str]:
    found = {}
    for source, setting in KEYS.items():
        value = await db.get_setting(setting)
        if value:
            found[source] = value
    return found


def _age(answers: list[sources.Answer], now: datetime) -> int | None:
    for name in ("rdap", "virustotal"):
        for answer in answers:
            created = answer.detail.get("created") if answer.source == name else None
            if created is not None:
                return max((now - created).days, 0)
    return None


async def check(db: Database, address: Address, shown: str | None = None,
                session: aiohttp.ClientSession | None = None) -> Report:
    found = signals(address, shown)
    answers: list[sources.Answer] = []
    if address.web:
        if session is None:
            async with aiohttp.ClientSession() as own:
                answers = await sources.ask_all(own, await keys(db), address)
        else:
            answers = await sources.ask_all(session, await keys(db), address)
    age = _age(answers, utcnow())
    if age is not None and age < NEW_DOMAIN_DAYS:
        found.append(Signal("orange", "new_domain", (("days", str(age)),)))
    levels = {s.level for s in found}
    states = {a.state for a in answers}
    if "red" in levels or "listed" in states:
        level = "red"
    elif "orange" in levels or "suspicious" in states:
        level = "orange"
    elif not address.web:
        level = "info"
    elif any(s.kind == "shortener" for s in found):
        level = "hidden"
    elif not any(a.source != "rdap" and a.state in ("clean", "listed", "suspicious") for a in answers):
        level = "address"
    else:
        level = "ok"
    return Report(address, found, answers, level, age)


# --- the answer in the chat -----------------------------------------------------------------

_THREAT_WORDS = {
    "phishing": "подозревается фишинг — страница выдаёт себя за другую, чтобы выманить пароль или деньги",
    "malware": "подозревается вредоносная программа",
    "unwanted": "подозреваются нежелательные программы",
    "harmful_app": "подозревается опасное приложение",
}


def _years(days: int) -> str:
    if days >= 365:
        n = days // 365
        return t("{n} {unit}").format(n=n, unit=plural(n, "год", "года", "лет"))
    if days >= 60:
        n = days // 30
        return t("{n} {unit}").format(n=n, unit=plural(n, "месяц", "месяца", "месяцев"))
    return t("{n} {unit}").format(n=days, unit=plural(days, "день", "дня", "дней"))


def _host(host: str) -> str:
    """A host shown, not linked: Telegram links every bare domain, Cyrillic ones too."""
    return host.replace(".", "[.]")


def _signal_line(signal: Signal, address: Address) -> str:
    host = _host(address.unicode_host)
    kind = signal.kind
    if kind == "code":
        return t("• Это не адрес сайта, а код ({scheme}:) — он выполнится, если нажать.").format(
            scheme=signal.arg("scheme"))
    if kind == "text_mismatch":
        return t("• Текст ссылки — {shown}, а ведёт она на {host}.").format(
            shown=_host(signal.arg("shown")), host=host)
    if kind == "userinfo":
        return t("• Перед «@» стоит «{userinfo}» — это для вида: откроется {host}.").format(
            userinfo=defang(signal.arg("userinfo")), host=host)
    if kind == "ip":
        return t("• Вместо имени сайта — IP-адрес: у настоящих сервисов так не бывает.")
    if kind == "mixed":
        return t("• В имени смешаны буквы разных алфавитов: «{label}» — так подделывают адреса.").format(
            label=signal.arg("label"))
    if kind == "lookalike":
        return t("• Адрес выдаёт себя за {brand}, но это другой сайт. Настоящий — {official}.").format(
            brand=t(signal.arg("brand")), official=_host(signal.arg("official")))
    if kind == "new_domain":
        return t("• Домен зарегистрирован {age} назад — у фишинга почти всегда свежие домены.").format(
            age=_years(int(signal.arg("days"))))
    if kind == "shortener":
        return t("ℹ️ Это сокращённая ссылка: настоящий адрес скрыт, а я её не открываю — базы проверили "
                 "только сам сокращатель.")
    if kind == "free_hosting":
        return t("ℹ️ Страница на бесплатном хостинге: такую может сделать кто угодно за минуту — "
                 "доверяй ей не больше, чем тому, кто прислал.")
    if kind == "http":
        return t("ℹ️ Без шифрования (http): что там вводишь, видно по дороге — не вводи пароли и коды.")
    if kind == "not_web":
        return t("ℹ️ Это не ссылка на сайт ({scheme}:) — базы опасных сайтов её не знают.").format(
            scheme=signal.arg("scheme"))
    return ""


def _answer_line(answer: sources.Answer) -> str:
    label = t(LABELS[answer.source])
    if answer.source in ("google", "yandex") and answer.state == "listed":
        words = "; ".join(t(_THREAT_WORDS.get(x, _THREAT_WORDS["phishing"])) for x in answer.threats)
        return f"• {label}: {words}."
    if answer.source == "urlhaus":
        if answer.state == "listed" and "malware" in answer.threats:
            return t("• URLhaus: по этой ссылке раздают вредоносные программы.")
        if answer.state == "listed":
            return t("• URLhaus: Spamhaus считает домен фишинговым или спамерским.")
        if answer.state == "suspicious":
            online = int(answer.detail.get("online") or 0)
            if online:
                return t("• URLhaus: с этого сайта сейчас раздают вредоносные программы ({n}).").format(n=online)
            return t("• URLhaus: Spamhaus отмечает, что сайт взломан или им злоупотребляют.")
    if answer.source == "virustotal" and answer.state in ("listed", "suspicious"):
        flagged = answer.detail.get("malicious", 0) or answer.detail.get("suspicious", 0)
        return t("• VirusTotal: {m} из {total} антивирусов считают сайт опасным.").format(
            m=flagged, total=answer.detail.get("total", 0))
    return ""


def render(report: Report) -> str:
    address = report.address
    head = {
        "red": t("🔴 Опасная ссылка — не открывай"),
        "orange": t("🟠 Подозрительная ссылка — лучше не открывать"),
        "info": t("ℹ️ Это не ссылка на сайт"),
        "hidden": t("ℹ️ Куда ведёт ссылка, не видно — она сокращённая"),
        "address": t("ℹ️ В самом адресе ничего подозрительного"),
        "ok": t("✅ В базах опасных сайтов не найдено"),
    }[report.level]
    lines = [head]
    if address.web:
        site = _host(address.unicode_host)
        if address.unicode_host != address.host:
            site += f" ({_host(address.host)})"
        if report.age_days is not None and report.level in ("ok", "address"):
            site += " · " + t("домену {age}").format(age=_years(report.age_days))
        lines.append(t("Сайт: {site}").format(site=site))
    lines += [line for line in (_answer_line(a) for a in report.answers) if line]
    lines += [line for line in (_signal_line(s, address) for s in report.signals if s.level != "info") if line]
    notes = [line for line in (_signal_line(s, address) for s in report.signals
                               if s.level == "info" and not (s.kind == "shortener" and report.level == "hidden"))
             if line]
    if report.level == "red":
        lines += ["", t("Не открывай и ничего там не вводи. Если уже вводил пароль или код — смени пароль на "
                        "настоящем сайте и везде, где он повторялся, и проверь, включена ли 2FA.")]
    elif report.level == "orange":
        lines += ["", t("Если нужно на этот сервис — набери его адрес сам, не по ссылке. Если уже вводил там "
                        "пароль — смени его.")]
    elif report.level == "hidden":
        lines += ["", t("Попроси у того, кто прислал, полную ссылку — и пришли её мне.")]
    elif report.level in ("ok", "address"):
        lines += ["", t("Это не гарантия: новые фишинговые страницы попадают в базы через часы. Если ссылка "
                        "просит войти, ввести код или оплатить — открой сайт сам, набрав адрес.")]
    if notes and report.level != "info":
        lines += [""] + notes
    return "\n".join(lines + _footer(report))


def _footer(report: Report) -> list[str]:
    if not report.address.web:
        return []
    asked = [a for a in report.answers if a.source != "rdap" and a.state != "skipped"]
    failed = [a for a in asked if a.state == "failed"]
    answered = [a for a in asked if a.state != "failed"]
    lines = [""]
    if answered:
        names = [t("Проверено Яндексом") if a.source == "yandex" else t(LABELS[a.source]) for a in answered]
        lines.append(t("Базы: {names}.").format(names=", ".join(names)))
    if failed:
        lines.append(t("⚠️ Не ответили: {names}.").format(
            names=", ".join(f"{t(LABELS[a.source])} ({reason(a.error)})" for a in failed)))
    if not asked:
        lines.append(t("Баз не подключено — проверил только сам адрес. Подключить: 🛡 Безопасность → "
                       "🔗 Проверка ссылок."))
    if any(a.source == "google" and a.state == "listed" for a in answered):
        lines.append(t("Данные Google Safe Browsing: Google не гарантирует их полноту и точность."))
    lines.append(t("Саму ссылку я не открывал."))
    return lines


def links_of(message) -> list[tuple[str, str | None]]:
    """(link, the text it wore) of a Telegram message: its links and text
    links, in the text and the caption, and the URL buttons under it — a
    forwarded scam often hides its link in a button. At most MAX_LINKS."""
    found: list[tuple[str, str | None]] = []
    for name in ("parse_entities", "parse_caption_entities"):
        parse_entities = getattr(message, name, None)
        if parse_entities is None:
            continue
        for entity, text in parse_entities(["url", "text_link"]).items():
            found.append((entity.url, text) if entity.type == "text_link" else (text, None))
    markup = getattr(message, "reply_markup", None)
    for row in getattr(markup, "inline_keyboard", None) or ():
        for button in row:
            if getattr(button, "url", None):
                found.append((button.url, button.text))
    seen: dict[str, str | None] = {}
    for url, shown in found:
        seen.setdefault(url, shown)
    return list(seen.items())[:MAX_LINKS]


async def check_links(db: Database, links: list[tuple[str, str | None]]) -> list[str]:
    """The answer for each link; one that is not a link at all is skipped."""
    out = []
    async with aiohttp.ClientSession() as session:
        for url, shown in links[:MAX_LINKS]:
            try:
                address = parse(url)
            except ValueError:
                address = None
            if address is not None:
                out.append(render(await check(db, address, shown, session)))
    return out
