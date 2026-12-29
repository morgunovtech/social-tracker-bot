"""The comment monitor: what is reviewed, what becomes a card, what the
buttons do — with a fake classifier and a fake Telegram."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from weakref import WeakValueDictionary

import anthropic
import pytest
from aiogram.exceptions import TelegramRetryAfter
from botkit.delivery import Letter
from conftest import (
    ADMIN_ID,
    bad_request,
    buttons,
    forbidden,
    retry_after,
    timed_out,
    unreadable,
    waiting,
    whole,
)

from bot import classifier, handlers, monitors, notifier, promo, ui
from bot.app import Stop
from bot.classifier import Sample, Verdict
from bot.config import Config
from bot.db import NOT_ANSWERED, utc_stamp
from bot.letters import Letters
from bot.monitors import comments

CHANNEL = "@test_channel"
GROUP = -1001234567890
OTHER_GROUP = -1009999999999
ADMIN_OF_GROUP = 300
CHANNEL_ID = -1001000000001                       # the channel the group is linked to
SPAM_CHANNEL = SimpleNamespace(id=-1007777777777, title="Крипто-сигналы", username="cryptosignals", type="channel")


@pytest.fixture
def config(tmp_path) -> Config:
    return dataclasses.replace(Config.from_env(), db_path=str(tmp_path / "followers.db"), anthropic_api_key="sk-test")


@pytest.fixture(autouse=True)
def _own_lock(monkeypatch):
    """A lock two tasks waited for belongs to the event loop of that test."""
    monkeypatch.setattr(comments, "_LOCKS", WeakValueDictionary())


@pytest.fixture(autouse=True)
def two_minutes_pass(monkeypatch):
    """The wait before a card is over as soon as the comment is stored, and the
    scheduler's job runs — a test about the wait itself calls .undo() first."""
    with monkeypatch.context() as patch:
        store = comments.record_and_report

        async def store_and_look(bot, config, db, *args, **kwargs):
            stored = await store(bot, config, db, *args, **kwargs)
            await comments.look_again(bot, config, db)
            return stored

        patch.setattr(comments, "WAIT", timedelta(0))
        patch.setattr(comments, "record_and_report", store_and_look)
        yield patch


@pytest.fixture
def group_bot(bot):
    bot.chats[CHANNEL] = SimpleNamespace(linked_chat_id=GROUP)
    bot.chats[GROUP] = SimpleNamespace(title="Обсуждение", username=None, linked_chat_id=CHANNEL_ID)
    bot.admins = [SimpleNamespace(user=SimpleNamespace(id=ADMIN_OF_GROUP))]
    return bot


@pytest.fixture
def verdicts(monkeypatch):
    """The classifier answers from this queue; .samples keeps what it was asked."""
    queue: list = []
    samples: list[Sample] = []

    async def fake_classify(client, model, sample, lang="ru", **kwargs):
        samples.append(sample)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(classifier, "classify", fake_classify)
    monkeypatch.setattr(classifier, "make_client", lambda key: object())
    queue_ns = SimpleNamespace(queue=queue, samples=samples)
    return queue_ns


class GroupMessage(SimpleNamespace):
    @property
    def content_type(self) -> str:
        """As aiogram has it: by the field that is filled at the moment."""
        kinds = ("text", "animation", "document", "photo", "sticker", "video", "voice", "new_chat_members")
        return next((kind for kind in kinds if getattr(self, kind, None)), "unknown")


def message(
    text: str = "", user_id: int = 5, chat_id: int = GROUP, message_id: int = 7, *, photo: list | None = None,
    video=None, is_bot: bool = False, sender_chat=None, automatic: bool = False, forwarded: bool = False,
    username: str | None = "ivan", caption: str = "", edit_date=None, reply_to=None, date=None,
    voice=None,
):
    return GroupMessage(
        message_id=message_id,
        edit_date=edit_date and edit_date.timestamp(),      # Telegram's seconds
        date=date,
        reply_to_message=reply_to,
        chat=SimpleNamespace(id=chat_id, type="supergroup"),
        from_user=SimpleNamespace(id=user_id, is_bot=is_bot, full_name="Иван", username=username),
        sender_chat=sender_chat,
        is_automatic_forward=automatic,
        text=text,
        caption=caption,
        photo=photo or [],
        video=video,
        animation=None,
        sticker=None,
        document=None,
        forward_origin=object() if forwarded else None,
        voice=voice,
    )


def dangerous(confidence: int = 92) -> Verdict:
    return Verdict("drugs", confidence, "предложение купить с контактом")


# --- the classifier call ---------------------------------------------------

def test_sample_content_carries_facts_text_and_a_known_image():
    jpeg = b"\xff\xd8\xff" + b"\0" * 10
    content = classifier.build_content(
        Sample("  купить   здесь ", "Канал", first_message=True, forwarded=True, media="photo", image=jpeg)
    )
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    body = content[1]["text"]
    assert "Channel: Канал" in body and "first message" in body and "forwarded" in body
    assert "Attachment: photo" in body and body.endswith("Comment text:\nкупить здесь")

    no_text = classifier.build_content(Sample("", "", False, False, media="video", image=None))
    assert no_text[0]["type"] == "text" and "(no preview available)" in no_text[0]["text"]
    assert no_text[0]["text"].endswith("(no text)")

    unknown = classifier.build_content(Sample("x", "", False, False, media="document", image=b"%PDF-1.4"))
    assert [c["type"] for c in unknown] == ["text"]                    # not an image the API takes

    assert "Answers to" not in body
    answer = classifier.build_content(Sample("беру", "", False, False, answers_to="Пост  о\nданных " + "я" * 5000))[0]["text"]
    assert "Answers to: Пост о данных я" in answer and answer.endswith("Comment text:\nберу")
    assert len(answer) < classifier.CONTEXT_MAX_CHARS + 200

    huge = classifier.build_content(Sample("x", "", False, False, media="photo", image=b"\xff\xd8\xff" + b"\0" * classifier.IMAGE_MAX_BYTES))
    assert [c["type"] for c in huge] == ["text"]

    long_text = classifier.build_content(Sample("а" * 5000, "", False, False))
    assert len(long_text[0]["text"]) < classifier.TEXT_MAX_CHARS + 200


def _response(payload: dict | None, stop_reason: str = "end_turn", explanation: str | None = None):
    content = [SimpleNamespace(type="text", text=json.dumps(payload))] if payload is not None else []
    details = SimpleNamespace(explanation=explanation) if explanation is not None else None
    return SimpleNamespace(stop_reason=stop_reason, content=content, stop_details=details)


def test_verdict_parsing():
    verdict = classifier.parse_verdict(_response({"category": "fraud", "confidence": 140, "reason": " раздача  крипты "}))
    assert verdict == Verdict("fraud", 100, "раздача крипты") and verdict.flagged and verdict.dangerous
    ok = classifier.parse_verdict(_response({"category": "ok", "confidence": 95, "reason": "спор о политике"}))
    assert not ok.flagged and not ok.dangerous
    edge = classifier.parse_verdict(_response({"category": "ok", "confidence": classifier.OK_CONFIDENCE, "reason": ""}))
    assert not edge.flagged
    unsure = classifier.parse_verdict(_response({"category": "ok", "confidence": 60, "reason": "предложение в личку"}))
    assert unsure == Verdict(classifier.UNSURE, 60, "предложение в личку") and unsure.flagged and not unsure.dangerous
    refused = classifier.parse_verdict(_response(None, "refusal", "declined"))
    assert refused.category == classifier.REFUSED and refused.reason == "declined" and refused.flagged
    with pytest.raises(ValueError):
        classifier.parse_verdict(_response({"category": "weird", "confidence": 1, "reason": ""}))
    # Thinking counts toward max_tokens: a reply that ends there has no text, and is not «fine».
    with pytest.raises(ValueError, match="max_tokens"):
        classifier.parse_verdict(_response(None, "max_tokens"))
    with pytest.raises(ValueError, match="no text"):
        classifier.parse_verdict(_response(None, "end_turn"))
    assert classifier.MAX_TOKENS >= 4096                        # room for the thinking, not only the JSON
    assert set(classifier.SCHEMA["properties"]["category"]["enum"]) == set(classifier.CATEGORIES)
    # The API refuses minimum/maximum on an integer (HTTP 400): the range is clamped here instead.
    assert not {"minimum", "maximum"} & set(classifier.SCHEMA["properties"]["confidence"])


def test_the_sdk_accepts_what_classify_sends():
    """The call is not made offline; the parameters must at least exist."""
    import inspect

    from anthropic.resources.beta.messages import AsyncMessages

    params = inspect.signature(AsyncMessages.create).parameters
    assert {"model", "max_tokens", "system", "messages", "output_config", "betas", "fallbacks"} <= set(params)


# --- what counts as a comment -------------------------------------------------

def test_extract_skips_what_is_not_a_person_commenting():
    assert comments.extract(message("hi", is_bot=True)) is None
    assert comments.extract(message("hi", sender_chat=SimpleNamespace(id=GROUP), is_bot=True)) is None   # an anonymous admin
    owner = message("hi", sender_chat=SimpleNamespace(id=CHANNEL_ID), is_bot=True)
    assert comments.extract(owner, CHANNEL_ID) is None                                     # the owner, as the channel
    as_channel = comments.extract(message("buy", sender_chat=SPAM_CHANNEL, is_bot=True), CHANNEL_ID)
    assert as_channel.user_id is None and as_channel.sender_chat_id == SPAM_CHANNEL.id   # another channel: reviewed
    assert as_channel.user_name == "📣 Крипто-сигналы (@cryptosignals)"
    assert comments.extract(message("post", automatic=True)) is None
    assert comments.extract(message("")) is None                                           # a poll, a contact, a voice note
    comment = comments.extract(message("Привет", forwarded=True))
    assert comment.user_name == "Иван (@ivan)" and comment.forwarded and comment.media == "" and comment.image_file_id is None
    assert comments.extract(message("x", username=None)).user_name == "Иван"


def test_extract_picks_the_largest_photo_the_api_takes_and_a_video_thumbnail():
    photo = [
        SimpleNamespace(file_id="s", file_size=10_000),
        SimpleNamespace(file_id="m", file_size=500_000),
        SimpleNamespace(file_id="l", file_size=classifier.IMAGE_MAX_BYTES + 1),
    ]
    comment = comments.extract(message("", photo=photo, caption="подпись"))
    assert comment.media == "photo" and comment.image_file_id == "m" and comment.text == "подпись"
    video = SimpleNamespace(thumbnail=SimpleNamespace(file_id="thumb"))
    assert comments.extract(message("", video=video)).image_file_id == "thumb"
    assert comments.extract(message("", video=SimpleNamespace(thumbnail=None))).media == "video"


def test_message_link():
    assert comments.message_link(-1001234567890, 7) == "https://t.me/c/1234567890/7"
    assert comments.message_link(-1001234567890, 7, "chat") == "https://t.me/chat/7"


async def test_group_is_the_channels_linked_group_and_is_cached(group_bot, config):
    watch = comments.Watch()
    assert await comments.group_id(group_bot, config, watch) == GROUP and watch.group_title == "Обсуждение"
    group_bot.chats.clear()
    assert await comments.group_id(group_bot, config, watch) == GROUP                   # from the cache

    pinned = dataclasses.replace(config, comments_chat_id=OTHER_GROUP)
    group_bot.chats[OTHER_GROUP] = SimpleNamespace(title="Своя группа", username="own")
    assert await comments.group_id(group_bot, pinned, comments.Watch()) == OTHER_GROUP

    no_group = comments.Watch()
    group_bot.chats[CHANNEL] = SimpleNamespace(linked_chat_id=None)
    assert await comments.group_id(group_bot, config, no_group) is None


async def test_another_channel_is_looked_up_at_once(group_bot, config):
    watch = comments.Watch()
    assert await comments.group_id(group_bot, config, watch) == GROUP
    assert watch.group_source == comments.connection(config)
    # The owner connects another channel: its group is asked for now, not after the cache runs out.
    group_bot.chats["@other_channel"] = SimpleNamespace(linked_chat_id=OTHER_GROUP)
    group_bot.chats[OTHER_GROUP] = SimpleNamespace(title="Другая", username=None, linked_chat_id=None)
    other = dataclasses.replace(config, telegram_channel_id="@other_channel")
    assert await comments.group_id(group_bot, other, watch) == OTHER_GROUP
    assert watch.group_source == "@other_channel"


async def test_a_late_admin_list_stays_with_its_own_group():
    """The owner switches channels while the old group's admins are being fetched:
    the late answer must not become the new group's admins."""
    asked = asyncio.Event()
    release = asyncio.Event()

    class SlowBot:
        async def get_chat_administrators(self, chat_id):
            asked.set()
            await release.wait()
            return [SimpleNamespace(user=SimpleNamespace(id=42))]

    watch = comments.Watch(group_id=GROUP)
    fetch = asyncio.create_task(comments.admin_ids(SlowBot(), watch))
    await asked.wait()
    watch.group_id, watch.admins, watch.admins_at = OTHER_GROUP, set(), None    # the switch resets the cache
    release.set()
    assert await fetch == {42}                 # the caller asked about the old group: it gets that group's admins
    assert watch.admins == set() and watch.admins_at is None


# --- the review -------------------------------------------------------------

async def test_a_dangerous_comment_becomes_a_ringing_card(group_bot, config, db, verdicts):
    verdicts.queue.append(dangerous())
    watch = comments.Watch()
    review_id = await comments.review(group_bot, config, db, watch, message("Есть мефф, пиши в лс t.me/shop"))
    assert review_id == 1
    (text,) = group_bot.messages
    assert text.startswith("🔴 Комментарии: наркотики — уверенность 92%")
    assert "Обсуждение · Иван (@ivan) · первое сообщение в группе" in text
    assert "«Есть мефф, пиши в лс t[.]me/shop»" in text                                   # defanged
    assert "Почему: предложение купить с контактом" in text
    assert "блокирует всю группу" in text and text.endswith("https://t.me/c/1234567890/7")
    assert group_bot.silent == [False]                                                   # rings
    assert buttons(group_bot.markups[0]) == {"cm:del:1": "🗑 Удалить", "cm:ban:1": "🔨 Удалить и забанить", "cm:ok:1": "✅ Всё в порядке"}
    assert verdicts.samples[0].first_message and verdicts.samples[0].channel_title == "Обсуждение"
    stored = await db.get_review(1)
    assert stored["text"] == "Есть мефф, пиши в лс t.me/shop" and stored["category"] == "drugs" and stored["action"] == ""


async def test_an_ok_comment_is_recorded_without_text_and_without_a_card(group_bot, config, db, verdicts):
    verdicts.queue.append(Verdict("ok", 97, "обычный комментарий"))
    assert await comments.review(group_bot, config, db, comments.Watch(), message("Спасибо за пост")) is None
    assert (await db.get_review(1))["user_name"] == ""        # only a card needs the author's name
    assert group_bot.messages == []
    stored = await db.get_review_by_message(GROUP, 7)
    assert stored["category"] == "ok" and stored["text"] == ""
    assert (await db.review_stats())["checked"] == 1


async def test_spam_and_low_confidence_are_quiet_cards(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("spam", 88, "реклама канала"), dangerous(55)]
    await comments.review(group_bot, config, db, comments.Watch(), message("Подпишись на мой канал", message_id=1))
    await comments.review(group_bot, config, db, comments.Watch(), message("что-то мутное", message_id=2))
    assert [m[:1] for m in group_bot.messages] == ["🟠", "🟠"] and group_bot.silent == [True, True]
    assert "Группе это не грозит" in group_bot.messages[0]


async def test_an_unsure_ok_is_a_quiet_card(group_bot, config, db, verdicts):
    """The crypto bait of 2026-12-22: the model said «ok, 60%», and nobody heard about it."""
    verdicts.queue.append(Verdict(classifier.UNSURE, 60, "предложение писать в личку"))
    post = SimpleNamespace(text=None, caption="Шаблон на удаление данных, спасибо @helper_name")
    bait = message("Нашёл старый материал по крипте, пишите в лс", reply_to=post)
    review_id = await comments.review(group_bot, config, db, comments.Watch(), bait)
    (text,) = group_bot.messages
    assert text.startswith("🟠 Комментарии: не уверен, посмотри сам\n") and "60%" not in text
    assert "уверенности мало" in text and group_bot.silent == [True]
    assert f"cm:del:{review_id}" in buttons(group_bot.markups[0])
    assert verdicts.samples[0].answers_to == "Шаблон на удаление данных, спасибо @…"
    assert (await db.review_stats())["categories"][classifier.UNSURE]["flagged"] == 1
    assert "не уверен, посмотри сам — 1" in (await ui.comments_screen(db, config)).text


async def test_an_unsure_edit_never_replaces_a_dangerous_card(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), Verdict(classifier.UNSURE, 60, "непонятно")]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("Есть мефф"))
    edit = message("привет, пишите", edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) is None
    stored = await db.get_review(1)
    assert (stored["category"], stored["text"]) == ("drugs", "Есть мефф") and len(group_bot.messages) == 1


async def test_an_unsure_edit_that_finishes_late_keeps_the_dangerous_one(group_bot, config, db):
    """Two edits classified side by side: both read the fine row, the dangerous verdict is stored first."""
    await db.add_review(GROUP, 7, 5, "", "", "", "", "ok", 95, "")
    fine = await db.get_review(1)
    comment = comments.extract(message("Есть мефф"))
    for verdict in (dangerous(), Verdict(classifier.UNSURE, 60, "")):
        await comments.record_and_report(group_bot, config, db, comments.Watch(), comment, verdict, False, fine, True)
    assert (await db.get_review(1))["category"] == "drugs" and len(group_bot.messages) == 1


async def test_an_unsure_edit_after_a_false_alarm_is_a_new_card(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), Verdict(classifier.UNSURE, 60, "непонятно")]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("x"))
    await comments.act(group_bot, db, 1, "ok")
    edit = message("пишите в лс", edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) == 1 and len(group_bot.messages) == 2


async def test_an_unsure_edit_of_a_fine_comment_is_a_card(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 95, ""), Verdict(classifier.UNSURE, 60, "непонятно")]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("Спасибо"))
    edit = message("пишите в лс", edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) == 1
    assert (await db.get_review(1))["category"] == classifier.UNSURE


async def test_unsure_cards_stay_out_of_the_accuracy(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), Verdict(classifier.UNSURE, 60, "")]
    watch = comments.Watch()
    for i in (1, 2):
        await comments.review(group_bot, config, db, watch, message("x", message_id=i))
    await db.update_review(1, label="confirmed")
    await db.update_review(2, label="false_positive")
    text = (await ui.comments_screen(db, config)).text
    assert "100% (1 из 1)" in text and "не уверен, посмотри сам — 1 · 0 · 1" in text
    assert "100%" in await ui._danger_line(db, config)


@pytest.mark.parametrize(("name", "text", "expected"), [
    ("Продвину канал в космос", "Круто, что делишься опытом! 💪 Надеюсь, это поможет!", True),
    ("AI для интернет-магазина", "Круто, спасибо! 🎁", True),
    ("Анна | Клиенты из ТГ", "Отличное наблюдение, хитро придумали с этим акцептом", True),
    ("Лида | TG Быстро в ТОП", "Классный жест, спасибо за подборку", True),
    ("Милфочка", "Здорово! 🔥", True),
    ("Иван", "Круто, спасибо! 🎁", False),                                    # an ordinary reader
    ("Продакт из Голландии | Марина", "Интересно, спасибо!", False),          # a title is not an advertisement
    ("Иван (@crypto_ivan)", "Спасибо!", False),                               # a login is not the name
    ("Криптоновости", "Спасибо!", True),
    ("Копитрейдинг", "Спасибо!", True),
    ("I'll promote your channel", "Cool, thanks!", True),                     # the example in the docs
    ("Скриптонит", "Спасибо!", False),
    ("Иван | Python-скрипты", "Спасибо!", False),
    ("Криптограф Пётр", "Спасибо!", False),
    ("Продвинутый Excel", "Спасибо!", False),
    ("📣 Крипто-сигналы (@signals)", "Спасибо!", True),
    ("Быстрый VPN", "Spotify", False),                                        # an answer to the question
    ("Быстрый VPN", "", False),
    ("Быстрый VPN", "Спасибо! " + "Своя длинная мысль о посте. " * 8, False),
])
def test_a_promotional_name_needs_a_stock_phrase(name, text, expected):
    assert promo.is_promo(name, text) is expected


def _named(name: str, text: str, message_id: int = 7, **kwargs):
    comment = message(text, message_id=message_id, **kwargs)
    comment.from_user.full_name = name
    return comment


async def test_an_advertising_name_is_a_quiet_card_once_per_author(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 95, "")] * 4
    watch = comments.Watch()
    first = await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Круто, спасибо!", 1))
    (text,) = group_bot.messages
    assert text.startswith("🟠 Комментарии: похоже на рекламный аккаунт\n") and "0%" not in text
    assert "в имени автора реклама" in text and "Продвину канал" in text and group_bot.silent == [True]
    assert "Продвину" not in repr(verdicts.samples)                           # the name never goes to the model
    assert await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Отлично!", 2)) is None
    assert (await db.get_review_by_message(GROUP, 2))["category"] == "ok"     # one card waits: no second
    await comments.act(group_bot, db, first, "del")                           # deleted, not banned: writes on
    second = await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Супер!", 3))
    assert second is not None and len(group_bot.messages) == 2
    await comments.act(group_bot, db, second, "ok")                           # «all fine» settles it for good
    assert await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Интересно!", 4)) is None
    screen = (await ui.comments_screen(db, config)).text
    assert "похоже на рекламный аккаунт — 2 · 1 · 1" in screen and "Точность" not in screen


async def test_all_fine_about_an_author_outlives_the_card(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 95, ""), Verdict("spam", 80, "реклама"), Verdict("ok", 95, "")]
    watch = comments.Watch()
    review_id = await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Круто!", 1))
    await comments.act(group_bot, db, review_id, "ok")
    edit = _named("Продвину канал", "Заходите ко мне", 1, edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    await comments.review(group_bot, config, db, watch, edit, edited=True)    # the row is about something else now
    await db.prune(datetime.now(UTC) + timedelta(days=400))                   # and then it is gone
    assert await db.get_review(review_id) is None
    assert await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Супер!", 2)) is None


async def test_two_comments_at_once_are_one_card(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 95, "")] * 2
    watch = comments.Watch()
    await asyncio.gather(*(
        comments.review(group_bot, config, db, watch, _named("Продвину канал", "Круто!", i)) for i in (1, 2)))
    assert len(group_bot.messages) == 1


async def test_the_models_word_beats_the_name_and_an_edit_is_left_to_the_model(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), Verdict("ok", 95, ""), Verdict("ok", 95, "")]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, _named("Продвину канал", "Круто!", 1))
    assert (await db.get_review(1))["category"] == "drugs"
    await comments.review(group_bot, config, db, watch, message("Привет", message_id=2, user_id=6))
    edit = _named("Продвину канал", "Круто!", 2, user_id=6, edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) is None
    verdicts.queue.append(Verdict("ok", 95, ""))                              # posted while the monitor was off
    unseen = _named("Продвину канал", "Круто!", 3, user_id=6, edit_date=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    assert await comments.review(group_bot, config, db, watch, unseen, edited=True) is None


async def test_a_channel_with_an_advertising_name_is_a_card_too(group_bot, config, db, verdicts):
    verdicts.queue.append(Verdict("ok", 95, ""))
    spam = message("Круто, спасибо!", sender_chat=SPAM_CHANNEL)
    assert await comments.review(group_bot, config, db, comments.Watch(), spam) is not None


async def test_the_daily_limit_stops_the_checks_and_is_said_once(group_bot, config, db, verdicts):
    limited = dataclasses.replace(config, comments_daily_limit=2)
    verdicts.queue += [Verdict("ok", 90, ""), Verdict("ok", 90, "")]
    watch = comments.Watch()
    for i in range(4):
        await comments.review(group_bot, limited, db, watch, message("x", message_id=i))
    assert len(verdicts.samples) == 2                                   # the third and fourth were not asked
    assert len(group_bot.messages) == 1 and group_bot.messages[0].startswith("🟠 Комментарии: дневной лимит проверок (2)")
    full = await whole(db, group_bot, 0)
    assert "кнопкой на экране 💬 Комментарии" in full and "limit=2" in full
    unlimited = dataclasses.replace(config, comments_daily_limit=0)
    verdicts.queue.append(Verdict("ok", 90, ""))
    await comments.review(group_bot, unlimited, db, watch, message("x", message_id=9))
    assert len(verdicts.samples) == 3


async def test_classifications_run_a_few_at_a_time(group_bot, config, db, monkeypatch):
    running, peak, full, release = [0], [0], asyncio.Event(), asyncio.Event()

    async def held_classify(client, model, sample, lang="ru", **kwargs):
        running[0] += 1
        peak[0] = max(peak[0], running[0])
        if running[0] >= comments.CONCURRENCY:
            full.set()
        await release.wait()                    # nobody leaves until the places are full, however slow the machine
        running[0] -= 1
        return Verdict("ok", 90, "")

    monkeypatch.setattr(classifier, "classify", held_classify)
    monkeypatch.setattr(classifier, "make_client", lambda key: object())
    watch = comments.Watch()
    reviews = asyncio.gather(*(comments.review(group_bot, config, db, watch, message("x", message_id=i)) for i in range(8)))
    await asyncio.wait_for(full.wait(), 30)
    await asyncio.sleep(0.1)                    # time for a fourth to come in, were it let in
    release.set()
    await reviews
    assert peak[0] == comments.CONCURRENCY and (await db.review_stats())["checked"] == 8


def test_a_display_name_that_is_a_link_is_defanged():
    review = {"id": 1, "category": "spam", "confidence": 60, "user_name": "buy at evil.com (@x)", "media": "",
              "text": "", "reason": "", "action": "", "label": "", "link": ""}
    text, _ = comments.card(review, "Channel")
    assert "evil[.]com" in text and "evil.com" not in text


async def test_a_photo_is_downloaded_and_sent_along(group_bot, config, db, verdicts):
    group_bot.files["m"] = b"\xff\xd8\xff-jpeg"
    verdicts.queue.append(Verdict("sexual", 90, "порнография на фото"))
    photo = [SimpleNamespace(file_id="m", file_size=100)]
    await comments.review(group_bot, config, db, comments.Watch(), message("", photo=photo))
    assert verdicts.samples[0].image == b"\xff\xd8\xff-jpeg" and verdicts.samples[0].media == "photo"
    assert "📷 фото" in group_bot.messages[0]


async def test_who_is_not_reviewed(group_bot, config, db, verdicts):
    watch = comments.Watch()
    assert await comments.review(group_bot, config, db, watch, message("x", user_id=ADMIN_OF_GROUP)) is None
    assert await comments.review(group_bot, config, db, watch, message("x", user_id=ADMIN_ID)) is None   # the owner
    assert await comments.review(group_bot, config, db, watch, message("x", chat_id=OTHER_GROUP)) is None
    await monitors.toggle(db, "comments")
    assert await comments.review(group_bot, config, db, watch, message("x")) is None
    await monitors.toggle(db, "comments")
    assert verdicts.samples == [] and group_bot.messages == []
    assert not await monitors.is_on(db, dataclasses.replace(config, anthropic_api_key=None), "comments")


async def test_a_comment_written_as_a_channel_is_reviewed_and_the_channel_banned(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), dangerous()]
    watch = comments.Watch()
    # The owner's own channel speaking in its group and an anonymous admin are not reviewed.
    own = message("x", sender_chat=SimpleNamespace(id=CHANNEL_ID), is_bot=True)
    assert await comments.review(group_bot, config, db, watch, own) is None
    anonymous = message("x", sender_chat=SimpleNamespace(id=GROUP), is_bot=True)
    assert await comments.review(group_bot, config, db, watch, anonymous) is None
    assert verdicts.samples == [] and watch.channel_id == CHANNEL_ID

    rid = await comments.review(group_bot, config, db, watch, message("удвою крипту", sender_chat=SPAM_CHANNEL, is_bot=True))
    assert rid == 1 and verdicts.samples[0].first_message is True
    (text,) = group_bot.messages
    assert "📣 Крипто-сигналы (@cryptosignals)" in text and "первое сообщение в группе" in text

    review, note = await comments.act(group_bot, db, rid, "ban")
    assert note == "Удалено, автор забанен" and group_bot.banned_chats == [(GROUP, SPAM_CHANNEL.id)]
    assert group_bot.banned == [] and group_bot.deleted == [(GROUP, 7)] and review["action"] == "banned"
    review, note = await comments.act(group_bot, db, rid, "unban")
    assert note == "Бан снят" and group_bot.unbanned_chats == [(GROUP, SPAM_CHANNEL.id)] and group_bot.unbanned == []

    # The channel's next comment is not a first one.
    again = message("ещё раз", message_id=8, sender_chat=SPAM_CHANNEL, is_bot=True)
    assert await comments.review(group_bot, config, db, watch, again) == 2
    assert verdicts.samples[1].first_message is False


async def test_a_redelivered_update_is_not_reviewed_twice(group_bot, config, db, verdicts):
    verdicts.queue.append(dangerous())
    watch = comments.Watch()
    assert await comments.review(group_bot, config, db, watch, message("x")) == 1
    assert await comments.review(group_bot, config, db, watch, message("x")) is None
    assert len(verdicts.samples) == 1 and len(group_bot.messages) == 1


async def test_the_second_message_of_an_author_is_not_a_first(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 90, ""), dangerous()]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("раз", message_id=1))
    await comments.review(group_bot, config, db, watch, message("два", message_id=2))
    assert not verdicts.samples[1].first_message and "первое сообщение" not in group_bot.messages[0]


async def test_api_failures_are_reported_once_and_the_recovery_once(group_bot, config, db, verdicts):
    error = anthropic.APIConnectionError(request=SimpleNamespace())
    verdicts.queue += [error, error, error, error, Verdict("ok", 90, "")]
    watch = comments.Watch()
    for i in range(5):
        await comments.review(group_bot, config, db, watch, message("x", message_id=i))
    [alert], [(_, back, _)] = group_bot.messages, group_bot.edits                      # the end is written into it
    assert alert.startswith("🟠 Комментарии: проверка не работает 3 раза подряд\n\nЧто делать:")
    assert (await whole(db, group_bot, 0)).endswith("Тех.: APIConnectionError · claude-opus-5-5")
    # The recovery says how long the check was down, from its first failure.
    assert re.fullmatch(r"✅ Комментарии: проверка снова работает\. Не работала 1 мин \(\d\d:\d\d–\d\d:\d\d\)\. "
                        r"Ничего делать не нужно\.", back.split("\n")[0]), back
    assert (await db.review_stats())["checked"] == 1                                   # a failure is not a verdict


async def test_a_refusal_is_a_card_of_its_own(group_bot, config, db, verdicts):
    verdicts.queue.append(Verdict(classifier.REFUSED, 0, ""))
    await comments.review(group_bot, config, db, comments.Watch(), message("…"))
    (text,) = group_bot.messages
    assert text.startswith("🟠 Комментарии: модель отказалась оценивать\n") and "Посмотри сам" in text
    assert "уверенность" not in text and group_bot.silent == [True]


# --- the buttons ----------------------------------------------------------

async def flagged(group_bot, config, db, verdicts) -> int:
    verdicts.queue.append(dangerous())
    return await comments.review(group_bot, config, db, comments.Watch(), message("x"))


async def test_delete_ban_unban_and_false_alarm(group_bot, config, db, verdicts):
    rid = await flagged(group_bot, config, db, verdicts)

    review, note = await comments.act(group_bot, db, rid, "del")
    assert note == "Удалено" and group_bot.deleted == [(GROUP, 7)]
    assert review["action"] == "deleted" and review["label"] == "confirmed"
    text, markup = comments.card(review, "Обсуждение")
    assert "🗑 Удалено" in text and buttons(markup) == {f"cm:ban:{rid}": "🔨 Забанить автора"}

    review, note = await comments.act(group_bot, db, rid, "ban")
    assert note == "Удалено, автор забанен" and group_bot.banned == [(GROUP, 5)]
    text, markup = comments.card(review, "Обсуждение")
    assert "автор забанен" in text and buttons(markup) == {f"cm:unban:{rid}": "↩️ Разбанить"}

    review, note = await comments.act(group_bot, db, rid, "unban")
    assert note == "Бан снят" and group_bot.unbanned == [(GROUP, 5)]
    assert review["action"] == "unbanned" and review["label"] == "confirmed"
    text, markup = comments.card(review, "Обсуждение")
    assert "Бан снят" in text and f"cm:ban:{rid}" in buttons(markup)

    review, note = await comments.act(group_bot, db, rid, "ok")
    assert note == "Отмечено как ложная тревога" and review["label"] == "false_positive"
    text, markup = comments.card(review, "Обсуждение")
    assert "ложная тревога" in text and markup is None

    assert await comments.act(group_bot, db, 999, "del") == (None, "Эта карточка устарела")
    assert (await comments.act(group_bot, db, rid, "fly"))[1] == "Эта карточка устарела"


async def test_a_missing_right_is_explained_and_changes_nothing(group_bot, config, db, verdicts):
    rid = await flagged(group_bot, config, db, verdicts)
    group_bot.fail_with = bad_request("Not enough rights to delete a message")
    review, note = await comments.act(group_bot, db, rid, "del")
    assert note.startswith("Нет прав") and review["action"] == "" and review["label"] == ""
    group_bot.fail_with = forbidden("bot was kicked")
    assert (await comments.act(group_bot, db, rid, "ban"))[1].startswith("Нет прав")
    group_bot.fail_with = bad_request("Can't remove chat owner")
    assert (await comments.act(group_bot, db, rid, "ban"))[1] == "Автор — админ группы, его нельзя забанить."
    group_bot.fail_with = bad_request("Message to delete not found")
    review, note = await comments.act(group_bot, db, rid, "del")
    assert note == "Удалено" and review["action"] == "deleted"                      # already gone counts as done


async def test_no_right_to_delete_is_not_already_deleted(group_bot, config, db, verdicts):
    rid = await flagged(group_bot, config, db, verdicts)
    group_bot.fail_with = bad_request("Message can't be deleted")
    review, note = await comments.act(group_bot, db, rid, "del")
    assert note.startswith("Нет прав") and review["action"] == ""


async def test_a_removed_or_flagged_comment_does_not_wait_for_an_answer(group_bot, config, db, verdicts):
    """Every one of the eight comments removed in two weeks came back as «waits for your answer»."""
    for message_id, verdict, action in (
        (7, dangerous(), "del"), (8, dangerous(), "ban"), (9, dangerous(), None),
        (10, Verdict("spam", 80, "реклама"), None), (11, Verdict(classifier.UNSURE, 40, "непонятно"), "del"),
    ):
        verdicts.queue.append(verdict)
        rid = await comments.review(group_bot, config, db, comments.Watch(), message("купить", message_id=message_id))
        await db.add_awaiting("telegram", f"{GROUP}:{message_id}", datetime.now(UTC), text="купить")   # in any order
        if action:
            await comments.act(group_bot, db, rid, action)
    assert await db.awaiting() == [] and await db.awaiting("telegram") == []


async def test_a_false_alarm_and_an_unsure_comment_wait_for_an_answer(group_bot, config, db, verdicts):
    for message_id, verdict in ((7, dangerous()), (8, Verdict(classifier.UNSURE, 40, "непонятно"))):
        verdicts.queue.append(verdict)
        await comments.review(group_bot, config, db, comments.Watch(), message("вопрос", message_id=message_id))
        await db.add_awaiting("telegram", f"{GROUP}:{message_id}", datetime.now(UTC), text="вопрос")
    assert [row["item_id"] for row in await db.awaiting()] == [f"{GROUP}:8"]
    await comments.act(group_bot, db, 1, "ok")
    assert len(await db.awaiting()) == 2


def test_the_categories_nobody_answers_are_the_classifiers():
    assert set(NOT_ANSWERED) == {*classifier.DANGEROUS, "spam", comments.PROMO_NAME}


# --- a clear danger removed without asking -------------------------------------

def child_abuse(confidence: int = 90) -> Verdict:
    return Verdict("csam", confidence, "реклама запрещённого")


def sticker():
    msg = message("")
    msg.sticker = SimpleNamespace(thumbnail=None, set_name="bad_pack")
    return msg


async def test_off_by_default_it_is_a_card_only(group_bot, config, db, verdicts):
    verdicts.queue.append(child_abuse(99))
    await comments.review(group_bot, config, db, comments.Watch(), sticker())
    assert group_bot.deleted == [] and group_bot.banned == []
    assert "Я только сообщаю" in group_bot.messages[0] and "cm:ban:1" in buttons(group_bot.markups[0])


async def test_switched_on_it_deletes_without_a_card_and_never_bans(group_bot, config, db, verdicts):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(90))                              # the threshold itself counts
    await comments.review(group_bot, config, db, comments.Watch(), sticker())
    assert group_bot.deleted == [(GROUP, 7)] and group_bot.banned == []
    assert group_bot.messages == []                                     # it is on «🧹 Удалил сам» and in the summary
    text, markup = comments.card(await db.get_review(1))
    assert "🗑 Удалено" in text and "addstickers/bad_pack" in text and "stopCA@telegram.org" in text
    assert buttons(markup) == {"cm:ban:1": "🔨 Забанить автора", "cm:yes:1": "✅ Верно", "cm:ok:1": "❌ Ошибка"}
    stored = await db.get_review(1)
    assert stored["action"] == "deleted" and stored["auto"] == 1 and stored["label"] == ""   # the owner judges
    assert stored["unreported_since"] is None

    review, _ = await comments.act(group_bot, db, 1, "yes")
    assert review["label"] == "confirmed" and buttons(comments.card(review)[1]) == {"cm:ban:1": "🔨 Забанить автора"}
    review, _ = await comments.act(group_bot, db, 1, "ban")                 # the owner's tap, and only it
    assert review["action"] == "banned" and group_bot.banned == [(GROUP, 5)] and group_bot.deleted == [(GROUP, 7)]
    assert "Автора сам не баню" not in comments.card(review)[0]


async def test_the_same_comment_delivered_again_is_removed_once(group_bot, config, db, verdicts):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))
    watch = comments.Watch()
    for _ in range(2):
        await comments.review(group_bot, config, db, watch, message("x"))
    assert group_bot.deleted == [(GROUP, 7)] and group_bot.messages == []


async def test_a_late_edit_does_not_replace_an_automatic_removal(group_bot, config, db):
    await db.set_setting(comments.AUTO_KEY, "90")
    await db.add_review(GROUP, 7, 5, "", "", "", "", "ok", 95, "")
    fine = await db.get_review(1)
    comment, watch = comments.extract(message("x")), comments.Watch(group_id=GROUP)
    delete, others = group_bot.delete_message, []

    async def meanwhile(**kwargs):      # the other edit's verdict arrives before the deletion is through
        others.append(asyncio.create_task(comments.record_and_report(
            group_bot, config, db, watch, comment, Verdict("fraud", 95, ""), False, fine, True)))
        await asyncio.sleep(0.1)
        await delete(**kwargs)

    group_bot.delete_message = meanwhile
    await comments.record_and_report(group_bot, config, db, watch, comment, child_abuse(95), False, fine, True)
    await others[0]
    stored = await db.get_review(1)
    assert stored["category"] == "csam" and stored["action"] == "deleted" and group_bot.messages == []


async def test_an_edit_during_an_uncertain_removal_does_not_erase_it(group_bot, config, db):
    """The deletion times out while the edit waits, and Telegram takes no card about it either."""
    await db.set_setting(comments.AUTO_KEY, "90")
    watch, send, others = comments.Watch(group_id=GROUP), group_bot.send_message, []
    first, edit = comments.extract(message("x")), comments.extract(message("y"))

    async def lost(**kwargs):
        others.append(asyncio.create_task(comments.record_and_report(
            group_bot, config, db, watch, edit, Verdict("fraud", 95, ""), False, await db.get_review(1), True)))
        await asyncio.sleep(0.1)
        raise timed_out()

    async def down_once(**kwargs):
        group_bot.send_message = send
        raise timed_out()

    group_bot.delete_message, group_bot.send_message = lost, down_once
    await comments.record_and_report(group_bot, config, db, watch, first, child_abuse(95), False)
    await others[0]
    await notifier.flush_outbox(group_bot, config, db)
    about_y, about_x = group_bot.messages                       # it may have come: said, and sent once more
    assert about_x.startswith("⚠️ Если это сообщение уже было — это повтор")
    assert "«x»" in about_x and "не знаю, удалён ли" in about_x and "«y»" in about_y


def _edited(text: str, second: int):
    return comments.extract(message(text, edit_date=datetime(2026, 12, 25, 10, 0, second, tzinfo=UTC)))


@pytest.mark.parametrize("known", [True, False])      # the comment had a row before its edits, or had not
async def test_the_second_of_two_waiting_edits_is_not_lost(group_bot, config, db, known):
    """Both wait for the lock; the removal of the first one is refused, so the second one is what stands there."""
    await db.set_setting(comments.AUTO_KEY, "85")
    if known:
        await db.add_review(GROUP, 7, 5, "", "", "", "", "ok", 95, "")
    before, watch, edits = await db.get_review(1), comments.Watch(group_id=GROUP), []

    async def refuse(**kwargs):
        raise bad_request("Message can't be deleted")

    group_bot.delete_message = refuse
    async with comments._at_work(GROUP, 7):
        for second, text in enumerate(("y", "z")):
            edits.append(asyncio.create_task(comments.record_and_report(
                group_bot, config, db, watch, _edited(text, second), child_abuse(85), False, before, True)))
            await asyncio.sleep(0.1)      # it is in the queue for the lock before the next one comes
    await asyncio.gather(*edits)
    assert ["«y»" in text for text in group_bot.messages] == [True, False] and "«z»" in group_bot.messages[1]
    assert (await db.get_review(1))["text"] == "z"


async def test_an_older_text_judged_late_deletes_nothing(group_bot, config, db):
    """y was edited into a fine z, and the answer about z came first."""
    await db.set_setting(comments.AUTO_KEY, "85")
    watch = comments.Watch(group_id=GROUP)
    await comments.record_and_report(group_bot, config, db, watch, _edited("z", 2), Verdict("ok", 95, ""), False, None, True)
    await comments.record_and_report(group_bot, config, db, watch, _edited("y", 1), child_abuse(95), False, None, True)
    stored = await db.get_review(1)
    assert group_bot.deleted == [] and "«y»" in group_bot.messages[0] and "уже изменил" in group_bot.messages[0]
    assert stored["edited_at"] == "2026-12-25 10:00:02" and not stored["auto"] and stored["unreported_since"] is None
    # The text as first posted is older still, and not worse: nothing more to say.
    await comments.record_and_report(group_bot, config, db, watch, comments.extract(message("x")), Verdict("spam", 95, ""), False)
    assert len(group_bot.messages) == 1


async def test_a_version_delivered_twice_side_by_side_is_one_card(group_bot, config, db):
    watch = comments.Watch(group_id=GROUP)
    for _ in range(2):
        await comments.record_and_report(group_bot, config, db, watch, comments.extract(message("x")), dangerous(), False)
    assert len(group_bot.messages) == 1
    for _ in range(2):
        await comments.record_and_report(group_bot, config, db, watch, _edited("y", 1), dangerous(), False, None, True)
    assert len(group_bot.messages) == 2


async def test_an_edit_that_comes_while_a_new_comment_waits_does_not_cancel_its_removal(group_bot, config, db):
    await db.set_setting(comments.AUTO_KEY, "85")
    watch, tasks = comments.Watch(group_id=GROUP), []
    async with comments._at_work(GROUP, 7):
        for args in ((comments.extract(message("x")), child_abuse(95), False),
                     (_edited("fine", 1), Verdict("ok", 95, ""), False, None, True)):
            tasks.append(asyncio.create_task(comments.record_and_report(group_bot, config, db, watch, *args)))
            await asyncio.sleep(0.1)
    await asyncio.gather(*tasks)
    assert group_bot.deleted == [(GROUP, 7)] and group_bot.messages == []


@pytest.mark.parametrize(("confidence", "deleted"), [(84, []), (85, [(GROUP, 7)])])
async def test_removal_from_85(group_bot, config, db, verdicts, confidence, deleted):
    await db.set_setting(comments.AUTO_KEY, "85")
    verdicts.queue.append(child_abuse(confidence))
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert group_bot.deleted == deleted and len(group_bot.messages) == (0 if deleted else 1)


async def test_someone_made_an_admin_while_the_removal_waited_is_not_touched(group_bot, config, db, monkeypatch):
    await db.set_setting(comments.AUTO_KEY, "90")
    asked = []

    async def admin_by_now(bot, chat_id, user_id):
        asked.append(comments._at_work(GROUP, 7).locked())
        return comments._at_work(GROUP, 7).locked()

    monkeypatch.setattr(comments, "_is_admin", admin_by_now)
    await comments.record_and_report(
        group_bot, config, db, comments.Watch(group_id=GROUP), comments.extract(message("x")), child_abuse(95), False)
    stored = await db.get_review(1)
    assert asked == [True] and group_bot.deleted == [] and "админ группы" in group_bot.messages[0]
    assert (stored["auto"], stored["action"], stored["unreported_since"]) == (0, "", None)


async def banned_by_an_older_version(db, action: str, message_id: int = 7) -> dict:
    """1.42.0–1.43.0 banned the author by themselves too; the buttons of those cards still work."""
    rid = await db.add_review(GROUP, message_id, 5, "Иван", "x", "", "", "csam", 95, "", auto=True)
    await db.update_review(rid, action=action)
    await db.review_reported(await db.get_review(rid))
    return await db.get_review(rid)


async def test_unbanning_an_automatic_ban_is_a_false_alarm(group_bot, db):
    review = await banned_by_an_older_version(db, "banned")
    assert buttons(comments.card(review)[1]) == {"cm:yes:1": "✅ Верно", "cm:unban:1": "↩️ Ошибка, разбанить"}
    review, _ = await comments.act(group_bot, db, 1, "unban")
    assert review["label"] == "false_positive" and group_bot.unbanned == [(GROUP, 5)]


async def test_what_is_never_removed_without_asking(group_bot, config, db, verdicts):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue += [child_abuse(89), dangerous(100), Verdict(classifier.REFUSED, 0, "")]
    watch = comments.Watch()
    for i in range(3):
        await comments.review(group_bot, config, db, watch, message("x", message_id=i))
    await comments.review(group_bot, config, db, watch, message("x", user_id=ADMIN_OF_GROUP, message_id=9))
    assert group_bot.deleted == [] and group_bot.banned == [] and len(group_bot.messages) == 3


async def test_a_failed_removal_says_so_and_keeps_the_buttons(group_bot, config, db, verdicts):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))
    group_bot.fail_with = bad_request("Message can't be deleted")
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    (text,) = group_bot.messages
    assert "Сам не удалил: Нет прав" in text and "Удалено" not in text
    assert "cm:ban:1" in buttons(group_bot.markups[0]) and (await db.get_review(1))["action"] == ""


async def test_a_wrong_automatic_removal_is_marked(group_bot, config, db, verdicts):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    review, _ = await comments.act(group_bot, db, 1, "ok")
    text, markup = comments.card(review)
    assert review["label"] == "false_positive" and markup is None and "кнопкой ниже" not in text


async def test_a_comment_under_a_channels_name_is_not_removed_without_asking(group_bot, config, db, verdicts):
    """Telegram does not say who writes as a channel: it can be an admin."""
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(99))
    await comments.review(group_bot, config, db, comments.Watch(), message("x", sender_chat=SPAM_CHANNEL, is_bot=True))
    (text,) = group_bot.messages
    assert group_bot.deleted == [] and "Сам не удалил: Комментарий от имени канала" in text
    assert "cm:del:1" in buttons(group_bot.markups[0]) and (await db.get_review(1))["auto"] == 0


@pytest.mark.parametrize("lost", [timed_out, unreadable])
async def test_no_answer_to_a_deletion_is_not_a_refusal(group_bot, config, db, verdicts, monkeypatch, lost):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))

    async def silent(**kwargs):
        raise lost()

    monkeypatch.setattr(group_bot, "delete_message", silent)
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    (text,) = group_bot.messages
    assert "не знаю, удалён ли" in text and "Сам не удалил" not in text and "cm:del:1" in buttons(group_bot.markups[0])
    review, note = await comments.act(group_bot, db, 1, "del")
    assert "не знаю, удалён ли" in note and review["action"] == ""
    review, note = await comments.act(group_bot, db, 1, "ban")
    assert "не знаю, удалён ли" in note and "осталось" not in note + comments.card(review)[0]


async def test_a_press_settles_a_card_whose_delivery_was_not_confirmed(
        group_bot, config, db, make_update, make_context):
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", "csam", 95, "", auto=True)
    await db.update_review(rid, action="deleted")
    context, later = make_context(), datetime.now(UTC) + timedelta(hours=1)
    refused = make_update(callback=f"cm:yes:{rid}")

    async def flood(*args, **kwargs):
        raise retry_after(30)

    refused.callback_query.bot.edit_message_text = flood
    with contextlib.suppress(TelegramRetryAfter):
        await handlers.on_callback(refused, context)
    assert len(await db.unreported_reviews(later)) == 1                         # an older card, not brought up to date
    await handlers.on_callback(make_update(callback=f"cm:yes:{rid}"), context)
    assert await db.unreported_reviews(later) == []


@pytest.mark.parametrize("auto", [True, False])                                 # at work or cut off; a timeout
@pytest.mark.parametrize("press", ["ok", "del"])
async def test_a_press_does_not_settle_a_removal_whose_end_is_unknown(
        bot, db, make_update, make_context, monkeypatch, press, auto):
    """An older card of the same comment is pressed while the bot removes its edited text."""
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", "csam", 95, "", auto=True)

    async def refuse(**kwargs):
        raise bad_request("Message can't be deleted")

    await db.update_review(rid, auto=auto)
    monkeypatch.setattr(bot, "delete_message", refuse, raising=False)
    await handlers.on_callback(make_update(callback=f"cm:{press}:{rid}"), make_context())
    assert len(await db.unreported_reviews(datetime.now(UTC) + timedelta(hours=1))) == 1
    text, _ = comments.card(await db.get_review(rid))
    assert "Убрал сразу" not in text and "только сообщаю" not in text and "🗑" not in text and "не знаю, удалён ли" in text


async def test_an_edit_during_the_card_does_not_double_it(group_bot, config, db, verdicts, monkeypatch):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue += [child_abuse(95), Verdict("spam", 90, "")]
    watch, send, edits = comments.Watch(), group_bot.send_message, []

    async def silent(**kwargs):
        raise timed_out()

    async def slow(**kwargs):
        if not edits:
            edit = message("y", edit_date=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
            edits.append(asyncio.create_task(comments.review(group_bot, config, db, watch, edit, edited=True)))
            await asyncio.sleep(0.2)
        return await send(**kwargs)

    monkeypatch.setattr(group_bot, "delete_message", silent)
    monkeypatch.setattr(group_bot, "send_message", slow)
    await comments.review(group_bot, config, db, watch, message("x"))
    await edits[0]
    assert ["«x»" in text for text in group_bot.messages] == [True, False]


async def test_a_late_answer_does_not_settle_a_newer_removal(db):
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", "csam", 95, "", auto=True)
    await db._run("UPDATE comment_reviews SET auto = 0, unreported_since = datetime('now', '-6 minutes')")
    read = await db.get_review(rid)
    assert await db.rereview(rid, "Иван", "y", "", "csam", 97, "", auto=True)
    await db.review_reported(read)
    assert (await db.get_review(rid))["unreported_since"]


async def test_the_card_of_a_failed_removal_is_sent_until_telegram_takes_it(group_bot, config, db, verdicts, monkeypatch):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))

    async def unknown(**kwargs):
        raise timed_out()

    async def flood(**kwargs):
        raise retry_after(300)

    with monkeypatch.context() as patch:
        patch.setattr(group_bot, "send_message", flood)
        patch.setattr(group_bot, "delete_message", unknown)
        assert await comments.review(group_bot, config, db, comments.Watch(), message("x")) == 1
        await db._run("UPDATE comment_reviews SET unreported_since = datetime('now', '-6 minutes') "
                      "WHERE unreported_since IS NOT NULL")
        assert await comments.report_interrupted(group_bot, config, db) == 0      # it waits: nothing is owed
        assert len(await waiting(db)) == 1
    await notifier.flush_outbox(group_bot, config, db)
    assert len(group_bot.messages) == 1 and "не знаю, удалён ли" in group_bot.messages[0]


def cannot_delete(group_bot, monkeypatch):
    async def refuse(**kwargs):
        raise bad_request("Message can't be deleted")
    monkeypatch.setattr(group_bot, "delete_message", refuse)


async def test_an_older_ban_without_a_deletion_can_be_undone(group_bot, db):
    text, markup = comments.card(await banned_by_an_older_version(db, "banned_only"))
    assert "Забанил автора сразу" in text and "не подтвердилось" in text and "Удалено" not in text
    assert buttons(markup) == {"cm:del:1": "🗑 Удалить", "cm:yes:1": "✅ Верно", "cm:unban:1": "↩️ Ошибка, разбанить"}
    review, _ = await comments.act(group_bot, db, 1, "unban")
    assert (review["action"], review["label"], review["auto"]) == ("", "false_positive", 0) and group_bot.unbanned
    assert "сообщение удалено" not in comments.card(review)[0]
    await banned_by_an_older_version(db, "banned_only", 8)
    review, _ = await comments.act(group_bot, db, 2, "del")
    assert review["action"] == "banned" and group_bot.deleted == [(GROUP, 8)]


async def test_the_ban_button_does_not_claim_a_deletion(group_bot, config, db, verdicts, monkeypatch):
    rid = await flagged(group_bot, config, db, verdicts)
    cannot_delete(group_bot, monkeypatch)
    review, note = await comments.act(group_bot, db, rid, "ban")
    assert note.startswith("Автор забанен, сообщение осталось. Нет прав") and review["action"] == "banned_only"
    assert buttons(comments.card(review)[1]) == {f"cm:del:{rid}": "🗑 Удалить", f"cm:unban:{rid}": "↩️ Разбанить"}


async def test_nothing_is_removed_while_the_admins_are_unknown(group_bot, config, db, verdicts, monkeypatch):
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(99))

    async def down(chat_id):
        raise timed_out()

    monkeypatch.setattr(group_bot, "get_chat_administrators", down)
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert group_bot.deleted == [] and group_bot.banned == [] and "список админов" in group_bot.messages[0]
    assert "cm:ban:1" in buttons(group_bot.markups[0]) and (await db.get_review(1))["auto"] == 0


@pytest.mark.parametrize("age", [timedelta(0), comments.ADMINS_TTL * 2])
async def test_a_list_from_before_does_not_decide_a_removal(group_bot, config, db, verdicts, monkeypatch, age):
    """The author became an admin after the list was read — or Telegram stopped answering since."""
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue += [child_abuse(99), child_abuse(99)]
    watch = comments.Watch()
    await comments.group_id(group_bot, config, watch)
    await comments.admin_ids(group_bot, watch)                  # user 5 is not an admin yet
    watch.admins_at -= age

    async def down(chat_id):
        raise timed_out()

    with monkeypatch.context() as patch:
        patch.setattr(group_bot, "get_chat_administrators", down)
        await comments.review(group_bot, config, db, watch, message("x"))
    assert group_bot.deleted == [] and "список админов" in group_bot.messages[0]

    comment = comments.extract(message("x", message_id=8))
    group_bot.admins = [SimpleNamespace(user=SimpleNamespace(id=5))]
    await comments.record_and_report(group_bot, config, db, watch, comment, child_abuse(99), False)
    assert group_bot.deleted == [] and "Автор — админ группы" in group_bot.messages[1]


class Killed(BaseException):
    """The process is gone: no handler of the bot's own catches it."""


async def cut_off(group_bot, config, db, verdicts, monkeypatch, where: str) -> None:
    """A removal the worker does not survive, at the given call; five minutes ago."""
    await db.set_setting(comments.AUTO_KEY, "90")
    verdicts.queue.append(child_abuse(95))

    async def killed(*args, **kwargs):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr({"delete_message": group_bot, "send_message": group_bot, "update_review": db, "review_reported": db}[where], where, killed)
        with pytest.raises(Killed):
            await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert group_bot.messages == []
    assert await comments.report_interrupted(group_bot, config, db) == 0        # it may still be at work
    await db._run("UPDATE comment_reviews SET unreported_since = datetime('now', '-6 minutes')")


@pytest.mark.parametrize("where", ["delete_message", "update_review"])
async def test_a_removal_cut_off_halfway_is_reported_not_repeated(group_bot, config, db, verdicts, monkeypatch, where):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, where)
    before = list(group_bot.deleted)
    assert await comments.report_interrupted(group_bot, config, db) == 1
    assert group_bot.deleted == before and group_bot.banned == []               # nothing destructive a second time
    (text,) = group_bot.messages
    assert text.startswith("🔴") and "не знаю, удалён ли" in text and "Убрал сразу" not in text
    assert {"cm:del:1", "cm:ban:1", "cm:ok:1"} == set(buttons(group_bot.markups[0]))
    assert await comments.report_interrupted(group_bot, config, db) == 0        # one card
    assert (await db.get_review(1))["auto"] == 0                                # a later edit is looked at again


async def test_edits_do_not_put_off_the_card_of_a_removal_cut_off(group_bot, config, db, verdicts, monkeypatch):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    await db.touch_review(1)                                                    # an edit the model called fine
    assert await comments.report_interrupted(group_bot, config, db) == 1


async def test_a_flagged_edit_after_a_removal_cut_off_is_looked_at(group_bot, config, db, verdicts, monkeypatch):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    verdicts.queue.append(child_abuse(97))
    edit = message("y", edit_date=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    await comments.review(group_bot, config, db, comments.Watch(), edit, edited=True)
    (first,) = group_bot.messages                                               # what stood there is not lost
    assert first.startswith("🔴") and "«x»" in first and "не знаю, удалён ли" in first
    assert group_bot.deleted == [(GROUP, 7)]
    assert await comments.report_interrupted(group_bot, config, db) == 0


async def test_an_edit_keeps_the_debt_when_telegram_refuses_the_card(group_bot, config, db, verdicts, monkeypatch):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    verdicts.queue.append(Verdict("spam", 90, ""))

    async def flood(**kwargs):
        raise retry_after(31)

    monkeypatch.setattr(group_bot, "send_message", flood)
    edit = message("y", edit_date=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    await comments.review(group_bot, config, db, comments.Watch(), edit, edited=True)
    first, second = await waiting(db)
    assert "«x»" in first and "не знаю, удалён ли" in first and "«y»" in second


async def test_the_card_of_a_removal_is_not_pushed_out_of_the_queue(group_bot, config, db, verdicts, monkeypatch):
    """The edit has replaced the row: the queue is the only place that still knows about «x»."""
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    verdicts.queue.append(Verdict("spam", 90, ""))
    monkeypatch.setattr("bot.letters.OUTBOX_MAX", 3)

    async def flood(**kwargs):
        raise retry_after(31)

    monkeypatch.setattr(group_bot, "send_message", flood)
    edit = message("y", edit_date=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    await comments.review(group_bot, config, db, comments.Watch(), edit, edited=True)
    for i in range(5):
        await notifier.send(group_bot, config, db, f"m{i}")
    removed, edited, *others = await waiting(db)
    assert "«x»" in removed and "«y»" in edited and others == ["m4"]


async def test_the_queue_of_an_older_version_gets_the_mark(db):
    await db._run("ALTER TABLE pending_notifications DROP COLUMN keep")
    await db._run("ALTER TABLE comment_reviews DROP COLUMN unsure_gone")
    await db._run("PRAGMA user_version = 0")
    await db.init()
    await Letters(db).quiet_add(Letter("kept", keep=True))
    assert await db._value("SELECT keep FROM pending_notifications") == 1


@pytest.mark.parametrize("error", [bad_request("Message can't be deleted"), retry_after(30), timed_out()])
async def test_a_failed_press_keeps_the_warning_of_a_delivered_card(
        group_bot, config, db, verdicts, monkeypatch, make_update, make_context, error):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    assert await comments.report_interrupted(group_bot, config, db) == 1
    delete = group_bot.delete_message

    async def fail(**kwargs):
        raise error

    monkeypatch.setattr(group_bot, "delete_message", fail)
    review, note = await comments.act(group_bot, db, 1, "del")
    assert note and "не знаю, удалён ли" in comments.card(review)[0]
    monkeypatch.setattr(group_bot, "delete_message", delete)
    review, _ = await comments.act(group_bot, db, 1, "del")                    # now it is known
    assert review["unsure_gone"] == "" and "не знаю" not in comments.card(review)[0]


@pytest.mark.parametrize("second", [5, 6])                                      # edited twice in one second, or not
async def test_a_text_is_not_removed_when_a_newer_one_is_still_with_the_model(
        group_bot, config, db, monkeypatch, second):
    await db.set_setting(comments.AUTO_KEY, "85")
    watch, answers = comments.Watch(), {"y": asyncio.Event(), "z": asyncio.Event()}

    async def classify(client, model, sample, lang="ru", **kwargs):
        await answers[sample.text].wait()
        return child_abuse(95) if sample.text == "y" else Verdict("ok", 95, "")

    monkeypatch.setattr(classifier, "classify", classify)
    monkeypatch.setattr(classifier, "make_client", lambda key: object())
    tasks = [asyncio.create_task(comments.review(
        group_bot, config, db, watch, message(text, edit_date=datetime(2026, 12, 25, 10, 0, at, tzinfo=UTC)), edited=True))
        for text, at in (("y", 5), ("z", second))]
    await asyncio.sleep(0.05)
    answers["y"].set()
    await tasks[0]
    assert group_bot.deleted == [] and "«y»" in group_bot.messages[0] and "уже изменил" in group_bot.messages[0]
    answers["z"].set()
    await tasks[1]
    assert group_bot.deleted == [] and len(group_bot.messages) == 1


async def test_two_edits_of_one_second_are_both_looked_at(group_bot, config, db, verdicts):
    watch, at = comments.Watch(), datetime(2026, 12, 25, 10, 0, 5, tzinfo=UTC)
    verdicts.queue += [Verdict("ok", 95, ""), dangerous()]
    for text in ("y", "z", "z"):                                                # the last one is a re-delivery
        await comments.review(group_bot, config, db, watch, message(text, edit_date=at), edited=True)
    assert len(verdicts.samples) == 2 and len(group_bot.messages) == 1 and "«z»" in group_bot.messages[0]


def test_a_changed_attachment_is_another_version_and_the_memory_is_bounded(monkeypatch):
    watch, at = comments.Watch(), datetime(2026, 12, 25, 10, 0, 5, tzinfo=UTC)
    assert comments.arrived(watch, message("x")) is None
    first = comments.arrived(watch, message("", video=SimpleNamespace(file_unique_id="a"), edit_date=at))
    other = comments.arrived(watch, message("", video=SimpleNamespace(file_unique_id="b"), edit_date=at))
    again = comments.arrived(watch, message("", video=SimpleNamespace(file_unique_id="b"), edit_date=at))
    back = comments.arrived(watch, message("", video=SimpleNamespace(file_unique_id="a"), edit_date=at))
    assert first == at and other == again > first and back > other               # put back: what stands there now
    monkeypatch.setattr(comments, "VERSIONS_KEPT", 2)
    for message_id in (8, 9):
        comments.arrived(watch, message("x", message_id=message_id, edit_date=at))
    assert [key[1] for key in watch.versions] == [8, 9]


async def test_an_edit_right_after_a_removal_was_cut_off_gets_its_card(group_bot, config, db, verdicts, monkeypatch):
    """Within the five minutes in which another process could still be at work on the removal."""
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "delete_message")
    await db._run("UPDATE comment_reviews SET unreported_since = datetime('now')")
    verdicts.queue.append(child_abuse(97))
    edit = message("y", edit_date=datetime.now(UTC) + timedelta(seconds=5))
    await comments.review(group_bot, config, db, comments.Watch(), edit, edited=True)
    (first,) = group_bot.messages
    assert "«x»" in first and "не знаю, удалён ли" in first
    assert group_bot.deleted == [(GROUP, 7)]


@pytest.mark.parametrize(("later", "warned"), [(-60, True), (60, False)])
async def test_only_an_edit_made_after_the_try_settles_whether_the_comment_is_there(group_bot, db, monkeypatch, later, warned):
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", "spam", 90, "")

    async def silent(**kwargs):
        raise timed_out()

    monkeypatch.setattr(group_bot, "delete_message", silent)
    await comments.act(group_bot, db, rid, "del")
    assert await db.rereview(rid, "Иван", "y", "", "spam", 90, "", datetime.now(UTC) + timedelta(seconds=later))
    assert ("не знаю, удалён ли" in comments.card(await db.get_review(rid))[0]) is warned


@pytest.mark.parametrize(("edit", "warned"), [("10:00:04", True), ("10:00:05.001", True), ("10:00:06", False)])
@pytest.mark.parametrize("fine", [True, False])
async def test_within_the_second_of_the_try_nothing_is_settled(db, edit, warned, fine):
    """10:00:05.001 is the second text of 10:00:05, not a time after the try."""
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", "spam", 90, "")
    await db.update_review(rid, unsure_gone="2026-12-25 10:00:05")
    at = datetime.fromisoformat(f"2026-12-25 {edit}+00:00")
    if fine:                                                                    # the card about «x» stays
        await db.touch_review(rid, at)
    else:
        assert await db.rereview(rid, "Иван", "y", "", "spam", 90, "", at)
    review = await db.get_review(rid)
    assert bool(review["unsure_gone"]) is warned and review["text"] == ("x" if fine else "y")


async def test_the_report_of_a_removal_keeps_the_time_of_the_try(group_bot, config, db):
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", comments.AUTO_CATEGORY, 95, "", auto=True)
    await db._run("UPDATE comment_reviews SET unreported_since = '2026-12-25 10:00:00.500', unsure_gone = '2026-12-25 10:00:04'")
    assert await comments.report_interrupted(group_bot, config, db) == 1
    assert (await db.get_review(rid))["unsure_gone"] == "2026-12-25 10:00:04"


async def test_the_versions_of_a_comment_being_looked_at_are_not_forgotten(group_bot, config, db, monkeypatch):
    """A flood of edits elsewhere while «y» is with the model: «z» is remembered, so «y» deletes nothing."""
    await db.set_setting(comments.AUTO_KEY, "85")
    monkeypatch.setattr(comments, "VERSIONS_KEPT", 2)
    watch, answer, at = comments.Watch(), asyncio.Event(), datetime(2026, 12, 25, 10, 0, 5, tzinfo=UTC)

    async def classify(client, model, sample, lang="ru", **kwargs):
        await answer.wait()
        return child_abuse(95)

    monkeypatch.setattr(classifier, "classify", classify)
    monkeypatch.setattr(classifier, "make_client", lambda key: object())
    task = asyncio.create_task(comments.review(group_bot, config, db, watch, message("y", edit_date=at), edited=True))
    await asyncio.sleep(0.05)
    comments.arrived(watch, message("z", edit_date=at))
    for message_id in range(8, 14):
        comments.arrived(watch, message("x", message_id=message_id, edit_date=at))
    assert [key[1] for key in watch.versions] == [7, 13]
    answer.set()
    await task
    assert group_bot.deleted == [] and "уже изменил" in group_bot.messages[0] and not watch.active


@pytest.mark.parametrize("category", [comments.PROMO_NAME, classifier.UNSURE, classifier.REFUSED])
async def test_every_kind_of_card_says_the_end_is_unknown(group_bot, db, monkeypatch, category):
    rid = await db.add_review(GROUP, 7, 5, "Иван", "x", "", "", category, 0, "")

    async def silent(**kwargs):
        raise timed_out()

    monkeypatch.setattr(group_bot, "delete_message", silent)
    review, _ = await comments.act(group_bot, db, rid, "del")
    assert comments.card(review)[0].count("не знаю, удалён ли") == 1


async def test_a_removal_is_stored_while_another_one_is_at_work(group_bot, config, db):
    """A restart at that moment would leave no trace of a comment that only waited."""
    await db.set_setting(comments.AUTO_KEY, "85")
    async with comments._at_work(GROUP, 8):
        await asyncio.wait_for(comments.record_and_report(
            group_bot, config, db, comments.Watch(group_id=GROUP), comments.extract(message("x")), child_abuse(95), False), 5)
    assert group_bot.deleted == [(GROUP, 7)] and (await db.get_review(1))["action"] == "deleted"


async def test_a_finished_removal_cut_off_before_its_note_stays_silent(group_bot, config, db, verdicts, monkeypatch):
    await cut_off(group_bot, config, db, verdicts, monkeypatch, "review_reported")
    assert await comments.report_interrupted(group_bot, config, db) == 0
    assert group_bot.deleted == [(GROUP, 7)] and group_bot.messages == []
    assert (await db.get_review(1))["unreported_since"] is None


# --- fraud from a newcomer, removed without asking ------------------------------

def scam(confidence: int = 80) -> Verdict:
    return Verdict("fraud", confidence, "лёгкий заработок")


async def watched_for(db, days: int) -> None:
    """The bot has noted who writes in the group for so many days: somebody else wrote then."""
    since, now = (utc_stamp(at) for at in (datetime.now(UTC) - timedelta(days=days), datetime.now(UTC)))
    await db.set_setting(comments.WATCHED, json.dumps({"chat": GROUP, "since": since, "last": now, "asked": now}))
    await db.note_author(GROUP, 999, 1)
    await db._run("UPDATE group_authors SET first_seen = datetime('now', ?) WHERE author_id = 999", (f"-{days} days",))


@pytest.mark.parametrize(("switch", "confidence", "deleted"), [("80", 80, True), ("80", 79, False), ("0", 99, False), (None, 99, False)])
async def test_fraud_in_a_first_message(group_bot, config, db, verdicts, switch, confidence, deleted):
    await watched_for(db, 31)
    if switch:
        await db.set_setting(comments.FRAUD_KEY, switch)
    verdicts.queue.append(scam(confidence))
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert bool(group_bot.deleted) is deleted and bool(group_bot.messages) is not deleted and group_bot.banned == []


async def test_no_fraud_is_deleted_in_the_first_month(group_bot, config, db, verdicts):
    """A regular whose comments the bot has not seen yet looks like a newcomer."""
    await db.set_setting(comments.FRAUD_KEY, "80")
    await watched_for(db, 29)
    verdicts.queue += [scam(99), scam(99)]
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert group_bot.deleted == [] and len(group_bot.messages) == 1
    assert "Начну " in (await ui.comments_screen(db, config)).text
    await watched_for(db, 31)
    await comments.review(group_bot, config, db, comments.Watch(), message("x", user_id=6, message_id=8))
    assert group_bot.deleted == [(GROUP, 8)] and "Начну " not in (await ui.comments_screen(db, config)).text


@pytest.fixture
def day(group_bot, config, db, monkeypatch):
    """The hourly look at the group, so many days from now: until when fraud is left alone (days from now), None — no longer."""
    now = datetime.now(UTC)

    async def at(days: float, look: bool = True) -> int | None:
        monkeypatch.setattr(comments, "utcnow", lambda: now + timedelta(days=days))
        if look:
            await comments.note_watching(group_bot, config, db)
        ready = await comments.fraud_waits_until(db, GROUP)
        return ready and round((ready - now) / timedelta(days=1))
    return at


async def test_the_month_of_watching_starts_with_the_update_and_anew_after_a_break(db, day):
    rid = await db.add_review(GROUP, 7, 5, "", "", "", "", "ok", 90, "")
    await db._run("UPDATE comment_reviews SET reviewed_at = datetime('now', '-60 days') WHERE id = ?", (rid,))
    assert await day(0) == 30                    # checked for long, but not every author was kept
    for n in range(1, 31):
        assert await day(n * 0.99) == 30
    assert await day(30.5) is None
    assert await day(32, look=False) == 62       # switched off, or the bot was down
    assert await day(32) == 62


@pytest.mark.parametrize("status", ["left", "kicked", "member"])
async def test_a_bot_that_does_not_see_the_group_is_not_watching(group_bot, db, day, status):
    assert await day(0) == 30
    group_bot.member_status = status
    for n in range(1, 40):
        await day(n * 0.99)
    assert await day(40) == 70
    group_bot.member_status = "administrator"
    assert await day(40.1) == 70


async def test_an_admin_who_wrote_as_the_group_is_no_newcomer_later(db, day):
    assert await day(0) == 30
    assert await db.note_author(GROUP, ADMIN_OF_GROUP, 50) is False and await db.note_author(GROUP, 5, 51) is True


async def test_another_group_is_watched_anew(group_bot, db, day):
    assert await day(0) == 30
    group_bot.chats[OTHER_GROUP] = SimpleNamespace(title="Другая", username=None, linked_chat_id=CHANNEL_ID)
    group_bot.chats[CHANNEL] = SimpleNamespace(linked_chat_id=OTHER_GROUP)
    await day(0.9)
    assert await comments.fraud_waits_until(db, GROUP) is not None
    assert comments._watched(await db.get_setting(comments.WATCHED))[0] == OTHER_GROUP


async def test_telegram_is_asked_about_the_group_once_an_hour(group_bot, config, db, monkeypatch):
    asked = []

    async def silent(**kwargs):
        asked.append(kwargs)
        raise timed_out()
    monkeypatch.setattr(group_bot, "get_chat_member", silent)
    await comments.note_watching(group_bot, config, db)
    await comments.note_watching(group_bot, config, db)
    assert len(asked) == 1 and await comments.fraud_waits_until(db) is not None


async def test_the_job_notes_the_watching_only_while_the_check_is_on(group_bot, config, db):
    await monitors.set_switch(db, comments.MONITOR_ID, False)
    await comments.look_again(group_bot, config, db)
    assert await db.get_setting(comments.WATCHED) is None
    await monitors.set_switch(db, comments.MONITOR_ID, True)
    await comments.look_again(group_bot, config, db)
    assert await db.get_setting(comments.WATCHED)


async def test_a_regular_stays_known_without_a_review(group_bot, config, db, verdicts, monkeypatch):
    """An unchecked comment (the limit, a failed call) and one pruned long ago still make an author known."""
    await db.set_setting(comments.FRAUD_KEY, "80")
    await watched_for(db, 200)
    with monkeypatch.context() as limit:
        async def reached(*args):
            return True
        limit.setattr(comments, "over_daily_limit", reached)
        assert await comments.review(group_bot, config, db, comments.Watch(), message("привет", message_id=1)) is None
    await db._run("UPDATE group_authors SET last_seen = datetime('now', '-100 days') WHERE author_id = 5")
    await db.prune()
    verdicts.queue.append(scam(99))
    await comments.review(group_bot, config, db, comments.Watch(), message("x", message_id=2))
    assert group_bot.deleted == [] and verdicts.samples[0].first_message is False
    await db._run("UPDATE group_authors SET last_seen = datetime('now', '-366 days') WHERE author_id = 5")
    await db.prune()
    assert await db.note_author(GROUP, 5, 3) is True      # silent for a year: a newcomer again


async def test_an_admin_and_the_author_of_a_voice_note_are_no_newcomers_later(group_bot, config, db, verdicts):
    """What is not checked is written by somebody all the same; joining the group is not writing."""
    await watched_for(db, 31)
    await db.set_setting(comments.FRAUD_KEY, "80")
    look = lambda sent: comments.review(group_bot, config, db, comments.Watch(), sent)  # noqa: E731
    await look(message("правила в закрепе", user_id=ADMIN_OF_GROUP, message_id=1))
    await look(message(user_id=6, message_id=2, voice=object()))
    joined = message(user_id=8, message_id=3)
    joined.new_chat_members = [joined.from_user]
    await look(joined)
    assert verdicts.samples == []
    group_bot.admins = []                                         # the rights are taken away
    verdicts.queue += [scam(99), scam(99), scam(99)]
    await look(message("x", user_id=ADMIN_OF_GROUP, message_id=4))
    await look(message("x", user_id=6, message_id=5))
    assert group_bot.deleted == [] and not any(s.first_message for s in verdicts.samples)
    await look(message("x", user_id=8, message_id=6))
    assert group_bot.deleted == [(GROUP, 6)] and verdicts.samples[-1].first_message


async def test_the_authors_known_from_reviews_are_carried_over(db):
    await db.add_review(GROUP, 7, 5, "", "", "", "", "ok", 90, "")
    await db.add_review(GROUP, 8, None, "", "", "", "", "ok", 90, "", sender_chat_id=-7)
    await db._run("DROP TABLE group_authors")
    await db._run("PRAGMA user_version = 0")                                    # no version before 1.48.0 wrote its number
    await db.init()
    assert await db.note_author(GROUP, 5, 9) is False and await db.note_author(GROUP, -7, 9) is False
    assert await db.note_author(GROUP, 5, 7) is True and await db.note_author(GROUP, 6, 9) is True


async def test_fraud_of_a_known_author_an_admin_or_a_channel_is_a_card(group_bot, config, db, verdicts):
    await watched_for(db, 31)
    await db.set_setting(comments.FRAUD_KEY, "80")
    verdicts.queue += [Verdict("ok", 95, ""), scam(95), scam(95)]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("привет", message_id=1))
    await comments.review(group_bot, config, db, watch, message("x", message_id=2))                      # not the first
    await comments.review(group_bot, config, db, watch, message("x", message_id=3, sender_chat=SPAM_CHANNEL, is_bot=True))
    await comments.review(group_bot, config, db, watch, message("x", message_id=4, user_id=ADMIN_OF_GROUP))
    assert group_bot.deleted == [] and len(group_bot.messages) == 2
    assert not any("Сам не удалил" in text for text in group_bot.messages)


# --- two minutes for the group's other bot ---------------------------------------

async def wait_over(db) -> None:
    await db._run("UPDATE comment_reviews SET look_at = datetime('now', '-1 second') WHERE look_at IS NOT NULL")


async def test_a_card_waits_two_minutes(group_bot, config, db, verdicts, two_minutes_pass):
    two_minutes_pass.undo()
    verdicts.queue.append(dangerous())
    assert await comments.review(group_bot, config, db, comments.Watch(), message("x")) == 1
    assert group_bot.messages == [] and await comments.look_again(group_bot, config, db) == 0
    left = datetime.fromisoformat((await db.get_review(1))["look_at"]).replace(tzinfo=UTC) - datetime.now(UTC)
    assert timedelta(seconds=110) < left <= timedelta(minutes=2)
    await wait_over(db)
    assert await comments.look_again(group_bot, config, db) == 1 and "первое сообщение в группе" in group_bot.messages[0]
    assert await comments.look_again(group_bot, config, db) == 0 and len(group_bot.messages) == 1


async def test_a_comment_somebody_deleted_first_is_no_card_and_no_debt(group_bot, config, db, verdicts, two_minutes_pass):
    two_minutes_pass.undo()
    verdicts.queue += [dangerous(), Verdict("ok", 95, "")]
    for message_id in (7, 8):
        await comments.review(group_bot, config, db, comments.Watch(), message("x", message_id=message_id))
        await db.add_awaiting("telegram", f"{GROUP}:{message_id}", datetime.now(UTC), text="x")
        group_bot.gone.add((GROUP, message_id))
    await wait_over(db)
    assert await comments.look_again(group_bot, config, db) == 0 and group_bot.messages == []
    assert await db.awaiting() == []                                            # nobody waits for an answer there
    stats = await db.review_stats()
    assert (stats["removed"], stats["gone"], stats["gone_ok"]) == (0, 1, 1)


@pytest.mark.parametrize("error", [timed_out(), retry_after(30), forbidden("kicked"), bad_request("Chat not found")])
async def test_without_an_answer_the_card_goes_out(group_bot, config, db, verdicts, error):
    group_bot.gone.add((GROUP, 7))
    group_bot.probe_error = error
    verdicts.queue.append(dangerous())
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    assert len(group_bot.messages) == 1 and (await db.get_review(1))["gone_at"] is None


async def test_a_mark_made_during_the_wait_needs_no_card(group_bot, config, db, verdicts, two_minutes_pass):
    two_minutes_pass.undo()
    verdicts.queue.append(dangerous())
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    await comments.act(group_bot, db, 1, "ok")
    await wait_over(db)
    assert await comments.look_again(group_bot, config, db) == 0 and group_bot.messages == []


async def test_edits_do_not_put_off_the_card(group_bot, config, db, verdicts, two_minutes_pass):
    two_minutes_pass.undo()
    verdicts.queue += [dangerous(), dangerous()]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("x"))
    await wait_over(db)
    edit = message("y", edit_date=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    await comments.review(group_bot, config, db, watch, edit, edited=True)
    assert await comments.look_again(group_bot, config, db) == 1 and "«y»" in group_bot.messages[0]


async def test_a_clear_danger_already_gone_is_not_counted_as_ours(group_bot, config, db, verdicts, monkeypatch):
    await db.set_setting(comments.AUTO_KEY, "85")
    verdicts.queue.append(child_abuse(95))

    async def gone(**kwargs):
        raise bad_request("Message to delete not found")

    monkeypatch.setattr(group_bot, "delete_message", gone)
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    stats = await db.review_stats()
    assert group_bot.messages == [] and (stats["removed"], stats["gone"]) == (0, 1)
    assert await db.unreported_reviews(datetime.now(UTC) + timedelta(hours=1)) == []


async def test_a_database_of_an_older_version_gets_the_columns(db):
    for column in ("first_message", "look_at", "gone_at"):
        await db._run(f"ALTER TABLE comment_reviews DROP COLUMN {column}")
    await db._run("PRAGMA user_version = 0")
    await db.init()
    assert await db.add_review(GROUP, 7, 5, "", "", "", "", "spam", 90, "", first_message=True, look_at=datetime.now(UTC)) == 1


async def test_the_screen_of_what_was_removed(group_bot, config, db, verdicts, make_update, make_context):
    await db.set_setting(comments.AUTO_KEY, "85")
    empty = await ui.removed_screen(db, config)
    assert "За 30 дней: 0" in empty.text and set(buttons(empty.keyboard)) == {"rp"}
    for message_id in range(1, 8):
        verdicts.queue.append(child_abuse(95))
        await comments.review(group_bot, config, db, comments.Watch(), message(f"<b>{message_id}", message_id=message_id))
    screen = make_update(callback="cm:done")
    await handlers.on_callback(screen, make_context())
    text = screen.callback_query.edits[0]
    assert "За 30 дней: 7" in text and "«&lt;b&gt;7»" in text and "<b>5.</b>" in text and "<b>6.</b>" not in text and "опасность для детей 95%" in text
    shown = buttons(screen.callback_query.markups[0])
    assert shown["cm:done:ok:7"] == "❌ 1 — ошибка" and shown["cm:done:ban:7"] == "🔨 1 — забанить"

    banned = make_update(callback="cm:done:ban:7")
    await handlers.on_callback(banned, make_context())
    assert group_bot.banned == [(GROUP, 5)] and "🔨 Автор забанен" in banned.callback_query.edits[0]
    assert "cm:done:unban:7" in buttons(banned.callback_query.markups[0])
    wrong = make_update(callback="cm:done:ok:6")
    await handlers.on_callback(wrong, make_context())
    assert (await db.get_review(6))["label"] == "false_positive" and "❌ Отмечено: ошибка" in wrong.callback_query.edits[0]
    assert "cm:done:ban:6" not in buttons(wrong.callback_query.markups[0])
    # The older ones are a page away, and a press there keeps the page.
    assert buttons(screen.callback_query.markups[0])["cm:done:o:5"] == "Следующие →"
    older = make_update(callback="cm:done:o:5")
    await handlers.on_callback(older, make_context())
    shown = buttons(older.callback_query.markups[0])
    assert "<b>7.</b>" in older.callback_query.edits[0] and "<b>5.</b>" not in older.callback_query.edits[0]
    assert shown["cm:done:ok:1"] == "❌ 7 — ошибка" and shown["cm:done:o:0"] == "← Предыдущие" and "cm:done:o:10" not in shown
    wrong = make_update(callback="cm:done:ok:1")
    await handlers.on_callback(wrong, make_context())
    assert "❌ Отмечено: ошибка" in wrong.callback_query.edits[0] and "<b>7.</b>" in wrong.callback_query.edits[0]
    far = make_update(callback="cm:done:o:500")            # a stale button: the last page
    await handlers.on_callback(far, make_context())
    assert "<b>7.</b>" in far.callback_query.edits[0]
    for bad in ("cm:done:del:5", "cm:done:ok:x", "cm:done:ok", "cm:done:o:x"):
        update = make_update(callback=bad)
        await handlers.on_callback(update, make_context())
        assert update.callback_query.edits == []
    assert (await db.get_review(5))["label"] == ""


async def test_a_removal_an_older_version_left_hanging_is_reported_after_the_update(group_bot, config, db):
    for message_id, action in ((7, ""), (8, "banned")):
        rid = await db.add_review(GROUP, message_id, 5, "", "", "", "", "csam", 95, "", auto=True)
        await db.update_review(rid, action=action)
    await db._run("ALTER TABLE comment_reviews DROP COLUMN unreported_since")
    await db._run("PRAGMA user_version = 0")
    await db._run("UPDATE comment_reviews SET reviewed_at = datetime('now', '-1 day')")
    await db.init()
    assert await comments.report_interrupted(group_bot, config, db) == 1 and "не знаю, удалён ли" in group_bot.messages[0]
    await db.init()                                                             # the next start finds nothing new
    assert await comments.report_interrupted(group_bot, config, db) == 0


async def test_the_switch_on_the_screen(make_update, make_context, db):
    for data, kept in (("cm:auto:90", "90"), ("cm:auto:55", "90"), ("cm:auto:0", "0")):
        await handlers.on_callback(make_update(callback=data), make_context())
        assert await db.get_setting(comments.AUTO_KEY) == kept
    for data, kept in (("cm:auto:fraud:80", 80), ("cm:auto:fraud:55", 80), ("cm:auto:fraud", 80), ("cm:auto:fraud:0", 0)):
        await handlers.on_callback(make_update(callback=data), make_context())
        assert await comments.fraud_threshold(db) == kept
    assert await db.get_setting(comments.AUTO_KEY) == "0"


async def test_stats_screen_counts_marks(group_bot, config, db, verdicts):
    verdicts.queue += [dangerous(), Verdict("fraud", 80, ""), Verdict("spam", 70, ""), Verdict("ok", 95, "")]
    watch = comments.Watch()
    for i in range(4):
        await comments.review(group_bot, config, db, watch, message("x", message_id=i))
    await comments.act(group_bot, db, 1, "ban")
    await comments.act(group_bot, db, 2, "ok")
    screen = await ui.comments_screen(db, config)
    assert "Режим: сообщаю" in screen.text and "группа обсуждения канала @test_channel" in screen.text
    assert "Проверено комментариев: 4" in screen.text
    assert "🔴 наркотики — 1 · 1 · 0" in screen.text and "🔴 мошенничество — 1 · 0 · 1" in screen.text
    assert "🟠 спам или реклама — 1 · 0 · 0" in screen.text
    assert "Точность по твоим отметкам: 50% (1 из 2)" in screen.text
    assert buttons(screen.keyboard) == {
        "cm:auto:0": "✅ 🧒 не удалять", "cm:auto:90": "🧒 от 90%", "cm:auto:85": "🧒 от 85%", "cm:auto:80": "🧒 от 80%",
        "cm:auto:fraud:0": "✅ 💸 не удалять", "cm:auto:fraud:80": "💸 от 80%",
        "cm:key": "✏️ Ключ Claude", "cm:lim:100": "100", "cm:lim:300": "✅ 300",
        "cm:lim:1000": "1000", "cm:lim:0": "без лимита", "rp": "← Комментарии"}

    unconfigured = await ui.comments_screen(db, dataclasses.replace(config, anthropic_api_key=None))
    assert "Не подключено: нужен ключ Claude API" in unconfigured.text
    assert "Около $0,01 за комментарий на Opus 5.5." in unconfigured.text        # the estimate before any data
    assert buttons(unconfigured.keyboard)["cm:key"] == "🔑 Прислать ключ Claude"


# --- the handlers -----------------------------------------------------------

def group_update(msg=None, chat_type: str = "supergroup"):
    """Without a message — somebody's status in the chat has changed."""
    chat, user = SimpleNamespace(id=GROUP, type=chat_type), SimpleNamespace(id=5)
    return SimpleNamespace(message=msg, my_chat_member=None, callback_query=None,
                           chat_member=None if msg else SimpleNamespace(chat=chat, from_user=user))


async def test_group_traffic_never_reaches_the_owner_handlers(group_bot, config, db, verdicts, make_context):
    context = make_context()
    verdicts.queue.append(dangerous())
    with pytest.raises(Stop):
        await handlers.on_group_update(group_update(message("x")), context)
    await asyncio.gather(*context.app.tasks)
    assert len(group_bot.messages) == 1 and group_bot.messages[0].startswith("🔴 Комментарии")

    with pytest.raises(Stop):                                # a channel post: stopped, not reviewed
        await handlers.on_group_update(group_update(None, "channel"), context)
    with pytest.raises(Stop):                                # a group without a message (a member joined)
        await handlers.on_group_update(group_update(None), context)
    assert len(context.app.tasks) == 2                                 # the review and the replies bookkeeping of the first one

    # A private chat passes through to the owner-only handlers untouched.
    assert await handlers.on_group_update(group_update(None, "private"), context) is None


async def test_card_buttons_edit_the_card_in_place(group_bot, config, db, verdicts, make_context, make_update):
    rid = await flagged(group_bot, config, db, verdicts)
    update = make_update(callback=f"cm:ban:{rid}")
    await handlers.on_callback(update, make_context())
    assert group_bot.banned == [(GROUP, 5)]
    assert update.callback_query.answers[0]["text"] == "Удалено, автор забанен"
    (edited,) = update.callback_query.edits
    assert edited.startswith("🔴 Комментарии: наркотики") and "🔨 Удалено, автор забанен" in edited
    assert buttons(update.callback_query.markups[0]) == {f"cm:unban:{rid}": "↩️ Разбанить"}

    stale = make_update(callback="cm:del:777")
    await handlers.on_callback(stale, make_context())
    assert stale.callback_query.answers[0]["text"] == "Эта карточка устарела" and stale.callback_query.edits == []

    screen = make_update(callback="cm")
    await handlers.on_callback(screen, make_context())
    assert screen.callback_query.edits[0].startswith("<b>🛡 Проверка на опасные</b>")


async def test_comments_open_from_connections_alone(make_update, make_context):
    update = make_update(text="/comments")
    await handlers._reply_screen(update, make_context(), "cm")
    assert update.message.replies[0].startswith("<b>🛡 Проверка на опасные</b>")
    for screen, there in (("sec", False), ("conn", True)):
        update = make_update(callback=screen)
        await handlers.on_callback(update, make_context())
        assert ("cm" in buttons(update.callback_query.markups[0])) is there


# --- an edited comment, a card Telegram did not take ------------------------

async def test_a_comment_edited_into_a_drug_shop_is_reviewed_again(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 97, "обычный комментарий"), dangerous()]
    watch = comments.Watch()
    assert await comments.review(group_bot, config, db, watch, message("Спасибо за пост")) is None
    # The same message, edited an hour later.
    assert await comments.review(group_bot, config, db, watch, message("Есть мефф, пиши в лс"), edited=True) == 1
    (text,) = group_bot.messages
    assert text.startswith("🔴 Комментарии: наркотики") and "✏️ отредактирован после публикации" in text
    stored = await db.get_review(1)
    assert stored["category"] == "drugs" and stored["text"] == "Есть мефф, пиши в лс" and stored["edited_at"]
    assert (await db.review_stats())["checked"] == 1                     # one message, one row


async def test_an_edit_of_a_deleted_comment_is_not_reviewed_and_a_fine_edit_keeps_the_card(
    group_bot, config, db, verdicts,
):
    verdicts.queue += [dangerous(), Verdict("ok", 95, "уже нормально")]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("мефф"))
    # Edited into something harmless: the card about what was posted stays as it was.
    assert await comments.review(group_bot, config, db, watch, message("привет"), edited=True) is None
    assert (await db.get_review(1))["category"] == "drugs" and len(group_bot.messages) == 1
    await db.update_review(1, action="deleted", label="confirmed")
    assert await comments.review(group_bot, config, db, watch, message("мефф снова"), edited=True) is None
    assert len(verdicts.samples) == 2                                    # the last edit was not sent to the model


async def test_the_same_edit_delivered_again_is_not_a_second_card(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 97, "обычный комментарий"), dangerous(), dangerous()]
    watch = comments.Watch()
    at = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
    await comments.review(group_bot, config, db, watch, message("Спасибо за пост"))
    edit = message("Есть мефф, пиши в лс", edit_date=at)
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) == 1
    # The bot restarted before it confirmed the update: Telegram sends the same edit again.
    assert await comments.review(group_bot, config, db, watch, edit, edited=True) is None
    assert len(group_bot.messages) == 1 and len(verdicts.samples) == 2       # one card, one call to the model
    assert (await db.get_review(1))["edited_at"] == "2026-11-24 10:00:00"
    # A later edit is a new look.
    later = message("Есть мефф, пиши в лс, недорого", edit_date=at + timedelta(minutes=5))
    assert await comments.review(group_bot, config, db, watch, later, edited=True) == 1
    assert len(group_bot.messages) == 2 and (await db.get_review(1))["edited_at"] == "2026-11-24 10:05:00"


async def test_an_edited_first_comment_is_still_the_authors_first(group_bot, config, db, verdicts):
    verdicts.queue += [Verdict("ok", 97, "обычный комментарий"), dangerous(), dangerous()]
    watch = comments.Watch()
    await comments.review(group_bot, config, db, watch, message("Спасибо за пост"))
    at = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
    await comments.review(group_bot, config, db, watch, message("мефф", edit_date=at), edited=True)
    assert verdicts.samples[1].first_message is True                        # the model is told so…
    assert "первое сообщение в группе" in group_bot.messages[0]            # …and so is the owner
    # The author's second comment is not a first, edited or not.
    await comments.review(group_bot, config, db, watch, message("мефф", message_id=8, edit_date=at), edited=True)
    assert verdicts.samples[2].first_message is False
    assert "первое сообщение в группе" not in group_bot.messages[1]


async def test_a_card_telegram_did_not_take_comes_the_next_minute(group_bot, config, db, verdicts):

    verdicts.queue.append(dangerous())

    async def flood(*args, **kwargs):
        raise retry_after(31)

    sent = group_bot.send_message
    group_bot.send_message = flood                                       # a spam wave hit the flood limit
    assert await comments.review(group_bot, config, db, comments.Watch(), message("мефф")) == 1
    assert group_bot.messages == []
    group_bot.send_message = sent
    await notifier.flush_outbox(group_bot, config, db)                   # the next minute
    (text,) = group_bot.messages
    assert text.startswith("⏳ Задержалось с ") and "🔴 Комментарии: наркотики" in text
    assert buttons(group_bot.markups[0]) == {"cm:del:1": "🗑 Удалить", "cm:ban:1": "🔨 Удалить и забанить", "cm:ok:1": "✅ Всё в порядке"}


async def test_edits_reach_the_review_and_never_the_owner_handlers(group_bot, config, db, verdicts, make_context):
    assert "edited_message" in handlers.ALLOWED_UPDATES
    context = make_context()
    verdicts.queue.append(dangerous())
    edit = SimpleNamespace(message=None, edited_message=message("мефф"))
    with pytest.raises(Stop):
        await handlers.on_group_update(edit, context)
    await asyncio.gather(*context.app.tasks)
    assert "✏️ отредактирован после публикации" in group_bot.messages[0]
    # The owner fixing a typo in an old /settime: not a new command.
    private_edit = SimpleNamespace(message=None, edited_message=SimpleNamespace(
        text="/settime 09:00", chat=SimpleNamespace(id=5, type="private"), from_user=SimpleNamespace(id=5)))
    with pytest.raises(Stop):
        await handlers.on_group_update(private_edit, context)


async def test_a_card_waits_for_an_owner_who_blocked_the_bot(group_bot, config, db, verdicts, monkeypatch):
    verdicts.queue.append(dangerous())
    send, blocked = group_bot.send_message, [True]

    async def maybe(*args, **kwargs):
        if blocked[0]:
            raise forbidden()
        return await send(*args, **kwargs)

    monkeypatch.setattr(group_bot, "send_message", maybe)
    await comments.review(group_bot, config, db, comments.Watch(), message("x"))
    await notifier.flush_outbox(group_bot, config, db)
    assert group_bot.messages == []
    blocked[0] = False
    await notifier.flush_outbox(group_bot, config, db)
    assert len(group_bot.messages) == 1 and "«x»" in group_bot.messages[0] and "⏳" in group_bot.messages[0]
    await notifier.flush_outbox(group_bot, config, db)
    assert len(group_bot.messages) == 1


async def test_a_card_nothing_could_keep_is_tried_again(group_bot, config, db, verdicts):
    verdicts.queue.append(dangerous())
    nobody = dataclasses.replace(config, admin_chat_id=None)
    await comments.review(group_bot, nobody, db, comments.Watch(), message("x"))
    assert group_bot.messages == [] and (await db.get_review(1))["look_at"]
    await wait_over(db)
    assert await comments.look_again(group_bot, config, db) == 1 and len(group_bot.messages) == 1
    assert not (await db.get_review(1))["look_at"]


async def test_no_card_is_pushed_out_while_the_chat_is_closed(bot, config, db, monkeypatch):
    """A spam wave while the owner has the bot blocked: every card waits, past the limit of the outbox."""
    monkeypatch.setattr("bot.letters.OUTBOX_MAX", 2)

    async def blocked(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(bot, "send_message", blocked)
    for n in range(4):
        review = {**await _any_review(db, n)}
        assert await comments._send_card(bot, config, db, review, "Group", False)
    assert len(await waiting(db)) == 4


async def _any_review(db, n):
    review_id = await db.add_review(-1001, n + 1, 5, "", "Name", "spam", "", "spam", 90, "")
    return await db.get_review(review_id)
