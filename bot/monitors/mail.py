"""Security emails: new sign-ins, password, email, phone and 2FA changes, new
keys and tokens, login codes.

The user forwards the security notifications of their accounts (a mail
filter on the sender) to the mail-worker address; the worker keeps them
until the bot fetches and acknowledges them. Classification lives here:
the worker only stores sender, subject and the start of the text.

The accounts are the social networks, GitHub and the infrastructure that holds the products and
the domain — Railway, Proton, Microsoft (Bing), Yandex.
Cloudflare is not here on purpose: TofsDevOps reads its audit log through
the API and tells new logins and new API tokens itself; a second alert from
its mail would say everything twice (BOT_PRINCIPLES, «Кто за что отвечает»). Every sender and every phrase below was taken from a real
mail or the service's own documentation, never guessed: a rule that matches
nothing is silence that looks like safety.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

import aiohttp
from telegram import Bot

from bot import hijack, humanize, notifier
from bot.callbacks import SECURITY
from bot.config import Config
from bot.db import Database, parse_utc, utcnow
from bot.i18n import t
from bot.monitors import defang, level_icon
from bot.notifier import Priority

logger = logging.getLogger(__name__)

# 288 polls a day: each is a KV list, and Cloudflare's free plan allows 1,000 lists a day.
POLL_INTERVAL = timedelta(minutes=5)
# Consecutive failed polls before the worker is reported unreachable (~30 min).
UNREACHABLE_AFTER = 6
# When the worker last answered a poll: «🩺 Проверки» shows it.
POLLED_KEY = "mail_polled_at"
# How many events the worker hands out at once, the oldest first (mail-worker/src/index.js, BATCH).
WORKER_BATCH = 50
# restore_from excludes live %fail% settings, including the delivery state.
WORKER_ALERTED = "mail_fail_alerted"
SUBJECT_LEN = 150
ABOUT_LEN = 60
# The same mail this soon after is the same event: LinkedIn and Google send some notices
# twice within seconds, and one poll may split the pair. What the mail tells is compared
# (digest), not the alert's headline: two sign-ins share a headline.
TWIN_WINDOW = timedelta(minutes=10)
# Only the start of the body is searched: footers say "if this wasn't you,
# reset your password" under every kind of notice.
BODY_HEAD = 600

# Sender (a whole address, or a domain matched as a suffix) -> display name
# and the connector the account belongs to (None: an
# account without a connector). A whole address comes before its domain:
# Search Console and Bing Webmaster write from google.com and microsoft.com.
# Seen in real mail (2026-11-24): noreply@github.com,
# hello@notify.railway.app, no-reply@verify.proton.me, no-reply@mail.proton.me,
# account-security-noreply@accountprotection.microsoft.com, bingwb@microsoft.com,
# noreply@id.yandex.ru, sc-noreply@google.com. From the service's own pages:
# devnull@webmaster.yandex.ru (Yandex.Webmaster's notifications).
SENDERS: tuple[tuple[str, str, str | None], ...] = (
    ("sc-noreply@google.com", "Search Console", None),
    ("haveibeenpwned.com", "Have I Been Pwned", None),
    ("bingwb@microsoft.com", "Bing Webmaster", None),
    ("google.com", "Google", "youtube"),
    ("youtube.com", "YouTube", "youtube"),
    ("linkedin.com", "LinkedIn", "linkedin"),
    ("telegram.org", "Telegram", "telegram"),
    ("instagram.com", "Instagram", "instagram"),
    ("facebookmail.com", "Facebook", None),
    ("tiktok.com", "TikTok", None),
    ("x.com", "X", None),
    ("twitter.com", "X", None),
    ("github.com", "GitHub", "github"),
    ("railway.app", "Railway", None),
    ("proton.me", "Proton", None),
    ("microsoft.com", "Microsoft", None),
    ("webmaster.yandex.ru", "Yandex Webmaster", None),
    ("yandex.ru", "Yandex", None),
)

# A strong sign alone: «🔴 GitHub: пароль изменён — это ты?»; a hijack —
# two signs within bot/hijack.WINDOW — has the headline bot/hijack.py builds.
MAIL_ASK = "{icon} {network}: {title} — {ask}"
# A weak sign whose mail names the device or the app: «🟠 Google: новый вход в аккаунт — Mac OS».
MAIL_ABOUT = "{icon} {network}: {title} — {about}"

GMAIL_FORWARDING = "forwarding-noreply@google.com"
FORWARDING_HEAD = "📬 Gmail просит подтвердить пересылку писем на адрес бота."


@dataclass(frozen=True)
class Kind:
    id: str
    level: str   # "critical" — a hijack sign, rings; "warning" — waits for the digest
    title: str   # what happened, for the headline
    meaning: str
    cause: str   # what it usually is
    advice: str  # what to do
    words: tuple[str, ...]


# Have I Been Pwned's notification («Notify me»): 🟠, not a hijack — the
# leaked base is someone else's site; bot/monitors/leaks.py does the same by
# the paid API. Only from HIBP itself (kind_of; first in KINDS for
# the log and the 🧩 list, never matched there): «breach» is anyone's word, and
# its own name has «pwned». Its account mail, seen in the owner's mailbox
# (2026-12-01) — «Verify your email address for Have I Been Pwned API key
# management», «Your Have I Been Pwned subscription has been successfully
# purchased / has now expired» — is not a breach; it reaches the owner as ℹ️.
HIBP = "Have I Been Pwned"
HIBP_ACCOUNT = ("verify", "verification", "confirm", "subscription", "api key", "receipt", "invoice", "payment")
BREACH = Kind(
    "breach", "warning", "почта в утечке данных",
    "Have I Been Pwned нашёл твою почту в базе, слитой со взломанного сайта.",
    "старый аккаунт на чужом сайте; если в базе были пароли — утёк и пароль от него",
    "Смени пароль на том сайте и везде, где он повторялся; проверь сохранённые пароли в менеджере паролей.",
    ("pwned", "breach"),
)
KINDS: tuple[Kind, ...] = (
    BREACH,
    Kind(
        # Weak since 1.37.0: the password is still the owner's; with a second
        # sign of the account within hours it is a hijack (bot/hijack.py).
        "password_reset", "warning", "запрошен сброс пароля",
        "Кто-то попросил сбросить пароль аккаунта.",
        "ты сам; если нет — кто-то знает твою почту или логин и пробует войти",
        "Если сброс запросил кто-то другой — значит, пробуют войти. Пароль цел, проверь, что 2FA включена.",
        ("password reset", "reset your password", "сброс пароля", "восстановление пароля"),
    ),
    Kind(
        "password_changed", "critical", "пароль изменён",
        "Пароль аккаунта сменили.",
        "ты сам; если нет — аккаунт уже уводят",
        "Если это не ты — восстанавливай доступ немедленно и заверши все сеансы.",
        ("password changed", "password was changed", "password has been changed", "changed your password",
         "пароль изменен", "пароль был изменен", "изменили пароль",
         "изменение пароля",                                # Microsoft: «Изменение пароля учетной записи Майкрософт»
         "password has changed", "password was reset"),     # GitHub: «Your password has changed», «…was reset»
    ),
    Kind(
        "email_changed", "critical", "изменена почта аккаунта",
        "Сменили почту, на которую приходят входы и сброс пароля.",
        "ты сам; если нет — это главный шаг угона: дальше пароль сбросят на чужую почту",
        "Если это не ты — аккаунт уводят: восстанавливай доступ немедленно.",
        ("email address changed", "email was changed", "email address has been changed", "changed your email",
         "адрес электронной почты изменен", "изменен адрес электронной почты", "почта изменена",
         "email address was added"),                        # GitHub: «An email address was added to your account.»
    ),
    Kind(
        "phone_changed", "critical", "изменён телефон аккаунта",
        "Сменили номер телефона, на который приходят коды входа и восстановления.",
        "ты сам — новый номер; если нет — угонщик забирает восстановление себе",
        "Если это не ты — восстанавливай доступ немедленно: с чужим номером пароль сбросят без тебя.",
        # Yandex ID: «The phone number linked to your Yandex account has been changed».
        ("phone number linked", "phone number has been changed", "номер телефона изменен",
         "изменен номер телефона"),
    ),
    Kind(
        "2fa_changed", "critical", "изменена двухфакторная защита",
        "Двухфакторную защиту выключили или сменили.",
        "ты сам; если нет — угонщик убирает второй ключ",
        "Если это не ты — верни 2FA и смени пароль.",
        ("2-step verification", "two-step verification", "two-factor", "двухэтапн", "двухфакторн",
         "passkey",                                         # GitHub: «A passkey was removed from your account»
         "этапа аутентификации"),                           # Google: «В качестве этапа аутентификации добавлено…»
    ),
    Kind(
        "new_owner", "critical", "у сайта новый владелец в поиске",
        "У сайта появился ещё один подтверждённый владелец в панели поисковика: он может убрать страницы из "
        "поиска, поменять настройки и видеть статистику.",
        "ты сам — подтвердил сайт заново или другим способом, подключил сервис; если нет — у кого-то есть доступ "
        "к DNS или файлам сайта",
        "Если это не ты — удали чужого владельца в настройках ресурса (Search Console: Настройки → Пользователи "
        "и разрешения) и убери его код подтверждения — запись DNS или файл, иначе права вернутся.",
        # Search Console: «New owner for example.com», «У сайта example.com появился новый владелец», and the
        # message id WNC-627102 in the body of every language (support.google.com/webmasters/answer/140528).
        # Yandex.Webmaster names the notification «Делегирование прав на управление сайтом» (its help pages);
        # no sample of the mail itself yet. Bing Webmaster: no public sample — not matched.
        ("new owner for", "появился новый владелец", "wnc-627102", "делегирование прав"),
    ),
    Kind(
        "new_key", "critical", "добавлен ключ, токен или приложение",
        "В аккаунт добавили новый способ входить без пароля: токен, ключ, пароль приложения или стороннее "
        "приложение с доступом.",
        "ты сам — для бота, деплоя или нового сервиса; если нет — угонщик закрепляется: такой ключ переживёт "
        "смену пароля",
        "Если это не ты — отзови ключ или приложение в настройках безопасности аккаунта, потом смени пароль.",
        # GitHub: «A personal access token (classic) has been added to your account», «A third-party OAuth
        # application has been added…»; Yandex ID: «Вы создали пароль для приложения…», «Вы привязали аккаунт…».
        ("added to your account", "пароль для приложения", "привязали аккаунт"),
    ),
    Kind(
        # Not a hijack sign: almost every such mail is the owner on a new phone or
        # browser, and the mail cannot tell. 🟠, silent, like a login code.
        "new_login", "warning", "новый вход в аккаунт",
        "В аккаунт вошли с нового устройства или из нового места.",
        "ты сам — новый телефон, браузер или VPN",
        "Если это не ты — смени пароль и заверши чужие сеансы.",
        ("new sign-in", "new login", "signed in", "logged in", "new device", "sign-in attempt",
         "login attempt", "новый вход", "выполнен вход", "вход в аккаунт", "новое устройство",
         "попытка входа",
         "review this sign in",                             # GitHub: «Please review this sign in»
         "unusual sign-in", "действия при входе"),          # Microsoft: «Необычные действия при входе…»
    ),
    Kind(
        # Google: «У приложения "…" есть доступ к некоторым данным вашего аккаунта Google» under the subject
        # «Оповещение системы безопасности» (seen 2026-12): until 1.47.0 it came as «оповещение безопасности».
        "app_access", "warning", "приложению открыт доступ к данным",
        "Стороннее приложение получило доступ к части данных аккаунта.",
        "ты сам — подключил сервис или бота",
        "Если это не ты — отзови доступ в настройках аккаунта («Сторонние приложения и сервисы») и смени пароль.",
        ("есть доступ к некоторым данным",),
    ),
    Kind(
        "login_code", "warning", "пришёл код входа",
        "Сервис прислал код для входа.",
        "ты сам входишь; если нет — кто-то знает пароль и упёрся в код",
        "Если код запрашивал не ты — кто-то знает твой пароль: смени его.",
        ("verification code", "login code", "security code", "confirmation code", "one-time code",
         "instagram code", "код подтверждения", "код для входа", "код безопасности", "одноразовый код",
         "verify your device"),                             # GitHub: a sign-in from a new device, by code
    ),
    Kind(
        "security_alert", "warning", "оповещение безопасности",
        "Сервис заметил в аккаунте что-то необычное.",
        "новый вход, смена настроек или подозрительная активность",
        "Проверь недавнюю активность в аккаунте.",
        ("security alert", "suspicious", "unusual activity", "оповещение системы безопасности",
         "оповещение о безопасности",                       # Microsoft: «Оповещение о безопасности учетной записи…»
         "подозрительн", "необычн"),
    ),
)
GENERIC = KINDS[-1]
# In the body only the specific kinds count: "reset your password" is a footer.
# Any sender's subject: not HIBP's breach (kind_of).
_SUBJECT_KINDS = tuple(k for k in KINDS if k is not BREACH)
_BODY_KINDS = tuple(k for k in _SUBJECT_KINDS if k.id not in ("password_reset", "security_alert"))

_FORWARDED_FROM = re.compile(r"(?:^|\n)\s*(?:From|От|De|Von):[^\n]*?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", re.IGNORECASE)
_FWD_PREFIX = re.compile(r"^\s*(?:(?:fwd?|пересл\.?)\s*:\s*)+", re.IGNORECASE)
_CODE = re.compile(r"\(#(\d+)\)")
# Gmail's own confirmation link since 2026: the confirmation mail has no code
# any more, only this. Nothing else from a mail is ever relayed as a link.
_GMAIL_CONFIRM = re.compile(r"https://mail\.google\.com/mail/vf-[A-Za-z0-9%_-]+(?=[\s<>\"')]|$)")


@dataclass(frozen=True)
class Mail:
    id: str
    sender: str
    subject: str
    text: str

    @classmethod
    def from_json(cls, raw: dict) -> Mail:
        return cls(
            id=str(raw["id"]),
            sender=str(raw.get("from") or ""),
            subject=str(raw.get("subject") or ""),
            text=str(raw.get("text") or ""),
        )


def _normalize(text: str) -> str:
    return text.lower().replace("ё", "е")


def _match(text: str, kinds: tuple[Kind, ...]) -> Kind | None:
    text = _normalize(text)
    return next((k for k in kinds if any(w in text for w in k.words)), None)


def sender_of(mail: Mail) -> tuple[str, str | None]:
    """(display name, connector id) of the network that sent the notice.

    A hand-forwarded mail comes from the user's own mailbox: the original
    sender is then taken from the forwarded header in the body.
    """
    candidates = [mail.sender] + _FORWARDED_FROM.findall(mail.text[:2000])
    for address in candidates:
        address = address.strip(" <>").lower()
        domain = address.rsplit("@", 1)[-1]
        for suffix, display, platform_id in SENDERS:
            if "@" in suffix:
                if address == suffix:
                    return display, platform_id
            elif domain == suffix or domain.endswith("." + suffix):
                return display, platform_id
    # An unknown sender is anyone's text: its domain must not be a link.
    return defang(mail.sender.rsplit("@", 1)[-1].strip(" <>").lower()) or "?", None


def kind_of(mail: Mail) -> Kind | None:
    """The subject decides; when it only says "security alert", the body may be specific.
    Have I Been Pwned's mail is a breach or nothing (BREACH)."""
    subject = _FWD_PREFIX.sub("", mail.subject)
    if sender_of(mail)[0] == HIBP:
        text = _normalize(subject).replace(HIBP.lower(), "")
        # «pwned» first: a breach's own name may hold an account word («pwned
        # in the Verifications.io data breach» read as account mail until
        # 1.25.5) — and the account words as whole words only.
        if "pwned" in text:
            return BREACH
        if any(re.search(rf"\b{re.escape(w)}\b", text) for w in HIBP_ACCOUNT):
            return None
        return BREACH if any(w in text for w in BREACH.words) else None
    kind = _match(subject, _SUBJECT_KINDS)
    if kind is None or kind is GENERIC:
        kind = _match(mail.text[:BODY_HEAD], _BODY_KINDS) or kind
    return kind


def _subject(text: str) -> humanize.Phrase | str:
    """The subject as quoted in an alert. Anyone who learns the worker's
    address can write it, so its links are defanged; no subject is the bot's
    own «(без темы)», translated where it is shown."""
    text = " ".join(_FWD_PREFIX.sub("", text).split())
    if not text:
        return humanize.phrase("(без темы)")
    return defang(text if len(text) <= SUBJECT_LEN else text[: SUBJECT_LEN - 1] + "…")


# What Google's mails name, from real ones (2026-12): the device of a sign-in, the app given access.
_ABOUT = (
    re.compile(r"вход в аккаунт на устройстве\s+([^\n]+?)\s*(?:\n|$)", re.IGNORECASE),
    re.compile(r"у приложения\s+[\"«]([^\"»\n]+)[\"»]\s+есть доступ", re.IGNORECASE),
)
_ADDRESS_LINE = re.compile(r"^\S+@\S+$")


def about(mail: Mail) -> str:
    """The device or the app the mail names; "" when it names none. Anyone's text: defanged."""
    if sender_of(mail)[0] != "Google":
        return ""
    for pattern in _ABOUT:
        if found := pattern.search(mail.text[:BODY_HEAD]):
            name = " ".join(found.group(1).split())
            return defang(name if len(name) <= ABOUT_LEN else name[: ABOUT_LEN - 1] + "…")
    return ""


def _heading(mail: Mail) -> str:
    """What Google's mail says happened: its subject is «Оповещение системы безопасности» whatever
    it is about, and the first paragraph of the text has the fact. "" for any other mail."""
    if mail.sender.rsplit("@", 1)[-1].strip(" <>").lower() != "accounts.google.com":
        return ""
    paragraph: list[str] = []
    for line in (raw.strip() for raw in mail.text[:BODY_HEAD].splitlines()):
        if line.startswith("[image:") or _ADDRESS_LINE.match(line) or not line:
            if paragraph:
                break
            continue
        paragraph.append(line)
    return " ".join(paragraph)


def _snippet(text: str) -> str:
    return humanize.render(_subject(text))


def _forwarding_notice(mail: Mail) -> str:
    """Gmail sends a confirmation to a new forwarding address: relay how to confirm.

    The code, when the subject has one (the format before 2026). Otherwise
    Gmail's confirmation link — and only a link on mail.google.com/mail/vf-:
    it opens Google's own page, which names both addresses before anything is
    confirmed, so a forged "confirmation" can't make the bot relay a link to
    anywhere else. Any other link in the mail is never shown.
    """
    code = _CODE.search(mail.subject)
    link = _GMAIL_CONFIRM.search(mail.text)
    lines = [t(FORWARDING_HEAD)]
    if code:
        lines.append(
            t("Код подтверждения: {code} — введи его в Gmail: Настройки → Пересылка.").format(code=code.group(1))
        )
    elif link:
        lines.append(t(
            "Подтверди по ссылке Gmail — откроется страница Google, где видно, с какого адреса на какой "
            "идёт пересылка; там нажми «Подтвердить»: {url}"
        ).format(url=link.group(0)))
    else:
        lines.append(t(
            "Ни кода, ни ссылки подтверждения не нашёл: «{subject}». Запроси письмо ещё раз: Gmail → Настройки → "
            "Пересылка и POP/IMAP → «Повторно отправить сообщение»."
        ).format(subject=_snippet(mail.subject)))
    lines.append(t("Потом создай фильтр по отправителям уведомлений безопасности — см. mail-worker/README.md."))
    return "\n".join(lines)


def _sender_domain(mail: Mail) -> str:
    return defang(mail.sender.rsplit("@", 1)[-1].strip(" <>").lower()) or "?"


# Mail kinds that are no sign of this account being taken: a breach is
# someone else's site (bot/monitors/leaks.py does the same by the API).
NOT_SIGNS = frozenset({BREACH.id})
# Kinds whose own advice stays first under a 🔴: what to remove is specific.
OWN_STEPS = frozenset({"new_owner"})


def signal_of(mail: Mail, kind: Kind | None = None) -> hijack.Signal | None:
    """The hijack sign a mail is (bot/hijack.py), or None: no kind, a breach,
    Gmail's forwarding confirmation."""
    kind = kind or kind_of(mail)
    if kind is None or kind.id in NOT_SIGNS or mail.sender.lower() == GMAIL_FORWARDING:
        return None
    network, platform_id = sender_of(mail)
    return hijack.Signal(platform_id or network, network, kind.id, kind.level == "critical",
                         humanize.phrase(kind.title))


def _alone(kind: Kind) -> hijack.Verdict:
    """The verdict of a sign with nothing before it: a strong one asks."""
    return hijack.Verdict(hijack.ASK if kind.level == "critical" else hijack.WARNING)


def headline(mail: Mail, verdict: hijack.Verdict | None = None) -> humanize.Phrase:
    """The first line of the mail's alert before translation — what the
    security log keeps (bot/security_log.py). verdict — what bot/hijack.py
    decided; without it, the sign as if alone."""
    if mail.sender.lower() == GMAIL_FORWARDING:
        return humanize.phrase(FORWARDING_HEAD)
    network, _ = sender_of(mail)
    kind = kind_of(mail)
    if kind is None:
        return humanize.phrase("ℹ️ Письмо без признаков тревоги: {network} — «{subject}»", network=network,
                               subject=_subject(mail.subject))
    verdict = verdict or _alone(kind)
    signal = signal_of(mail, kind)
    if verdict.level == hijack.HIJACK and signal is not None:
        return hijack.hijack_headline(signal, verdict)
    # One strong sign rings and asks; «похоже на взлом» is only for signs that add up.
    if verdict.level == hijack.ASK:
        return humanize.phrase(MAIL_ASK, icon=level_icon("critical"), network=network,
                               title=humanize.phrase(kind.title), ask=humanize.phrase(hijack.ASK_WORDS))
    if named := about(mail):
        return humanize.phrase(MAIL_ABOUT, icon=level_icon("warning"), network=network,
                               title=humanize.phrase(kind.title), about=named)
    return humanize.phrase("{icon} {network}: {title}", icon=level_icon("warning"), network=network,
                           title=humanize.phrase(kind.title))


def describe(mail: Mail, verdict: hijack.Verdict | None = None) -> tuple[str, Kind | None, str, str | None]:
    """(alert text, kind, network, connector id) for one mail: the headline
    and the quoted subject, what it means, what it usually is, what to do,
    the sender last. Under a 🔴 «what to do» is the account's recovery page
    and its steps (bot/hijack.py); a 🟠 keeps the kind's own advice."""
    if mail.sender.lower() == GMAIL_FORWARDING:
        return _forwarding_notice(mail), None, "Gmail", None
    network, platform_id = sender_of(mail)
    kind = kind_of(mail)
    head = humanize.render(headline(mail, verdict))
    if kind is None:
        return head, None, network, platform_id
    verdict = verdict or _alone(kind)
    subject = t("«{subject}»").format(subject=_snippet(_heading(mail) or mail.subject))
    sender = t("письмо от {domain}").format(domain=_sender_domain(mail))
    signal = signal_of(mail, kind)
    account = signal.account if signal else network
    if verdict.level == hijack.HIJACK and signal is not None:
        text = humanize.alert([head, subject], hijack.hijack_explanation(signal, verdict), sender,
                              todo=t("Что делать сейчас:"))
    elif verdict.level == hijack.ASK:
        steps = hijack.recovery(account)
        if kind.id in OWN_STEPS:
            steps = (t(kind.advice), *steps)
        text = humanize.alert([head, subject], humanize.Explanation(t(kind.meaning), t(kind.cause), steps), sender,
                              todo=hijack.todo_header())
    else:
        # A sign quieted by «✅ Это я» says why under the subject: the technical line stays last.
        note = [hijack.mine_note(verdict.mine)] if verdict.mine else []
        text = humanize.alert([head, subject, *note],
                              humanize.Explanation(kind.meaning, kind.cause, (kind.advice,)), sender)
    return text, kind, network, platform_id


async def _fetch(session: aiohttp.ClientSession, config: Config) -> tuple[list[dict] | None, str]:
    """(events, '') — or (None, why not, for the technical line)."""
    try:
        async with session.get(
            f"{config.security_mail_url}/events",
            headers={"Authorization": f"Bearer {config.security_mail_token}"},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            if resp.status != 200:
                logger.warning("Mail worker returned HTTP %s", resp.status)
                return None, f"HTTP {resp.status}"
            return (await resp.json())["events"], ""
    except Exception as e:
        logger.warning("Mail worker poll failed", exc_info=True)
        return None, type(e).__name__


async def _ack(session: aiohttp.ClientSession, config: Config, ids: list[str]) -> None:
    try:
        async with session.post(
            f"{config.security_mail_url}/events/ack",
            json={"ids": ids},
            headers={"Authorization": f"Bearer {config.security_mail_token}"},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            if resp.status != 200:
                logger.warning("Mail worker ack returned HTTP %s", resp.status)
    except Exception:
        # Not fatal: the next poll gets them again and the uid dedup skips them.
        logger.warning("Mail worker ack failed", exc_info=True)


def _when(raw: str | None) -> datetime | None:
    try:
        return parse_utc(raw) if raw else None
    except ValueError:
        return None


async def resume_outage(db: Database, key: str, fails: int) -> None:
    # Earlier releases tried once at the threshold and kept only the streak.
    # Preserve their recovery behaviour on upgrade without a duplicate alert.
    if fails >= UNREACHABLE_AFTER and await db.get_setting(key) is None:
        await db.set_setting(key, "1")


def _outage_key(key: str) -> str:
    # Keeps "fail" in the name: restore_from leaves live %fail% state out.
    return key + "_outage"


async def completed_outage(db: Database, key: str, since_key: str, last_key: str,
                           now: datetime) -> tuple[datetime | None, datetime | None, datetime]:
    """The outage a recovery notice reports: first failed poll, last failed
    poll, first good poll. Frozen at that good poll, so a new failure series
    that starts before the notice is delivered cannot rewrite it."""
    saved = (await db.get_setting(_outage_key(key)) or "").split("|")
    if len(saved) == 3 and _when(saved[2]):
        return _when(saved[0]), _when(saved[1]), _when(saved[2])
    since, last = await db.get_setting(since_key) or "", await db.get_setting(last_key) or ""
    await db.set_setting(_outage_key(key), f"{since}|{last}|{now.isoformat()}")
    return _when(since), _when(last), now


async def send_transition(bot: Bot, config: Config, db: Database, key: str, text: str,
                          priority: Priority, *, recovery: bool = False, actions: tuple = ()) -> None:
    """Persist the delivery separately from the poll counter. A refused send
    leaves the transition due on the next poll, even across a restart. A
    deferred notice already has a durable queue entry, so it counts once."""
    state = await db.get_setting(key)
    if recovery:
        if not state:
            return
        if state == "pending":
            text = t("⚠️ Предупреждение о сбое почты не дошло вовремя.") + "\n" + text
    elif state == "1":
        return
    else:
        # An outage alert is due, so the series is failing: a frozen interval
        # belongs to an earlier outage whose recovery never went out. The
        # recovery after this alert describes this outage.
        await db.set_setting(_outage_key(key), "")
        if not state:
            await db.set_setting(key, "pending")
    try:
        accepted = await notifier.send(bot, config, db, text, priority, actions=actions, monitor="mail")
    except Exception:
        # Do not keep a recovery delivery failure from processing new mail.
        logger.warning("Mail status delivery failed, retrying on next poll (%s)", key)
        return
    if accepted:
        await db.set_setting(key, "" if recovery else "1")
        if recovery:
            await db.set_setting(_outage_key(key), "")


async def _track_reachability(bot: Bot, config: Config, db: Database, error: str | None) -> None:
    """The poll count drives the status screen. Only an accepted notice
    acknowledges the outage or its recovery."""
    fails = int(await db.get_setting("mail_fail_streak") or "0")
    await resume_outage(db, WORKER_ALERTED, fails)
    now = utcnow()
    if error is None:
        await db.set_setting(POLLED_KEY, now.isoformat())
        if fails:
            await db.set_setting("mail_fail_streak", "0")
        if await db.get_setting(WORKER_ALERTED):
            since, last, recovered = await completed_outage(
                db, WORKER_ALERTED, "mail_fail_since", "mail_fail_last", now)
            how_long = humanize.lasted(since, last, recovered, await notifier.owner_tz(db, config), POLL_INTERVAL)
            await send_transition(
                bot, config, db, WORKER_ALERTED,
                humanize.recovery(t("✅ Почтовый воркер снова отвечает"), how_long, "Молчал"),
                Priority.CRITICAL, recovery=True,
            )
        return
    if fails == 0:
        await db.set_setting("mail_fail_since", now.isoformat())
    await db.set_setting("mail_fail_last", now.isoformat())
    fails += 1
    await db.set_setting("mail_fail_streak", str(fails))
    if fails >= UNREACHABLE_AFTER:
        # 🔴: while the worker is silent, a new sign-in or a changed password
        # reaches nobody — the one thing this monitor is for.
        await send_transition(
            bot, config, db, WORKER_ALERTED,
            humanize.alert(
                t("🔴 Почтовый воркер не отвечает ~30 мин — письма безопасности не доходят"), "mail_silent",
                error, t("{n} опросов подряд, раз в 5 мин").format(n=fails),
            ),
            Priority.CRITICAL,
        )


# LinkedIn's block «When and where it happened», the value beside its label or on the next line.
_FACT = re.compile(r"^[ \t]*(Date|Browser|Operating System|Approximate Location):\s*(\S.*)$", re.MULTILINE)


def digest(mail: Mail) -> str:
    """What the mail tells, as one value: sender, subject and text. LinkedIn writes about one sign-in twice in
    different words («the instructions in your app», «the code of your authenticator»), so a mail that states
    all of when, the browser, the system and where is known by these. What follows «?» in a link is left
    out: a sender's tracking marks differ in two copies of one mail."""
    facts = {label: value for label, value in _FACT.findall(mail.text)}
    text = "\n".join(facts[label] for label in sorted(facts)) if len(facts) == 4 else re.sub(r"(https?://[^\s?<>\"]+)\?[^\s<>\"]*", r"\1", mail.text)
    parts = (" ".join(part.split()) for part in (mail.sender, mail.subject, text))
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


async def handle(bot: Bot, config: Config, db: Database, mails: list[Mail]) -> tuple[int, set[str]]:
    """Alert on each mail; returns (alerts sent, ids of the mails handled).

    A mail is handled once its alert went out (or it was handled before:
    the security log's uid keeps it from being alerted twice); the caller
    acknowledges or marks only those, so a failed send is retried next poll.
    The mail-worker's events and the separate mailbox (bot/mailbox.py) both
    come here."""
    handled: set[str] = set()
    sent = 0
    for mail in mails:
        uid = f"mail:{mail.id}"
        if await db.has_event(uid):
            handled.add(mail.id)
            continue
        # A sign is kept with its time before the alert goes out: the next mail
        # of the account adds up with it (bot/hijack.py). A retried send finds its row by uid
        # and gives it this attempt's verdict, so the button labels what this alert says.
        signal = signal_of(mail)
        verdict, mine = None, None
        if signal is not None:
            verdict = await hijack.decide(db, signal, uid)
        kept = humanize.dump(headline(mail, verdict))
        content = digest(mail)
        if await db.event_twin(content, utcnow() - TWIN_WINDOW):
            # The owner has just read exactly this: logged so that it is not looked at again, told once.
            # Without the digest: the window counts from the one that was told.
            await db.add_event(uid, sender_of(mail)[0], "info", kept)
            handled.add(mail.id)
            continue
        if signal is not None:
            mine = (await hijack.record(db, uid, signal, verdict))["id"]
        text, kind, network, platform_id = describe(mail, verdict)
        # A hijack or a strong sign (a changed password, a new key) rings through quiet
        # hours and a mute, with «✅ Это я»; a weak one or an unrecognised mail waits for the digest.
        loud = verdict is not None and verdict.level != hijack.WARNING
        priority = Priority.CRITICAL if loud else Priority.NORMAL
        try:
            if not await notifier.send(bot, config, db, text, priority, no_preview=True,
                                       actions=(SECURITY,), monitor="mail", mine=mine if loud else None):
                continue
        except Exception:
            logger.exception("Mail alert send failed — will retry on the next poll")
            continue
        sent += 1
        handled.add(mail.id)
        if loud:
            await db.mark_signal_shown(mine)
        # Every handled mail is logged, so none is alerted twice; "info" ones
        # (unrecognized, Gmail's confirmation) stay out of the events of 🛡 Безопасность.
        # The log keeps the headline before translation (bot/security_log.py).
        await db.add_event(uid, network, kind.id if kind else "info", kept, content)
    return sent, handled


async def check(bot: Bot, config: Config, db: Database, session: aiohttp.ClientSession, *,
                security: bool = True) -> int:
    """Fetch the mail-worker's new mail, alert on each, acknowledge what was
    handled; returns alerts sent.

    security=False — «Письма безопасности» is switched off in 🩺 Проверки: the
    worker is still asked, because people's mail for 📥 Входящие comes the same
    way and is nobody's to switch off here (until 1.38.2 the switch stopped it
    too, without a word). The security mail is then neither alerted nor
    acknowledged — it waits in the worker, as it did — and the worker's
    silence is not this monitor's alert."""
    events, error = await _fetch(session, config)
    if security:
        await _track_reachability(bot, config, db, None if events is not None else error or "?")
    if not events:
        return 0
    # Mail to the inbox address (INBOX_TO in the worker) is people, not a security notice: 📥 Входящие.
    from bot import inbox  # here: bot.inbox reads the replies monitor, which reads this package
    taken: list[str] = []
    for raw in [e for e in events if isinstance(e, dict) and e.get("kind") == "inbox"]:
        try:
            if await inbox.from_mail(bot, config, db, raw):
                taken.append(str(raw["id"]))
        except Exception:
            logger.exception("Inbox mail not taken — next poll")
    if taken:
        await _ack(session, config, taken)
    events = [e for e in events if not (isinstance(e, dict) and e.get("kind") == "inbox")]
    if not security:
        # The worker hands out its oldest WORKER_BATCH events: a batch full of
        # security mail nobody takes would hold people's mail back until it
        # expires there. Only then it is let go, unread: the owner switched its
        # alerts off, and the originals are in the mailbox it was forwarded from.
        if len(events) >= WORKER_BATCH:
            logger.info("Security mail is switched off: %d waiting mails let go so that the inbox gets through",
                        len(events))
            await _ack(session, config, [str(e["id"]) for e in events if isinstance(e, dict) and e.get("id")])
        return 0
    mails = []
    for raw in events:
        try:
            mails.append(Mail.from_json(raw))
        except (KeyError, TypeError):
            logger.warning("Malformed mail event skipped")
    sent, handled = await handle(bot, config, db, mails)
    if handled:
        await _ack(session, config, [m.id for m in mails if m.id in handled])
    return sent
