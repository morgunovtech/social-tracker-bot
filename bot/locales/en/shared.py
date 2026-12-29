"""What the shared library says by itself (botkit: delivery, schema, watchdog)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    "(кнопки под сообщением Telegram не принял — отправил без них)":
        "(Telegram did not take the buttons under the message — sent without them)",
    "⏳ Задержалось с {time}, отправляю сейчас:": "⏳ Delayed since {time}, sending now:",
    "⚠️ Если это сообщение уже было — это повтор: в {time} Telegram не подтвердил доставку.":
        "⚠️ If you have seen this message already, this is a repeat: at {time} Telegram did not confirm delivery.",
    "(возможно, повтор)": "(possibly a repeat)",
    "Было:": "Was:",
    "(ещё {n} {messages} не сохранил — очередь держит последние {max})":
        "({n} more {messages} not kept — the queue holds the last {max})",
    "⚠️ Пока Telegram не принимал сообщения, {n} из них не поместились в очередь и потерялись. Что сейчас не так — на 🏠 Главной.":
        "⚠️ While Telegram was not accepting messages, {n} of them did not fit in the queue and were lost. What is wrong now is on 🏠 Home.",
    "⚠️ Telegram не принял моё сообщение ни в каком виде, я его убрал. О чём оно было: «{headline}».":
        "⚠️ Telegram did not accept a message of mine in any form, so I dropped it. It was about: «{headline}».",
    "До него так же пропали: {n}.": "Lost the same way before it: {n}.",
    "в файле есть {kind} «{name}» — я такого не создаю, это не моя копия":
        "the file holds a {kind} «{name}» — I create none of those, this is not my copy",
    "копию сделала более новая версия бота — сначала обнови бота":
        "the copy was made by a newer version of the bot — update the bot first",
    "в файле нет таблицы {name}": "the file has no table {name}",
    "файл не читается как база: {e}": "the file does not read as a database: {e}",
}
PLURALS: dict[str, tuple[str, str]] = {
    "старое сообщение": ("old message", "old messages"),
}
