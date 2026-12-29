"""English for bot/ui (see bot/i18n.py)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    "✅ Это я": "✅ It was me",
    "Снова сохранять примеры": "Resume saving examples",
    "Удалить примеры ответов": "Delete reply examples",
    "Удалить и остановить сбор": "Delete and stop saving",
    "Удалить все примеры для черновиков и остановить их сбор? Комментарии в очереди и ранее отправленные копии останутся. Сбор можно снова включить здесь.":
        "Delete all draft examples and stop saving them? Waiting comments and earlier backups will remain. You can resume here.",
    # Reply keyboard and greeting
    "✅ Теперь этот бот твой: он отвечает только тебе.": "✅ This bot is yours now: it answers only you.",
    # Report schedule in words
    "каждый день": "every day",
    "по будням": "on weekdays",
    "по выходным": "on weekends",
    "ни в один день": "on no day",
    "Пн": "Mon",
    "Вт": "Tue",
    "Ср": "Wed",
    "Чт": "Thu",
    "Пт": "Fri",
    "Сб": "Sat",
    "Вс": "Sun",
    "по понедельникам": "on Mondays",
    "по вторникам": "on Tuesdays",
    "по средам": "on Wednesdays",
    "по четвергам": "on Thursdays",
    "по пятницам": "on Fridays",
    "по субботам": "on Saturdays",
    "по воскресеньям": "on Sundays",
    "Нью-Йорк": "New York",
    "Лондон": "London",
    "Берлин": "Berlin",
    "Калининград": "Kaliningrad",
    "Москва": "Moscow",
    "Самара": "Samara",
    "Тбилиси": "Tbilisi",
    "Екатеринбург": "Yekaterinburg",
    "Ташкент": "Tashkent",
    "Алматы": "Almaty",
    "Новосибирск": "Novosibirsk",
    "Владивосток": "Vladivostok",
    "сегодня": "today",
    "завтра": "tomorrow",
    "{when} в {time}": "{when} at {time}",
    "не запланирован": "not scheduled",
    # Home and followers
    "⏭ Следующий отчёт: {next}": "⏭ Next report: {next}",
    "🔄 Обновить": "🔄 Refresh",
    "🧾 Итоги недели": "🧾 Weekly summary",
    "📈 За 30 дней": "📈 30 days",
    "🛡 Безопасность": "🛡 Security",
    "⚙️ Настройки": "⚙️ Settings",
    "⏳ Собираю свежие данные — это займёт несколько секунд…": "⏳ Collecting fresh data — this takes a few seconds…",
    "🖼 График за 30 дней": "🖼 30-day chart",
    "📋 По дням": "📋 By day",
    "Все": "All",
    "За 30 дней": "30 days",
    # Security
    "Безопасность": "Security",
    # Settings
    "<b>⚙️ Настройки</b>": "<b>⚙️ Settings</b>",
    "включён": "on",
    "выключен": "off",
    "📅 Дни отчёта": "📅 Report days",
    "🕗 Время отчёта": "🕗 Report time",
    "🌍 Часовой пояс": "🌍 Time zone",
    "🗣 Язык / Language": "🗣 Language",
    "<b>🗣 Язык / Language</b>": "<b>🗣 Language / Язык</b>",
    "Сейчас: {current}": "Now: {current}",
    "На этом языке — кнопки, отчёты и тревоги.": "Buttons, reports and alerts come in this language.",
    "🗣 Язык: {lang}": "🗣 Language: {lang}",
    "русский": "Russian",
    "английский": "English",
    "🗣 Говорю по-английски, как твой Telegram. Перейти на русский — кнопка ниже.": "🗣 I speak English, as your Telegram does. To switch to Russian, use the button below.",
    "📦 Бэкап сейчас": "📦 Backup now",
    "🖥 <b>Копия на твой сервер</b>\n\nПо этому адресу сервер может сам забирать свежую базу, например каждую ночь:\n"
    "<code>{url}</code>\n\nКлючей и токенов в копии нет, но адрес сам как ключ: кто его знает, скачает базу. "
    "Сменить его — выпустить новый токен бота в @BotFather.":
        "🖥 <b>A copy for your server</b>\n\nA server can take the fresh database from this address by itself, every "
        "night for example:\n<code>{url}</code>\n\nThe copy holds no keys or tokens, but the address is a key itself: "
        "whoever has it can download the database. To change it, get a new bot token from @BotFather.",
    "<b>📅 Дни отчёта</b>\n\n"
    "Сейчас: {days}, в {time}\n\n"
    "Отметь дни, когда присылать отчёт. Данные собираются каждый день, "
    "а о проблемах я пишу сразу, в любой день.":
        "<b>📅 Report days</b>\n\n"
        "Now: {days}, at {time}\n\n"
        "Mark the days to send the report on. Data is collected every day, "
        "and I report problems right away, on any day.",
    "Каждый день": "Every day",
    "Будни": "Weekdays",
    "Выходные": "Weekends",
    "Настройки": "Settings",
    "Часы ниже — по поясу {tz}.": "The hours below are in {tz}.",
    "<b>🕗 Время отчёта</b>\n\n"
    "Сейчас: {time}\n\n"
    "{zone} Час — в сетке, минуты — в ряду под ней.":
        "<b>🕗 Report time</b>\n\n"
        "Now: {time}\n\n"
        "{zone} The hour in the grid, the minutes in the row under it.",
    "✏️ Другой пояс…": "✏️ Another zone…",
    "<b>🌍 Часовой пояс</b>\n\n"
    "Сейчас: {tz}, там {now:%H:%M}\n\n"
    "По этому поясу считаются время и дни отчёта. Выбери свой — или нажми «✏️ Другой пояс…» и пришли его название, "
    "например Asia/Kolkata":
        "<b>🌍 Time zone</b>\n\n"
        "Now: {tz}, where it is {now:%H:%M}\n\n"
        "The report time and days follow this zone. Pick yours — or press «✏️ Another zone…» and send its "
        "name, e.g. Asia/Kolkata",
    "не подключено": "not connected",
    # LinkedIn
    "Профиль: {url}": "Profile: {url}",
    "не задан": "not set",
    "введено вручную": "entered by hand",
    "собрано по cookie": "collected via cookie",
    "Последнее значение: {count} — {how} {when}": "Last value: {count} — {how} {when}",
    "Последнее значение: пока нет": "Last value: none yet",
    "🟠 LinkedIn отклонил cookie: пришли новый — «🔑 Прислать cookie» ниже — или вводи число вручную.":
        "🟠 LinkedIn rejected the cookie: send a new one — «🔑 Send the cookie» below — or enter the count by hand.",
    "🟠 Cookie установлен {age} {d} назад и скоро истечёт — пора обновить.":
        "🟠 The cookie was set {age} {d} ago and expires soon — time to renew it.",
    "✅ Число собирается само по cookie. Он установлен {age} {d} назад, "
    "напомню обновить через ~{left} {ld}.":
        "✅ The count is collected automatically via cookie. It was set {age} {d} ago; "
        "I will remind you to renew it in ~{left} {ld}.",
    "✅ Число собирается само по cookie, но срок его жизни я не вижу. "
    "Пришли cookie заново — «🔑 Прислать cookie» ниже — и я напомню, когда его обновить.":
        "✅ The count is collected automatically via cookie, but I cannot see how long it lives. "
        "Send the cookie again — «🔑 Send the cookie» below — and I will remind you when to renew it.",
    "🔑 Прислать cookie": "🔑 Send the cookie",
    "🔑 Прислать токен": "🔑 Send the token",
    "<i>LinkedIn запрещает автоматический доступ, так что автосбор — на твой риск.</i>":
        "<i>LinkedIn forbids automated access, so automatic collection is at your own risk.</i>",
    # Instagram
    "Аккаунт: {account}": "Account: {account}",
    "Последнее значение: {count} — собрано {when}": "Last value: {count} — collected {when}",
    "🟠 Токена нет: без него число не собирается.": "🟠 No token: without it the count is not collected.",
    "🟠 Instagram отклонил токен: отозван или истёк — пришли новый: «🔑 Прислать токен» ниже.":
        "🟠 Instagram rejected the token: revoked or expired — send a new one: «🔑 Send the token» below.",
    "🟠 Токен истекает {date}: продлить его сам я не могу. Нажми «Generate token» в кабинете Meta "
    "и пришли новый через «🔑 Прислать токен».":
        "🟠 The token expires on {date}: I cannot renew it myself. Press «Generate token» in Meta's dashboard "
        "and send the new one with «🔑 Send the token».",
    "✅ Число собирается само по токену. Он задан {age} {d} назад.":
        "✅ The count is collected automatically with the token. It was set {age} {d} ago.",
    "По данным Meta, срока у токена нет: если Meta его отзовёт, я скажу.":
        "Meta says the token does not expire: if Meta revokes it, I will tell you.",
    "Действует до {date}: срок задан в настройках приложения Meta, продлить токен сам я не могу. "
    "За неделю до срока напомню.":
        "It works until {date}: the term is set in the Meta app's settings, and I cannot renew the token myself. "
        "I will remind you a week before.",
    "Срок токена Meta мне не сообщила: он задаётся в настройках приложения, по умолчанию токен "
    "бессрочный. Если Meta его отклонит, я скажу.":
        "Meta did not tell me the token's term: it is set in the app's settings, and by default the token "
        "does not expire. If Meta rejects it, I will tell you.",
    "<i>Это официальный API: бот читает только публичные данные своего аккаунта.</i>":
        "<i>This is the official API: the bot reads only its own account's public data.</i>",
    # Manual LinkedIn input
    "\nСейчас: {count}": "\nNow: {count}",
    "Сохранить {count}": "Save {count}",
    # Help
    # The icon dictionary (bot/monitors/__init__.py, ICON_LEGEND)
    "нужно действие сейчас": "act now",
    "нужно действие, но не сегодня": "act, but not today",
    "в порядке · снова работает · включено": "fine · works again · on",
    "не смог проверить": "could not check",
    "попробую ещё раз сам, тревогу не поднимаю": "I will try again myself, no alarm raised",
    "жду первой проверки": "waiting for the first check",
    "факт, который не проблема": "a fact, not a problem",
    # 🔔 Когда писать: quiet hours and «🔕 Помолчать…» (bot/ui.py when_to_write, bot/notifier.py)
    "🔔 Когда писать: {when}": "🔔 When to write: {when}",
    "🔔 Когда писать": "🔔 When to write",
    "тихие часы {start}–{end}": "quiet hours {start}–{end}",
    "<b>🔔 Когда писать</b>": "<b>🔔 When to write</b>",
    "🌙 выкл": "🌙 off",
    "🔕 Молчу до {until}.": "🔕 Muted until {until}.",
    "🌙 Тихие часы до {end:02d}:00": "🌙 Quiet hours until {end:02d}:00",
    "🌙 Накопилось, пока было тихо:": "🌙 Piled up while it was quiet:",
    "🌙 (продолжение)": "🌙 (continued)",
    "ℹ️ N — пункт целиком, с его кнопками.": "ℹ️ N — the item in full, with its buttons.",
    # Comments screen
    "Не подключено — нужно: {needs}. Тогда я буду смотреть каждый комментарий в группе обсуждения "
    "и присылать карточку с кнопками на запрещённый контент.": (
        "Not connected — needed: {needs}. Then I will look at every comment in the discussion group "
        "and send a card with buttons for prohibited content."
    ),
    "Режим: сообщаю. Каждый комментарий в группе обсуждения смотрит модель; на запрещённый контент "
    "через 2 минуты приходит карточка, если за это время его не удалил другой бот. Удалить или забанить — "
    "кнопкой под ней.": (
        "Mode: reporting. A model looks at every comment in the discussion group; prohibited content "
        "becomes a card 2 minutes later, unless another bot has deleted it by then. Deleting or banning is a "
        "button under it."
    ),
    "🧒 Опасность для детей (сексуализация, вербовка подростков) от {n}%: удаляю сразу, без "
    "вопросов и без карточки.": (
        "🧒 Danger to children (sexualization, recruiting teenagers) from {n}%: I delete it at once, without "
        "asking and without a card."
    ),
    "💸 Мошенничество от {n}% в первом сообщении автора: удаляю сразу, без карточки.":
        "💸 Fraud from {n}% in an author's first message: I delete it at once, without a card.",
    "Удалённое — на экране 🧹 Удалил сам. Остальное сам не удаляю и никого сам не баню.":
        "What I deleted is on 🧹 Deleted by me. I delete nothing else and ban nobody myself.",
    "Сам я ничего не удаляю. Кнопками ниже можно включить удаление сразу, без вопросов: 🧒 того, "
    "что опасно для детей, и 💸 мошенничества в первом сообщении автора.": (
        "I delete nothing myself. The buttons below switch on deleting at once, without asking: 🧒 what "
        "endangers children, and 💸 fraud in an author's first message."
    ),
    "💸 от {n}%": "💸 from {n}%",
    "💸 не удалять": "💸 don't delete",
    "<b>🧹 Удалил сам</b>": "<b>🧹 Deleted by me</b>",
    "🧹 Удалил сам": "🧹 Deleted by me",
    "За {days} дней: {n}": "In {days} days: {n}",
    "❌ Отмечено: ошибка": "❌ Marked: a mistake",
    "🔨 Автор забанен": "🔨 The author is banned",
    "❌ {n} — ошибка": "❌ {n} — a mistake",
    "↩️ {n} — разбанить": "↩️ {n} — unban",
    "🔨 {n} — забанить": "🔨 {n} — ban",
    "<b>Удалили без меня</b>": "<b>Deleted without me</b>",
    "Опасные, которых не стало раньше карточки: {n}": "Flagged ones gone before their card: {n}",
    "Обычные, по мнению модели: {n}": "Fine ones, as the model sees them: {n}",
    "<i>Это другой бот группы или сам автор: кто удалил, Telegram не говорит. Смотрю один раз, через "
    "2 минуты после комментария.</i>": (
        "<i>That is another bot of the group or the author: Telegram does not say who deleted it. I look once, "
        "2 minutes after the comment.</i>"
    ),
    "🧒 от {n}%": "🧒 from {n}%",
    "🧒 не удалять": "🧒 don't delete",
    "Группа: группа обсуждения канала {channel}, бот должен быть в ней админом с правом удалять "
    "сообщения и блокировать участников.": (
        "Group: the discussion group of {channel}; the bot must be its admin with the rights to delete "
        "messages and ban members."
    ),
    "Группа: {chat}, бот должен быть в ней админом с правом удалять сообщения и блокировать "
    "участников.": (
        "Group: {chat}; the bot must be its admin with the rights to delete messages and ban members."
    ),
    "Модель: {model}": "Model: {model}",
    "<b>За {days} дней</b>": "<b>Last {days} days</b>",
    "Проверено комментариев: {n}": "Comments checked: {n}",
    "Помеченных пока нет.": "Nothing flagged yet.",
    "Помечено · подтверждено · ложных:": "Flagged · confirmed · false:",
    "Точность по твоим отметкам: {pct}% ({confirmed} из {judged})": "Accuracy by your marks: {pct}% ({confirmed} of {judged})",
    "Отмечай карточки кнопками — из отметок складывается точность.": "Mark the cards with the buttons — the marks add up to the accuracy.",
    # The channel screen (bot/ui.py channel_screen)
    "📣 Канал": "📣 Channel",
    "<b>📣 Канал {channel}</b>": "<b>📣 Channel {channel}</b>",
    "Не подключено — нужно: {needs}.": "Not connected — needed: {needs}.",
    # the text-input conversations and the restore prompt
    "✅ Восстановить": "✅ Restore",
    # the reply keyboard, the home screen, 🔌 Подключения
    "сегодня {time}": "today {time}",
    "📤 <b>Отправки</b>": "📤 <b>Deliveries</b>",
    # 🔎 Репутация (bot/ui.py reputation_screen) and its inputs
    "🔎 Репутация": "🔎 Reputation",
    "<b>🔎 Репутация</b>": "<b>🔎 Reputation</b>",
    (
        "Раз в неделю — один отчёт: сколько раз тебя и твои продукты искали и сколько раз ИИ-ассистенты "
        "открывали твои страницы, рядом — рост подписчиков. "
        "Нечего сказать — молчу. Я только читаю: ключи Google и Cloudflare ничего другого и не умеют, "
        "токен Яндекса по его правилам умеет ещё добавлять сайты в Вебмастер. "
        "Ключи я не показываю и в бэкап не кладу."
    ): (
        "Once a week, one report: how often you and your products were searched for and how often AI assistants "
        "opened your pages, next to the follower growth. "
        "Nothing to say — I stay silent. I only read: the Google and Cloudflare keys can do nothing else, "
        "the Yandex token, by Yandex's rules, can also add sites to Webmaster. "
        "I never show the keys or put them in the backup."
    ),
    "🏷 Брендовые слова: {words}": "🏷 Brand words: {words}",
    "{icon} Брендовые слова не заданы — без них поиски не считаются":
        "{icon} No brand words yet — without them searches are not counted",
    "🏷 Брендовые слова": "🏷 Brand words",
    "Search Console — брендовые запросы": "Search Console — brand queries",
    "Вебмастер — брендовые запросы": "Yandex.Webmaster — brand queries",
    "Обновлено: {when}": "Updated: {when}",
    "За неделю подключённые источники ничего не нашли.": "The connected sources found nothing this week.",
    "Цифр ещё нет — нажми «🔄 Обновить».": "No numbers yet — tap «🔄 Refresh».",
    (
        "🏷 Пришли через запятую, как тебя и твои продукты ищут: имя и фамилию (обоими алфавитами, если так ищут), "
        "названия продуктов и сайтов — например: Семён Моргунов, Semyon Morgunov, FoundYou, Fingerprint. "
        "Регистр не важен; пробел внутри слова находит и слитное написание."
    ): (
        "🏷 Send, comma-separated, how people search for you and your products: your name (in both alphabets if "
        "people search that way), the names of the products and sites — for example: Semyon Morgunov, FoundYou, "
        "Fingerprint. Case does not matter; a space inside a word also finds it written as one."
    ),
    "🕒 Последний сбор: {when}": "🕒 Last collection: {when}",
    "🧭 Осталось настроить:": "🧭 Left to set up:",
    "часовой пояс — пока {tz}, выбери свой": "the time zone — {tz} for now, pick yours",
    "токен Instagram — без него число не собирается": "the Instagram token — no count without it",
    "LinkedIn — cookie для автосбора или первое число вручную":
        "LinkedIn — a cookie for automatic collection, or the first number by hand",
    "🌍 Выбрать часовой пояс": "🌍 Choose the time zone",
    "<b>🔌 Подключения</b>": "<b>🔌 Connections</b>",
    "Подключения": "Connections",
    "{icon} {label} — не подключено": "{icon} {label} — not connected",
    "📣 Пришли @username канала или ссылку t.me/…, а если канал закрытый — перешли сюда любой его пост. Сначала добавь меня в администраторы канала: так я увижу и подписчиков, и вступления с постами. Убрать канал, заданный здесь, — пришли «-».":
        "📣 Send the channel's @username or a t.me/… link; for a private channel, forward any of its posts here. "
        "Make me an admin of the channel first: that is how I see the followers, the joins and the posts. "
        "To remove a channel set here, send «-».",
    "📣 Ты сделал меня администратором канала «{title}». Подключить его? Я буду считать подписчиков и записывать вступления, посты и реакции.":
        "📣 You made me an admin of the channel «{title}». Connect it? I'll count the subscribers and record "
        "joins, posts and reactions.",
    "✅ Подключить канал": "✅ Connect the channel",
    "▶️ Шаг 1 из 2. Пришли id канала YouTube — 24 знака, начинается с UC (studio.youtube.com → Настройки → Канал → Расширенные настройки), или ссылку youtube.com/channel/UC…. Убрать канал, заданный здесь, — пришли «-».":
        "▶️ Step 1 of 2. Send the YouTube channel id — 24 characters, starts with UC "
        "(studio.youtube.com → Settings → Channel → Advanced settings), or a youtube.com/channel/UC… link. "
        "To remove a channel set here, send «-».",
    "📸 Пришли @username Instagram (аккаунт должен быть профессиональным: Creator или Business). Токен попрошу следующим шагом. Убрать аккаунт, заданный здесь, — пришли «-».":
        "📸 Send your Instagram @username (the account must be professional: Creator or Business). "
        "I will ask for the token as the next step. To remove an account set here, send «-».",
    "💼 Пришли ссылку на свой профиль LinkedIn вида https://www.linkedin.com/in/имя/. Убрать профиль, заданный здесь, — пришли «-».":
        "💼 Send the link to your LinkedIn profile, like https://www.linkedin.com/in/name/. "
        "To remove a profile set here, send «-».",
    "🐙 Пришли логин GitHub или ссылку github.com/логин. Ключ не нужен: подписчики и звёзды открыты "
    "всем. Убрать профиль, заданный здесь, — пришли «-».":
        "🐙 Send your GitHub login or a github.com/login link. No key is needed: followers and stars "
        "are public. To remove a profile set here, send «-».",
    "🟠 нужен токен": "🟠 a token is needed",
    "🟠 токен отклонён": "🟠 the token was rejected",
    "🟠 токен истекает {date}": "🟠 the token expires on {date}",
    "🟠 cookie отклонён, число вручную": "🟠 the cookie was rejected, the number by hand",
    "🟠 подтверди первое число": "🟠 confirm the first number",
    "✅ собирается": "✅ collected",
    "⏳ первый сбор ещё не был": "⏳ no collection yet",
    # bot/callbacks.py — the rows under alerts and reports
    "🏠 Главная": "🏠 Home",
    "💬 Комментарии": "💬 Comments",
    "🔌 Подключения": "🔌 Connections",
    "⚙️ Не присылать такие": "⚙️ Stop sending these",
    "ℹ️ Подробнее": "ℹ️ Details",
    # The ☰ menu, the old buttons under the input field (BOT_PRINCIPLES §2) and the greeting
    "📖 Что я умею": "📖 What I do",
    "❓ Значки": "❓ Icons",
    "✖️ Отмена": "✖️ Cancel",
    "Это не похоже на число. Пришли только цифры, например 4520, или нажми «✖️ Отмена».":
        "That does not look like a number. Send digits only, e.g. 4520, or press «✖️ Cancel».",
    # «🔕 Помолчать…» on the home screen
    "🔕 Помолчать…": "🔕 Mute…",
    "<b>🔕 Помолчать</b>": "<b>🔕 Mute</b>",
    "Тихие часы на каждую ночь — ⚙️ Настройки → 🔔 Когда писать.":
        "Quiet hours for every night — ⚙️ Settings → 🔔 When to write.",
    # «📖 Что я умею»
    "<b>Подписчики</b>": "<b>Followers</b>",
    "<b>Безопасность</b>": "<b>Security</b>",
    "<b>Сам за собой</b>": "<b>Looking after myself</b>",
    # «❓ Значки»
    # ⏱ Сторож (bot/watchdog.py, bot/ui.py)
    "⏱ Сторож": "⏱ Watchdog",
    "{icon} ⏱ Сторож — не подключён: если я остановлюсь, никто не скажет":
        "{icon} ⏱ Watchdog — not connected: if I stop, nobody will tell you",
    "{icon} ⏱ Сторож — {who}: {reason}": "{icon} ⏱ Watchdog — {who}: {reason}",
    "{icon} ⏱ Сторож — {who}, отметка {when}": "{icon} ⏱ Watchdog — {who}, last ping {when}",
    "{icon} ⏱ Сторож — {who}, первая отметка после ежедневного сбора":
        "{icon} ⏱ Watchdog — {who}, the first ping after the daily collection",
    "<b>⏱ Сторож</b>": "<b>⏱ Watchdog</b>",
    "Ссылка задана здесь, в чате; адрес я не показываю — по нему можно отмечаться за меня.":
        "The link was set here, in the chat; I do not show the address — it lets anyone ping in my name.",
    "Последние письма: {senders}": "Latest emails: {senders}",
    "Ни одного письма: {networks} — если они пишут на другой ящик, перешли и его.": (
        "Not a single email: {networks} — if they write to another mailbox, forward that one too."
    ),
    "Заменить токен — «🔑 Прислать токен» и новый одним сообщением. "
    "Я проверю его и сразу удалю сообщение.":
        "To replace the token — «🔑 Send the token» and the new one in one message. "
        "I will check it and delete the message right away.",
    "<b>Как подключить</b> (бесплатно, 2 минуты):": "<b>How to connect it</b> (free, 2 minutes):",
    "🔗 Прислать ссылку": "🔗 Send the link",
    "📡 Проверить связь": "📡 Check the link",
    "⏏ Отключить": "⏏ Disconnect",
    "✅ Да, отключить": "✅ Yes, disconnect",
    "check не найден — удалён или ссылка скопирована не целиком": "check not found — deleted, or the link was copied in part",
    "отвечает ошибкой {status}": "answers with error {status}",
    "не ответил за 10 с": "did not answer within 10 s",
    "не удаётся подключиться — сеть или DNS": "cannot connect — network or DNS",
    "не отвечает": "does not answer",
    "TofsDevOps не принял отметку": "TofsDevOps did not take the ping",
    "Начнём: выбери сеть, которую подключить первой. Проще всего — Telegram-канал: достаточно сделать меня его админом.":
        "Let's start: pick the network to connect first. The easiest is a Telegram channel: just make me its admin.",
    "сеть — пока ни одна не подключена":
        "a network — none is connected yet",
    "🔌 Подключить сеть":
        "🔌 Connect a network",
    "📸 Токен Instagram":
        "📸 Instagram token",
    "💼 Первое число LinkedIn":
        "💼 First LinkedIn count",
    "Ссылка задана в настройках хостинга (HEALTHCHECK_URL). Пришли другую — она её заменит.":
        "The link is set in the hosting settings (HEALTHCHECK_URL). Send another one and it replaces it.",
    "1. Зарегистрируйся на healthchecks.io и нажми «Add Check».":
        "1. Sign up at healthchecks.io and press «Add Check».",
    "2. В «Period» поставь 1 day, в «Grace Time» — 3 hours: сторож подождёт 3 часа после пропущенной отметки и только потом напишет тебе.":
        "2. Set «Period» to 1 day and «Grace Time» to 3 hours: the watchdog waits 3 hours after a missed check-in and only then writes to you.",
    "3. Скопируй ссылку вида https://hc-ping.com/… и нажми «🔗 Прислать ссылку» — я сразу отмечусь по ней и скажу, дошло ли.":
        "3. Copy the link that looks like https://hc-ping.com/… and press «🔗 Send the link» — I check in on it at once and tell you whether it got through.",
    "Ссылка из TofsDevOps (задача «раз в сутки») тоже подходит — тогда на его главном экране появятся строки по сетям.":
        "A link from TofsDevOps (a «once a day» job) works too — then its home screen gets a line per network.",
    "Пошагово: {guide}":
        "Step by step: {guide}",
    "Cloudflare — сколько раз ChatGPT, Claude, Perplexity и другие ассистенты открывали твои страницы":
        "Cloudflare — how many times ChatGPT, Claude, Perplexity and other assistants opened your pages",
    "<b>⏏ Отключить сторожа?</b>\n\nЯ перестану отмечаться по ссылке из чата. Саму проверку на healthchecks.io поставь на паузу, иначе она напишет, что я пропал.":
        "<b>⏏ Disconnect the watchdog?</b>\n\nI will stop checking in with the link from the chat. Pause the check itself on healthchecks.io, or it will write that I am gone.",
    "Буду отмечаться по ссылке из настроек хостинга.":
        "I will check in with the link from the hosting settings.",
    " · сборка {commit}":
        " · build {commit}",
    "Версия {version}":
        "Version {version}",
    "<b>Автосбор</b>: нажми «🔑 Прислать cookie» и пришли cookie li_at — строку, по которой LinkedIn узнаёт, что ты вошёл. Я проверю её и сразу удалю сообщение.":
        "<b>Automatic collection</b>: press «🔑 Send the cookie» and send the li_at cookie — the string by which LinkedIn knows you are signed in. I will check it and delete the message right away.",
    "Нужно: профессиональный аккаунт (Автор или Бизнес) и около 15 минут в кабинете Meta для разработчиков. Пошагово: {guide}":
        "You need a professional account (Creator or Business) and about 15 minutes in Meta's developer dashboard. Step by step: {guide}",
    "✅ Число собирается само по токену из настроек хостинга.":
        "✅ The number is collected by itself with the token from the hosting settings.",
    "Когда токен готов, нажми «🔑 Прислать токен» и пришли его одним сообщением. Я проверю его и сразу удалю сообщение.":
        "When the token is ready, press «🔑 Send the token» and send it in one message. I will check it and delete the message right away.",
    "🔑 Ключ Google для Search Console, только на чтение: в Google Cloud заводится служебный аккаунт с файлом ключа, а в Search Console ему открывают доступ к сайту. Пошагово: {guide}\nПришли файл или его текст одним сообщением — я проверю ключ и сразу удалю сообщение.":
        "🔑 A Google key for Search Console, read-only: Google Cloud gets a service account with a key file, and Search Console gives it access to your site. Step by step: {guide}\nSend the file or its text in one message — I will check the key and delete the message right away.",
    "🔑 Токен Яндекс.Вебмастера: приложение на oauth.yandex.ru с правами webmaster:hostinfo и webmaster:verify — так велит Яндекс; второе умеет ещё добавлять сайты, я только читаю. Токен живёт полгода — когда истечёт, отчёт скажет. Пошагово: {guide}\nПришли его одним сообщением — я проверю и сразу удалю.":
        "🔑 A Yandex Webmaster token: an app at oauth.yandex.ru with the rights webmaster:hostinfo and webmaster:verify — Yandex asks for both; the second can also add sites, I only read. The token lives half a year — the report says when it expires. Step by step: {guide}\nSend it in one message — I will check it and delete it right away.",
    "🔑 Токен Cloudflare, только на чтение: dash.cloudflare.com → My Profile → API Tokens → Create Token, права «Zone Read» и «Analytics Read». Пошагово: {guide}\nПришли токен одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A Cloudflare token, read-only: dash.cloudflare.com → My Profile → API Tokens → Create Token, permissions «Zone Read» and «Analytics Read». Step by step: {guide}\nSend the token in one message — I will check it and delete the message right away.",
    "🔑 Шаг 2 из 2. Ключ YouTube бесплатный, делается за 5 минут в Google Cloud: {guide}\nПришли его одним сообщением — я проверю его на твоём канале и сразу удалю сообщение.":
        "🔑 Step 2 of 2. A YouTube key is free and takes 5 minutes in Google Cloud: {guide}\nSend it in one message — I will check it on your channel and delete the message right away.",
    "🔑 Пришли cookie li_at одним сообщением. Это длинная строка, по которой LinkedIn узнаёт, что ты вошёл. На компьютере в Chrome: linkedin.com → правый клик → «Просмотреть код» → Application → Cookies → linkedin.com → li_at → Value. Пошагово: {guide}\nЯ проверю его и сразу удалю сообщение.":
        "🔑 Send the li_at cookie in one message. It is a long string by which LinkedIn knows you are signed in. On a computer, in Chrome: linkedin.com → right click → «Inspect» → Application → Cookies → linkedin.com → li_at → Value. Step by step: {guide}\nI will check it and delete the message right away.",
    "🔑 Пришли токен Instagram одним сообщением: его выдаёт кабинет Meta для разработчиков, кнопка «Generate token». Пошагово: {guide}\nЯ проверю его и сразу удалю сообщение.":
        "🔑 Send the Instagram token in one message: Meta's developer dashboard issues it, the «Generate token» button. Step by step: {guide}\nI will check it and delete the message right away.",
    "🌍 Пришли город или название пояса одним сообщением: Ташкент, Berlin, Asia/Tashkent.":
        "🌍 Send a city or a zone name in one message: Tashkent, Berlin, Asia/Tashkent.",
    "🔗 Пришли ссылку сторожа одним сообщением: https://hc-ping.com/… из healthchecks.io или ссылку из TofsDevOps. Я сразу отмечусь по ней, скажу, дошло ли, и удалю сообщение.":
        "🔗 Send the watchdog link in one message: https://hc-ping.com/… from healthchecks.io or a link from TofsDevOps. I will check in on it at once, tell you whether it got through and delete the message.",
    "Не знаю такой пояс. Пришли город по-английски (Berlin) или название вида Europe/Berlin — или нажми «✖️ Отмена».":
        "I do not know that zone. Send a city in English (Berlin) or a name like Europe/Berlin — or press «✖️ Cancel».",
    "Платно: каждый комментарий — запрос к Claude по твоему ключу.":
        "Paid: every comment is a request to Claude on your key.",
    "Цену модели {model} я не знаю — после первых проверок покажу израсходованные токены.":
        "I don't know the price of {model} — after the first checks I will show the tokens spent.",
    "Около {usd} за комментарий на {model}.":
        "About {usd} per comment on {model}.",
    "За {days} дней: {checks}, ≈ {usd} ({models}).":
        "Last {days} days: {checks}, ≈ {usd} ({models}).",
    "За {days} дней: {checks}.":
        "Last {days} days: {checks}.",
    "{model}: {tokens_in} токенов на входе, {tokens_out} на выходе — цену этой модели я не знаю.":
        "{model}: {tokens_in} input tokens, {tokens_out} output — I don't know this model's price.",
    "<i>По ценам Anthropic на {date}; точный счёт — на console.anthropic.com.</i>":
        "<i>At Anthropic's prices of {date}; the exact bill is on console.anthropic.com.</i>",
    "Не подключено: нужен ключ Claude API и Telegram-канал с группой обсуждения. Тогда я буду смотреть каждый комментарий в группе обсуждения и присылать карточку с кнопками на запрещённый контент.":
        "Not connected: it needs a Claude API key and a Telegram channel with a discussion group. Then I look at every comment in the discussion group and send a card with buttons for prohibited content.",
    "Ключ Claude есть; осталось подключить Telegram-канал с группой обсуждения: ⚙️ → 🔌 Подключения → «➖ Telegram».":
        "The Claude key is there; what is left is a Telegram channel with a discussion group: ⚙️ → 🔌 Connections → «➖ Telegram».",
    "задан в чате":
        "set in the chat",
    "из настроек хостинга":
        "from the hosting settings",
    "🔑 Ключ Claude: {source}":
        "🔑 Claude key: {source}",
    "✏️ Ключ Claude":
        "✏️ Claude key",
    "🔑 Прислать ключ Claude":
        "🔑 Send the Claude key",
    "Лимит: {n} {checks} в сутки — волна спама не станет счётом.":
        "Limit: {n} {checks} a day — a spam wave will not become a bill.",
    "Лимит: нет — каждая проверка оплачивается, сколько бы их ни было.":
        "Limit: none — every check is paid for, however many there are.",
    "без лимита":
        "no limit",
    "{icon} 💬 Комментарии — ключ Claude задан":
        "{icon} 💬 Comments — the Claude key is set",
    "{icon} 💬 Комментарии — нужен ключ Claude (платный)":
        "{icon} 💬 Comments — needs a Claude key (paid)",
    "🔑 Пришли ключ Claude API одним сообщением. Где взять: console.anthropic.com → API Keys → Create Key. Совет: заведи для бота отдельное рабочее пространство (Workspace) с лимитом расходов — тогда волна спама не станет счётом. Пошагово: {guide}\nЯ проверю ключ и сразу удалю сообщение. Убрать ключ, заданный здесь, — пришли «-».":
        "🔑 Send the Claude API key in one message. Where to get it: console.anthropic.com → API Keys → Create Key. Tip: give the bot a Workspace of its own with a spend limit — then a spam wave will not become a bill. Step by step: {guide}\nI will check the key and delete the message right away. To remove a key set here, send «-».",
    "{icon} ✉️ Письма безопасности — подключены":
        "{icon} ✉️ Security emails — connected",
    "{icon} ✉️ Письма безопасности — не подключены":
        "{icon} ✉️ Security emails — not connected",
    "✉️ Письма безопасности":
        "✉️ Security emails",
    "{icon} не принимает пароль приложения":
        "{icon} does not take the app password",
    "{icon} не смог проверить ({when})":
        "{icon} could not check ({when})",
    "{icon} проверен {when}":
        "{icon} checked {when}",
    "{icon} первая проверка — в течение 5 минут":
        "{icon} first check within 5 minutes",
    "{icon} не отвечает":
        "{icon} not answering",
    "{icon} не ответил на последний опрос":
        "{icon} did not answer the last poll",
    "{icon} отвечает":
        "{icon} answering",
    "<b>✉️ Письма безопасности</b>":
        "<b>✉️ Security emails</b>",
    "Письма «новый вход», «пароль изменён», «добавлен ключ» от соцсетей, GitHub, Microsoft и Яндекса — сюда, в течение 5 минут. Тревожные звонят даже ночью.":
        "«New sign-in», «password changed», «key added» emails from the social networks, GitHub, Microsoft and Yandex — here, within 5 minutes. The alarming ones ring even at night.",
    "📮 Ящик: {address} — {state}":
        "📮 Mailbox: {address} — {state}",
    "✏️ Ящик":
        "✏️ Mailbox",
    "{icon} 📮 Отдельный ящик — не подключён":
        "{icon} 📮 A separate mailbox — not connected",
    "📮 Отдельный ящик (просто)":
        "📮 A separate mailbox (simple)",
    "☁️ Воркер: {host} — {state}":
        "☁️ Worker: {host} — {state}",
    "✏️ Воркер":
        "✏️ Worker",
    "{icon} ☁️ Свой воркер на Cloudflare — не подключён":
        "{icon} ☁️ Your own Cloudflare worker — not connected",
    "☁️ Свой воркер на Cloudflare (для продвинутых)":
        "☁️ Your own Cloudflare worker (advanced)",
    "⬜ Проверка писем выключена: ⚙️ Настройки → 🩺 Проверки.":
        "⬜ The email check is switched off: ⚙️ Settings → 🩺 Checks.",
    "Как это устроено: заведи отдельный ящик только для бота, в основном ящике настрой фильтр, который пересылает туда уведомления безопасности, а мне дай пароль приложения от отдельного ящика. Пошагово: {guide}":
        "How it works: make a separate mailbox just for the bot, set a filter in your main mailbox that forwards the security notifications there, and give me an app password of the separate one. Step by step: {guide}",
    "⏏ Отключить ящик":
        "⏏ Disconnect the mailbox",
    "⏏ Отключить воркер":
        "⏏ Disconnect the worker",
    "<b>⏏ Отключить ящик?</b>\n\nЯ перестану читать отдельный ящик и забуду пароль приложения. Сам пароль удали в настройках аккаунта (Gmail: myaccount.google.com/apppasswords; Яндекс: id.yandex.ru → Безопасность → Пароли приложений), а фильтр пересылки — в основном ящике.":
        "<b>⏏ Disconnect the mailbox?</b>\n\nI will stop reading the separate mailbox and forget the app password. Delete the password itself in the account's settings (Gmail: myaccount.google.com/apppasswords; Yandex: id.yandex.ru → Security → App passwords), and the forwarding filter in your main mailbox.",
    "<b>⏏ Отключить воркер?</b>\n\nЯ перестану забирать письма у воркера, заданного в чате. Если воркер задан в настройках хостинга — буду забирать у него.":
        "<b>⏏ Disconnect the worker?</b>\n\nI will stop fetching mail from the worker set in the chat. If a worker is set in the hosting settings, I will fetch from that one.",
    "📮 Шаг 1 из 2. Пришли адрес отдельного ящика для бота — Gmail или Яндекс, например my.alerts.bot@gmail.com. Заведи новый, не основной: пароль приложения даёт доступ ко всему ящику. Пошагово: {guide}\nУбрать ящик, заданный здесь, — пришли «-».":
        "📮 Step 1 of 2. Send the address of a separate mailbox for the bot — Gmail or Yandex, for example my.alerts.bot@gmail.com. Make a new one, not your main one: an app password opens the whole mailbox. Step by step: {guide}\nTo remove a mailbox set here, send «-».",
    "📮 Шаг 2 из 2. Пришли пароль приложения от этого ящика одним сообщением.\nGmail: включи двухэтапную проверку → myaccount.google.com/apppasswords → создай пароль.\nЯндекс: id.yandex.ru → Безопасность → Пароли приложений → Почта, и в настройках почты разреши почтовые программы (IMAP).\nЯ проверю вход и сразу удалю сообщение.":
        "📮 Step 2 of 2. Send an app password of this mailbox in one message.\nGmail: turn on 2-Step Verification → myaccount.google.com/apppasswords → create a password.\nYandex: id.yandex.ru → Security → App passwords → Mail, and allow email clients (IMAP) in the mail settings.\nI will check the sign-in and delete the message right away.",
    "☁️ Шаг 1 из 2. Пришли адрес своего почтового воркера на Cloudflare, вида https://socialbot-mail.<аккаунт>.workers.dev. Это путь для продвинутых: нужен свой домен в Cloudflare. Пошагово: {guide}\nУбрать воркер, заданный здесь, — пришли «-».":
        "☁️ Step 1 of 2. Send the address of your own mail worker on Cloudflare, like https://socialbot-mail.<account>.workers.dev. This is the advanced way: it needs a domain of your own on Cloudflare. Step by step: {guide}\nTo remove a worker set here, send «-».",
    "🔑 Шаг 2 из 2. Пришли токен, который ты задал воркеру при установке, одним сообщением — я проверю его запросом к воркеру и сразу удалю сообщение.":
        "🔑 Step 2 of 2. Send the token you gave the worker when you set it up, in one message — I will check it with a request to the worker and delete the message right away.",
    # The home screen (bot/ui.py home) and what needs the owner (bot/attention.py)
    "…и ещё {n}": "…and {n} more",
    "{icon} Остальное в порядке": "{icon} Everything else is fine",
    "{icon} Всё в порядке": "{icon} Everything is fine",
    "{what} — {day}": "{what} — {day}",
    "{what} ×{n}": "{what} ×{n}",
    "{what}: не доходят — {reason}": "{what}: not arriving — {reason}",
    "Почта для писем безопасности не принимает пароль приложения":
        "The mailbox for security emails does not accept its app password",
    "{source}: отчёт о репутации без данных — {reason}": "{source}: the reputation report got no data — {reason}",
    # --- bot/status.py and its screen: «🩺 Проверки»
    "Число подписчиков на сайте": "The follower count on the site",
    "Сторож {who}": "Watchdog {who}",
    "Сторожа нет: мой сбой никто не заметит": "No watchdog: nobody will notice if I stop",
    "↳ — подробности строки над ней: кто пришёл и ушёл, за какие дни данные":
        "↳ — details of the line above: who joined and left, which days the data covers",
    "без пропусков": "no gaps",
    "сбор {when}": "collected {when}",
    ", правок: {n}": ", changes: {n}",
    "проверка {when}": "checked {when}",
    "{what} — ещё не было": "{what} — none yet",
    "вручную {when}": "by hand {when}",
    "сбора ещё не было": "no collection yet",
    "последний сбор {when}": "the last collection {when}",
    "пропуски: {missed}": "gaps: {missed}",
    "сверен {when}": "checked {when}",
    "{labels}: не сверялся с {when}": "{labels}: not checked since {when}",
    "ссылок нет": "no links",
    "ящик не принимает пароль": "the mailbox refuses the password",
    "ящик {when}": "mailbox {when}",
    "воркер молчит {n} опросов": "the worker silent for {n} polls",
    "воркер {when}": "worker {when}",
    ", тревог за неделю: {n}": ", alarms this week: {n}",
    "без данных: {reason}": "no data: {reason}",
    "{n}, обновлено {day}": "{n}, updated {day}",
    "событий ещё не было": "no events yet",
    "событие {when}": "event {when}",
    "{n} за неделю": "{n} this week",
    "{what} — сбой с {when}": "{what} — failing since {when}",
    "Сторож — не подключён": "Watchdog — not connected",
    ", ждут: {n}": ", waiting: {n}",
    "Сети": "Networks",
    "Проверки": "Checks",
    "Сам бот": "The bot itself",
    "собрано {when}": "collected {when}",
    "токен до {date}": "token until {date}",
    "токен бессрочный": "token without an end date",
    "cookie {age} дн.": "cookie {age} days old",
    "все {n} открываются": "all {n} open",
    "{broken} из {n} не открываются": "{broken} of {n} do not open",
    "Claude не отвечает с {when}": "Claude has not answered since {when}",
    "{label} — не подключено": "{label} — not connected",
    "включено — пишет только о проблеме": "on — writes only about a problem",
    "не работает: подробности — 📥 Входящие": "not working: details in 📥 Inbox",
    "сбоев не вижу": "no failures seen",
    "Сторож — не подключён: если я остановлюсь, никто не скажет":
        "Watchdog — not connected: if I stop, nobody will say so",
    # 1.27.0: each thing said one way
    "{icon} Сейчас всё в порядке": "{icon} All is well now",
    "{icon} Посмотри «🛡 Безопасность» ниже": "{icon} See «🛡 Security» below",
    "<b>🔢 LinkedIn вручную</b>\n\nПришли число подписчиков одним сообщением, например 4520.{current}": "<b>🔢 LinkedIn by hand</b>\n\nSend the follower count in one message, e.g. 4520.{current}",
    "<b>🔢 Проверь число</b>\n\n{count} сильно отличается от прошлого значения {prev}. Возможно, это опечатка.": "<b>🔢 Check the number</b>\n\n{count} differs a lot from the previous value {prev}. It may be a typo.",
    "Без ключей проверяю сам адрес: не выдаёт ли он себя за известный сервис, давно ли зарегистрирован домен. С ключами — ещё и по базам опасных сайтов; все бесплатные:": "Without keys I check the address itself: whether it poses as a known service, how long ago the domain was registered. With keys — also against databases of dangerous sites; all of them free:",
    "Поиски — за неделю, закончившуюся три дня назад: поисковики отдают данные с задержкой, а редкие запросы Google не показывает — поиски по личному имени часто дают 0.": "Searches are for the week that ended three days ago: the search engines give their data late, and Google does not show rare queries — searches for a personal name often come out as 0.",
    "Пришли мне ссылку или перешли сообщение с ней — скажу, можно ли по ней переходить. Саму ссылку я не открываю.": "Send me a link or forward a message with one — I'll tell you whether it is safe to open. I don't open the link itself.",
    "Просмотры, пересылки и цитирование Telegram боту не сообщает — они в статистике канала (в канале: ⋮ → Статистика).": "Telegram does not tell a bot about views, forwards and citations — they are in the channel's statistics (in the channel: ⋮ → Statistics).",
    "Сколько раз тебя и твои продукты искали и сколько раз ИИ-ассистенты открывали твои страницы. Раз в неделю цифры приходят в «🧾 Итоги недели», подробно — здесь. Нужен свой сайт в Google Search Console, Яндекс.Вебмастере или Cloudflare: без сайта этот раздел можно пропустить.": "How many times people searched for you and your products and how many times AI assistants opened your pages. Once a week the numbers come in «🧾 Weekly summary», in detail — here. It needs a site of your own in Google Search Console, Yandex Webmaster or Cloudflare: without a site you can skip this section.",
    "Сторож — сервис, у которого я отмечаюсь после каждого ежедневного сбора; не отметился вовремя — он пишет тебе сам.": "A watchdog is a service I check in with after every daily collection; when I miss it, it writes to you itself.",
    "Я только читаю; ключи не показываю и в бэкап не кладу.": "I only read; I never show the keys or put them in the backup.",
    "без звука; ночью и в «🔕 Помолчать» ждёт сводки": "silent; at night and during «🔕 Mute» it waits for the digest",
    "воркер опрошу за 5 мин": "worker — I'll poll it within 5 min",
    "ждут: {n}": "waiting: {n}",
    "звонит сразу, даже ночью и в «🔕 Помолчать»": "rings at once, even at night and during «🔕 Mute»",
    "молчу до {until}": "muted until {until}",
    "посмотреть: {n}": "to look at: {n}",
    "проверю при ежедневном сборе": "I'll check with the daily collection",
    "сверю за 30 мин": "I'll check within 30 min",
    "ящик проверю за 5 мин": "mailbox — I'll check it within 5 min",
    "✏️ Сменить аккаунт": "✏️ Change account",
    "✏️ Сменить профиль": "✏️ Change profile",
    "⬜ Выключено — комментарии не проверяются. Включить: ⚙️ Настройки → 🩺 Проверки.": "⬜ Switched off — comments are not checked. To switch it on: ⚙️ Settings → 🩺 Checks.",
    "⬜ Выключено — события не записываются. Включить: ⚙️ Настройки → 🩺 Проверки.": "⬜ Switched off — events are not recorded. To switch it on: ⚙️ Settings → 🩺 Checks.",
    "🔔 Снова писать": "🔔 Unmute",
    "🔕 Молчу до {until}": "🔕 Muted until {until}",
    "🔕 Помолчать 8 ч": "🔕 Mute for 8 h",
    "🔢 Ввести заново": "🔢 Enter again",
    "🔢 Ввести число вручную": "🔢 Enter count by hand",
    "🔢 Число вводится вручную: cookie не задан.": "🔢 The count is entered by hand: no cookie is set.",
    "🔢 число вручную": "🔢 the number by hand",
    "🔴 — похоже на взлом, смена пароля или почты, пропавший профиль, проверка писем молчит, опасный комментарий — придёт сразу, со звуком. Остальное, и новый вход в аккаунт тоже, подождёт и придёт одной сводкой.": "🔴 — a likely hijack, a changed password or email, a vanished profile, a mail check gone silent, a dangerous comment — comes at once, with sound. Everything else, a new sign-in included, waits and comes as one digest.",
    # bot/ui.py — 💭 Без ответа, and its lines in attention.py and status.py
    "⬜ Выключено — новые комментарии не записываются. Включить: ⚙️ Настройки → 🩺 Проверки.": (
        "⬜ Switched off — new comments are not recorded. To switch it on: ⚙️ Settings → 🩺 Checks."
    ),
    "✍️ Черновики ответов": "✍️ Reply drafts",
    "<b>✍️ Черновики ответов</b>": "<b>✍️ Reply drafts</b>",
    "<i>Черновики ответов в твоём стиле — с ключом Claude: ⚙️ → 🔌 Подключения → 💬 Комментарии.</i>": (
        "<i>Reply drafts in your style — with a Claude key: ⚙️ → 🔌 Connections → 💬 Comments.</i>"
    ),
    "✅ Все комментарии отвечены.": "✅ Every comment is answered.",
    "<b>Откуда читаю</b>": "<b>Where I read from</b>",
    "<i>Лайк или ♥ API YouTube и Instagram не показывают: ответил так — отметь кнопкой ниже.</i>": (
        "<i>The YouTube and Instagram APIs do not show a like or a ♥: if that was your answer, mark it with the button below.</i>"
    ),
    "🔎 Собрать прошлые": "🔎 Collect past ones",
    "✅ Все отвечены": "✅ All answered",
    "← К первым": "← To the first",
    "Следующие →": "Next →",
    "✅ Да, все отвечены": "✅ Yes, all answered",
    "Отметить все {n} {comments} отвеченными? Они уйдут из списка и из напоминаний, вернуть их нельзя.": (
        "Mark all {n} {comments} as answered? They leave the list and the reminders, and cannot be brought back."
    ),
    "Нашёл старых без ответа: {found}.": "Old unanswered ones found: {found}.",
    "Прочитать прошлое не удалось — причина ниже, в «Откуда читаю».": "Could not read the past — the reason is below, in «Where I read from».",
    "Прошлое Telegram бот не видит — для него скрипт scripts/unanswered_history.py (docs/connect/replies.md).": (
        "A bot cannot see Telegram's past — there is the script scripts/unanswered_history.py for it (docs/connect/replies.en.md)."
    ),
    "<i>Нажми на черновик — он скопируется; поправь и ответь сам. Я ничего не публикую.</i>": (
        "<i>Tap a draft to copy it; edit it and answer yourself. I publish nothing.</i>"
    ),
    "<i>без черновика: похоже на спам — реакция или удаление</i>": "<i>no draft: looks like spam — a reaction or deletion</i>",
    "{icon} {network} — не подключён": "{icon} {network} — not connected",
    "{icon} Telegram — ответы и реакции в группе обсуждения вижу сразу, если бот в ней админ": (
        "{icon} Telegram — I see answers and reactions in the discussion group at once, if the bot is its admin"
    ),
    "{icon} Telegram — из группы обсуждения ещё ничего не пришло: бот должен быть в ней админом": (
        "{icon} Telegram — nothing has come from the discussion group yet: the bot must be its admin"
    ),
    "{icon} {network} — ещё не читал: читаю раз в час": "{icon} {network} — not read yet: I read once an hour",
    "issues и PR, обсуждения": "issues and PRs, discussions",
    "issues и PR; обсуждения — с GITHUB_TOKEN": "issues and PRs; discussions with GITHUB_TOKEN",
    "раз в час": "once an hour",
    "{icon} {network} — {what}, прочитан {when}": "{icon} {network} — {what}, read {when}",
    "не смог прочитать комментарии — попробую через час": "could not read the comments — I will try in an hour",
    "нет доступа к комментариям": "no access to the comments",
    "нет токена — 📸 Instagram → «🔑 Прислать токен»": "no token — 📸 Instagram → «🔑 Send the token»",
    "ключ YouTube API отклонён или кончилась квота на сутки": "the YouTube API key was refused or the daily quota ran out",
    "токену нужно разрешение instagram_manage_comments: добавь его в конфигурацию входа "
    "приложения Meta и пришли новый токен (📸 Instagram)": (
        "the token needs the instagram_manage_comments permission: add it to the Meta app's login configuration "
        "and send a new token (📸 Instagram)"
    ),
    "{network}: нет доступа к комментариям": "{network}: no access to the comments",
    "не читаются комментарии: {networks}": "comments are not read: {networks}",
    "{networks}: не читал с {when}": "{networks}: not read since {when}",
    "прочитаю за час": "will read within an hour",
    "без ответа дольше 8 ч: {n}": "unanswered for over 8 h: {n}",
    "ждут ответа: {n}, все моложе 8 ч": "waiting: {n}, all under 8 h",
    "Telegram: жду первое сообщение": "Telegram: waiting for a first message",
    "всё отвечено": "everything answered",
    # 1.35.0
    "{n} {comments} в {network} {wait} твоего ответа больше 8 ч": "{n} {comments} on {network} {wait} for your reply for over 8 h",
    "{n} {comments} {wait} твоего ответа больше 8 ч: {split}": "{n} {comments} {wait} for your reply for over 8 h: {split}",
    "📖 Как я работаю":
        "📖 How I work",
    "<b>📖 Как я работаю</b>":
        "<b>📖 How I work</b>",
    "Пока всё в порядке — молчу. О проблеме пишу сразу, по расписанию присылаю «🧾 Итоги недели». Всё настраивается кнопками.":
        "While everything is fine, I stay quiet. I report a problem right away and send «🧾 Weekly summary» on schedule. Everything is set with buttons.",
    "<b>Что звонит, а что ждёт</b>":
        "<b>What rings and what waits</b>",
    "🔴 звонит сразу, даже ночью и в «🔕 Помолчать»: похоже на взлом — два признака угона одного аккаунта за 6 ч или новый владелец канала; «это ты?» с кнопкой «✅ Это я» — новый админ, ссылка в описании, смена пароля, почты, телефона или 2FA, новый ключ, токен или приложение, новый владелец сайта в Search Console; пропали видео или публикации; профиль не читается; проверка писем молчит; комментарий, за который блокируют группу.":
        "🔴 rings at once, even at night and during «🔕 Mute»: looks like a hijack — two hijack signs of one account within 6 h or a new channel owner; «was it you?» with a «✅ It was me» button — a new admin, a link in the description, a changed password, email, phone or 2FA, a new key, token or app, a new site owner in Search Console; videos or posts gone; the profile cannot be read; the email check is silent; a comment that gets a group blocked.",
    "🟠 без звука, ночью ждёт сводки: новый вход в аккаунт, запрос сброса пароля, смена названия, описания без ссылки или аватарки, удалён админ, стало меньше репозиториев, падение подписчиков, истёкший cookie или токен, сбои сбора, комментарии без ответа дольше 8 ч.":
        "🟠 silent, and at night it waits for the digest: a new sign-in, a password reset request, a changed name, description without a link or avatar, an admin removed, fewer repositories, a drop in followers, an expired cookie or token, collection failures, comments unanswered for over 8 h.",
    "Тихие часы — ⚙️ Настройки → 🔔 Когда писать; «⚙️ Не присылать такие» под тревогой выключает такие уведомления.":
        "Quiet hours — ⚙️ Settings → 🔔 When to write; «⚙️ Stop sending these» under an alert switches such notifications off.",
    "• Каждый день собираю подписчиков подключённых сетей; «📈 За 30 дней» под итогами недели — график и таблица.":
        "• Every day I collect the followers of the connected networks; «📈 30 days» under the weekly summary has the chart and the table.",
    "• GitHub: новые звёзды и форки — одним сообщением в день сбора.":
        "• GitHub: new stars and forks — one message on the day of the collection.",
    "• 📣 Канал — кто пришёл, ушёл и откуда, посты и реакции.":
        "• 📣 Channel — who joined, who left and from where, posts and reactions.",
    "• «🧾 Итоги недели» — по расписанию и кнопкой на главной; первые после конца месяца — и за месяц.":
        "• «🧾 Weekly summary» — on schedule and by a button on the home screen; the first one after a month ends has the month too.",
    "• Каждые 30 минут сверяю профили: название, описание, ссылки, аватарку, админов и владельца, число видео, публикаций и репозиториев. Раз в неделю проверяю, что ссылки в описаниях открываются.":
        "• Every 30 minutes I compare the profiles: the name, the description, the links, the avatar, the admins and the owner, the number of videos, posts and repositories. Once a week I check that the links in the descriptions open.",
    "• ✉️ Письма безопасности: новые входы, смена пароля, почты, телефона или 2FA, новый ключ или приложение, новый владелец сайта в Search Console, коды входа.":
        "• ✉️ Security emails: new sign-ins, a changed password, email, phone or 2FA, a new key or app, a new site owner in Search Console, sign-in codes.",
    "• При подключении сети — один совет про 2FA и резервные коды; паролей не спрашиваю.":
        "• On connecting a network, one tip on 2FA and backup codes; I never ask for passwords.",
    "• 🔓 Утечки почты — по Have I Been Pwned. 🔗 Пришли ссылку — скажу, можно ли по ней переходить; саму не открываю.":
        "• 🔓 Email breaches — from Have I Been Pwned. 🔗 Send me a link — I'll tell you whether it is safe to open; I don't open it myself.",
    "• Для разработчика: упавший деплой, PR от Dependabot, уязвимости в пакетах.":
        "• For a developer: a failed deploy, a Dependabot PR, vulnerabilities in packages.",
    "<b>Комментарии и репутация</b>":
        "<b>Comments and reputation</b>",
    "• 💬 Комментарии — те, что ждут твоего ответа: раз в день напоминаю о тех, что ждут дольше 8 ч, и по кнопке пишу черновики ответов.":
        "• 💬 Comments — the ones waiting for your reply: once a day I remind you of those waiting over 8 h, and on a button I draft the replies.",
    "• Проверка на опасные (с ключом Claude): карточка с кнопками на то, за что блокируют группу. Сам ничего не удаляю; сразу убирать опасное для детей и мошенничество новичков можно включить.":
        "• The check for dangerous ones (with a Claude key): a card with buttons for what gets a group blocked. I delete nothing myself; removing danger to children and newcomers' fraud at once can be switched on.",
    "• 🔎 Репутация — сколько раз тебя искали в Google и Яндексе и сколько раз ИИ-ассистенты открывали твои страницы.":
        "• 🔎 Reputation — how many times people searched for you on Google and Yandex, and how many times AI assistants opened your pages.",
    "• ⏱ Сторож скажет, если я остановлюсь. Копия базы — по кнопке «📦 Бэкап сейчас».":
        "• ⏱ Watchdog tells you if I stop. A copy of the database — the «📦 Backup now» button.",
    "• 🩺 Проверки — каждая проверка, когда она шла, и выключатель к ней.":
        "• 🩺 Checks — every check, when it last ran, and its switch.",
    "<b>Значки</b>":
        "<b>Icons</b>",
    "👋 Привет! Я слежу за подписчиками и безопасностью твоих аккаунтов.\n\nПока всё в порядке, я молчу. О падении подписчиков, накрутке, смене названия, ссылок или админов и о письмах про новые входы пишу сразу, а по расписанию присылаю «🧾 Итоги недели». В них 🎯 — сеть, которая за неделю перешагнула круглое число ({examples}), а ↳ — подробности строки над ней.\n\nГлавный экран — «{home}» под моими сообщениями и в меню ☰ слева от поля ввода; там же «{about}» — что звонит, что я делаю и что значат значки.":
        "👋 Hi! I keep an eye on your accounts' followers and security.\n\nWhile everything is fine, I stay quiet. A drop in followers, fake growth, a changed name, links or admins, and emails about new sign-ins I report right away; «🧾 Weekly summary» comes on schedule. In it, 🎯 marks a network that passed a round number this week ({examples}), and ↳ gives the details of the line above.\n\nThe home screen is «{home}» under my messages and in the ☰ menu, left of the input field; «{about}» is there too — what rings, what I do and what the icons mean.",
    "Сети и ключи, к которым я подключён. Включить или выключить проверку — ⚙️ Настройки → 🩺 Проверки.":
        "The networks and keys I am connected to. To switch a check on or off — ⚙️ Settings → 🩺 Checks.",
    "✉️ Письма":
        "✉️ Emails",
    "🔓 Утечки":
        "🔓 Breaches",
    "🔗 Ссылки":
        "🔗 Links",
    "Кнопка сети с ➖ подключает её, с другим значком — меняет или убирает.":
        "A network button with ➖ connects it; with any other icon it changes or removes it.",
    "отчёт {days} в {time}":
        "report {days} at {time}",
    "тихих часов нет":
        "no quiet hours",
    "Отчёт — {days} в {time}, {tz}. В это же время каждый день собираю данные.":
        "The report — {days} at {time}, {tz}. At the same time every day I collect the data.",
    "Тихая неделя — одной строкой: если за неделю ничего не изменилось, вместо отчёта пришлю «всё стабильно».":
        "A quiet week in one line: if nothing changed during the week, instead of the report I send «all steady».",
    "Ночью с {start} до {end} некритичное ждёт до утра и приходит одной сводкой; 🔴 звонит всегда.":
        "At night from {start} to {end} what is not critical waits for the morning and comes as one digest; 🔴 always rings.",
    "Тихих часов нет: некритичное приходит сразу; 🔴 звонит всегда.":
        "No quiet hours: what is not critical comes at once; 🔴 always rings.",
    "🔕 Молчу до {until} — снять на главной.":
        "🔕 Muted until {until} — lift it on the home screen.",
    "Тихая неделя — одной строкой":
        "A quiet week in one line",
    "Когда писать":
        "When to write",
    "🩺 Проверки":
        "🩺 Checks",
    "Часы ниже — по UTC. Чтобы выбирать по своим часам, укажи пояс: 🔔 Когда писать → 🌍 Часовой пояс.":
        "The hours below are UTC. To pick by your own clock, set the zone: 🔔 When to write → 🌍 Time zone.",
    "С чего начать:\n1. ⚙️ → 🔌 Подключения → кнопка своей сети.\n2. ⚙️ Настройки → 🔔 Когда писать → 🌍 Часовой пояс — чтобы отчёт приходил в твоё утро.\n3. ⏱ Сторож — после первой сети я предложу его сам: он скажет, если я остановлюсь.":
        "Where to start:\n1. ⚙️ → 🔌 Connections → your network's button.\n2. ⚙️ Settings → 🔔 When to write → 🌍 Time zone — so the report comes in your morning.\n3. ⏱ Watchdog — I will offer it myself after the first network: it tells you if I stop.",
    "<b>🩺 Проверки</b> · {time}":
        "<b>🩺 Checks</b> · {time}",
    "Включить или выключить проверку — кнопкой ниже; подключить сеть — ⚙️ → 🔌 Подключения, письма, утечки и ссылки — 🛡 Безопасность.":
        "A check is switched on or off with the buttons below; a network is connected in ⚙️ → 🔌 Connections, emails, breaches and links in 🛡 Security.",
    "<b>🛡 Проверка на опасные</b>":
        "<b>🛡 Check for dangerous ones</b>",
    "🛡 Проверка на опасные":
        "🛡 Check for dangerous ones",
    "<b>💬 Комментарии</b>":
        "<b>💬 Comments</b>",
    "Комментарии без ответа: нужен Telegram-канал с группой обсуждения, YouTube, Instagram или GitHub — 🔌 Подключения.":
        "Comments without an answer: needs a Telegram channel with a discussion group, YouTube, Instagram or GitHub — 🔌 Connections.",
    "Ответишь или поставишь реакцию — уйдут отсюда сами. Раз в день напомню о тех, что ждут дольше 8 ч.":
        "Reply or react — they leave this list by themselves. Once a day I remind you of those waiting over 8 h.",
    "<b>Ждут твоего ответа: {n}</b>, дольше 8 ч — {late}":
        "<b>Waiting for your reply: {n}</b>, over 8 h — {late}",
    "Проверка на опасные — с ключом Claude: кнопка ниже.":
        "The check for dangerous ones — with a Claude key: the button below.",
    "Проверка на опасные — ключ Claude есть, нужен Telegram-канал с группой обсуждения.":
        "The check for dangerous ones — the Claude key is there; it needs a Telegram channel with a discussion group.",
    "⬜ Проверка на опасные выключена: ⚙️ Настройки → 🩺 Проверки.":
        "⬜ The check for dangerous ones is off: ⚙️ Settings → 🩺 Checks.",
    "Проверка на опасные (группа обсуждения канала): за {days} дн. проверено {checked}, отмечено {flagged}":
        "The check for dangerous ones (the channel's discussion group): in {days} days {checked} checked, {flagged} flagged",
    "точность {pct}%":
        "accuracy {pct}%",
    "{label} — выключено":
        "{label} — off",
    "{label} — нужно: {needs}":
        "{label} — needs: {needs}",
    "Всё работает: {n}":
        "Working: {n}",
    "выключено: {n}":
        "off: {n}",
    "{label} — не подключено: ⚙️ → 🔌 Подключения → {screen}":
        "{label} — not connected: ⚙️ → 🔌 Connections → {screen}",
    "Письма безопасности, утечки и проверка ссылок — в 🛡 Безопасность.":
        "Security mails, breaches and the link check are in 🛡 Security.",
    "<b>📈 За 30 дней</b>\n\nГрафик и таблица по дням — кнопками ниже.":
        "<b>📈 30 days</b>\n\nThe chart and the table by day are the buttons below.",
    "<b>🛡 Безопасность</b>":
        "<b>🛡 Security</b>",
    "<b>Откуда узнаю</b>":
        "<b>Where I learn from</b>",
    "За {days} дней: {n} {events}":
        "In {days} days: {n} {events}",
    "За {days} дней событий не было":
        "No events in {days} days",
}

# Russian singular → (English singular, English plural).
PLURALS: dict[str, tuple[str, str]] = {
    "событие": ("event", "events"),
    "проверка": ("check", "checks"),
    "ждёт": ("is waiting", "are waiting"),
    "запрос": ("request", "requests"),
    "проблема": ("problem", "problems"),
    "дн.": ("day", "days"),
    "день": ("day", "days"),
    "час": ("hour", "hours"),
    "минута": ("minute", "minutes"),
    "комментарий": ("comment", "comments"),
}
