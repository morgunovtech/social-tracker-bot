"""English for bot/reporter, bot/tofs_status, bot/updates and the platform
labels (see bot/i18n.py)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    "нет сравнения": "no comparison",
    "данные за {date} · нет сравнения": "as of {date} · no comparison",
    # --- bot/reporter.py: the daily report
    "{delta} за неделю": "{delta} this week",
    "🟠 Instagram подключён, но токена нет — пришли его: 🔌 Подключения → 📸 Instagram":
        "🟠 Instagram is connected but there is no token — send it: 🔌 Connections → 📸 Instagram",
    "🔮 {label}: {goal} через ~{weeks} нед.": "🔮 {label}: {goal} in ~{weeks} wk.",
    "Данных пока нет — нажми «🔄 Обновить данные».":
        'No data yet — tap "🔄 Refresh data".',
    "🎯 {label} перешагнул {milestone}!": "🎯 {label} passed {milestone}!",
    # --- the weekly report
    "📅 Неделя\n\nДанных пока нет — недельное сравнение появится после первых сборов.":
        "📅 Week\n\nNo data yet — the weekly comparison appears after the first collections.",
    # --- the month digest
    "январь": "January",
    "февраль": "February",
    "март": "March",
    "апрель": "April",
    "май": "May",
    "июнь": "June",
    "июль": "July",
    "август": "August",
    "сентябрь": "September",
    "октябрь": "October",
    "ноябрь": "November",
    "декабрь": "December",
    "🗓 Итоги месяца — {month} {year}": "🗓 Month in review — {month} {year}",
    "{label} — {count} (нет данных на начало месяца)": "{label} — {count} (no data for the start of the month)",
    # --- history tables
    "<b>📋 Все платформы · {days} дн.</b>": "<b>📋 All platforms · {days} days</b>",
    "За последние {days} дн. данных нет.": "No data for the last {days} days.",
    "Дата": "Date",
    " (поместились последние {n} дн.)": " (only the last {n} days fit)",
    "<b>📋 {label} · {days} дн.</b>": "<b>📋 {label} · {days} days</b>",
    "Подписчики": "Followers",
    "Изменение": "Change",
    # --- bot/tofs_status.py: the lines on the TofsDevOps main screen
    "Соцсети": "Social networks",
    "профиль не читается — удалён, скрыт или у бота отобрали права?":
        "profile unreadable — deleted, hidden, or did the bot lose its rights?",
    "cookie истёк — пришли новый: 🔌 Подключения → 💼 LinkedIn": "cookie expired — send a new one: 🔌 Connections → 💼 LinkedIn",
    "по cookie получено {count} — введи его сам: 🔌 Подключения → 💼 LinkedIn": "the cookie read {count} — enter it yourself: 🔌 Connections → 💼 LinkedIn",
    "токен истёк — пришли новый: 🔌 Подключения → 📸 Instagram": "token expired — send a new one: 🔌 Connections → 📸 Instagram",
    "нет токена — пришли его: 🔌 Подключения → 📸 Instagram": "no token — send it: 🔌 Connections → 📸 Instagram",
    "собрать не удалось": "collection failed",
    "пока нет данных": "no data yet",
    "Почта безопасности": "Security mail",
    "воркер не отвечает {duration} — письма безопасности не доходят":
        "the worker has not answered for {duration} — security mail is not getting through",
    "воркер не ответил {n} {times} подряд, опрос раз в 5 мин": "the worker did not answer {n} {times} in a row, polled every 5 min",
    "воркер ещё не опрошен — первый опрос через 5 мин": "the worker is not polled yet — the first poll is in 5 min",
    "воркер не опрашивался {duration} — письма ждут у него": "the worker has not been polled for {duration} — the mail waits there",
    "воркер отвечает, писем ещё не было": "the worker answers, no mail yet",
    "воркер отвечает, последнее письмо меньше суток назад": "the worker answers, the last mail came less than a day ago",
    "воркер отвечает, последнее письмо {days} {d} назад": "the worker answers, the last mail came {days} {d} ago",
    ", {delta} за сутки": ", {delta} today",
    "{head} — введено вручную {days} дн. назад": "{head} — entered by hand {days} days ago",
    "{head} — свежие данные собрать не удаётся": "{head} — fresh data cannot be collected",
    "{head} — сегодня собрать не удалось": "{head} — today's collection failed",
    "{head} — cookie живёт {days} дн., пора обновить": "{head} — the cookie is {days} days old, time to renew it",
    "{head} — токен истекает через {days} {d}": "{head} — the token expires in {days} {d}",
    # --- bot/behavior.py: what an update moved in how the bot behaves
    "ℹ️ После обновления я работаю иначе — это поменяла новая версия, а не ты:":
        "ℹ️ Since the update I work differently — the new version changed this, not you:",
    "Если так не нужно — поменяй кнопкой ниже.": "If that is not what you want, change it with a button below.",
    "{days}, {time} по поясу {zone}": "{days}, {time} in the {zone} zone",
    "• Отчёт: {now} — было {before}": "• Report: {now} — was {before}",
    "• Тихие часы: {now} — было {before}": "• Quiet hours: {now} — were {before}",
    "• Проверка «{label}»: {now} — была {before}": "• The «{label}» check: {now} — was {before}",
    "• Новая проверка включена: {label} — {what}": "• A new check is on: {label} — {what}",
    "• Письма «{title}» теперь распознаю: {level}": "• I now recognise «{title}» mails: {level}",
    "• Письма «{title}»: {now} — было {before}": "• «{title}» mails: {now} — were {before}",
    "• {label}: {now} — было {before}": "• {label}: {now} — was {before}",
    "🔴 звонит": "🔴 rings",
    "🟠 без звука": "🟠 silent",
    "включена": "on",
    "выключена": "off",
    "падение подписчиков — тревога от стольких за сутки": "a drop in followers — an alert from this many a day",
    "падение подписчиков — и от такой доли, %": "a drop in followers — and from this share, %",
    "сбор не удаётся — тревога на такой день подряд": "collection fails — an alert on this day in a row",
    "профиль не читается — тревога после стольких проверок подряд":
        "the profile can't be read — an alert after this many checks in a row",
    "почтовый воркер молчит — тревога после стольких опросов подряд":
        "the mail worker is silent — an alert after this many polls in a row",
    "опасный комментарий звонит при уверенности от, %": "a dangerous comment rings from this confidence, %",
    (
        "• Отчёт: {now}. До версии {version} это же время считалось по UTC — {then} по этому поясу: "
        "с {version} пояс, пока его не выбрали, следует языку бота. Я не знаю, где ты, — выбери свой пояс, "
        "отчёт останется в тот же момент, а время поправишь кнопкой «🕗 Время отчёта»."
    ): (
        "• Report: {now}. Before version {version} the same time was read in UTC — {then} in this zone: "
        "since {version} the zone follows the bot's language until one is chosen. I don't know where you are — "
        "pick your zone, the report stays at the same moment, and set the time with «🕗 Report time»."
    ),
    # --- the home screen's network lines (reporter.home_lines)
    "{label} — пока нет данных": "{label} — no data yet",
    "Всего: {change}": "Total: {change}",
    # --- bot/summary.py: «🧾 Итоги недели» (and reporter.audience_week)
    "💬 Комментарии: {checked}, отмечено {flagged}": "💬 Comments: {checked}, flagged {flagged}",
    "{icon} Ссылки в профилях: {parts}": "{icon} Profile links: {parts}",
    "Чек-лист: пока ничего не проверено": "Checklist: nothing checked yet",
    "{n} через переадресацию": "{n} through a redirect",
    "{n} на технический адрес": "{n} to a technical address",
    "строки в TofsDevOps": "lines to TofsDevOps",
    "цифры на сайт": "counts to the site",
    # --- bot/reputation/: the reputation numbers and their details
    "Яндекс": "Yandex",
    "🔍 {source}: {shows} {shows_word}, {clicks} {clicks_word} по брендовым запросам{change}":
        "🔍 {source}: {shows} {shows_word}, {clicks} {clicks_word} on brand queries{change}",
    "🔍 {source}: {shows} {shows_word} по брендовым запросам{change}": "🔍 {source}: {shows} {shows_word} on brand queries{change}",
    "🤖 ИИ-ассистенты открывали твои страницы {n} {times}{change}": "🤖 AI assistants opened your pages {n} {times}{change}",
    "🤖 ИИ-ассистенты открывали твои страницы {n} {times}": "🤖 AI assistants opened your pages {n} {times}",
    "чаще всего — {host}": "most often — {host}",
    "подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели":
        "a count of requests by AI-assistant user agents in Cloudflare, not the «AI Answer retrievals» of its dashboard",
    "это не тот ключ или он не читается": "it is not the right key, or it cannot be read",
    "у ключа нет доступа ни к одному сайту": "the key has access to no site",
    "не заданы брендовые слова": "no brand words are set",
    "на этом тарифе API этих данных не отдаёт": "the API does not give this data on this plan",
    "у ключа нет доступа ни к одному сайту — добавь {who} в пользователи ресурса":
        "the key has access to no site — add {who} as a user of the property",
    "⚠️ {source}: не смог получить данные — {reason}": "⚠️ {source}: could not get the data — {reason}",
    "токен не принимается — истёк или отозван, выпусти новый":
        "the token is not accepted — it expired or was revoked, issue a new one",
    "у токена нет права на запросы — в приложении на oauth.yandex.ru нужны "
    "webmaster:hostinfo и webmaster:verify, потом выпусти токен заново":
        "the token has no right to the queries — the app at oauth.yandex.ru needs "
        "webmaster:hostinfo and webmaster:verify, then issue the token again",
    "🔎 Есть ещё репутация, и она пока не подключена. Раз в неделю в «🧾 Итоги недели»: "
    "сколько раз тебя и твои продукты искали в Google и Яндексе и сколько раз ChatGPT, Perplexity и другие "
    "ИИ-ассистенты открывали твои страницы. Нужен свой сайт в Google Search Console, Яндекс.Вебмастере "
    "или Cloudflare: брендовые слова и ключ доступа к источнику, 5–10 минут на источник — кнопка ниже. "
    "Сайта нет — пропусти, больше не напомню.":
        "🔎 There is also reputation, and it is not connected yet. Once a week in «🧾 Weekly summary»: "
        "how many times people searched for you and your products in Google and Yandex, and how many times "
        "ChatGPT, Perplexity and other AI assistants opened your pages. It needs a site of your own in Google "
        "Search Console, Yandex Webmaster or Cloudflare: brand words and an access key to the source, 5–10 minutes per "
        "source — button below. No site — skip it, I won't remind you again.",
    "🔍 {sources}: 0 показов по брендовым запросам": "🔍 {sources}: 0 impressions for brand queries",
    "Поиски — за {period}: поисковики отдают данные с задержкой в {n} дня":
        "Searches — for {period}: the search engines give their data {n} days late",
    # --- bot/summary.py: the weekly summary, 1.22
    "👥 Аудитория": "👥 Audience",
    "Всего — {total}": "Total — {total}",
    "Неделей раньше: {delta}": "The week before: {delta}",
    "🎯 — сеть перешагнула круглое число на этой неделе: {examples}":
        "🎯 — a network passed a round number this week: {examples}",
    "пришли {joins}, ушли {leaves}": "joined {joins}, left {leaves}",
    ", ещё {n} без уведомления": ", {n} more without a notice",
    "💬 Комментариев не было": "💬 No comments",
    "за {period}: поисковики отдают данные с задержкой": "for {period}: the search engines give their data late",
    "за {period}": "for {period}",
    "Событий не было": "No events",
    "Ссылки в профилях: все {n} открываются": "Profile links: all {n} open",
    "🤖 Как я работал": "🤖 How I worked",
    "{icon} Собирал данные каждый день": "{icon} Collected every day",
    "{icon} Пропускал сбор: {missed}": "{icon} Missed collections: {missed}",
    "{icon} Сторожа нет: мой сбой никто не заметит": "{icon} No watchdog: nobody will notice if I stop",
    "{icon} Если я остановлюсь, {who} напишет": "{icon} If I stop, {who} will tell you",
    "{icon} Сторож {who}: {reason}": "{icon} Watchdog {who}: {reason}",
    "{icon} Сторож {who}: первая отметка впереди": "{icon} Watchdog {who}: the first ping is ahead",
    "TofsDevOps показывает мои строки": "TofsDevOps shows my lines",
    "TofsDevOps не получает мои строки": "TofsDevOps does not get my lines",
    "TofsDevOps ещё не получал строк": "TofsDevOps has had no lines yet",
    "Число подписчиков на сайте обновляется": "The follower count on the site is updated",
    "Число подписчиков на сайте не обновляется": "The follower count on the site is not updated",
    "Число подписчиков на сайт ещё не отправлялось": "The follower count has not been sent to the site yet",
    # --- bot/updates.py: the bot's own updates
    "  • сборка {old} → {new}": "  • build {old} → {new}",
    "📄 Лог сборки": "📄 Build log",
    "🔗 Что в этой версии": "🔗 What is in this version",
    "🟠 Новая версия бота не запустилась\n"
    "Railway не смог выкатить «{title}» ({sha}). Я работаю на прежней "
    "версии ({running}), но и следующие обновления не встанут, пока сборка падает.\n\n"
    "Что делать: открой лог сборки — обычно там видно, какой пакет не поставился. "
    "Быстрый выход — откатить этот коммит в GitHub (Revert).":
        "🟠 The new version of the bot did not start\n"
        'Railway could not roll out "{title}" ({sha}). I am running the previous '
        "version ({running}), and the next updates will not land either while the build keeps failing.\n\n"
        "What to do: open the build log — it usually shows which package failed to install. "
        "The quick way out is to revert this commit on GitHub (Revert).",
    "🛡 В пакетах бота нашлись известные уязвимости:\n{listed}\n"
    "Dependabot откроет PR с исправлением; после мержа я напишу, что обновился.":
        "🛡 Known vulnerabilities were found in the bot's packages:\n{listed}\n"
        "Dependabot will open a PR with the fix; once it is merged I will say that I have updated.",
    "✅ Уязвимых зависимостей больше нет.": "✅ No vulnerable dependencies left.",
    "🔀 Ждёт твоего решения: {bump} — крупное обновление, само не вливается. "
    "Прочитай «что поменялось» и нажми Merge: {url}":
        "🔀 Waiting for your decision: {bump} — a major update, it does not merge on its own. "
        'Read "what changed" and press Merge: {url}',
    "🟠 Обновление не встало само — тесты не прошли: {bump} {url}":
        "🟠 An update did not land on its own — the tests failed: {bump} {url}",
    # --- bot/platforms/*: labels built at import time, translated where shown
    "аккаунт владельца канала": "channel owner's account",
    "название канала": "channel name",
    "@username канала": "channel @username",
    "описание канала": "channel description",
    "аватарка канала": "channel avatar",
    "доступ бота к списку админов": "bot's access to the admin list",
    "админы канала": "channel admins",
    # Stored values of the admin_access field; shown in a profile-change alert.
    "есть": "yes",
    "нет": "no",
    "Google-аккаунт канала": "the channel's Google account",
    "@handle канала": "channel @handle",
    "видео на канале": "videos on the channel",
    "аккаунт Instagram": "Instagram account",
    "имя профиля": "profile name",
    "описание профиля": "profile bio",
    "ссылка в профиле": "profile link",
    "публикаций": "posts",
    "аккаунт LinkedIn": "LinkedIn account",
    "аккаунт GitHub": "GitHub account",
    "публичные репозитории": "public repositories",
    "Данных пока нет: сначала подключи сеть — кнопка ниже.":
        "No data yet: connect a network first — the button below.",
    "• Лимит проверок комментариев в сутки: {now} — было {before}":
        "• Comment checks a day: {now} — was {before}",
    # 1.27.0: each thing said one way
    "📅 Неделя · {period}": "📅 Week · {period}",
    "🔄 Бот обновился:": "🔄 The bot has been updated:",
    "🔄 Бот обновился: {versions}": "🔄 The bot has been updated: {versions}",
    # 1.35.0: the home screen and «🧾 Итоги недели» in sentences
    "🔍 По имени и продуктам тебя искали {where} {n} {times}": "🔍 People searched for your name and products {where} {n} {times}",
    " и ": " and ",
    "в поиске": "in search",
    "в Google": "on Google",
    "в Яндексе": "on Yandex",
    " — столько же, сколько неделей раньше": " — as many as the week before",
    " — в {k} {times} чаще, чем неделей раньше ({before})": " — {k} {times} as often as the week before ({before})",
    " — в {k} {times} реже, чем неделей раньше ({before})": " — {k} {times} less often than the week before ({before})",
    " — неделей раньше было {before}": " — {before} the week before",
    "Чек-лист: проверено {known} {items} из {total}": "Checklist: {known} {items} of {total} checked",
    ", не в порядке {n}": ", {n} not in order",
    ", всё в порядке": ", all in order",
    "главное — {problem}": "the main one — {problem}",
    "{what} — {n} {times}": "{what} — {n} {times}",
    "изменилась": "changed",
    "изменился": "changed",
    "изменилось": "changed",
    "{icon} {platform}: {hijack} — {changed} {field}": "{icon} {platform}: {hijack} — {field} {changed}",
    "{icon} {platform}: {changed} {field}": "{icon} {platform}: {field} {changed}",
    "📣 Канал за {days} дн.: постов не было": "📣 Channel, last {days} days: no posts",
    "• «Тихая неделя — одной строкой»: {now} — было {before}":
        "• «A quiet week in one line»: {now} — was {before}",
}

# Russian singular → (English singular, English plural).
PLURALS: dict[str, tuple[str, str]] = {
    "подписчик": ("follower", "followers"),
    "показ": ("impression", "impressions"),
    "клик": ("click", "clicks"),
    "раз": ("time", "times"),
    "не открывается": ("doesn't open", "don't open"),
}
