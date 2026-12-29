"""What the bot says about its own start and its own jobs (bot/start.py, bot/config.py)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    "целое число от {lo} до {hi}": "a whole number from {lo} to {hi}",
    "дни недели: sat, mon,thu, mon-fri или daily": "days of the week: sat, mon,thu, mon-fri or daily",
    "часовой пояс, например Europe/Moscow": "a time zone, such as Europe/Moscow",
    "язык: ru или en": "a language: ru or en",
    "число, например -1001234567890": "a number, such as -1001234567890",
    "ссылка: начинается с https://": "a link that starts with https://",
    "1 (да) или 0 (нет)": "1 (yes) or 0 (no)",
    "пусто": "nothing",
    "{name} — {expected}. Пока взял: {used}.": "{name} is {expected}. Using for now: {used}.",
    "Исправь в .env или в переменных Railway и перезапусти меня.":
        "Correct it in .env or in the Railway variables and restart me.",
    "🟠 Не понял часть настроек сервера — работаю с обычными значениями":
        "🟠 I could not read some of the server's settings, so I run on the defaults",
    "🟠 Обновил базу без копии перед обновлением: не смог её сохранить ({reason})\n\n"
    "Данные целы. Если понадобится вернуть прежнюю версию бота, пригодится «📦 Бэкап сейчас» из ⚙️ Настроек.\n\n"
    "Что делать: проверь, есть ли место на диске с базой.":
        "🟠 I updated the database without the copy I make before an update: it could not be saved ({reason})\n\n"
        "The data is intact. If you ever need the previous version of the bot, «📦 Backup now» in ⚙️ Settings will help.\n\n"
        "What to do: check that the disk with the database has free space.",
    "⚠️ У меня не работает «{title}»: {why}. Остальное идёт как обычно, подробности — в логе бота.":
        "⚠️ «{title}» does not work: {why}. Everything else runs as usual; the details are in the bot's log.",
    "прошлый запуск ещё не закончился": "the previous run has not finished yet",
    "запуск пропущен, бот в это время не работал": "the run was missed, the bot was not running at that time",
    "ежедневный сбор и отчёт": "the daily collection and report",
    "проверка, встала ли новая версия": "the check that a new version is live",
    "сводка после тишины": "the digest after the silence",
    "повторная отправка сообщений": "sending delayed messages again",
    "проверка комментариев, ждущих решения": "the check of comments that wait for a decision",
    "карточки удалённых комментариев": "the cards of deleted comments",
    "срочные письма из «📥 Входящих»": "urgent mail from «📥 Inbox»",
    "проверка профилей": "the profile check",
    "проверка новых комментариев": "the check for new comments",
    "письма безопасности": "security emails",
    "меню ☰": "the ☰ menu",
    "присмотр за ботом для сайтов": "the watch over the bot for your sites",
}
PLURALS: dict[str, tuple[str, str]] = {}
