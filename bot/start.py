"""What the bot has to tell the owner about its own start and its own jobs:
settings of the server it could not read, a database updated without a copy,
a scheduled job that keeps failing. The container's log is read by nobody."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from botkit.run import JobStreaks
from telegram import Bot

from bot import notifier
from bot.config import Config
from bot.db import Database
from bot.i18n import t

logger = logging.getLogger(__name__)

WRONG_TOLD_KEY = "config_wrong_told"     # the names the owner was told about: once, not at every deploy

# Every job that repeats, in the owner's words; the rest (a retry) answers for the job it repeats.
JOB_TITLES = {
    "scheduled_report": "ежедневный сбор и отчёт",
    "deploy_watch": "проверка, встала ли новая версия",
    "flush_queue": "сводка после тишины",
    "flush_outbox": "повторная отправка сообщений",
    "comments_look_again": "проверка комментариев, ждущих решения",
    "comments_interrupted": "карточки удалённых комментариев",
    "inbox_flush": "срочные письма из «📥 Входящих»",
    "profile_check": "проверка профилей",
    "replies_poll": "проверка новых комментариев",
    "mail_check": "письма безопасности",
    "menu": "меню ☰",
    "inbox_bot_watch": "присмотр за ботом для сайтов",
}
DAILY = "scheduled_report"
_RETRIES = {"collect_retry": DAILY, "collect_catch_up": DAILY}
# Told after three failures in a row; any other job at once. The checks are here too: one bad answer is not news.
_OFTEN = ("flush_queue", "flush_outbox", "comments_look_again", "inbox_flush", "mail_check", "profile_check", "replies_poll")


async def tell_wrong_settings(bot: Bot, config: Config, db: Database) -> None:
    """Variables that could not be read, once for the same list of them. Asked at the start and at every
    /start: at the first one there was nobody to tell before."""
    names = json.dumps(sorted(x.name for x in config.wrong))
    if names == (await db.get_setting(WRONG_TOLD_KEY) or "[]"):
        return
    if config.wrong:
        steps = [t("{name} — {expected}. Пока взял: {used}.").format(
            name=x.name, expected=t(x.expected).format(**x.limits), used=x.used or t("пусто")) for x in config.wrong]
        steps.append(t("Исправь в .env или в переменных Railway и перезапусти меня."))
        if not await notifier.send(bot, config, db, "\n".join([
                t("🟠 Не понял часть настроек сервера — работаю с обычными значениями"), "", t("Что делать:"),
                *(f"• {step}" for step in steps)])):
            return
    await db.set_setting(WRONG_TOLD_KEY, names)


async def tell_no_copy(bot: Bot, config: Config, db: Database) -> None:
    """The schema was updated, and the copy that makes going back easy was not kept (Database.init)."""
    if db.without_copy:
        await notifier.send(bot, config, db, t(
            "🟠 Обновил базу без копии перед обновлением: не смог её сохранить ({reason})\n\n"
            "Данные целы. Если понадобится вернуть прежнюю версию бота, пригодится «📦 Бэкап сейчас» из ⚙️ Настроек.\n\n"
            "Что делать: проверь, есть ли место на диске с базой.").format(reason=db.without_copy))


def watch_jobs(scheduler: AsyncIOScheduler, tell: Callable) -> JobStreaks:
    """A job that fails, or is skipped because its last run still hangs, is
    told once per streak; so is a day's collection that was missed (the
    machine slept through it: no other job of ours matters by its hour). A job that returns False did not do its work and
    did not fail: the streak goes on. tell(title, why) is a coroutine
    function; False — nobody was told, and the next failure says it."""
    streaks, tasks = JobStreaks(_OFTEN), set()

    def heard(event) -> None:
        job = _RETRIES.get(event.job_id, event.job_id)
        if event.code == EVENT_JOB_EXECUTED:
            if event.retval is not False:
                streaks.ok(job)
        elif event.code == EVENT_JOB_MISSED and job != DAILY:
            return
        elif streaks.failed(job):
            error = getattr(event, "exception", None)
            why = (type(error).__name__ if error else t("запуск пропущен, бот в это время не работал")
                   if event.code == EVENT_JOB_MISSED else t("прошлый запуск ещё не закончился"))
            task = asyncio.get_running_loop().create_task(tell(job, why))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
            task.add_done_callback(lambda done: streaks.ok(job) if not done.cancelled() and done.result() is False else None)

    scheduler.add_listener(heard, EVENT_JOB_ERROR | EVENT_JOB_EXECUTED | EVENT_JOB_MAX_INSTANCES | EVENT_JOB_MISSED)
    return streaks


def job_teller(bot: Bot, config: Config, db: Database) -> Callable:
    async def tell(job: str, why: str) -> bool:
        try:
            return bool(await notifier.send(bot, config, db, t(
                "⚠️ У меня не работает «{title}»: {why}. Остальное идёт как обычно, подробности — в логе бота."
            ).format(title=t(JOB_TITLES.get(job, job)), why=why)))
        except Exception:
            logger.exception("Could not tell the owner about the broken job %s", job)
            return False
    return tell
