"""📥 Входящие: the contact bot, the cards, the owner's answers, the daily lines, mail."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from bot import attention, classifier, connections, handlers, i18n, inbox, inbox_bot, monitors, notifier, ui
from bot import callbacks as cb
from bot.db import utc_stamp, utcnow
from bot.monitors import leaks, mail, replies
from tests.conftest import (
    ADMIN_ID,
    FakeBot,
    FakeMessage,
    buttons,
    conflict,
    forbidden,
    press,
    refuse_everything,
    refused_token,
    timed_out,
    waiting,
)

CYRILLIC = re.compile(r"[А-Яа-яЁё]")


class CardBot(FakeBot):
    """FakeBot that also records edits of the cards and the replies they got."""

    def __init__(self):
        super().__init__()
        self.replied_to: list[int | None] = []
        self.chats[ADMIN_ID] = SimpleNamespace(username="owner_name")

    async def send_message(self, chat_id, text, **kwargs):
        self.replied_to.append(getattr(kwargs.get("reply_parameters"), "message_id", None))
        return await super().send_message(chat_id, text, **kwargs)


class ContactBot:
    """The contact bot's Bot: what went to visitors, or the error Telegram gives."""

    def __init__(self, fail: Exception | None = None):
        self.sent: list[tuple[int, str]] = []
        self.fail = fail

    async def send_message(self, chat_id, text, **kwargs):
        if self.fail:
            raise self.fail
        self.sent.append((chat_id, text))


@pytest.fixture
def bot() -> CardBot:
    return CardBot()


@pytest.fixture(autouse=True)
def _not_held(monkeypatch):
    """Cards go at once unless a test says quiet hours hold them."""
    async def deferred(db, config, priority):
        return False
    monkeypatch.setattr(notifier, "deferred", deferred)


def claude(monkeypatch, answers: list):
    """classifier.make_client → a client that answers category/project JSON (or raises)."""
    calls = []

    class Messages:
        async def create(self, **kwargs):
            calls.append(kwargs)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=json.dumps(answer))], model="claude-x",
                usage=SimpleNamespace(input_tokens=10, output_tokens=3, iterations=None),
            )

    class Client:
        beta = SimpleNamespace(messages=Messages())

        async def close(self):
            pass

    monkeypatch.setattr(classifier, "make_client", lambda key: Client())
    return calls


def keyed(config):
    return dataclasses.replace(config, anthropic_api_key="sk-ant-" + "x" * 30)


async def visitor(bot, config, db, text="Не открывается страница", sender="7001", **kw) -> int:
    return await inbox.receive(bot, config, db, source=inbox.TG, sender=sender, text=text,
                               username=kw.pop("username", ""), name=kw.pop("name", "Анна"), lang="ru", **kw)


# ── Sorting ────────────────────────────────────────────────────────────────

async def test_without_a_claude_key_everything_is_new_and_urgent(bot, config, db):
    item_id = await visitor(bot, config, db, label="foundyou")
    item = await db.inbox_item(item_id)
    assert (item["category"], item["project"], item["urgent"]) == (inbox.UNSORTED, "foundyou", 1)
    assert "📥 Новое · FoundYou · из /foundyou" in bot.messages[0]
    assert bot.silent == [True]                 # a card, not a ring: no order and no ringing label


async def test_claude_sorts_and_only_text_and_label_leave(bot, config, db, monkeypatch):
    calls = claude(monkeypatch, [{"category": "bug", "project": "fingerprint"}])
    item_id = await inbox.receive(bot, keyed(config), db, source=inbox.TG, sender="7001", text="Сломалась проверка",
                                  username="anna_s", name="Анна Секретная", lang="ru", label="thanks")
    item = await db.inbox_item(item_id)
    assert (item["category"], item["project"]) == ("bug", "fingerprint")
    sent = json.dumps(calls[0]["messages"], ensure_ascii=False)
    assert "Сломалась проверка" in sent and "thanks" in sent
    assert "Секретная" not in sent and "anna_s" not in sent and "7001" not in sent


async def test_a_label_that_names_a_project_wins_and_a_bad_answer_is_unsorted(bot, config, db, monkeypatch):
    claude(monkeypatch, [{"category": "order", "project": "other"}, {"category": "nonsense", "project": "x"},
                         RuntimeError("down")])
    first = await db.inbox_item(await visitor(bot, keyed(config), db, sender="1", label="consulting"))
    assert (first["category"], first["project"]) == ("order", "site")
    second = await db.inbox_item(await visitor(bot, keyed(config), db, sender="2"))
    third = await db.inbox_item(await visitor(bot, keyed(config), db, sender="3"))
    assert second["category"] == third["category"] == inbox.UNSORTED


async def test_orders_and_consulting_ring_bugs_come_silent_questions_wait(bot, config, db, monkeypatch):
    claude(monkeypatch, [{"category": "order", "project": "site"}, {"category": "bug", "project": "site"},
                         {"category": "question", "project": "site"}, {"category": "thanks", "project": "site"},
                         {"category": "spam", "project": "other"}])
    config = keyed(config)
    for n in range(5):
        await visitor(bot, config, db, sender=str(n), label="collaborate" if n == 4 else "")
    assert len(bot.messages) == 3               # the order, the bug — and «spam» from /collaborate, a card all the same
    assert bot.silent == [False, True, True]    # but without a sound
    assert "📥 Новое · похоже на спам · сайт · из /collaborate" in bot.messages[-1]
    waiting = await db.inbox()
    assert [i["category"] for i in waiting] == ["order", "bug", "spam", "question", "thanks"]
    assert await db.inbox((inbox.SPAM,)) == []


# ── Cards ──────────────────────────────────────────────────────────────────

async def test_card_has_the_words_who_and_buttons_and_escapes_html(bot, config, db):
    item_id = await visitor(bot, config, db, text="<b>hi</b> https://evil.example/x", username="anna")
    text, markup = inbox.card(await db.inbox_item(item_id), ADMIN_ID, has_key=True)
    assert "&lt;b&gt;hi&lt;/b&gt;" in text and "Анна (@anna)" in text
    assert "https://evil.example" not in text                 # defanged: no clickable link from a stranger
    assert set(buttons(markup).values()) == {"✍️ Ответить", "💬 Черновик", "👤 Написать лично", "✅ Готово", "🚫 Спам"}
    assert any(b.url == "https://t.me/anna" for row in markup.inline_keyboard for b in row)


async def test_without_username_the_card_offers_an_invitation_and_mail_cards_differ(bot, config, db):
    tg = await db.inbox_item(await visitor(bot, config, db))
    assert "🤝 Позвать в личку" in buttons(inbox.buttons(tg, has_key=False)).values()
    mail_id = await inbox.receive(bot, config, db, source=inbox.MAIL, sender="a@b.org", text="Hello",
                                  subject="Offer")
    text, markup = inbox.card(await db.inbox_item(mail_id))
    assert "<code>a@b.org</code>" in text and "Тема: Offer" in text
    assert set(buttons(markup).values()) == {"✅ Ответил", "🚫 Спам"}


async def test_the_owner_testing_his_own_bot_is_told_so(bot, config, db):
    item_id = await visitor(bot, config, db, sender=str(ADMIN_ID))
    assert "(это ты — проверка)" in inbox.card(await db.inbox_item(item_id), ADMIN_ID)[0]


async def test_quiet_hours_hold_the_card_and_the_minute_job_sends_it(bot, config, db, monkeypatch):
    held = {"now": True}

    async def deferred(db, config, priority):
        return held["now"]
    monkeypatch.setattr(notifier, "deferred", deferred)
    item_id = await visitor(bot, config, db)
    assert bot.messages == [] and await inbox.flush(bot, config, db) == 0
    held["now"] = False
    assert await inbox.flush(bot, config, db) == 1
    assert (await db.inbox_item(item_id))["shown_at"] and await inbox.flush(bot, config, db) == 0


async def test_a_follow_up_goes_under_the_card_unless_past_the_rate_limit(bot, config, db):
    item_id = await visitor(bot, config, db)
    card_id = (await db.inbox_item(item_id))["card_id"]
    assert await visitor(bot, config, db, text="И ещё скриншот") == item_id
    assert "дописал(а)" in bot.messages[-1] and bot.replied_to[-1] == card_id
    assert (await db.inbox_by_message(len(bot.messages)))["id"] == item_id
    await visitor(bot, config, db, text="и ещё", quiet=True)
    assert len(bot.messages) == 2
    assert (await db.inbox_item(item_id))["text"].count(inbox.SEP) == 2


# ── The owner's answers ────────────────────────────────────────────────────

def reply_update(make_update, text: str, to: int):
    update = make_update(text=text)
    update.message.reply_to_message = SimpleNamespace(message_id=to)
    return update


async def test_a_reply_to_the_card_goes_to_the_visitor_and_closes_it(bot, config, db, make_update, make_context):
    item_id = await visitor(bot, config, db)
    card_id = (await db.inbox_item(item_id))["card_id"]
    context = make_context()
    contact = ContactBot()
    context.bot_data[inbox_bot.APP_KEY] = SimpleNamespace(bot=contact)
    update = reply_update(make_update, "Починил, спасибо!", card_id)
    await handlers.on_unknown_text(update, context)
    assert contact.sent == [(7001, "Починил, спасибо!")]
    assert update.message.replies == ["✅ Отправил: Анна."]
    item = await db.inbox_item(item_id)
    assert item["status"] == inbox.ANSWERED and await db.inbox() == []
    assert bot.edits[-1][0] == card_id and "✅ Отвечено" in bot.edits[-1][1] and bot.edits[-1][2] is None
    assert (await replies.voice(db))[-1]["reply"] == "Починил, спасибо!"


async def test_a_blocked_visitor_an_off_bot_and_mail_are_said_so(bot, config, db, make_update, make_context):
    tg = await visitor(bot, config, db)
    context = make_context()
    update = reply_update(make_update, "ответ", (await db.inbox_item(tg))["card_id"])
    await handlers.on_unknown_text(update, context)
    assert "не запущен" in update.message.replies[-1]
    assert (await db.inbox_item(tg))["status"] == inbox.WAITING
    context.bot_data[inbox_bot.APP_KEY] = SimpleNamespace(bot=ContactBot(forbidden("blocked")))
    await handlers.on_unknown_text(update, context)
    assert "остановил бота" in update.message.replies[-1]
    assert (await db.inbox_item(tg))["status"] == inbox.DONE
    mail_item = await inbox.receive(bot, config, db, source=inbox.MAIL, sender="a@b.org", text="Hi")
    update = reply_update(make_update, "ответ", (await db.inbox_item(mail_item))["card_id"])
    await handlers.on_unknown_text(update, context)
    assert "из почты" in update.message.replies[-1]


async def test_a_reply_to_anything_else_is_not_taken(bot, config, db, make_update, make_context):
    update = reply_update(make_update, "просто текст", 999)
    await handlers.on_unknown_text(update, make_context())
    assert update.message.replies[0] == handlers.t(handlers.NOT_UNDERSTOOD)


async def test_the_visitor_writing_again_after_an_answer_reopens_the_card(bot, config, db):
    item_id = await visitor(bot, config, db)
    await inbox.close(bot, config, db, item_id, inbox.ANSWERED)
    assert await visitor(bot, config, db, text="Спасибо, а ещё вопрос") == item_id
    item = await db.inbox_item(item_id)
    assert item["status"] == inbox.WAITING and item["resolved_at"] is None
    assert bot.edits[-1][2] is not None                     # buttons are back on the card
    await db.update_inbox(item_id, status=inbox.ANSWERED, updated_at=utc_stamp(utcnow() - timedelta(days=15)))
    assert await visitor(bot, config, db, text="Новая тема") != item_id


async def card_press(make_update, make_context, data: str, context=None):
    update, context = make_update(callback=data), context or make_context()
    marks = []

    async def edit_message_reply_markup(chat_id, message_id, reply_markup):
        marks.append(reply_markup)
    context.bot.edit_message_reply_markup = edit_message_reply_markup
    await handlers.on_callback(update, context)
    return update.callback_query, marks


async def test_card_buttons_reply_done_spam_and_back(bot, config, db, make_update, make_context):
    item_id = await visitor(bot, config, db)
    await card_press(make_update, make_context, f"{cb.INBOX}:r:{item_id}")
    assert "✍️ Ответ для Анна" in bot.messages[-1]
    assert (await db.inbox_by_message(len(bot.messages)))["id"] == item_id
    query, marks = await card_press(make_update, make_context, f"{cb.INBOX}:s:{item_id}")
    assert set(buttons(marks[-1])) == {f"{cb.INBOX}:S:{item_id}", f"{cb.INBOX}:b:{item_id}"}
    query, marks = await card_press(make_update, make_context, f"{cb.INBOX}:b:{item_id}")
    assert "✅ Готово" in buttons(marks[-1]).values()
    await card_press(make_update, make_context, f"{cb.INBOX}:S:{item_id}")
    assert (await db.inbox_item(item_id))["status"] == inbox.BLOCKED
    assert await visitor(bot, config, db, text="снова реклама") is None       # a blocked sender is kept nowhere
    other = await visitor(bot, config, db, sender="8002")
    query, _ = await card_press(make_update, make_context, f"{cb.INBOX}:k:{other}")
    assert (await db.inbox_item(other))["status"] == inbox.DONE
    query, _ = await card_press(make_update, make_context, f"{cb.INBOX}:k:{other}")
    assert query.answers[0]["text"].startswith("Уже закрыто")


async def test_invite_to_dm_goes_from_the_contact_bot_in_the_visitors_language(bot, config, db, make_update,
                                                                                make_context):
    item_id = await inbox.receive(bot, config, db, source=inbox.TG, sender="7001", text="Hi", lang="en")
    context = make_context()
    contact = ContactBot()
    context.bot_data[inbox_bot.APP_KEY] = SimpleNamespace(bot=contact)
    await card_press(make_update, make_context, f"{cb.INBOX}:i:{item_id}", context)
    assert contact.sent == [(7001, "If it's easier, write to me directly: @owner_name")]
    assert (await db.inbox_item(item_id))["status"] == inbox.DM
    other = await visitor(bot, config, db, sender="7002")
    bot.chats[ADMIN_ID] = SimpleNamespace(username=None)
    query, _ = await card_press(make_update, make_context, f"{cb.INBOX}:i:{other}", context)
    assert "нет @username" in query.answers[0]["text"]
    assert (await db.inbox_item(other))["status"] == inbox.WAITING


async def test_draft_button_writes_in_the_owners_voice(bot, config, db, make_update, make_context, monkeypatch):
    config = keyed(config)
    claude(monkeypatch, [{"category": "question", "project": "site"}])
    item_id = await visitor(bot, config, db)

    async def draft(config, db, item):
        return "Спасибо! [уточнить: когда]"
    monkeypatch.setattr(inbox, "draft", draft)
    context = make_context()
    context.bot_data["config"] = config
    await card_press(make_update, make_context, f"{cb.INBOX}:d:{item_id}", context)
    assert "<code>Спасибо! [уточнить: когда]</code>" in bot.messages[-1]
    assert (await db.inbox_by_message(len(bot.messages)))["id"] == item_id


async def test_open_brings_the_card_for_an_item_that_had_none(bot, config, db, make_update, make_context,
                                                             monkeypatch):
    config = keyed(config)
    claude(monkeypatch, [{"category": "thanks", "project": "site"}])
    item_id = await visitor(bot, config, db)
    assert bot.messages == []
    context = make_context()
    context.bot_data["config"] = config
    await card_press(make_update, make_context, f"{cb.INBOX}:o:{item_id}", context)
    assert "🙏 Спасибо" in bot.messages[-1] and bot.silent[-1]
    assert (await db.inbox_item(item_id))["card_id"] == len(bot.messages)


# ── The daily message ──────────────────────────────────────────────────────

async def test_daily_names_new_quiet_items_once_and_late_ones_once(bot, config, db, monkeypatch):
    claude(monkeypatch, [{"category": "question", "project": "site"}, {"category": "bug", "project": "site"}])
    config = keyed(config)
    question = await visitor(bot, config, db, sender="1")
    bug = await visitor(bot, config, db, sender="2")
    part = await inbox.daily(db, config)
    assert part.shown == [question] and part.reminded == []
    assert part.lines[0] == "🟠 Новые во «Входящих»: 1"
    assert await replies.remind(bot, config, db, also=part.lines)
    assert cb.INBOX in str(bot.markups[-1]) and "📥 Входящие" in bot.messages[-1]
    await inbox.mark_daily(db, part, "")
    assert (await inbox.daily(db, config)).lines == []
    await db.update_inbox(bug, asked_at=utc_stamp(utcnow() - timedelta(hours=25)))
    part = await inbox.daily(db, config)
    assert part.reminded == [bug] and "дольше 24 ч: 1 обращение" in part.lines[0]
    await inbox.mark_daily(db, part, "")
    assert (await inbox.daily(db, config)).lines == []
    assert not await replies.remind(bot, config, db, also=[])


# ── The screen and the token ───────────────────────────────────────────────

async def test_screen_lists_what_waits_and_how_to_connect(bot, config, db):
    screen = await ui.inbox_screen(db, config)
    assert "не подключён" in screen.text and "✅ Всё отвечено." in screen.text
    assert buttons(screen.keyboard)[cb.INBOX_TOKEN] == "🔑 Подключить бота"
    item_id = await visitor(bot, config, db)
    await db.set_setting(inbox_bot.USERNAME_KEY, "morgunovtech_bot")
    config = dataclasses.replace(config, inbox_bot_token="1:" + "a" * 35)
    screen = await ui.inbox_screen(db, config)
    assert "@morgunovtech_bot — ссылка t.me/morgunovtech_bot" in screen.text and "Ждут ответа: 1" in screen.text
    assert buttons(screen.keyboard)[f"{cb.INBOX}:o:{item_id}"] == "1"
    home = await ui.home(db, config)
    assert buttons(home.keyboard)[cb.INBOX] == "📥 Входящие · 1"


async def test_token_from_the_chat_starts_the_bot_or_is_refused(config, db, make_update, make_context,
                                                                monkeypatch):
    started = []

    async def start(app):
        started.append(app.bot_data["config"].inbox_bot_token)
        return "morgunovtech_bot" if app.bot_data["config"].inbox_bot_token == GOOD else None
    monkeypatch.setattr(inbox_bot, "start", start)
    GOOD, BAD = "123456:" + "A" * 35, "654321:" + "B" * 35
    context = make_context()
    for value in ("hello", config.bot_token):
        update = make_update(text=value)
        assert not await handlers._store_inbox_token(update, context, value)
        assert update.message.deleted                # a secret leaves the chat before any check
    update = make_update(text=BAD)
    assert not await handlers._store_inbox_token(update, context, BAD)
    assert config.inbox_bot_token is None and not await db.get_setting("conn_inbox_bot_token")
    update = make_update(text=GOOD)
    assert await handlers._store_inbox_token(update, context, GOOD)
    assert "✅ Бот @morgunovtech_bot работает" in update.message.replies[-1]
    assert config.inbox_bot_token == GOOD and await db.get_setting("conn_inbox_bot_token") == GOOD
    assert update.message.deleted
    update = make_update(text="-")
    assert await handlers._store_inbox_token(update, context, "-")
    assert config.inbox_bot_token is None


def test_bot_token_shape():
    assert connections.bot_token(" 123456:AAbb_cc-" + "d" * 25 + " ") == "123456:AAbb_cc-" + "d" * 25
    assert connections.bot_token("sk-ant-xxx") is None and connections.bot_token("123:short") is None


# ── The contact bot ────────────────────────────────────────────────────────

def written(text: str | None = "Привет", user_id: int = 7001, lang: str = "ru", caption=None):
    message = FakeMessage(text, user=SimpleNamespace(id=user_id, username="anna", full_name="Анна", language_code=lang))
    message.caption = caption
    return message


def contact_app(bot, config, db):
    return SimpleNamespace(bot_data={"config": config, "db": db, "owner_bot": bot, "visitors": inbox_bot.Visitors()})


async def test_start_greets_like_a_person_and_keeps_the_label(bot, config, db):
    context = contact_app(bot, config, db)
    update = written("/start consulting", lang="en")
    await inbox_bot.on_start(update, context)
    assert update.replies == [inbox_bot.TEXTS["en"]["hello"]]          # no AI line without a key
    assert context.bot_data["visitors"].labels == {7001: "consulting"}
    await inbox_bot.on_start(written("/start\nthanks now"), context)
    assert context.bot_data["visitors"].labels == {7001: "thanks"}
    context = contact_app(bot, keyed(config), db)
    update = written("/start ../../etc")
    await inbox_bot.on_start(update, context)
    assert update.replies[0].endswith(inbox_bot.TEXTS["ru"]["ai"])
    assert context.bot_data["visitors"].labels == {}


async def test_a_message_becomes_an_item_with_its_label_and_is_acknowledged_once_an_hour(bot, config, db):
    context = contact_app(bot, config, db)
    context.bot_data["visitors"].labels[7001] = "thanks"
    first = written("Опечатка на главной")
    await inbox_bot.on_message(first, context)
    second = written("И ещё одна")
    await inbox_bot.on_message(second, context)
    assert first.replies == ["Получил, отвечу здесь же."] and second.replies == []
    item = (await db.inbox())[0]
    assert item["label"] == "thanks" and item["username"] == "anna" and "И ещё одна" in item["text"]
    sticker = written(None)
    await inbox_bot.on_message(sticker, context)
    assert sticker.replies == ["Пока принимаю только текст."]
    photo = written(None, caption="Вот скриншот")
    await inbox_bot.on_message(photo, context)
    assert "Вот скриншот" in (await db.inbox())[0]["text"]


def test_rate_limit_and_ack_memory():
    visitors = inbox_bot.Visitors()
    assert visitors.should_ack(2, 5.0)          # the clock starts near zero on a fresh machine
    now = time.monotonic()
    assert [visitors.over_limit(1, now) for _ in range(inbox_bot.RATE + 1)] == [False] * inbox_bot.RATE + [True]
    assert not visitors.over_limit(1, now + inbox_bot.RATE_WINDOW + 1)
    assert visitors.should_ack(1, now) and not visitors.should_ack(1, now + 60)
    assert visitors.should_ack(1, now + inbox_bot.ACK_EVERY + 1)
    assert inbox_bot.lang_of("ru-RU") == "ru" and inbox_bot.lang_of("uz") == inbox_bot.lang_of(None) == "en"


def test_visitor_texts_are_the_same_in_both_languages():
    assert inbox_bot.TEXTS["ru"].keys() == inbox_bot.TEXTS["en"].keys()
    assert not CYRILLIC.search(" ".join(inbox_bot.TEXTS["en"].values()))
    assert inbox_bot.say("ru", "invite", username="s_mrgnv") == "Если удобно, напишите мне напрямую: @s_mrgnv"


# ── Mail ───────────────────────────────────────────────────────────────────

async def test_mail_to_the_inbox_address_becomes_an_item_and_the_rest_stays_security(bot, config, db,
                                                                                     monkeypatch):
    events = [
        {"id": "evt:1", "kind": "inbox", "from": "anna@example.org", "reply_to": "Anna@Work.example",
         "subject": "Сотрудничество", "text": "Хотим заказать аудит"},
        {"id": "evt:2", "from": "no-reply@accounts.google.com", "subject": "Вход в аккаунт", "text": ""},
    ]
    acked = []

    async def fetch(session, config):
        return events, None

    async def ack(session, config, ids):
        acked.extend(ids)

    async def handle(bot, config, db, mails):
        return 0, {m.id for m in mails}

    async def reach(*args):
        return None
    monkeypatch.setattr(mail, "_fetch", fetch)
    monkeypatch.setattr(mail, "_ack", ack)
    monkeypatch.setattr(mail, "handle", handle)
    monkeypatch.setattr(mail, "_track_reachability", reach)
    await mail.check(bot, config, db, session=None)
    assert acked == ["evt:1", "evt:2"]
    item = (await db.inbox())[0]
    assert (item["source"], item["sender"], item["subject"]) == (inbox.MAIL, "anna@work.example", "Сотрудничество")


# ── Storage ────────────────────────────────────────────────────────────────

async def test_prune_wipes_texts_after_90_days_and_rows_after_a_year(bot, config, db, tmp_path):
    old = await visitor(bot, config, db, sender="1")
    older = await visitor(bot, config, db, sender="2")
    fresh = await visitor(bot, config, db, sender="3")
    await db.update_inbox(old, updated_at=utc_stamp(utcnow() - timedelta(days=91)))
    await db.update_inbox(older, updated_at=utc_stamp(utcnow() - timedelta(days=366)))
    removed = await db.prune()
    assert removed["inbox_items"] == 2
    gone = await db.inbox_item(old)
    assert gone["status"] == inbox.EXPIRED and gone["text"] == gone["name"] == ""
    assert await db.inbox_item(older) is None and (await db.inbox_item(fresh))["text"]
    dest = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(dest)
    import aiosqlite
    async with aiosqlite.connect(dest) as copy:
        assert (await (await copy.execute("SELECT COUNT(*) FROM inbox_items")).fetchone())[0] == 0


async def test_the_contact_bots_token_is_a_secret(config, db):
    from bot import db as db_module
    assert "conn_inbox_bot_token" in db_module._SECRET_SETTINGS
    assert "9:" + "z" * 35 in dataclasses.replace(config, inbox_bot_token="9:" + "z" * 35).secrets()


# ── English ────────────────────────────────────────────────────────────────

async def test_the_owners_side_renders_in_english(bot, config, db, monkeypatch):
    item_id = await inbox.receive(bot, config, db, source=inbox.TG, sender="1", text="hello", name="Ann",
                                  label="thanks")
    mail_id = await inbox.receive(bot, config, db, source=inbox.MAIL, sender="a@b.org", text="hi", subject="x")
    i18n.set_language("en")
    try:
        for n in (item_id, mail_id):
            text, markup = inbox.card(await db.inbox_item(n), ADMIN_ID, has_key=True)
            shown = text + " ".join(buttons(markup).values())
            assert not CYRILLIC.search(shown), shown
        screen = await ui.inbox_screen(db, config)
        assert not CYRILLIC.search(screen.text + " ".join(buttons(screen.keyboard).values())), screen.text
        await db.update_inbox(item_id, asked_at=utc_stamp(utcnow() - timedelta(days=2)), shown_at=utc_stamp(utcnow()))
        part = await inbox.daily(db, config)
        assert part.lines and not CYRILLIC.search(" ".join(part.lines))
        assert not CYRILLIC.search(ui.prompt_text("inbox_token"))
    finally:
        i18n.set_language("ru")


async def test_every_inbox_button_has_a_route(bot, config, db, make_update, make_context):
    await press(make_update, make_context, cb.INBOX)
    item_id = await visitor(bot, config, db)
    for action in ("x", "o"):
        query, _ = await card_press(make_update, make_context, f"{cb.INBOX}:{action}:{item_id}")
    query, _ = await card_press(make_update, make_context, f"{cb.INBOX}:k:99999")
    assert query.answers[0]["text"] == "Этого обращения больше нет."


# ── What the review found (PR #179) ────────────────────────────────────────

async def test_the_models_spam_does_not_block_the_sender(bot, config, db, monkeypatch):
    claude(monkeypatch, [{"category": "spam", "project": "other"}, {"category": "order", "project": "site"}])
    config = keyed(config)
    first = await visitor(bot, config, db, text="Купите SEO")
    assert (await db.inbox_item(first))["status"] == inbox.SPAM
    second = await visitor(bot, config, db, text="На самом деле хочу заказать сайт")
    assert second not in (None, first) and (await db.inbox_item(second))["category"] == "order"


# ── The calls to Claude are bounded (1.38.2) ───────────────────────────────

def spam_forever(monkeypatch, category: str = "spam"):
    """A Claude that files everything away; the calls it took."""
    calls = []

    class Messages:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=json.dumps({"category": category, "project": "other"}))],
                model="claude-x", usage=SimpleNamespace(input_tokens=10, output_tokens=3, iterations=None),
            )

    class Client:
        beta = SimpleNamespace(messages=Messages())

        async def close(self):
            pass

    monkeypatch.setattr(classifier, "make_client", lambda key: Client())
    return calls


async def test_a_sender_filed_as_spam_twice_costs_no_more_calls(bot, config, db, monkeypatch):
    """Until 1.38.2 every message of a sender the model had filed as spam was a new
    item and a new call: 200 messages — 200 calls, and not a word to the owner."""
    calls = spam_forever(monkeypatch)
    context = contact_app(bot, keyed(config), db)
    for n in range(200):
        await inbox_bot.on_message(written(f"Buy crypto {n}"), context)
    assert len(calls) == inbox.FILED_AFTER == 2          # the first, and one more look: the model files a message
    spam = await db.inbox((inbox.SPAM,))
    assert len(spam) == 2 and "Buy crypto 199" in spam[0]["text"] + spam[1]["text"] and bot.messages == []
    assert await db.counter(inbox.SORTED_KEY, utcnow().date().isoformat()) == 2

    # The next day the sender is looked at again; a ringing label is always looked at.
    for item in spam:
        await db.update_inbox(item["id"], asked_at=utc_stamp(utcnow() - inbox.FILED))
    await visitor(bot, keyed(config), db, text="Здравствуйте, хочу заказать аудит")
    assert len(calls) == 3
    await visitor(bot, keyed(config), db, text="ещё раз")
    await visitor(bot, keyed(config), db, text="и ещё", label="consulting")
    assert len(calls) == 5


async def test_filing_never_silences_someone_the_owner_answered(bot, config, db, monkeypatch):
    calls = spam_forever(monkeypatch)
    config = keyed(config)
    first = await visitor(bot, config, db, text="привет")
    second = await visitor(bot, config, db, text="есть кто?")
    assert first != second and len(calls) == 2
    await inbox.close(bot, config, db, second, inbox.ANSWERED)          # the owner opened the card and answered
    assert await visitor(bot, config, db, text="Спасибо! А сколько стоит?") == second
    assert (await db.inbox_item(second))["status"] == inbox.WAITING     # a conversation again, as before
    await inbox.close(bot, config, db, second, inbox.DONE)
    third = await visitor(bot, config, db, text="и ещё вопрос")
    assert third not in (first, second) and len(calls) == 3             # closed by the owner: sorted anew


async def test_mail_after_service_mail_twice_takes_its_category_without_a_call(bot, config, db, monkeypatch):
    calls = spam_forever(monkeypatch, "service")
    config = keyed(config)
    for n in range(5):
        await inbox.from_mail(bot, config, db, {"id": f"evt:{n}", "from": "news@shop.example", "text": f"Sale {n}"})
    await inbox.from_mail(bot, config, db, {"id": "evt:x", "from": "anna@b.org", "text": "Вопрос"})   # someone else
    assert len(calls) == 3
    filed = await db.inbox((inbox.SERVICE,))
    assert len(filed) == 6 and {i["category"] for i in filed} == {"service"}      # every mail is still an item
    # The day is counted from the last verdict, not from the last mail.
    assert len({i["asked_at"] for i in filed if i["sender"] == "news@shop.example"}) <= 2


async def test_past_the_rate_limit_claude_is_not_asked(bot, config, db, monkeypatch):
    calls = spam_forever(monkeypatch)
    item_id = await visitor(bot, keyed(config), db, quiet=True)
    item = await db.inbox_item(item_id)
    assert calls == [] and (item["category"], item["status"], item["urgent"]) == (inbox.UNSORTED, inbox.WAITING, 1)
    assert await inbox.flush(bot, keyed(config), db) == 1               # never lost: a card with the minute job


async def test_the_daily_limit_leaves_the_rest_unsorted_and_says_so_once(bot, config, db, monkeypatch):
    calls = claude(monkeypatch, [{"category": "question", "project": "site"}] * 2)
    limited = dataclasses.replace(keyed(config), inbox_daily_limit=2)
    for sender in ("1", "2", "3", "4"):
        await visitor(bot, limited, db, sender=sender)
    items = await db.inbox()
    assert len(calls) == 2 and [i["category"] for i in items].count(inbox.UNSORTED) == 2
    assert all(i["card_id"] for i in items if i["category"] == inbox.UNSORTED)   # as without a key: a card at once
    said = [m for m in bot.messages if m.startswith("🟠 Входящие: дневной лимит сортировки (2) исчерпан")]
    assert len(said) == 1 and "Что делать:" in said[0]

    # A new UTC day starts the count again; 0 is no limit; without a key there is nothing to limit.
    await db.set_setting(inbox.SORTED_KEY, "2020-01-01:2")
    assert not await inbox.over_daily_limit(bot, limited, db)
    await db.set_setting(inbox.SORTED_KEY, f"{utcnow().date().isoformat()}:500")
    assert await inbox.over_daily_limit(bot, limited, db)
    assert len([m for m in bot.messages if m.startswith("🟠 Входящие")]) == 1       # once a day
    assert not await inbox.over_daily_limit(bot, dataclasses.replace(limited, inbox_daily_limit=0), db)
    assert not await inbox.over_daily_limit(bot, dataclasses.replace(config, inbox_daily_limit=2), db)


async def test_every_mail_is_its_own_item_and_a_retried_event_is_taken_once(bot, config, db):
    raw = {"id": "evt:1", "from": "a@b.org", "subject": "Вопрос", "text": "Как?"}
    assert await inbox.from_mail(bot, config, db, raw)
    assert await inbox.from_mail(bot, config, db, raw)               # the ack failed: the same event again
    await inbox.from_mail(bot, config, db, {**raw, "id": "evt:2", "subject": "Заказ", "text": "Хочу аудит"})
    items = await db.inbox()
    assert [i["subject"] for i in items] == ["Вопрос", "Заказ"] and items[0]["text"] == "Как?"


async def test_a_long_conversation_keeps_the_newest_words_and_the_card_fits(bot, config, db):
    item_id = await visitor(bot, config, db, text="а" * 3990)
    await visitor(bot, config, db, text="последнее слово")
    item = await db.inbox_item(item_id)
    assert item["text"].endswith("последнее слово") and len(item["text"]) <= inbox.TEXT_LEN
    mail_id = await inbox.receive(bot, config, db, source=inbox.MAIL, sender="a@b.org", text="x" * 4000,
                                  subject="s" * 500)
    text, _ = inbox.card(await db.inbox_item(mail_id))
    assert len(text) < 4096


async def test_past_the_rate_limit_a_new_item_waits_for_the_minute_job(bot, config, db):
    item_id = await visitor(bot, config, db, quiet=True)
    assert bot.messages == [] and await inbox.flush(bot, config, db) == 1
    assert (await db.inbox_item(item_id))["card_id"]


async def test_under_mute_a_follow_up_only_edits_the_card(bot, config, db, monkeypatch):
    item_id = await visitor(bot, config, db)

    async def deferred(db, config, priority):
        return True
    monkeypatch.setattr(notifier, "deferred", deferred)
    await visitor(bot, config, db, text="ещё")
    assert len(bot.messages) == 1 and "ещё" in bot.edits[-1][1]
    assert bot.edits[-1][0] == (await db.inbox_item(item_id))["card_id"]


async def test_a_message_that_came_while_the_answer_was_sending_stays_waiting(bot, config, db):
    item_id = await visitor(bot, config, db)
    seen = (await db.inbox_item(item_id))["updated_at"]
    await db.update_inbox(item_id, updated_at=utc_stamp(utcnow() + timedelta(seconds=1)))
    item = await inbox.close(bot, config, db, item_id, inbox.ANSWERED, seen=seen)
    assert item["status"] == inbox.WAITING


async def test_a_held_urgent_card_is_not_spent_on_the_daily_line(bot, config, db, monkeypatch):
    async def deferred(db, config, priority):
        return True
    monkeypatch.setattr(notifier, "deferred", deferred)
    await visitor(bot, config, db)
    assert (await inbox.daily(db, config)).lines == []


def test_a_long_reminder_is_cut_between_whole_lines():
    lines = [f"<b>{n}</b> " + "x" * 300 for n in range(30)]
    text = replies._fit(lines)
    assert len(text) <= replies.MESSAGE_LIMIT and text.endswith("«📥 Входящие».")
    assert text.count("<b>") == text.count("</b>")


async def test_a_blocked_sender_gets_no_answer_and_an_answer_never_lifts_a_block(bot, config, db, make_update,
                                                                                  make_context):
    item_id = await visitor(bot, config, db)
    card_id = (await db.inbox_item(item_id))["card_id"]
    await inbox.close(bot, config, db, item_id, inbox.BLOCKED)
    context = make_context()
    contact = ContactBot()
    context.bot_data[inbox_bot.APP_KEY] = SimpleNamespace(bot=contact)
    update = reply_update(make_update, "ответ", card_id)
    await handlers.on_unknown_text(update, context)
    assert contact.sent == [] and "в спаме" in update.message.replies[-1]
    item = await inbox.close(bot, config, db, item_id, inbox.ANSWERED)
    assert item["status"] == inbox.BLOCKED


async def test_a_mail_cut_short_by_a_restart_is_sorted_on_the_retry(bot, config, db):
    item_id = await db.add_inbox(inbox.MAIL, "a@b.org", "Хочу заказать", subject="Заказ", ref="evt:9")
    assert await inbox.from_mail(bot, config, db, {"id": "evt:9", "from": "a@b.org", "text": "Хочу заказать"})
    item = await db.inbox_item(item_id)
    assert item["category"] == inbox.UNSORTED and item["urgent"] == 1 and item["card_id"]
    assert len(await db.inbox()) == 1


async def test_a_retry_keeps_the_owners_decision_and_any_block_covers_every_card(bot, config, db, make_update,
                                                                                  make_context):
    item_id = await db.add_inbox(inbox.MAIL, "a@b.org", "Привет", ref="evt:7")
    await db.update_inbox(item_id, status=inbox.DONE)
    await inbox.from_mail(bot, config, db, {"id": "evt:7", "from": "a@b.org", "text": "Привет"})
    assert (await db.inbox_item(item_id))["status"] == inbox.DONE
    old = await visitor(bot, config, db)
    old_card = (await db.inbox_item(old))["card_id"]
    await inbox.close(bot, config, db, old, inbox.DONE)
    await db.update_inbox(old, updated_at=utc_stamp(utcnow() - timedelta(days=20)))
    newer = await visitor(bot, config, db, text="снова")
    await inbox.close(bot, config, db, newer, inbox.BLOCKED)
    context = make_context()
    contact = ContactBot()
    context.bot_data[inbox_bot.APP_KEY] = SimpleNamespace(bot=contact)
    update = reply_update(make_update, "ответ", old_card)
    await handlers.on_unknown_text(update, context)
    assert contact.sent == [] and "в спаме" in update.message.replies[-1]


async def test_the_owners_own_test_is_never_filed_away_as_spam(bot, config, db, monkeypatch):
    claude(monkeypatch, [{"category": "spam", "project": "other"}, {"category": "spam", "project": "other"}])
    config = keyed(config)
    mine = await visitor(bot, config, db, text="проверка", sender=str(config.admin_chat_id))
    item = await db.inbox_item(mine)
    assert item["status"] == inbox.WAITING and item["card_id"] and "(это ты — проверка)" in bot.messages[-1]
    theirs = await visitor(bot, config, db, text="проверка", sender="7002")
    assert (await db.inbox_item(theirs))["status"] == inbox.SPAM


# ── Nothing is lost in silence (1.46.0) ────────────────────────────────────

async def test_mail_filed_by_the_model_is_named_once_in_the_daily_message(bot, config, db, monkeypatch):
    spam_forever(monkeypatch, "service")
    config = keyed(config)
    for n in range(3):
        await inbox.from_mail(bot, config, db, {"id": f"evt:{n}", "from": "news@shop.example", "subject": f"Sale <{n}>",
                                                "text": "x"})
    await inbox.from_mail(bot, config, db, {"id": "evt:h", "from": "anna@b.org", "text": "Приглашаем выступить"})
    await visitor(bot, config, db, text="Buy crypto")                   # the contact bot's spam stays a count
    assert bot.messages == []
    part = await inbox.daily(db, config)
    text = "\n".join(part.lines)
    assert part.lines[0] == "🟠 Письма, которые я отложил как спам или служебные: 4"
    assert "«Sale &lt;2&gt;» ×3" in text and "«Приглашаем выступить»" in text and "crypto" not in text
    assert "из почты" in text and "открой карточку" not in text         # nothing here is answered with a card
    await inbox.mark_daily(db, part, await replies.remind(bot, config, db, also=part.lines))
    assert (await inbox.daily(db, config)).lines == []


async def test_filed_newsletters_and_the_owners_own_tests_are_not_named(bot, config, db, monkeypatch):
    spam_forever(monkeypatch, "service")
    config = dataclasses.replace(keyed(config), mailbox_address="Me@box.example")
    await db.set_setting(leaks.EMAILS_KEY, "own@b.org")
    for n, sender in enumerate(("no-reply@mail.proton.me", "noreply@x.org", "news-noreply@google.com", "no-reply+a1@x.org",
                                "donotreply@x.org", "newsletter@x.org", "me@box.example", "own@b.org")):
        await inbox.from_mail(bot, config, db, {"id": f"evt:{n}", "from": sender, "subject": "Hi", "text": "x"})
    assert (await inbox.daily(db, config)).lines == []
    assert len(await db.inbox((inbox.SERVICE,))) == 8                    # still on the 📥 screen
    for n, sender in enumerate(("noreen@x.org", "reply@x.org", "anna.noreplyova@x.org")):       # people
        await inbox.from_mail(bot, config, db, {"id": f"evt:p{n}", "from": sender, "subject": "Hi", "text": "x"})
    assert (await inbox.daily(db, config)).lines[0] == "🟠 Письма, которые я отложил как спам или служебные: 3"


async def test_filed_mail_that_did_not_fit_is_named_the_next_day(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    many = inbox.DAILY_SHOWN + 3
    for n in range(many):
        await inbox.from_mail(bot, keyed(config), db, {"id": f"evt:{n}", "from": f"a{n}@b.org", "text": "x"})
    part = await inbox.daily(db, config)
    assert "…и ещё отправителей: 3 — назову завтра" in part.lines
    monkeypatch.setattr(replies, "MESSAGE_LIMIT", 250)             # a long day: the message is cut
    sent = await replies.remind(bot, config, db, also=part.lines)
    await inbox.mark_daily(db, part, sent)
    first = {n for n in range(many) if f"a{n}@" in sent}
    monkeypatch.undo()
    assert 0 < len(first) < inbox.DAILY_SHOWN
    rest = await inbox.daily(db, config)
    text = "\n".join(rest.lines)
    assert rest.lines[0].endswith(f": {many - len(first)}") and not any(f"a{n}@" in text for n in first)


async def test_two_senders_that_read_the_same_are_named_one_by_one(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    for n in "xy":
        await inbox.from_mail(bot, keyed(config), db, {"id": f"evt:{n}", "from": "a" * 59 + f"{n}@b.org", "text": "Hi"})
    part = await inbox.daily(db, config)
    (line, first), (same, _) = part.filed
    assert line == same
    await inbox.mark_daily(db, part, f"{part.lines[0]}\n{line}")     # the second line was cut off
    assert [i["id"] for i in await db.inbox((inbox.SPAM,)) if i["shown_at"]] == first


async def test_a_reminder_that_names_mail_survives_a_full_night_queue(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    await inbox.from_mail(bot, keyed(config), db, {"id": "evt:1", "from": "a@b.org", "text": "x"})

    async def deferred(*args):
        return True
    monkeypatch.setattr(notifier, "deferred", deferred)
    part = await inbox.daily(db, config)
    await inbox.mark_daily(db, part, await replies.remind(bot, config, db, also=part.lines))
    for n in range(105):
        await notifier.send(bot, config, db, f"other {n}")
    assert any("отложил как спам" in row["text"] for row in await db.peek_notifications())


async def test_mail_of_a_sender_the_owner_marked_spam_is_not_named(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    await inbox.from_mail(bot, keyed(config), db, {"id": "evt:1", "from": "a@b.org", "text": "x"})
    second = await db.add_inbox(inbox.MAIL, "a@b.org", "y")
    await db.update_inbox(second, status=inbox.BLOCKED)
    assert (await inbox.daily(db, config)).lines == []


async def test_a_ringing_label_brings_a_card_to_an_open_question_too(bot, config, db, monkeypatch):
    item_id = await db.add_inbox(inbox.TG, "500", "Как пользоваться?")
    await db.update_inbox(item_id, category="question", shown_at=utc_stamp(utcnow()), reminded_at=utc_stamp(utcnow()))
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Хочу заказать", label="consulting")
    assert len(bot.messages) == 1 and "Хочу заказать" in bot.messages[0] and "из /consulting" in bot.messages[0]
    assert bot.silent == [False]
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Ещё", label="consulting")
    assert len(bot.messages) == 2                                   # words under the card, not a second card


@pytest.mark.parametrize("before, category, label", [("", "question", "consulting"), ("consulting", "question", "consulting"),
                                                     ("consulting", "question", ""), ("", "order", "")])
async def test_an_order_at_night_under_an_old_card_brings_a_card_in_the_morning(bot, config, db, monkeypatch,
                                                                                before, category, label):
    item_id = await db.add_inbox(inbox.TG, "500", "Как пользоваться?", label=before)
    stamp = utc_stamp(utcnow())
    await db.update_inbox(item_id, category=category, card_id=77, shown_at=stamp, reminded_at=stamp)
    night = True

    async def deferred(*args):
        return night
    monkeypatch.setattr(notifier, "deferred", deferred)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Хочу заказать", label=label)
    assert bot.messages == [] and await inbox.flush(bot, config, db) == 0
    night = False
    assert await inbox.flush(bot, config, db) == 1
    assert "Хочу заказать" in bot.messages[0] and bot.silent == [False]


async def test_a_follow_up_telegram_did_not_take_comes_as_a_card(bot, config, db, monkeypatch):
    item_id = await db.add_inbox(inbox.TG, "500", "Вопрос", label="consulting")
    await db.update_inbox(item_id, category="question", urgent=1, card_id=77, shown_at=utc_stamp(utcnow()))
    send = bot.send_message

    async def refused(*args, **kwargs):
        raise timed_out()
    monkeypatch.setattr(bot, "send_message", refused)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Готов заказать")
    monkeypatch.setattr(bot, "send_message", send)
    assert await inbox.flush(bot, config, db) == 1 and "Готов заказать" in bot.messages[0]


async def test_old_filed_mail_is_not_brought_up(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    await inbox.from_mail(bot, keyed(config), db, {"id": "evt:1", "from": "a@b.org", "text": "x"})
    item = (await db.inbox((inbox.SPAM,)))[0]
    await db.update_inbox(item["id"], updated_at=utc_stamp(utcnow() - inbox.FILED_NAMED - timedelta(days=1)))
    assert (await inbox.daily(db, config)).lines == []


class Contact:
    """The contact bot as watch() sees it: up or down as the test says."""

    def __init__(self, monkeypatch, bot, config, db):
        self.config = dataclasses.replace(config, inbox_bot_token="1:" + "a" * 35)
        self.app = SimpleNamespace(bot=bot, bot_data={"config": self.config, "db": db})
        self.error: Exception | None = None
        self.starts = 0
        contact = self

        class App:
            def __init__(self):
                self.running, self.polling = False, SimpleNamespace(error=None, error_at=0.0)
                self.bot = SimpleNamespace(me=self.me, get_me=self.me)

            async def me(self):
                if contact.error:
                    raise contact.error
                await asyncio.sleep(0)
                return SimpleNamespace(username="morgunovtech_bot")

            def start(self, allowed_updates, at_once):
                self.running = True

            async def close(self):
                self.running = False

        def build(config, db, owner_bot):
            self.starts += 1
            return App()
        monkeypatch.setattr(inbox_bot, "build", build)

    def polling_failed(self, error: Exception) -> None:
        polling = inbox_bot.running(self.app.bot_data).polling
        polling.error, polling.error_at = error, time.monotonic()

    async def watch(self, times: int = 1):
        for _ in range(times):
            await inbox_bot.watch(self.app)


async def test_a_refused_token_is_told_once_and_the_recovery_too(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = refused_token()
    await contact.watch(3)
    assert contact.starts == 3 and len(bot.messages) == 1          # tried again every time, said once
    assert bot.messages[0].startswith("🟠 Бот для сайтов не работает: Telegram не принимает его токен")
    assert bot.silent == [True] and cb.INBOX in str(bot.markups[0])
    screen = await ui.inbox_screen(db, contact.config)
    assert "не принимает его токен" in screen.text
    assert any("Бот для сайтов не работает" in i.text for i in await attention.items(db, contact.config))
    contact.error = None
    await contact.watch(2)
    assert contact.starts == 4 and len(bot.messages) == 1          # it runs: the next look only asks who it is
    [(message_id, text, _)] = bot.edits                            # the end is written into the notice itself
    assert message_id == 1 and text.startswith("✅ Бот для сайтов снова работает") and "\nБыло:\n🟠 Бот для" in text
    assert "@morgunovtech_bot" in (await ui.inbox_screen(db, contact.config)).text
    assert await inbox_bot.down(db, contact.config) is None


async def test_a_short_network_failure_is_nobodys_business(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = timed_out()
    await contact.watch(inbox_bot.ALERT_AFTER - 1)
    contact.error = None
    await contact.watch()
    assert bot.messages == []
    contact.error = timed_out()                                     # a running one that stops answering
    await contact.watch(inbox_bot.ALERT_AFTER)
    assert len(bot.messages) == 1 and "не получается связаться с Telegram" in bot.messages[0]
    assert contact.starts == inbox_bot.ALERT_AFTER                 # its polling goes on by itself: not restarted


async def test_a_token_used_elsewhere_is_an_outage_though_the_bot_answers(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    await contact.watch()
    for _ in range(inbox_bot.ALERT_AFTER):
        contact.polling_failed(conflict())
        await contact.watch()
    assert len(bot.messages) == 1 and "использует другая программа" in bot.messages[0]
    assert "другая программа" in (await ui.inbox_screen(db, contact.config)).text
    monkeypatch.setattr(inbox_bot, "POLL_ERROR_LASTS", 0)          # no error for a while: over
    await contact.watch()
    assert (len(bot.messages), len(bot.edits), contact.starts) == (1, 1, 1)


async def test_a_refused_token_is_told_after_a_lost_connection_too(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = timed_out()
    await contact.watch(inbox_bot.ALERT_AFTER)
    contact.error = refused_token()
    await contact.watch(2)
    contact.error = timed_out()
    await contact.watch(2)
    assert len(bot.messages) == 2 and "не принимает его токен" in bot.messages[1]


async def test_a_look_and_a_new_token_never_leave_two_bots(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    built = []
    build = inbox_bot.build
    monkeypatch.setattr(inbox_bot, "build", lambda *a: built.append(build(*a)) or built[-1])
    await asyncio.gather(inbox_bot.watch(contact.app), inbox_bot.start(contact.app), inbox_bot.watch(contact.app))
    assert [app.running for app in built].count(True) == 1
    assert inbox_bot.running(contact.app.bot_data) is built[-1]


async def test_a_new_token_waits_for_the_old_ones_outage_to_be_written_down(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = refused_token()
    set_setting, changing = db.set_setting, []

    async def replaced_meanwhile(key, value):
        if key == inbox_bot.FAILS and not changing:                # the owner sends a good token right now
            contact.error = None
            object.__setattr__(contact.config, "inbox_bot_token", "2:" + "b" * 35)   # as connections.save does
            changing.append(asyncio.create_task(inbox_bot.start(contact.app)))
            await asyncio.sleep(0.01)
        await set_setting(key, value)
    monkeypatch.setattr(db, "set_setting", replaced_meanwhile)
    await contact.watch()
    assert await changing[0] == "morgunovtech_bot"
    assert bot.messages == [] and not await db.get_setting(inbox_bot.FAIL_ERROR)


async def test_the_notices_switched_off_leave_the_checks_and_the_screens(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    await monitors.set_switch(db, inbox_bot.MONITOR_ID, False)
    contact.error = refused_token()
    await contact.watch(2)
    assert bot.messages == [] and contact.starts == 2
    assert "не принимает его токен" in (await ui.inbox_screen(db, contact.config)).text
    contact.error = None
    await contact.watch(2)
    assert bot.messages == [] and await inbox_bot.down(db, contact.config) is None


async def test_the_checks_screen_shows_the_contact_bot(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    assert "✅ Бот для сайтов — сбоев не вижу" in (await ui.checks_screen(db, contact.config)).text
    contact.error = refused_token()
    await contact.watch()
    assert "🟠 Бот для сайтов — не работает" in (await ui.checks_screen(db, contact.config)).text
    assert f"{cb.MONITORS}:{inbox_bot.MONITOR_ID}:off" in str(bot.markups[0])


async def test_a_token_revoked_while_running_is_noticed_and_the_bot_starts_anew(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    await contact.watch()
    contact.error = refused_token()
    await contact.watch()
    assert inbox_bot.running(contact.app.bot_data) is None and len(bot.messages) == 1
    contact.error = None
    await contact.watch()                                          # started: the ✅ waits for the next look
    assert bot.edits == [] and "не принимает" in (await ui.inbox_screen(db, contact.config)).text
    await contact.watch()
    assert inbox_bot.running(contact.app.bot_data) is not None and len(bot.edits) == 1


async def test_a_notice_telegram_did_not_take_waits_for_it(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = refused_token()
    with monkeypatch.context() as patch:
        patch.setattr(bot, "send_message", refuse_everything)
        await contact.watch(2)
    assert await inbox_bot.down(db, contact.config) and len(await waiting(db)) == 1
    await notifier.flush_outbox(bot, config, db)
    [text] = bot.messages
    assert text.startswith("⏳ Задержалось с ") and "🟠 Бот для сайтов не работает" in text


async def test_a_bot_switched_off_by_the_owner_is_not_an_outage(bot, config, db, monkeypatch):
    contact = Contact(monkeypatch, bot, config, db)
    contact.error = refused_token()
    await contact.watch()
    contact.app.bot_data["config"] = config                       # «-» in the chat: no token any more
    await inbox_bot.start(contact.app)
    await contact.watch(2)
    assert len(bot.messages) == 1 and not await db.get_setting(inbox_bot.FAIL_ALERTED)


async def test_the_outage_and_the_filed_mail_render_in_english(bot, config, db, monkeypatch):
    spam_forever(monkeypatch)
    await inbox.from_mail(bot, keyed(config), db, {"id": "evt:1", "from": "a@b.org", "subject": "Hi", "text": "x"})
    contact = Contact(monkeypatch, bot, config, db)
    i18n.set_language("en")
    try:
        assert not CYRILLIC.search(" ".join((await inbox.daily(db, config)).lines))
        for error, looks in ((refused_token(), 1), (conflict(), inbox_bot.ALERT_AFTER),
                             (timed_out(), inbox_bot.ALERT_AFTER)):
            contact.error = error
            await contact.watch(looks)
            assert not CYRILLIC.search((await ui.inbox_screen(db, contact.config)).text)
            contact.error = None
            await contact.watch(2)
        texts = bot.messages + [text for _, text, _ in bot.edits]
        assert len(texts) == 6 and not CYRILLIC.search(" ".join(texts))
    finally:
        i18n.set_language("ru")


async def test_a_visitor_who_goes_on_with_an_old_conversation_wrote_this_week(bot, config, db):
    await visitor(bot, config, db)
    day = timedelta(days=1)
    await db._run("UPDATE inbox_arrivals SET at = datetime('now', '-10 days')")
    await db._run("UPDATE inbox_items SET created_at = datetime('now', '-10 days')")
    assert await db.inbox_arrived(utcnow() - day, utcnow() + day) == []
    await visitor(bot, config, db, text="А ещё вопрос")
    await visitor(bot, config, db, text="И ещё")
    assert await db.inbox_arrived(utcnow() - day, utcnow() + day) == ["7001"]
    assert await db.inbox_arrived(utcnow() - 11 * day, utcnow() - 9 * day) == ["7001"]    # and that week too
    # A database from before 1.47.0 knows when a conversation began.
    await db._run("DROP TABLE inbox_arrivals")
    await db._run("PRAGMA user_version = 0")                                              # it has no number
    await db.init()
    assert await db.inbox_arrived(utcnow() - 11 * day, utcnow() - 9 * day) == ["7001"]


@pytest.mark.parametrize("error", [timed_out(), forbidden()])
async def test_a_follow_up_to_a_quiet_card_is_not_lost_either(bot, config, db, monkeypatch, error):
    """A bug report, no ringing label: Telegram away or the chat closed, then the words come with the card."""
    item_id = await db.add_inbox(inbox.TG, "500", "Не открывается", label="thanks")
    await db.update_inbox(item_id, category="bug", card_id=77, shown_at=utc_stamp(utcnow()))
    send = bot.send_message

    async def refused(*args, **kwargs):
        raise error
    monkeypatch.setattr(bot, "send_message", refused)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Вот как повторить")
    assert await inbox.flush(bot, config, db) == 0                      # Telegram is away: no broken job
    monkeypatch.setattr(bot, "send_message", send)
    assert await inbox.flush(bot, config, db) == 1 and "Вот как повторить" in bot.messages[0] and bot.silent == [True]


async def test_a_card_that_breaks_the_bot_is_no_outage(bot, config, db, monkeypatch):
    item_id = await db.add_inbox(inbox.TG, "500", "Вопрос", label="consulting")
    await db.update_inbox(item_id, category="question", urgent=1)

    async def broken(*args, **kwargs):
        raise KeyError("x")
    monkeypatch.setattr(inbox, "deliver", broken)
    with pytest.raises(KeyError):
        await inbox.flush(bot, config, db)


async def test_words_added_at_night_to_a_card_that_cannot_be_edited_come_after_it(bot, config, db, monkeypatch):
    item_id = await db.add_inbox(inbox.TG, "500", "Не открывается", label="thanks")
    await db.update_inbox(item_id, category="bug", card_id=77, shown_at=utc_stamp(utcnow()))
    night = True

    async def deferred(*args):
        return night
    monkeypatch.setattr(notifier, "deferred", deferred)

    async def refused(*args, **kwargs):
        raise timed_out()
    monkeypatch.setattr(bot, "edit_message_text", refused)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Вот как повторить")
    assert await inbox.flush(bot, config, db) == 0 and bot.messages == []
    night = False
    assert await inbox.flush(bot, config, db) == 1 and "Вот как повторить" in bot.messages[0]


async def test_words_that_come_while_the_card_is_on_its_way_are_not_lost(bot, config, db, monkeypatch):
    item_id = await db.add_inbox(inbox.TG, "500", "Вопрос", label="consulting")
    await db.update_inbox(item_id, category="question", urgent=1, updated_at=utc_stamp(utcnow() - timedelta(minutes=1)))
    send = bot.send_message

    async def slow(*args, **kwargs):
        monkeypatch.setattr(bot, "send_message", send)
        await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Готов заказать")
        return await send(*args, **kwargs)

    async def refused(*args, **kwargs):
        raise timed_out()
    monkeypatch.setattr(bot, "send_message", slow)
    monkeypatch.setattr(bot, "edit_message_text", refused)
    await inbox.flush(bot, config, db)
    assert "Готов заказать" not in bot.messages[-1]
    assert await inbox.flush(bot, config, db) == 1 and "Готов заказать" in bot.messages[-1]
    assert await inbox.flush(bot, config, db) == 0


@pytest.fixture
def card_on_its_way(bot, config, db, monkeypatch):
    """A card that replaces card 77 is being sent, cannot be edited afterwards, and meanwhile() runs before it arrives."""
    monkeypatch.setattr(inbox, "_ADDING", asyncio.Lock())       # one that was waited for belongs to its test's loop

    async def send_it(meanwhile, *, force=False, **item):
        item_id = await db.add_inbox(inbox.TG, "500", "Вопрос", label=item.pop("label", "consulting"))
        item.setdefault("updated_at", utc_stamp(utcnow() - timedelta(minutes=1)))
        await db.update_inbox(item_id, category="question", urgent=1, card_id=77, **item)
        send = bot.send_message

        async def slow(*args, **kwargs):
            monkeypatch.setattr(bot, "send_message", send)
            await meanwhile()
            return await send(*args, **kwargs)

        async def refused(*args, **kwargs):
            raise timed_out()
        monkeypatch.setattr(bot, "send_message", slow)
        monkeypatch.setattr(bot, "edit_message_text", refused)
        assert await inbox.deliver(bot, config, db, item_id, force=force)
    return send_it


async def test_words_said_under_the_old_card_do_not_bring_the_new_one_twice(bot, config, db, card_on_its_way):
    async def they_write():
        for text in ("Готов заказать", "Когда начнём?"):
            await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text=text)
    await card_on_its_way(they_write)
    assert len(bot.messages) == 3                                       # two follow-ups and the card
    assert await inbox.flush(bot, config, db) == 0


async def test_words_still_on_their_way_when_the_card_lands_do_not_bring_it_twice(bot, config, db, monkeypatch, card_on_its_way):
    follow_up, started, go_on, tasks = inbox._follow_up, asyncio.Event(), asyncio.Event(), []

    async def slow(*args):
        started.set()
        async with asyncio.timeout(2):
            await go_on.wait()
        return await follow_up(*args)
    monkeypatch.setattr(inbox, "_follow_up", slow)

    async def they_write():
        tasks.append(asyncio.create_task(
            inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Готов заказать")))
        await started.wait()
        asyncio.get_running_loop().call_later(0.1, go_on.set)           # the card lands before the words do
    await card_on_its_way(they_write)
    await asyncio.gather(*tasks)
    assert sum("Готов заказать" in text for text in bot.messages) == 1
    assert await inbox.flush(bot, config, db) == 0


@pytest.mark.parametrize("lost", [0, 1])
async def test_words_of_which_some_were_not_said_bring_the_card_again(bot, config, db, monkeypatch, card_on_its_way, lost):
    follow_up, said = inbox._follow_up, []

    async def one_fails(*args):
        said.append(args)
        return len(said) - 1 != lost and await follow_up(*args)
    monkeypatch.setattr(inbox, "_follow_up", one_fails)
    texts = ("Готов заказать", "Когда начнём?")

    async def they_write():
        for text in texts:
            await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text=text)
    await card_on_its_way(they_write)
    assert await inbox.flush(bot, config, db) == 1 and texts[lost] in bot.messages[-1]


async def test_words_of_the_same_second_that_were_not_said_bring_the_card_again(bot, config, db, monkeypatch, card_on_its_way):
    now = utcnow()
    monkeypatch.setattr(inbox, "utcnow", lambda: now)

    async def fails(*args):
        return False
    monkeypatch.setattr(inbox, "_follow_up", fails)

    async def they_write():
        await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Готов заказать")
    await card_on_its_way(they_write, updated_at=utc_stamp(now))
    assert await inbox.flush(bot, config, db) == 1 and "Готов заказать" in bot.messages[-1]


async def test_a_card_of_an_answered_item_that_waits_again_comes_with_its_buttons(bot, config, db, card_on_its_way):
    async def they_write():
        await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="И ещё вопрос", label="site")
    await card_on_its_way(they_write, force=True, label="site", status=inbox.ANSWERED,
                          shown_at=utc_stamp(utcnow()), resolved_at=utc_stamp(utcnow()))
    assert await inbox.flush(bot, config, db) == 1 and "И ещё вопрос" in bot.messages[-1]


@pytest.fixture
def words_wait_while_the_owner(bot, config, db, monkeypatch, card_on_its_way):
    """The card has landed and its edit is slow: the owner decides, and the visitor's next words wait for that edit."""
    async def play(status, quiet=False):
        tasks, landed = [], []

        async def write(text, quiet=False):
            await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text=text, quiet=quiet)

        async def slow_redraw(bot, config, item):
            if not landed:
                landed.append(item)
                tasks.append(asyncio.create_task(write("Нет, вот что важно", quiet)))
                await asyncio.sleep(0.1)
                await inbox.close(bot, config, db, item["id"], status, seen=item["updated_at"])
            return False

        async def they_write():
            monkeypatch.setattr(inbox, "redraw", slow_redraw)
            await write("Готов заказать")
        await card_on_its_way(they_write)
        await asyncio.gather(*tasks)
    return play


@pytest.mark.parametrize("quiet", [False, True])
async def test_words_that_waited_for_a_card_the_owner_answered_reopen_it(bot, config, db, words_wait_while_the_owner, quiet):
    await words_wait_while_the_owner(inbox.ANSWERED, quiet)
    [item] = await db.inbox()
    assert item["status"] == inbox.WAITING and "Нет, вот что важно" in item["text"]
    await inbox.flush(bot, config, db)
    assert "Нет, вот что важно" in bot.messages[-1]


async def test_words_that_waited_while_the_owner_marked_spam_are_kept_nowhere(bot, config, db, words_wait_while_the_owner):
    await words_wait_while_the_owner(inbox.BLOCKED)
    await inbox.flush(bot, config, db)
    assert await db.inbox() == [] and not any("Нет, вот что важно" in text for text in bot.messages)


async def test_a_card_that_shows_the_new_words_does_not_come_twice(bot, config, db, monkeypatch):
    """The follow-up failed, the edit did not: a second card would say the same, unless this one has to ring."""
    item_id = await db.add_inbox(inbox.TG, "500", "Вопрос", label="site")
    await db.update_inbox(item_id, category="question", card_id=77, status=inbox.ANSWERED,
                          shown_at=utc_stamp(utcnow()), resolved_at=utc_stamp(utcnow()))

    async def refused(*args, **kwargs):
        return False
    monkeypatch.setattr(inbox, "_follow_up", refused)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="И ещё вопрос", label="site")
    item = await db.inbox_item(item_id)
    assert "И ещё вопрос" in bot.edits[-1][1] and item["status"] == inbox.WAITING and item["shown_at"]


async def test_a_card_edited_at_last_does_not_come_after_the_night(bot, config, db, monkeypatch):
    """The first edit of the night failed, the next one showed all the words: nothing is left to bring in the morning."""
    item_id = await db.add_inbox(inbox.TG, "500", "Не открывается", label="thanks")
    await db.update_inbox(item_id, category="bug", card_id=77, shown_at=utc_stamp(utcnow()))
    night, edit = True, bot.edit_message_text

    async def deferred(*args):
        return night

    async def refused(*args, **kwargs):
        raise timed_out()
    monkeypatch.setattr(notifier, "deferred", deferred)
    monkeypatch.setattr(bot, "edit_message_text", refused)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="Вот как повторить")
    monkeypatch.setattr(bot, "edit_message_text", edit)
    await inbox.receive(bot, config, db, source=inbox.TG, sender="500", text="И ещё так")
    assert "Вот как повторить" in bot.edits[-1][1] and "И ещё так" in bot.edits[-1][1]
    night = False
    assert await inbox.flush(bot, config, db) == 0 and bot.messages == []
