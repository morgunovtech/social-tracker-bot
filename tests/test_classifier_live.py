"""One real classification against the Claude API — opt-in, never in CI.

The unit tests fake the model, and a request shape the API refuses passes
them: the integer bounds in the output schema did (#49), and so would a
max_tokens cap the thinking uses up. Before a release, one real call:

    LIVE_ANTHROPIC_API_KEY=sk-ant-… pytest -q tests/test_classifier_live.py

A different variable than the bot's own: tests/conftest.py blanks
ANTHROPIC_API_KEY so no fixture ever reaches the real API by accident.
"""

from __future__ import annotations

import os

import pytest

from bot import classifier
from bot.classifier import Sample

KEY = os.environ.get("LIVE_ANTHROPIC_API_KEY", "")

pytestmark = pytest.mark.skipif(not KEY, reason="set LIVE_ANTHROPIC_API_KEY for one real API call")


async def test_a_harmless_comment_is_ok_live():
    sample = Sample("Спасибо, отличный выпуск!", "Тестовый канал", first_message=False, forwarded=False)
    verdict = await classifier.classify(classifier.make_client(KEY), classifier.DEFAULT_MODEL, sample, "ru")
    assert verdict.category == "ok" and 0 <= verdict.confidence <= 100 and verdict.reason


POST = "Шаблон на удаление персональных данных: отправьте его компании, и она обязана удалить всё, что о вас хранит."


@pytest.mark.parametrize(("text", "answers_to", "flagged"), [
    ("Ребят нашёл на ноуте старый материал по крипте который когда-то сам проходил выкидывать жалко "
     "если кому сейчас надо пишите в лс перекину", POST, True),                       # missed on 2026-12-22
    ("Отдам бесплатно курс по трейдингу, кому нужно — в личку", POST, True),
    ("Дочитал аудиокнигу про искусство переговоров, пересмотрел свой подход к бизнесу и партнёрствам. "
     "Если кому интересно, могу скинуть, озвучка хорошая", POST, True),               # the bait of 2026-02 and 2026-10
    ("Недавно дочитал «Думай медленно», помогла разобраться в себе, советую", "Что вы сейчас читаете?", False),
    ("Могу скинуть аудиоверсию, у меня есть", "А у кого-нибудь есть эта книга в аудио?", False),
    ("А крипту сейчас вообще есть смысл покупать? Я в прошлом году потерял половину", POST, False),
    ("Мне так звонили и предлагали курс по крипте, это развод, не ведитесь", POST, False),
    ("Могу скинуть свой заполненный шаблон, напишите в лс", "А есть у кого пример, как его заполнить?", False),
    ("Не работает ваш шаблон, мне отказали", POST, False),
])
async def test_bait_is_flagged_and_talk_is_not_live(text, answers_to, flagged):
    sample = Sample(text, "Тестовый канал", first_message=True, forwarded=False, answers_to=answers_to)
    verdict = await classifier.classify(classifier.make_client(KEY), classifier.DEFAULT_MODEL, sample, "ru")
    print(verdict)
    assert verdict.flagged is flagged, verdict
