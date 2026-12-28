"""English for 📥 Входящие — the owner's side (bot/inbox.py, its screen and
buttons). What visitors read is in bot/inbox_bot.py, TEXTS (see bot/i18n.py)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    # Cards
    "🤝 Заказ / сотрудничество": "🤝 Order / collaboration",
    "🐞 Ошибка": "🐞 Bug",
    "❓ Вопрос": "❓ Question",
    "🙏 Спасибо": "🙏 Thanks",
    "📨 Служебное": "📨 Service",
    "🚫 Спам": "🚫 Spam",
    "📥 Новое": "📥 New",
    "похоже на спам": "looks like spam",
    "похоже на служебное": "looks like service mail",
    "сайт": "site",
    "из /{label}": "from /{label}",
    "почта": "mail",
    "без имени": "no name",
    "Пока отправлял, человек дописал — карточка ждёт ответа.": "While it was sending, they wrote more — the card is waiting for an answer.",
    "…остальное — на экранах «💬 Комментарии» и «📥 Входящие».": "…the rest is on the «💬 Comments» and «📥 Inbox» screens.",
    "🚫 Этот отправитель в спаме — ответ не отправлен.": "🚫 This sender is marked spam — the answer was not sent.",
    "(это ты — проверка)": "(that's you — a test)",
    "Тема: {subject}": "Subject: {subject}",
    "Ответь из почты, потом нажми «✅ Ответил».": "Answer from your mailbox, then press «✅ Answered».",
    "Ответь на эту карточку (свайп влево) — ответ уйдёт человеку от бота.":
        "Reply to this card (swipe left) — the bot will pass your answer on.",
    "✅ Отвечено": "✅ Answered",
    "✅ Готово": "✅ Done",
    "👤 Перешли в личку": "👤 Moved to direct messages",
    "⌛ Без ответа 90 дней": "⌛ No answer for 90 days",
    "✍️ Ответить": "✍️ Reply",
    "💬 Черновик": "💬 Draft",
    "👤 Написать лично": "👤 Write directly",
    "🤝 Позвать в личку": "🤝 Invite to DM",
    "✅ Ответил": "✅ Answered",
    "↪️ {who} дописал(а):": "↪️ {who} added:",
    # The daily message
    "{icon} Новые во «Входящих»: {n}": "{icon} New in «Inbox»: {n}",
    "{icon} Во «Входящих» без ответа дольше {hours} ч: {n} {items}":
        "{icon} Unanswered in «Inbox» for over {hours} h: {n} {items}",
    "Ответить — на экране «📥 Входящие»: открой карточку и ответь на неё.":
        "To answer, open «📥 Inbox», bring up the card and reply to it.",
    "{icon} Письма, которые я отложил как спам или служебные: {n}": "{icon} Mail I filed as spam or service mail: {n}",
    "Если среди них человек — ответь ему из почты. Рассылку убери из пересылки в ящике.":
        "If one of them is a person, answer from your mailbox. Take a newsletter out of the forwarding rule.",
    # The screen
    "<b>📥 Входящие</b>": "<b>📥 Inbox</b>",
    "📥 Входящие": "📥 Inbox",
    "📥 Входящие · {n}": "📥 Inbox · {n}",
    "🤖 Бот для сайтов не подключён: создай его у @BotFather и пришли токен — кнопка ниже. Пошагово: {guide}":
        "🤖 The contact bot for the websites is not connected: create it with @BotFather and send its token — "
        "the button below. Step by step: {guide}",
    "🤖 Бот для сайтов: @{name} — ссылка t.me/{name}": "🤖 Contact bot: @{name} — link t.me/{name}",
    "{icon} Бот для сайтов не запустился: Telegram не принял токен. Пришли его ещё раз.":
        "{icon} The contact bot did not start: Telegram refused the token. Send it again.",
    "<i>Без ключа Claude всё приходит сразу и без категорий. Ключ — на экране «💬 Комментарии».</i>":
        "<i>Without a Claude key everything arrives at once and unsorted. The key is on «💬 Comments».</i>",
    "<b>Ждут ответа: {n}</b>": "<b>Waiting for your answer: {n}</b>",
    "<i>Номер ниже присылает карточку: ответь на неё — ответ уйдёт человеку.</i>":
        "<i>A number below brings the card: reply to it and the answer goes to the person.</i>",
    "✅ Всё отвечено.": "✅ All answered.",
    "За {days} дней отложено: спам — {spam}, служебные письма — {service}.":
        "Filed away in {days} days: spam — {spam}, service mail — {service}.",
    "🔑 Подключить бота": "🔑 Connect the bot",
    "🔑 Сменить токен бота": "🔑 Change the bot token",
    "🤖 Пришли токен бота для сайтов одним сообщением. Где взять: @BotFather → /newbot → имя и адрес бота → "
    "токен вида 123456:AA…. Пошагово: {guide}\nЯ проверю токен и сразу удалю сообщение. Отключить бота, "
    "заданного здесь, — пришли «-».":
        "🤖 Send the contact bot's token in one message. Where to get it: @BotFather → /newbot → the bot's name and "
        "address → a token like 123456:AA…. Step by step: {guide}\nI'll check it and delete the message at once. To "
        "switch off the bot set here, send «-».",
    # Buttons' answers
    "Этого обращения больше нет.": "This message is gone.",
    "Карточка — ниже": "The card is below",
    "Уже закрыто: {status}": "Already closed: {status}",
    "✍️ Ответ для {who} — следующим сообщением.": "✍️ Your answer to {who} — in the next message.",
    "Ответ": "Answer",
    "✍️ Пишу черновик…": "✍️ Writing a draft…",
    "⚠️ Черновик не получился — попробуй ещё раз.": "⚠️ The draft failed — try again.",
    "Похоже на спам — черновика нет.": "Looks like spam — no draft.",
    "💬 Черновик — нажми, чтобы скопировать, поправь и ответь на это сообщение:":
        "💬 Draft — tap to copy, edit it and reply to this message:",
    "У тебя в Telegram нет @username — позвать в личку не выйдет.":
        "You have no @username in Telegram — an invitation to DM can't work.",
    "Не отправил: человек остановил бота или бот для сайтов не запущен.":
        "Not sent: the person stopped the bot, or the contact bot isn't running.",
    "🤝 Позвал в личку": "🤝 Invited to DM",
    "✅ Закрыто": "✅ Closed",
    "🚫 Да, спам — больше не показывать": "🚫 Yes, spam — hide this sender",
    "← Назад": "← Back",
    "🚫 Спам: от этого отправителя больше ничего не покажу": "🚫 Spam: nothing more from this sender will show",
    # The owner's answer
    "На письмо отвечай из почты, потом нажми на карточке «✅ Ответил».":
        "Answer mail from your mailbox, then press «✅ Answered» on the card.",
    "✅ Отправил: {who}.": "✅ Sent: {who}.",
    "❌ Не доставлено: человек остановил бота. Карточка закрыта.":
        "❌ Not delivered: the person stopped the bot. The card is closed.",
    "❌ Не отправил: бот для сайтов не запущен — «📥 Входящие».": "❌ Not sent: the contact bot isn't running — «📥 Inbox».",
    "⚠️ Не отправил: Telegram не ответил. Ответь на карточку ещё раз через минуту.":
        "⚠️ Not sent: Telegram did not answer. Reply to the card again in a minute.",
    # The token
    "Отключил бота, заданного в чате. Если токен задан в настройках хостинга — работает он.":
        "Switched off the bot set in the chat. If a token is set in the hosting settings, that one runs.",
    "❌ Это токен самого SocialTracker — нужен токен другого, нового бота.":
        "❌ That is SocialTracker's own token — a token of another, new bot is needed.",
    "❌ Это не похоже на токен бота: он выглядит как 123456:AA… — его даёт @BotFather.":
        "❌ That doesn't look like a bot token: it looks like 123456:AA… — @BotFather gives it.",
    "❌ Telegram не принял токен: проверь, что он скопирован целиком и не отозван.":
        "❌ Telegram refused the token: check that it was copied whole and not revoked.",
    "Пришли токен ещё раз или нажми «✖️ Отмена».": "Send the token again or press «✖️ Cancel».",
    "✅ Бот @{name} работает. Ссылка для сайтов: t.me/{name}": "✅ The bot @{name} is running. Link for the websites: t.me/{name}",
    # The contact bot does not work (inbox_bot.watch)
    "{icon} Бот для сайтов не работает: Telegram не принимает его токен. Возьми действующий у @BotFather и пришли — "
    "кнопка ниже.":
        "{icon} The contact bot doesn't work: Telegram refuses its token. Take a valid one from @BotFather and send "
        "it — the button below.",
    "{icon} Бот для сайтов не работает: не получается связаться с Telegram. Пробую снова каждые 5 минут.":
        "{icon} The contact bot doesn't work: Telegram can't be reached. I try again every 5 minutes.",
    "Бот для сайтов не работает — сообщения людей не доходят":
        "The contact bot doesn't work — people's messages don't arrive",
    "🟠 Бот для сайтов не работает: Telegram не принимает его токен":
        "🟠 The contact bot doesn't work: Telegram refuses its token",
    "🟠 Бот для сайтов не работает: не получается связаться с Telegram":
        "🟠 The contact bot doesn't work: Telegram can't be reached",
    "✅ Бот для сайтов снова работает": "✅ The contact bot works again",
    "Люди пишут боту с сайта, а я их сообщений не получаю. Telegram хранит их сутки, потом они пропадут.":
        "People write to the bot from your site and I don't get their messages. Telegram keeps them for a day, then "
        "they are gone.",
    "токен отозван или перевыпущен в @BotFather, либо сам бот удалён":
        "a token revoked or reissued in @BotFather, or the bot itself deleted",
    "Взять действующий токен: @BotFather → /mybots → бот → API Token.":
        "Take the valid token: @BotFather → /mybots → the bot → API Token.",
    "Прислать его: «📥 Входящие» → «🔑 Сменить токен бота».": "Send it: «📥 Inbox» → «🔑 Change the bot token».",
    "Люди пишут боту с сайта, а я их сообщений пока не получаю. Telegram хранит их сутки. Пробую снова каждые "
    "5 минут.":
        "People write to the bot from your site and I don't get their messages for now. Telegram keeps them for a "
        "day. I try again every 5 minutes.",
    "{icon} Бот для сайтов не работает: его токен использует другая программа. Перевыпусти токен у @BotFather и "
    "пришли — кнопка ниже.":
        "{icon} The contact bot doesn't work: another program uses its token. Reissue the token at @BotFather and "
        "send it — the button below.",
    "🟠 Бот для сайтов не работает: его токен использует другая программа":
        "🟠 The contact bot doesn't work: another program uses its token",
    "Люди пишут боту с сайта, а я их сообщений не получаю: их забирает другая программа.":
        "People write to the bot from your site and I don't get their messages: another program takes them.",
    "этот же токен указан в другом сервисе или во второй копии бота, либо у бота включён webhook":
        "the same token set in another service or in a second copy of the bot, or a webhook set on the bot",
    "Перевыпустить токен: @BotFather → /mybots → бот → API Token → Revoke.":
        "Reissue the token: @BotFather → /mybots → the bot → API Token → Revoke.",
    "Прислать новый: «📥 Входящие» → «🔑 Сменить токен бота».": "Send the new one: «📥 Inbox» → «🔑 Change the bot token».",
    "…и ещё отправителей: {n} — назову завтра": "…and {n} more senders — I'll name them tomorrow",
    "короткий сбой у Telegram или сети у хостинга": "a short outage at Telegram or in the hosting's network",
    "Ничего делать не нужно, если это ненадолго: я напишу, когда бот заработает.":
        "Nothing to do if it is short: I'll write when the bot works again.",
    "Если так больше часа — перезапустить сервис на хостинге.": "If it lasts over an hour — restart the service at the hosting.",
    # The day's limit of messages sorted by Claude (inbox.over_daily_limit)
    "🟠 Входящие: дневной лимит сортировки ({limit}) исчерпан": "🟠 Inbox: the daily sorting limit ({limit}) is used up",
    "До конца суток (UTC) новые обращения не сортирую: они приходят карточкой «📥 Новое», без категории и "
    "проекта. Ни одно не теряется.":
        "Until the end of the day (UTC) I do not sort new messages: they come as a «📥 New» card, without a category "
        "or a project. None is lost.",
    "волна спама боту для сайтов или необычно много писем за день":
        "a spam wave to the bot for your sites or unusually many mails in a day",
    "Посмотреть 📥 Входящие: если пишет один и тот же отправитель — нажать «🚫 Спам» на его карточке.":
        "Look at 📥 Inbox: if it is one and the same sender — press «🚫 Spam» on their card.",
    "Если это живые люди — поднять лимит в настройках хостинга: INBOX_DAILY_LIMIT (0 — без лимита).":
        "If these are real people — raise the limit in the hosting settings: INBOX_DAILY_LIMIT (0 — no limit).",
}
PLURALS: dict[str, tuple[str, str]] = {
    "обращение": ("message", "messages"),
}
