import dataclasses
import re
import sqlite3
from datetime import UTC, datetime, timedelta

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from conftest import buttons

from bot import notifier, scheduler
from bot.db import utcnow
from bot.monitors import mail
from bot.monitors.mail import Mail, describe, kind_of, sender_of


def _mail(sender, subject, text="", id="evt:1"):
    return Mail(id=id, sender=sender, subject=subject, text=text)


# --- classification ----------------------------------------------------------

@pytest.mark.parametrize(
    ("sender", "subject", "text", "network", "kind"),
    [
        ("no-reply@accounts.google.com", "Security alert",
         "New sign-in to your account\nWe noticed a new sign-in on a Mac device.", "Google", "new_login"),
        ("no-reply@accounts.google.com", "Оповещение системы безопасности",
         "Выполнен вход в аккаунт с нового устройства", "Google", "new_login"),
        ("no-reply@accounts.google.com", "2-Step Verification turned off", "", "Google", "2fa_changed"),
        ("security@mail.instagram.com", "123456 is your Instagram code", "", "Instagram", "login_code"),
        ("security-noreply@linkedin.com", "Your password was changed", "", "LinkedIn", "password_changed"),
        ("security@facebookmail.com", "Пароль изменён", "", "Facebook", "password_changed"),
        ("no-reply@account.tiktok.com", "Password reset request", "", "TikTok", "password_reset"),
        ("info@x.com", "Your email address has been changed", "", "X", "email_changed"),
        ("noreply@telegram.org", "Your login code", "", "Telegram", "login_code"),
        ("no-reply@accounts.google.com", "Security alert", "Unusual activity on your account", "Google",
         "security_alert"),
    ],
)
def test_classification(sender, subject, text, network, kind):
    m = _mail(sender, subject, text)
    assert sender_of(m)[0] == network
    assert kind_of(m).id == kind


# Subjects and senders exactly as they arrived in the owner's mailbox (2026-11-24).
@pytest.mark.parametrize(
    ("sender", "subject", "network", "kind"),
    [
        ("noreply@github.com", "[GitHub] Please review this sign in", "GitHub", "new_login"),
        ("noreply@github.com", "[GitHub] Please verify your device", "GitHub", "login_code"),
        ("noreply@github.com", "[GitHub] A personal access token (classic) has been added to your account",
         "GitHub", "new_key"),
        ("noreply@github.com", "[GitHub] A third-party OAuth application has been added to your account",
         "GitHub", "new_key"),
        ("noreply@github.com", "[GitHub] A third-party GitHub Application has been added to your account",
         "GitHub", "new_key"),
        ("noreply@github.com", "[GitHub] A passkey was removed from your account", "GitHub", "2fa_changed"),
        ("account-security-noreply@accountprotection.microsoft.com",
         "Необычные действия при входе в учетную запись Майкрософт", "Microsoft", "new_login"),
        ("account-security-noreply@accountprotection.microsoft.com",
         "Изменение пароля учетной записи Майкрософт", "Microsoft", "password_changed"),
        ("account-security-noreply@accountprotection.microsoft.com",
         "Код безопасности для учетной записи Майкрософт", "Microsoft", "login_code"),
        ("account-security-noreply@accountprotection.microsoft.com",
         "Оповещение о безопасности учетной записи Майкрософт", "Microsoft", "security_alert"),
        ("noreply@id.yandex.ru", "The phone number linked to your Yandex account has been changed", "Yandex",
         "phone_changed"),
        ("noreply@id.yandex.ru", "Вы создали пароль для приложения в аккаунте min***", "Yandex", "new_key"),
        ("noreply@id.yandex.ru", "Вы привязали аккаунт Mos.ru к аккаунту min***", "Yandex", "new_key"),
    ],
)
def test_infrastructure_accounts(sender, subject, network, kind):
    m = _mail(sender, subject)
    assert sender_of(m) == (network, "github" if network == "GitHub" else None)   # GitHub's mail names its connector
    assert kind_of(m).id == kind


# Subjects from the services' own pages and published copies (sources in bot/monitors/mail.py).
@pytest.mark.parametrize(
    ("sender", "subject", "text", "network", "kind"),
    [
        ("sc-noreply@google.com", "New owner for https://s.morgunov.tech/", "", "Search Console", "new_owner"),
        ("sc-noreply@google.com", "У сайта https://s.morgunov.tech/ появился новый владелец", "", "Search Console",
         "new_owner"),
        ("sc-noreply@google.com", "Search Console", "… has been added as an owner … Message ID: WNC-627102",
         "Search Console", "new_owner"),
        ("devnull@webmaster.yandex.ru", "Яндекс.Вебмастер", "Делегирование прав на управление сайтом",
         "Yandex Webmaster", "new_owner"),
        ("noreply@github.com", "[GitHub] Your password has changed", "", "GitHub", "password_changed"),
        ("noreply@github.com", "[GitHub] Your password was reset", "", "GitHub", "password_changed"),
        ("noreply@github.com", "[GitHub] An email address was added to your account.", "", "GitHub",
         "email_changed"),
        ("noreply@github.com", "[GitHub] A new SSH authentication public key was added to your account", "",
         "GitHub", "new_key"),
        ("noreply@github.com", "[GitHub] Please download your two-factor recovery codes", "", "GitHub",
         "2fa_changed"),
    ],
)
def test_infrastructure_accounts_by_their_docs(sender, subject, text, network, kind):
    m = _mail(sender, subject, text)
    assert sender_of(m)[0] == network
    assert kind_of(m).id == kind


def test_a_new_owner_rings_as_a_hijack_sign():
    text, kind, network, _ = describe(_mail("sc-noreply@google.com", "New owner for https://s.morgunov.tech/"))
    # One sign alone asks; its own advice (who to remove) comes first, then the account's recovery.
    assert text.startswith("🔴 Search Console: у сайта новый владелец в поиске — это ты?")
    assert "Пользователи и разрешения" in text and kind.level == "critical"




@pytest.mark.parametrize(
    ("sender", "subject"),
    [
        # Not a security event: no alert, an ℹ️ at most.
        ("noreply@github.com", "[GitHub] Your personal access token (classic) has expired"),
        ("noreply@github.com", "[GitHub] Your personal access token (classic) is about to expire"),
        ("noreply@notify.cloudflare.com", "[Cloudflare]: Verify Email Routing address"),
        ("hello@notify.railway.app", "All aboard! Welcome to Railway!"),
        ("bingwb@microsoft.com", "Improve the search presence of s.morgunov.tech"),
        ("noreply@id.yandex.ru", "Вы удалили карту 986060****5440 из аккаунта min***"),
    ],
)
def test_routine_mail_of_those_accounts_raises_nothing(sender, subject):
    assert kind_of(_mail(sender, subject)) is None


def test_a_whole_address_wins_over_its_domain():
    assert sender_of(_mail("bingwb@microsoft.com", "x")) == ("Bing Webmaster", None)
    assert sender_of(_mail("sc-noreply@google.com", "x")) == ("Search Console", None)
    assert sender_of(_mail("no-reply@accounts.google.com", "x")) == ("Google", "youtube")
    # Cloudflare's own mail is TofsDevOps's (its audit log): not a sender here.
    assert sender_of(_mail("noreply@notify.cloudflare.com", "x"))[1] is None
    assert kind_of(_mail("noreply@notify.cloudflare.com",
                         "Your Cloudflare account has been accessed from a new IP address")) is None
    assert sender_of(_mail("no-reply@verify.proton.me", "x"))[0] == "Proton"



def test_footer_advice_does_not_decide_the_kind():
    m = _mail(
        "no-reply@accounts.google.com", "Security alert",
        "A new device signed in to your account. If this wasn't you, reset your password.",
    )
    assert kind_of(m).id == "new_login"


def test_hand_forwarded_mail_takes_the_original_sender():
    m = _mail(
        "me@gmail.com", "Fwd: Your password was changed",
        "---------- Forwarded message ---------\nFrom: LinkedIn <security-noreply@linkedin.com>\nDate: ...",
    )
    assert sender_of(m) == ("LinkedIn", "linkedin")
    text, kind, *_ = describe(m)
    assert kind.id == "password_changed" and "«Your password was changed»" in text


def test_lookalike_domain_is_not_trusted():
    assert sender_of(_mail("security@notgoogle.com", "Security alert"))[1] is None


def test_alert_text_has_advice_and_recovery_link():
    text, kind, network, platform_id = describe(_mail("no-reply@accounts.google.com", "New sign-in on Windows"))
    assert text.startswith("🟠 Google: новый вход в аккаунт\n«New sign-in on Windows»")
    assert "Если это не ты — смени пароль" in text and platform_id == "youtube"
    text, *_ = describe(_mail("no-reply@accounts.google.com", "Your password was changed"))
    assert text.startswith("🔴 Google: пароль изменён — это ты?") and "https://g.co/recover" in text
    assert "Что делать, если это не ты:" in text and "похоже на взлом" not in text


def test_links_in_the_subject_are_defanged():
    text, *_ = describe(_mail("no-reply@accounts.google.com", "Password changed: verify at https://evil.example/login"))
    assert "hxxps://evil[.]example/login" in text and "https://evil" not in text
    assert "https://g.co/recover" in text                  # our own recovery link stays clickable


def test_unrecognized_mail_is_reported_plainly():
    text, kind, *_ = describe(_mail("news@linkedin.com", "5 people viewed your profile"))
    assert kind is None and text.startswith("ℹ️ Письмо без признаков тревоги: LinkedIn")


def test_an_unknown_sender_domain_is_not_a_link():
    text, kind, network, _ = describe(_mail("promo@win-prize.example", "Hello"))
    assert network == "win-prize[.]example" and "win-prize.example" not in text


def test_gmail_forwarding_confirmation_is_relayed():
    m = _mail(
        "forwarding-noreply@google.com", "(#867530912) Gmail Forwarding Confirmation - Receive Mail from me@gmail.com",
        "To allow forwarding click https://mail-settings.google.com/mail/vf-abc123 ...",
    )
    text, kind, *_ = describe(m)
    assert kind is None and "867530912" in text
    assert "https://" not in text                         # a forged confirmation can't relay a link


# The confirmation as Gmail sends it since 2026 (Russian account): no code, a link only.
GMAIL_2026 = (
    "Мы получили запрос на автоматическую пересылку писем с адреса\nme@gmail.com на вашу почту "
    "sec-1@alerts.example.com.\n\nЧтобы разрешить автоматическую пересылку писем с me@gmail.com\nна ваш адрес, "
    "перейдите по ссылке:\n\nhttps://mail.google.com/mail/vf-%5BANGjdJ_EI2D-sy6s%5D-3dSNm4LtNF\n\n"
    "Если ссылка не работает, скопируйте и вставьте ее в новой вкладке браузера.\n"
    "Чтобы отменить запрос, перейдите по ссылке: https://mail.google.com/mail/uf-%5BANGjdJ9s%5D-3dSNm4"
)


def test_gmail_2026_confirmation_relays_only_googles_vf_link():
    text, kind, *_ = describe(_mail("forwarding-noreply@google.com",
                                    "Подтверждение пересылки писем с me@gmail.com в Gmail", GMAIL_2026))
    assert kind is None
    assert "https://mail.google.com/mail/vf-%5BANGjdJ_EI2D-sy6s%5D-3dSNm4LtNF" in text
    assert "/uf-" not in text and text.count("https://") == 1   # the «cancel» link is not relayed


@pytest.mark.parametrize("link", [
    "https://mail.google.com.evil.example/mail/vf-abc",
    "https://evil.example/mail.google.com/mail/vf-abc",
    "http://mail.google.com/mail/vf-abc",
    "https://mail-settings.google.com/mail/vf-abc",
    "https://mail.google.com/mail/u/0/#settings",
])
def test_no_other_link_is_relayed_as_a_confirmation(link):
    text, *_ = describe(_mail("forwarding-noreply@google.com", "Подтверждение пересылки", f"перейдите: {link} ."))
    assert "https://" not in text.replace("hxxps://", "") and "Ни кода, ни ссылки" in text


# --- polling the worker ------------------------------------------------------

@pytest.fixture
async def worker():
    """A fake mail-worker: queued events, acks recorded, status switchable."""
    state = {"events": [], "acked": [], "status": 200, "auth": []}

    async def events(request):
        state["auth"].append(request.headers.get("Authorization"))
        if state["status"] != 200:
            return web.json_response({"error": "down"}, status=state["status"])
        return web.json_response({"events": [e for e in state["events"] if e.get("id") not in state["acked"]]})

    async def ack(request):
        state["acked"] += (await request.json())["ids"]
        return web.json_response({"deleted": 1})

    app = web.Application()
    app.router.add_get("/events", events)
    app.router.add_post("/events/ack", ack)
    server = TestServer(app)
    await server.start_server()
    state["url"] = str(server.make_url("")).rstrip("/")
    yield state
    await server.close()


@pytest.fixture
def mail_config(config, worker):
    return dataclasses.replace(config, security_mail_url=worker["url"], security_mail_token="s3cret")


async def _check(bot, cfg, db):
    async with aiohttp.ClientSession() as session:
        return await mail.check(bot, cfg, db, session)


async def test_alert_ack_and_no_duplicate_on_redelivery(bot, mail_config, db, worker):
    worker["events"].append({"id": "evt:1", "from": "security-noreply@linkedin.com",
                             "subject": "Your password was changed", "text": ""})
    assert await _check(bot, mail_config, db) == 1
    assert worker["auth"][0] == "Bearer s3cret" and worker["acked"] == ["evt:1"]
    assert bot.messages[0].startswith("🔴 LinkedIn: пароль изменён — это ты?")
    assert "✅ Это я" in buttons(bot.markups[0]).values()
    (event,) = await db.recent_events()
    assert event["kind"] == "password_changed"

    worker["acked"].clear()                                  # the ack got lost: the worker re-delivers
    assert await _check(bot, mail_config, db) == 0
    assert len(bot.messages) == 1 and worker["acked"] == ["evt:1"]


async def test_a_password_change_rings_a_sign_in_and_a_login_code_wait(bot, mail_config, db, worker):
    await notifier.set_mute(db, timedelta(hours=1))
    worker["events"] += [
        {"id": "evt:1", "from": "security-noreply@linkedin.com", "subject": "Your password was changed", "text": ""},
        {"id": "evt:2", "from": "security@mail.instagram.com", "subject": "123456 is your Instagram code", "text": ""},
        # Every sign-in from a new browser sends one: the owner, nearly always (1.34.0).
        {"id": "evt:3", "from": "no-reply@accounts.google.com", "subject": "Security alert",
         "text": "New sign-in on Windows"},
    ]
    assert await _check(bot, mail_config, db) == 3
    assert bot.silent == [False] and bot.messages[0].startswith("🔴 LinkedIn: пароль изменён — это ты?")
    held = [row["text"].split("\n", 1)[0] for row in await db.peek_notifications()]
    assert held == ["🟠 Instagram: пришёл код входа", "🟠 Google: новый вход в аккаунт"]
    assert sorted(worker["acked"]) == ["evt:1", "evt:2", "evt:3"]     # queued counts as handled


async def test_unrecognized_mail_is_not_realerted_and_stays_out_of_events(bot, mail_config, db, worker):
    worker["events"].append({"id": "evt:1", "from": "news@linkedin.com", "subject": "5 people viewed your profile"})
    assert await _check(bot, mail_config, db) == 1
    worker["acked"].clear()
    assert await _check(bot, mail_config, db) == 0
    assert len(bot.messages) == 1 and await db.recent_events() == []


async def test_failed_send_is_not_acknowledged(bot, mail_config, db, worker):
    worker["events"].append({"id": "evt:1", "from": "no-reply@accounts.google.com", "subject": "New sign-in"})

    async def broken(*args, **kwargs):
        raise RuntimeError("Telegram is down")

    bot.send_message = broken
    assert await _check(bot, mail_config, db) == 0
    assert worker["acked"] == [] and await db.recent_events() == []


async def test_switched_off_the_worker_still_hands_over_peoples_mail(bot, mail_config, db, worker):
    """«Письма безопасности» off in 🩺 Проверки: until 1.38.2 the worker was not asked at
    all, and mail for 📥 Входящие stopped coming with it — and expired there in 14 days."""
    worker["events"] += [
        {"id": "evt:1", "from": "security-noreply@linkedin.com", "subject": "Your password was changed", "text": ""},
        {"id": "evt:2", "kind": "inbox", "from": "anna@example.org", "subject": "Вопрос", "text": "Как подключить?"},
    ]
    await db.set_setting("monitor_mail", "off")
    await scheduler._mail_job(bot, mail_config, db)
    (item,) = await db.inbox()
    assert (item["sender"], item["subject"]) == ("anna@example.org", "Вопрос") and item["card_id"]
    assert worker["acked"] == ["evt:2"]                      # the security mail waits in the worker, as before
    assert not any("LinkedIn" in m for m in bot.messages) and await db.recent_events() == []

    worker["status"] = 500                                   # the worker's silence is not this check's alert now
    for _ in range(mail.UNREACHABLE_AFTER + 1):
        await scheduler._mail_job(bot, mail_config, db)
    assert not any(m.startswith("🔴") for m in bot.messages)

    worker["status"] = 200
    await db.set_setting("monitor_mail", "on")               # switched back on: the mail that waited is told
    await scheduler._mail_job(bot, mail_config, db)
    assert any(m.startswith("🔴 LinkedIn: пароль изменён") for m in bot.messages) and "evt:1" in worker["acked"]


async def test_switched_off_a_batch_full_of_security_mail_does_not_hold_the_inbox_back(bot, mail_config, db, worker):
    """The worker hands out its oldest 50: fifty security mails nobody takes would keep
    people's mail behind them until they expire. Only then they are let go, unread."""
    worker["events"] += [{"id": f"evt:{n}", "from": "security@mail.instagram.com",
                          "subject": "123456 is your Instagram code", "text": ""} for n in range(mail.WORKER_BATCH - 1)]
    await db.set_setting("monitor_mail", "off")
    await scheduler._mail_job(bot, mail_config, db)
    assert worker["acked"] == []                             # not full: they wait
    worker["events"].append({"id": "evt:last", "from": "security@mail.instagram.com", "subject": "x", "text": ""})
    await scheduler._mail_job(bot, mail_config, db)
    assert len(worker["acked"]) == mail.WORKER_BATCH and bot.messages == [] and await db.recent_events() == []


async def test_unreachable_worker_alerted_once_then_recovery(bot, mail_config, db, worker, monkeypatch):
    # A pinned noon: a 40-minute silence that crossed midnight would be written with dates.
    now = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(mail, "utcnow", lambda: now)
    worker["status"] = 500
    for _ in range(mail.UNREACHABLE_AFTER + 2):
        await _check(bot, mail_config, db)
    assert await db.get_setting(mail.POLLED_KEY) is None                         # a failed poll is no answer
    assert len(bot.messages) == 1 and bot.messages[0].startswith("🔴 Почтовый воркер не отвечает")
    # 🔴: while the worker is silent a hijack sign reaches nobody — the alert rings.
    assert bot.silent == [False]
    assert "Что делать:" in bot.messages[0] and "Тех.: HTTP 500 · 6 опросов подряд" in bot.messages[0]
    since = now - timedelta(minutes=40)
    await db.set_setting("mail_fail_since", since.isoformat())                    # the first failed poll
    worker["status"] = 200
    await _check(bot, mail_config, db)
    assert await db.get_setting(mail.POLLED_KEY) == now.isoformat()             # «🩺 Все статусы» reads it
    # One message with how long it was silent; after a 🔴 silence the return rings too.
    assert re.fullmatch(r"✅ Почтовый воркер снова отвечает\. Молчал 40 мин \(\d\d:\d\d–\d\d:\d\d\)\. "
                        r"Ничего делать не нужно\.", bot.messages[-1]), bot.messages[-1]
    assert bot.silent == [False, False]


async def test_a_return_after_the_bot_itself_was_down_says_so(bot, mail_config, db, worker):
    worker["status"] = 500
    for _ in range(mail.UNREACHABLE_AFTER):
        await _check(bot, mail_config, db)
    now = utcnow()
    await db.set_setting("mail_fail_since", (now - timedelta(hours=5)).isoformat())
    await db.set_setting("mail_fail_last", (now - timedelta(hours=3)).isoformat())   # no polls for three hours
    worker["status"] = 200
    await _check(bot, mail_config, db)
    assert "Молчал не меньше 2 ч" in bot.messages[-1] and "я не проверял" in bot.messages[-1]


async def test_malformed_event_is_skipped(bot, mail_config, db, worker):
    worker["events"] += [{"from": "x"}, {"id": "evt:2", "from": "noreply@telegram.org", "subject": "Your login code"}]
    assert await _check(bot, mail_config, db) == 1
    assert worker["acked"] == ["evt:2"]


# --- checklist marks -----------------------------------------------------------
# Each rule rests on a real mail from the owner's mailbox (names and addresses
# replaced); the dates are when it came.

GOOGLE_2FA_ON = (  # 2019
    "no-reply@accounts.google.com", "Двухэтапная аутентификация включена",
    "Двухэтапная аутентификация включена\n\nЗдравствуйте, Алекс!\nВы включили двухэтапную аутентификацию для "
    "аккаунта user@gmail.com.\nНиже рассказано, как не потерять к нему доступ.\n\n*Как добавить резервный номер*\n"
    "Представьте, что Ваш телефон потерялся… Вы сможете получить код подтверждения на резервный\nномер.\n\n"
    "*Как получить резервные коды*\nЕсли воспользоваться ни основным, ни резервным номером телефона не удается…",
)
LINKEDIN_2FA_ON = (  # 2024
    "security-noreply@linkedin.com", "Alex, you turned on two-step-verification",
    "Hi Alex,\n\nYou've successfully turned on two-step verification for your LinkedIn account.\n\nYou can use your "
    "authenticator app to get a verification code whenever you sign in from a new device or browser.",
)
GOOGLE_PHONE = (  # 2014
    "no-reply@accounts.google.com", "Изменен номер телефона в аккаунте Google",
    "Здравствуйте!\n\nДополнительный номер телефона этого аккаунта Google (user@gmail.com)\nбыл изменен. Если номер "
    "телефона изменили вы, то дальнейшие действия не\nтребуются.",
)
GOOGLE_AUTHENTICATOR = (  # 2022, 2024
    "no-reply@accounts.google.com", "Оповещение системы безопасности",
    "[image: Google]\nВ качестве этапа аутентификации добавлено приложение Google Authenticator\n\nuser@gmail.com\n"
    "Если вы не добавляли приложение Google Authenticator, возможно, вашим\nаккаунтом пользуется кто-то ещё.",
)
LINKEDIN_EMAIL = (  # 2025
    "security-noreply@linkedin.com", "Alex, a new email address was added to your account",
    "Hi Alex,\n\nThe email address alex@example.com was recently added to your LinkedIn account.",
)






async def test_two_signs_of_one_account_add_up_to_a_hijack(bot, mail_config, db, worker):
    # A new sign-in alone is the owner nearly always; a changed password right after it is how
    # an account is taken: the second mail rings as «похоже на взлом» with both signs (bot/hijack.py).
    worker["events"].append({"id": "evt:1", "from": "no-reply@accounts.google.com", "subject": "Security alert",
                             "text": "New sign-in on Windows"})
    assert await _check(bot, mail_config, db) == 1
    assert bot.silent == [True] and "✅ Это я" not in buttons(bot.markups[0]).values()
    worker["events"].append({"id": "evt:2", "from": "no-reply@accounts.google.com",
                             "subject": "Your password was changed", "text": ""})
    assert await _check(bot, mail_config, db) == 1
    head, rest = bot.messages[1].split("\n", 1)
    assert head == "🔴 Google: похоже на взлом — новый вход в аккаунт, через 1 мин пароль изменён", head
    assert bot.silent == [True, False] and "Что делать сейчас:" in rest and "https://g.co/recover" in rest
    assert "У аккаунта 2 признака угона за 6 ч." in rest
    assert "✅ Это я" in buttons(bot.markups[1]).values()
    events = {e["kind"] for e in await db.recent_events()}
    assert {"new_login", "password_changed"} <= events


# --- what the mail names, and the same mail twice (1.47.0) -------------------

GOOGLE = "no-reply@accounts.google.com"
SUBJECT = "Оповещение системы безопасности"
SIGN_IN = ("[image: Google]\nВход в аккаунт на устройстве Mac OS\n\nuser@example.com\nМы заметили, что в ваш аккаунт "
           "Google выполнен вход на устройстве Mac OS.\nЕсли это вы, ничего делать не нужно.")
ACCESS = ('[image: Google]\nУ приложения "{app}" есть доступ к некоторым данным\nвашего аккаунта Google\n\n'
          'user@example.com\n\nЕсли вы не разрешали приложению "{app}" использовать данные вашего\nаккаунта Google, '
          'возможно, кто-то ещё пытается получить к ним доступ.')


def test_googles_mail_says_what_happened_and_on_which_device():
    text, kind, _, _ = describe(_mail(GOOGLE, SUBJECT, SIGN_IN))
    assert kind.id == "new_login"
    assert text.split("\n")[:2] == ["🟠 Google: новый вход в аккаунт — Mac OS", "«Вход в аккаунт на устройстве Mac OS»"]
    text, kind, _, _ = describe(_mail(GOOGLE, SUBJECT, ACCESS.format(app="rclone")))
    assert kind.id == "app_access"
    assert text.split("\n")[:2] == ["🟠 Google: приложению открыт доступ к данным — rclone",
                                    "«У приложения \"rclone\" есть доступ к некоторым данным вашего аккаунта Google»"]


def test_a_mail_of_google_in_other_words_quotes_its_first_paragraph():
    text, kind, _, _ = describe(_mail(GOOGLE, "Security alert", "Something new\nhappened\n\nuser@example.com\nMore."))
    assert kind.id == "security_alert" and text.split("\n")[1] == "«Something new happened»"
    text, *_ = describe(_mail("x@evil.example", SUBJECT, SIGN_IN))            # not Google: its text is not quoted
    assert text.split("\n")[1] == f"«{SUBJECT}»" and "Mac OS" not in text


def test_a_name_in_the_mail_is_no_link_and_no_novel():
    head = describe(_mail(GOOGLE, SUBJECT, ACCESS.format(app="evil.example")))[0].split("\n")[0]
    assert head.endswith("— evil[.]example")
    head = describe(_mail(GOOGLE, SUBJECT, ACCESS.format(app="a" * 200)))[0].split("\n")[0]
    assert len(head) < 120 and head.endswith("…")


async def test_the_same_mail_twice_is_one_alert_and_one_event(bot, mail_config, db, worker):
    twin = {"from": "security-noreply@linkedin.com", "subject": "New sign-in to your account", "text": ""}
    worker["events"] += [{"id": "evt:1", **twin}, {"id": "evt:2", **twin}]
    assert await _check(bot, mail_config, db) == 1
    worker["events"].append({"id": "evt:3", **twin})                           # the pair split by a poll
    assert await _check(bot, mail_config, db) == 0
    assert len(bot.messages) == 1 and sorted(worker["acked"]) == ["evt:1", "evt:2", "evt:3"]
    assert len(await db.recent_events()) == 1
    with sqlite3.connect(db._db_path) as conn:
        conn.execute("UPDATE security_events SET occurred_at = datetime('now', '-11 minutes')")
    worker["events"].append({"id": "evt:4", **twin})                           # later: another sign-in
    assert await _check(bot, mail_config, db) == 1


# The two mails LinkedIn sent about one sign-in, six seconds apart (links shortened).
BY_APP = """Hi Semyon,

You can finish signing in by following the instructions that we sent to your LinkedIn App.

When and where it happened:
Date:
{date}
Browser:
LinkedIn
Operating System:
iOS
Approximate Location:
Tashkent, Tashkent City, Uzbekistan
"""
BY_CODE = """Hi Semyon,

You can finish signing in by inputting the code generated by your authenticator app.

When and where this happened:
Date: {date}
Browser: LinkedIn
Operating System: iOS
Approximate Location: Tashkent, Tashkent City, Uzbekistan
"""


async def test_two_mails_about_one_sign_in_are_one_alert(bot, mail_config, db, worker):
    head = {"from": "security-noreply@linkedin.com", "subject": "Semyon, please verify your new device"}
    first, later = "December 15, 2026 at 6:16 AM (GMT)", "December 15, 2026 at 6:21 AM (GMT)"
    worker["events"] += [{"id": "evt:1", **head, "text": BY_APP.format(date=first)},
                         {"id": "evt:2", **head, "text": BY_CODE.format(date=first)}]
    assert await _check(bot, mail_config, db) == 1
    worker["events"].append({"id": "evt:3", **head, "text": BY_CODE.format(date=later)})      # tried again
    assert await _check(bot, mail_config, db) == 1


async def test_two_events_under_one_headline_are_two_alerts(bot, mail_config, db, worker):
    head = {"from": "security-noreply@linkedin.com", "subject": "Your password was changed"}
    link = "https://www.linkedin.com/psettings/sessions"
    worker["events"] += [{"id": "evt:1", **head, "text": f"When: 10:00, Tashkent {link}?trk=a1"},
                         {"id": "evt:2", **head, "text": f"When: 10:00,  Tashkent {link}?trk=b2"},     # its copy
                         {"id": "evt:3", **head, "text": f"When: 10:04, Lagos {link}?trk=c3"}]         # another one
    assert await _check(bot, mail_config, db) == 2 and len(bot.messages) == 2


async def test_the_window_of_a_copy_counts_from_the_alert(bot, mail_config, db, worker):
    twin = {"from": "security-noreply@linkedin.com", "subject": "New sign-in to your account", "text": ""}
    worker["events"].append({"id": "evt:1", **twin})
    await _check(bot, mail_config, db)
    with sqlite3.connect(db._db_path) as conn:
        conn.execute("UPDATE security_events SET occurred_at = datetime('now', '-9 minutes')")
    worker["events"].append({"id": "evt:2", **twin})
    assert await _check(bot, mail_config, db) == 0
    with sqlite3.connect(db._db_path) as conn:
        conn.execute("UPDATE security_events SET occurred_at = datetime(occurred_at, '-2 minutes')")
    worker["events"].append({"id": "evt:3", **twin})      # 2 minutes after the silent copy, 11 after the alert
    assert await _check(bot, mail_config, db) == 1


async def test_two_apps_at_once_are_two_alerts(bot, mail_config, db, worker):
    worker["events"] += [{"id": f"evt:{app}", "from": GOOGLE, "subject": SUBJECT, "text": ACCESS.format(app=app)}
                         for app in ("Mail helper", "Calendar helper")]
    assert await _check(bot, mail_config, db) == 2


async def test_a_twin_of_an_alert_that_did_not_go_out_is_told(bot, mail_config, db, worker, monkeypatch):
    twin = {"from": "security-noreply@linkedin.com", "subject": "Your password was changed", "text": ""}
    worker["events"] += [{"id": "evt:1", **twin}, {"id": "evt:2", **twin}]
    real, failed = notifier.send, []

    async def once(*args, **kwargs):
        if not failed:
            failed.append(1)
            raise RuntimeError("Telegram is down")
        return await real(*args, **kwargs)

    monkeypatch.setattr(notifier, "send", once)
    assert await _check(bot, mail_config, db) == 1 and len(bot.messages) == 1
    assert await _check(bot, mail_config, db) == 0 and len(bot.messages) == 1  # the first of the pair: told already
