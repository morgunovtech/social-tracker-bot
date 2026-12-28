"""English for bot/monitors (see bot/i18n.py)."""

from __future__ import annotations

STRINGS: dict[str, str] = {
    "{where} подтвердил новую доставку. Статус прежнего адреса неизвестен.":
        "{where} confirmed a new delivery. The previous endpoint’s status is unknown.",
    "Пакет доставлен, сайт не подтвердил замеры по сетям": "Delivered, no per-network readings confirmed",
    "Пакет доставлен, сайт пока не принял ни одного замера": "Delivered, no readings accepted yet",
    "Сайт принял только часть замеров": "The site accepted only some readings",
    "Доставка прошла, свежесть показателей не подтверждена": "Delivered, freshness not confirmed",
    "сайт не подтвердил сохранение показателей": "the site did not confirm saving the counts",
    "Сайт подтвердил доставку без разбивки по сетям.": "The site confirmed delivery without a per-network receipt.",
    "Приняты": "Accepted",
    "Ждут подтверждения": "Pending confirmation",
    "Сайт пропустил": "Skipped by the site",
    "Нет замера": "No reading",
    # bot/monitors/__init__.py — the monitors on 🩺 Проверки
    "Подписчики": "Followers",
    "падения, наплыв ботов, круглые числа": "drops, bot waves, round numbers",
    "Сбор данных": "Data collection",
    "сбои несколько дней подряд, истёкший cookie LinkedIn или токен Instagram": (
        "failures several days in a row, an expired LinkedIn cookie or Instagram token"
    ),
    "Профиль": "Profile",
    "смена названия, описания и ссылок, аватарки; новые админы; пропавшие видео и репозитории": (
        "changed name, description, links or avatar; new admins; missing videos and repositories"
    ),
    "Telegram-канал, YouTube, Instagram или GitHub": "a Telegram channel, YouTube, Instagram or GitHub",
    "Звёзды GitHub": "GitHub stars",
    "новые звёзды и форки твоих репозиториев, новые достижения — одним сообщением в день сбора":
        "new stars and forks of your repositories, new achievements — one message on the day of the collection",
    "GitHub — ⚙️ → 🔌 Подключения → ➕ GitHub": "GitHub — ⚙️ → 🔌 Connections → ➕ GitHub",
    # bot/monitors/github.py
    "⭐ GitHub: +{n} {stars}": "⭐ GitHub: +{n} {stars}",
    "🍴 GitHub: +{n} {forks}": "🍴 GitHub: +{n} {forks}",
    "🏅 GitHub: новое достижение — {badge}": "🏅 GitHub: a new achievement — {badge}",
    "⭐ {n} {stars} в репозиториях": "⭐ {n} {stars} on the repositories",
    "🏅 новые достижения: {badges}": "🏅 new achievements: {badges}",
    "⭐ {n}, сверены {when}": "⭐ {n}, compared {when}",
    "Отправки наружу": "Outgoing deliveries",
    "цифры на сайт, строки в TofsDevOps, отметки сторожу: сутки не доходят — скажу, где и почему":
        "the counts to your site, the lines to TofsDevOps, the watchdog's marks: a day without one landing — I say where and why",
    "Ссылки в профилях": "Profile links",
    "Поиски в Google": "Searches on Google",
    "раз в неделю: сколько раз тебя и твои продукты искали в Google — показы и клики по брендовым запросам":
        "weekly: how often you and your products were searched for on Google — impressions and clicks of brand queries",
    "Поиски в Яндексе": "Searches on Yandex",
    "раз в неделю: брендовые запросы в Яндексе — показы и клики": "weekly: brand queries on Yandex — impressions and clicks",
    "ИИ-ассистенты": "AI assistants",
    "раз в неделю: сколько раз ChatGPT, Perplexity и другие открывали твои страницы по запросам людей":
        "weekly: how often ChatGPT, Perplexity and others opened your pages for people's questions",
    "раз в неделю: куда ведут ссылки в описаниях — не открывается, переадресация, технический адрес":
        "weekly — where the links in the descriptions lead: does not open, a redirect, a technical host",
    # bot/monitors/links.py
    "адрес {host} не находится": "the address {host} does not resolve",
    "сертификат сайта не принимается": "the site's certificate is not accepted",
    "защищённое соединение не устанавливается": "a secure connection cannot be set up",
    "сайт не принимает соединение": "the site refuses the connection",
    "сайт не ответил за 15 с": "the site did not answer in 15 s",
    "страница не найдена ({status})": "page not found ({status})",
    "сайт отвечает ошибкой {status}": "the site answers with error {status}",
    "переадресаций больше {n}": "more than {n} redirects",
    "{platform}, {field}": "{platform}, {field}",
    "🟠 {where}: ссылка не открывается — {why}": "🟠 {where}: a link does not open — {why}",
    "проверка ссылок раз в неделю": "links are checked weekly",
    "✅ {where}: ссылка снова открывается — {link}": "✅ {where}: the link opens again — {link}",
    "Не открывалась": "Did not open for",
    "• {where}: {link} → {final} — ведёт через переадресацию, лучше поставить конечный адрес":
        "• {where}: {link} → {final} — goes through a redirect; the final address is better",
    (
        "• {where}: {link} — ведёт на технический адрес {final}; если у сайта есть свой домен, "
        "лучше он"
    ): "• {where}: {link} — lands on the technical host {final}; if the site has a domain of its own, that one is better",
    "ℹ️ Ссылки в профилях — можно лучше:": "ℹ️ Profile links — could be better:",
    "Поправить можно в самом профиле; я проверю снова через неделю.":
        "Fix them in the profile itself; I'll check again in a week.",
    "Кто нажмёт эту ссылку в профиле, попадёт на ошибку, а не к тебе.":
        "Whoever taps this link in the profile gets an error instead of you.",
    "страницу удалили или переименовали, домен переехал или истёк, сайт лежит":
        "the page was deleted or renamed, the domain moved or expired, the site is down",
    "Открыть ссылку самому: может, сайт лежит прямо сейчас.": "Open the link yourself: the site may be down right now.",
    "Если адрес сменился — поправить описание в профиле.": "If the address changed, fix the description in the profile.",
    # bot/monitors/outgoing.py
    "Цифры на сайт": "Counts to the site",
    "Строки в TofsDevOps": "Lines to TofsDevOps",
    "Отметки сторожу": "Marks to the watchdog",
    "🟠 {where} не принимает цифры подписчиков уже {how_long}: {reason}":
        "🟠 {where} has not accepted the follower counts for {how_long}: {reason}",
    "✅ {where} снова принимает цифры подписчиков": "✅ {where} accepts the follower counts again",
    "🟠 TofsDevOps не принимает строки состояния уже {how_long}: {reason}":
        "🟠 TofsDevOps has not accepted the status lines for {how_long}: {reason}",
    "✅ TofsDevOps снова принимает строки состояния": "✅ TofsDevOps accepts the status lines again",
    "🟠 Сторож {where} не принимает отметки уже {how_long}: {reason}":
        "🟠 The watchdog {where} has not accepted the marks for {how_long}: {reason}",
    "✅ Сторож {where} снова принимает отметки": "✅ The watchdog {where} accepts the marks again",
    "Не принимал": "Did not accept them for",
    "последняя удачная {when}": "the last one that landed {when}",
    "удачных ещё не было": "none has landed yet",
    ", последняя удачная {when}": ", the last one that landed {when}",
    "{icon} {what}: не доходят с {since} — {reason}{last}": "{icon} {what}: not landing since {since} — {reason}{last}",
    "{icon} {what}: последняя удачная {when}": "{icon} {what}: the last one landed {when}",
    "{icon} {what}: ещё не отправлялись": "{icon} {what}: not sent yet",
    "На сайте застыли последние принятые цифры — посетители видят старое число.":
        "The site shows the last counts it accepted — visitors see an old number.",
    (
        "сменился SOCIALBOT_INGEST_TOKEN у бота или секрет у сайта, переехал адрес приёма, сайт лежит или не "
        "задеплоился"
    ): "SOCIALBOT_INGEST_TOKEN changed on the bot or the secret on the site, the ingest address moved, the site is down or was not deployed",
    (
        "Сверить SOCIALBOT_INGEST_TOKEN у бота и секрет сайта — они должны совпадать; новый секрет сайт на "
        "Cloudflare Pages подхватывает только после нового деплоя (Retry deployment)."
    ): (
        "Compare SOCIALBOT_INGEST_TOKEN on the bot with the site's secret — they must match; a site on Cloudflare "
        "Pages picks up a new secret only after a new deploy (Retry deployment)."
    ),
    "Проверить SITE_INGEST_URL: после переезда домена адрес приёма мог смениться.":
        "Check SITE_INGEST_URL: after a domain move the ingest address may have changed.",
    "На главном экране TofsDevOps застыли строки по сетям: он показывает прошлое состояние.":
        "The network lines on TofsDevOps's main screen are frozen: it shows a past state.",
    "TofsDevOps обновился и не принимает формат, адрес heartbeat удалён или сменился, TofsDevOps не работает":
        "TofsDevOps was updated and rejects the format, the heartbeat address was deleted or changed, TofsDevOps is down",
    "Открыть ⏱ Сторож и нажать «📡 Проверить связь».": "Open ⏱ Watchdog and tap «📡 Check the link».",
    "Если heartbeat в TofsDevOps удалён — создать новый и прислать ссылку здесь.":
        "If the heartbeat was deleted in TofsDevOps, create a new one and send its link here.",
    (
        "Сторож не слышит меня: скоро он напишет, что я пропал, хотя я работаю, — а если check удалён, не напишет "
        "ничего, когда я правда остановлюсь."
    ): (
        "The watchdog does not hear me: soon it will write that I am gone although I work — and if the check was "
        "deleted, it will write nothing when I really stop."
    ),
    "check удалён или поставлен на паузу, ссылка скопирована не целиком, сбой у сервиса сторожа":
        "the check was deleted or paused, the link was copied incompletely, the watchdog service has a failure",
    "Если check удалён — создать новый на healthchecks.io и прислать ссылку.":
        "If the check was deleted, create a new one on healthchecks.io and send its link.",
    "Письма безопасности": "Security emails",
    (
        "новые входы, смена пароля, телефона и 2FA, новые ключи и токены, новый владелец сайта в поиске, коды входа — "
        "из пересланных писем соцсетей, GitHub, Microsoft, Яндекса"
    ): (
        "new sign-ins, password, phone and 2FA changes, new keys and tokens, a new owner of the site in search, login "
        "codes — from forwarded emails of the networks, GitHub, Microsoft, Yandex"
    ),
    "Комментарии": "Comments",
    "запрещённый контент в обсуждении канала: наркотики, порно, экстремизм, мошенничество — карточка с кнопками": (
        "prohibited content in the channel's discussion group: drugs, porn, extremism, fraud — a card with buttons"
    ),
    # bot/monitors/comments.py — the cards
    "наркотики": "drugs",
    "порнография": "pornography",
    "сексуализация детей": "sexualization of minors",
    "экстремизм или терроризм": "extremism or terrorism",
    "мошенничество": "fraud",
    "спам или реклама": "spam or advertising",
    "модель отказалась оценивать": "the model declined to judge it",
    "не уверен, посмотри сам": "not sure, have a look yourself",
    "похоже на рекламный аккаунт": "looks like an advertising account",
    "Комментарий безобидный, но дежурный, а в имени автора реклама: так боты зовут в свой профиль. "
    "Удалить или забанить можно кнопкой.": (
        "The comment is harmless but a stock phrase, and the author's name is an advertisement: this is how bots lure "
        "people to their profile. You can delete or ban with a button."),
    "📷 фото": "📷 photo",
    "🎬 видео": "🎬 video",
    "🎬 GIF": "🎬 GIF",
    "🩵 стикер": "🩵 sticker",
    "📎 файл": "📎 file",
    "🗑 Удалено": "🗑 Deleted",
    "🔨 Удалено, автор забанен": "🔨 Deleted, author banned",
    "🔨 Автор забанен, но удаление сообщения не подтвердилось": "🔨 Author banned, but the deletion of the message is not confirmed",
    "Автор забанен, сообщение осталось. {reason}": "Author banned, the message is still there. {reason}",
    "❌ Ошибка": "❌ Wrong",
    "Автор уже изменил этот текст. Открой ссылку и посмотри, что там сейчас.":
        "The author has already changed this text. Open the link and see what is there now.",
    "Telegram не отдал список админов группы — вдруг автор один из них.": (
        "Telegram did not give the list of the group's admins — the author may be one of them."),
    "Забанил автора сразу, без вопросов: так включено на экране 🛡 Проверка на опасные.": (
        "Banned the author at once, without asking: switched on at 🛡 Check for dangerous ones."),
    "↩️ Бан снят, сообщение удалено": "↩️ Ban lifted, the message stays deleted",
    "🗑 Удалить": "🗑 Delete",
    "🔨 Удалить и забанить": "🔨 Delete and ban",
    "✅ Всё в порядке": "✅ All fine",
    "↩️ Разбанить": "↩️ Unban",
    "🔨 Забанить автора": "🔨 Ban the author",
    "{icon} Комментарии: {label}": "{icon} Comments: {label}",
    "{icon} Комментарии: {label} — уверенность {confidence}%": "{icon} Comments: {label} — confidence {confidence}%",
    "первое сообщение в группе": "first message in the group",
    "✏️ отредактирован после публикации": "✏️ edited after posting",
    "Почему: {reason}": "Why: {reason}",
    "Модель не стала оценивать это сообщение — обычно так бывает с самым тяжёлым контентом. Посмотри сам.": (
        "The model declined to judge this message — that usually happens with the worst content. Have a look yourself."
    ),
    "За такой контент Telegram блокирует всю группу. Я только сообщаю — удалить или забанить можно кнопкой.": (
        "Telegram blocks the whole group for content like this. I only report — delete or ban with a button."
    ),
    "Группе это не грозит, но и не нужно. Удалить или забанить можно кнопкой.": (
        "No threat to the group, but unwanted. Delete or ban with a button."
    ),
    "Похоже на обычный комментарий, но уверенности мало. Удалить или забанить можно кнопкой.": (
        "Looks like an ordinary comment, but the model is not sure. Delete or ban with a button."
    ),
    "✅ Верно": "✅ Right",
    "↩️ Ошибка, разбанить": "↩️ Wrong, unban",
    "Отмечено: верно": "Marked: right",
    "Убрал сразу, без вопросов: так включено на экране 🛡 Проверка на опасные.": (
        "Removed at once, without asking: that is switched on at 🛡 Check for dangerous ones."
    ),
    "⚠️ Сам не удалил: {reason}": "⚠️ Not deleted by me: {reason}",
    "Автор — админ группы, его комментарии я не трогаю.": "The author is a group admin; I leave their comments alone.",
    "Автора сам не баню — это кнопкой ниже.": "I do not ban the author myself: that is the button below.",
    "⚠️ Начал удалять, но не знаю, удалён ли комментарий. Проверь по ссылке.": (
        "⚠️ I began to delete it, but do not know whether the comment is gone. Check by the link."),
    "Telegram не ответил: не знаю, удалён ли комментарий. Открой ссылку или нажми 🗑.": (
        "Telegram did not answer: I do not know whether the comment is gone. Open the link or press 🗑."),
    "Комментарий от имени канала — не могу проверить, не админ ли его написал.": (
        "The comment is written under a channel's name — I cannot check whether an admin wrote it."),
    "Автор забанен. {reason}": "Author banned. {reason}",
    "Пожаловаться в Telegram бот не может. Напиши на {email}: id автора {author}, группа, ссылка на сообщение.": (
        "A bot cannot report to Telegram. Write to {email}: the author's id {author}, the group, the link to the message."
    ),
    "✅ Отмечено: ложная тревога — учту в статистике": "✅ Marked: false alarm — counted in the statistics",
    "✅ Комментарии: проверка снова работает": "✅ Comments: the check works again",
    "Нет прав: сделай бота админом группы с правом удалять сообщения и блокировать участников.": (
        "No rights: make the bot a group admin with the rights to delete messages and ban members."
    ),
    "Сообщение уже удалено.": "The message is already deleted.",
    "Автор — админ группы, его нельзя забанить.": "The author is a group admin and cannot be banned.",
    "Telegram не нашёл этого пользователя.": "Telegram could not find this user.",
    "Telegram ответил ошибкой: {error}": "Telegram answered with an error: {error}",
    "Эта карточка устарела": "This card is out of date",
    "Отмечено как ложная тревога": "Marked as a false alarm",
    "Удалено": "Deleted",
    "Автор неизвестен": "The author is unknown",
    "Удалено, автор забанен": "Deleted, author banned",
    "Бан снят": "Ban lifted",
    # bot/monitors/hygiene.py — the checklist
    "да": "yes",
    "нет": "no",
    "2FA": "2FA",
    "Облачный пароль": "Cloud password",
    "включён": "on",
    "сегодня": "today",
    # bot/monitors/profile.py — profile integrity alerts
    "(пусто)": "(empty)",
    "похоже на взлом": "looks like a hijack",
    "🔴 {label}: {hijack} — новый админ {name}": "🔴 {label}: {hijack} — new admin {name}",
    "🟠 {label}: админ удалён — {name}": "🟠 {label}: admin removed — {name}",
    "🔴 {label}: новый админ": "🔴 {label}: new admin",
    "🔴 {platform}: новый SSH-ключ": "🔴 {platform}: new SSH key",
    "🔴 {platform}: новая почта в аккаунте": "🔴 {platform}: new email on the account",
    "🔴 {platform}: основная почта сменилась": "🔴 {platform}: primary email changed",
    "🔴 {platform}: двухфакторная защита выключена": "🔴 {platform}: two-factor turned off",
    "🟠 {label}: админ удалён": "🟠 {label}: admin removed",
    "🔴 {label}: {hijack} — сменился владелец": "🔴 {label}: {hijack} — owner changed",
    "🔴 {platform}: {field} — резкое падение": "🔴 {platform}: {field} — a sharp drop",
    "🔴 {label}: {hijack} — сменился владелец: {before} → {after}": "🔴 {label}: {hijack} — owner changed: {before} → {after}",
    "{icon} {platform}: {hijack} — {field}: «{before}» → «{after}»": '{icon} {platform}: {hijack} — {field}: "{before}" → "{after}"',
    "{icon} {platform}: {field} — «{before}» → «{after}»": '{icon} {platform}: {field} — "{before}" → "{after}"',
    "новые ссылки: {links}{more}": "new links: {links}{more}",
    "🟠 {platform}: новая {field}": "🟠 {platform}: new {field}",
    "🔴 {platform}: {hijack} — {field}: было {was}, стало {now} (−{drop})":
        "🔴 {platform}: {hijack} — {field}: was {was}, now {now} (−{drop})",
    "🔴 {platform}: {field} — было {was}, стало {now} (−{drop}), это ты?":
        "🔴 {platform}: {field} — was {was}, now {now} (−{drop}), was it you?",
    "✅ {label}: профиль снова доступен": "✅ {label}: the profile is reachable again",
    (
        "🔴 {label}: профиль не читается {n} {checks} подряд — "
        "канал удалён или скрыт, или у бота отобрали права?"
    ): (
        "🔴 {label}: the profile could not be read {n} {checks} in a row — "
        "was the channel deleted or hidden, or did the bot lose its rights?"
    ),
    # bot/monitors/mail.py — security emails
    "запрошен сброс пароля": "password reset requested",
    "Если сброс запросил кто-то другой — значит, пробуют войти. Пароль цел, проверь, что 2FA включена.": (
        "If someone else requested the reset, they are trying to get in. The password is intact; check that 2FA is on."
    ),
    "пароль изменён": "password changed",
    "Если это не ты — восстанавливай доступ немедленно и заверши все сеансы.": (
        "If this wasn't you — recover access immediately and terminate all sessions."
    ),
    "изменена почта аккаунта": "account email changed",
    "Если это не ты — аккаунт уводят: восстанавливай доступ немедленно.": (
        "If this wasn't you — the account is being taken over: recover access immediately."
    ),
    "изменена двухфакторная защита": "two-factor authentication changed",
    "изменён телефон аккаунта": "the account's phone number changed",
    "Сменили номер телефона, на который приходят коды входа и восстановления.":
        "The phone number that gets the sign-in and recovery codes was changed.",
    "ты сам — новый номер; если нет — угонщик забирает восстановление себе":
        "you — a new number; if not, a hijacker is taking the recovery for themselves",
    "Если это не ты — восстанавливай доступ немедленно: с чужим номером пароль сбросят без тебя.":
        "If it wasn't you, recover access right away: with someone else's number the password is reset without you.",
    "добавлен ключ, токен или приложение": "a key, token or app was added",
    "у сайта новый владелец в поиске": "the site has a new owner in search",
    (
        "У сайта появился ещё один подтверждённый владелец в панели поисковика: он может убрать страницы из "
        "поиска, поменять настройки и видеть статистику."
    ): "The site has one more verified owner in a search engine's console: they can remove pages from search, change the settings and see the statistics.",
    (
        "ты сам — подтвердил сайт заново или другим способом, подключил сервис; если нет — у кого-то есть доступ "
        "к DNS или файлам сайта"
    ): "you — you verified the site again or another way, or connected a service; if not, someone has access to the site's DNS or files",
    (
        "Если это не ты — удали чужого владельца в настройках ресурса (Search Console: Настройки → Пользователи "
        "и разрешения) и убери его код подтверждения — запись DNS или файл, иначе права вернутся."
    ): "If it wasn't you, remove the stranger in the property's settings (Search Console: Settings → Users and permissions) and delete their verification token — the DNS record or the file — or the rights come back.",
    (
        "В аккаунт добавили новый способ входить без пароля: токен, ключ, пароль приложения или стороннее "
        "приложение с доступом."
    ): "A new way into the account without the password was added: a token, a key, an app password or a third-party app with access.",
    (
        "ты сам — для бота, деплоя или нового сервиса; если нет — угонщик закрепляется: такой ключ переживёт "
        "смену пароля"
    ): "you — for a bot, a deploy or a new service; if not, a hijacker is digging in: such a key survives a password change",
    "Если это не ты — отзови ключ или приложение в настройках безопасности аккаунта, потом смени пароль.":
        "If it wasn't you, revoke the key or the app in the account's security settings, then change the password.",
    "Если это не ты — верни 2FA и смени пароль.": "If this wasn't you — restore 2FA and change the password.",
    "новый вход в аккаунт": "new sign-in to the account",
    "Если это не ты — смени пароль и заверши чужие сеансы.": (
        "If this wasn't you — change the password and terminate other sessions."
    ),
    "пришёл код входа": "a login code arrived",
    "Если код запрашивал не ты — кто-то знает твой пароль: смени его.": (
        "If you didn't request the code, someone knows your password: change it."
    ),
    "оповещение безопасности": "security alert",
    "Проверь недавнюю активность в аккаунте.": "Check the recent activity in the account.",
    "(без темы)": "(no subject)",
    "📬 Gmail просит подтвердить пересылку писем на адрес бота.": (
        "📬 Gmail asks you to confirm forwarding mail to the bot's address."
    ),
    "Код подтверждения: {code} — введи его в Gmail: Настройки → Пересылка.": (
        "Confirmation code: {code} — enter it in Gmail: Settings → Forwarding."
    ),
    (
        "Подтверди по ссылке Gmail — откроется страница Google, где видно, с какого адреса на какой "
        "идёт пересылка; там нажми «Подтвердить»: {url}"
    ): (
        "Confirm with Gmail's link — it opens Google's page that shows which address forwards to which; "
        "press «Confirm» there: {url}"
    ),
    (
        "Ни кода, ни ссылки подтверждения не нашёл: «{subject}». Запроси письмо ещё раз: Gmail → Настройки → "
        "Пересылка и POP/IMAP → «Повторно отправить сообщение»."
    ): (
        'Found neither a code nor a confirmation link: "{subject}". Ask for the mail again: Gmail → Settings → '
        "Forwarding and POP/IMAP → «Resend email»."
    ),
    "Потом создай фильтр по отправителям уведомлений безопасности — см. mail-worker/README.md.": (
        "Then create a filter on the senders of security notifications — see mail-worker/README.md."
    ),
    "ℹ️ Письмо без признаков тревоги: {network} — «{subject}»": 'ℹ️ Email with no signs of trouble: {network} — "{subject}"',
    "{icon} {network}: {hijack} — {title}": "{icon} {network}: {hijack} — {title}",
    "{icon} {network}: {title}": "{icon} {network}: {title}",
    "Восстановление доступа: {url}": "Recover access: {url}",
    "⚠️ Предупреждение о сбое почты не дошло вовремя.": "⚠️ The mail outage warning could not be delivered in time.",
    "✅ Почтовый воркер снова отвечает": "✅ The mail worker is responding again",
    # bot/monitors/followers.py — follower anomalies
    "🟠 {label}: −{drop} подписчиков за день ({prev} → {new})": "🟠 {label}: −{drop} followers in a day ({prev} → {new})",
    "🟠 {label}: +{gain} за день ({prev} → {new}) — аномально резкий рост, возможен наплыв ботов": (
        "🟠 {label}: +{gain} in a day ({prev} → {new}) — abnormally sharp growth, possibly a bot wave"
    ),
    "🎯 {label} перешагнул {milestone}!": "🎯 {label} passed {milestone}!",
    # bot/monitors/collection.py — collection health
    "🟠 LinkedIn cookie истёк или отклонён — пришли новый: ⚙️ → 🔌 Подключения → 💼 LinkedIn": (
        "🟠 The LinkedIn cookie has expired or was rejected — send a new one: ⚙️ → 🔌 Connections → 💼 LinkedIn"
    ),
    # Also the report's line (bot/reporter.py): one text, one entry.
    "🟠 Токен Instagram истекает через {left} {d} — пришли новый: ⚙️ → 🔌 Подключения → 📸 Instagram":
        "🟠 The Instagram token expires in {left} {d} — send a new one: ⚙️ → 🔌 Connections → 📸 Instagram",
    "debug_token: действует до {date}": "debug_token: works until {date}",
    "🟠 Instagram отклонил токен: истёк или отозван — пришли новый: ⚙️ → 🔌 Подключения → 📸 Instagram": (
        "🟠 Instagram rejected the token: expired or revoked — send a new one: ⚙️ → 🔌 Connections → 📸 Instagram"
    ),
    "🟠 {label}: не удаётся собрать данные {streak} дн. подряд": "🟠 {label}: data collection has failed {streak} days in a row",
    "🟠 LinkedIn: по cookie получено {count} — первое число введи сам: ⚙️ → 🔌 Подключения → "
    "💼 LinkedIn → «🔢 Ввести число вручную», дальше буду собирать сам": (
        "🟠 LinkedIn: the cookie read {count} — enter the first number yourself: ⚙️ → 🔌 Connections → "
        "💼 LinkedIn → «🔢 Enter count by hand», I collect it myself from then on"
    ),
    # bot/monitors/channel.py — life of the channel
    "Лучший пост": "Best post",
    "Постов не было": "No posts",
    "Жизнь канала": "Life of the channel",
    "подписки и отписки, откуда пришли, посты и реакции: экран 📣 Канал и строка в отчёте": (
        "joins and leaves, where they came from, posts and reactions — the 📣 Channel screen and a line in the report"
    ),
    "Telegram-канал, бот в его админах": "a Telegram channel with the bot among its admins",
    "по ссылке без имени": "by an unnamed link",
    "по заявке": "by join request",
    "через папку": "via a chat folder",
    "напрямую": "directly",
    "по ссылке «{name}»": 'by the link "{name}"',
    "📣 Канал за {days} дн.: {parts}": "📣 Channel, last {days} days: {parts}",
    "Пока пусто. Подписки, отписки, посты и реакции приходят, когда бот — админ канала; "
    "первые цифры появятся с первым событием.": (
        "Nothing yet. Joins, leaves, posts and reactions arrive while the bot is an admin of the channel; "
        "the first numbers come with the first event."
    ),
    "За 24 часа": "Last 24 hours",
    "За {days} дней": "Last {days} days",
    "Подписки · отписки · посты · реакции на посты за период": "Joins · leaves · posts · reactions on the period's posts",
    "<b>Откуда приходят</b> · {days} дней": "<b>Where they come from</b> · {days} days",
    "<b>Больше всего реакций</b> · {days} дней": "<b>Most reactions</b> · {days} days",
    "пост": "post",
    "старый пост": "an older post",
    "<b>Последние</b>": "<b>Latest</b>",
    # The one alert shape (bot/humanize.py)
    "{meaning} Обычно это {cause}.": "{meaning} Usually it is {cause}.",
    "Что делать:": "What to do:",
    "Тех.: {details}": "Tech: {details}",
    "{m} мин": "{m} min",
    "{h} ч {m} мин": "{h} h {m} min",
    "{h} ч": "{h} h",
    "не меньше {span}; когда именно наладилось — не знаю: с {from_} до {to} я не проверял":
        "at least {span}; when exactly it came back I do not know: I did not check from {from_} to {to}",
    "{verb} {how_long}.": "{verb} {how_long}.",
    "Ничего делать не нужно.": "Nothing to do.",
    "Не работал": "Was down for",
    "Не работала": "Was down for",
    "Не читался": "Was unreadable for",
    "Молчал": "Was silent for",
    "Не собирались": "Not collected for",
    "Не выполнялся": "Did not run for",
    "Подписчиков стало заметно меньше за сутки — больше, чем обычные отписки.":
        "Noticeably fewer followers within a day — more than the usual unfollows.",
    "отписки после поста или рекламы, чистка удалённых аккаунтов самой сетью, реже — уход ботов после накрутки":
        "unfollows after a post or an ad, the network clearing out deleted accounts, less often bots leaving after fake growth",
    "Посмотреть «📈 За 30 дней» под итогами недели: разовое это падение или тренд.": "Look at «📈 30 days» under the weekly summary: a one-off drop or a trend.",
    "Сравнить с последними постами — после чего ушли.": "Compare with the latest posts — what they left after.",
    "Подписчиков пришло во много раз больше обычного.": "Many times more followers came than usual.",
    "репост в большом канале или удачный пост; реже — нагнанные боты: накрутку, которой ты не заказывал, "
    "сеть может наказать":
        "a repost in a big channel or a lucky post; less often bots pumped in: the network may punish fake growth "
        "you never ordered",
    "Если был репост или реклама — всё в порядке.": "If there was a repost or an ad — all is well.",
    "Если нет — посмотреть, через какую ссылку пришли (📣 Канал) и похожи ли имена на ботов.":
        "If not — see which link they came through (📣 Channel) and whether the names look like bots.",
    "Числа за эти дни не записаны: не было ни отчёта, ни проверок, которые идут вместе со сбором.":
        "No numbers were recorded for these days: no report, and none of the checks that run with the collection.",
    "сбой базы или диска на сервере, ошибка в новой версии бота, нет сети у сервера":
        "a database or disk failure on the server, a bug in a new version of the bot, no network on the server",
    "Посмотреть логи бота (на Railway — Deployments → View logs).": "Look at the bot's logs (on Railway — Deployments → View logs).",
    "Если бот недавно обновлялся — откатить деплой и написать в issues.":
        "If the bot was updated recently — roll the deploy back and open an issue.",
    "Автосбор LinkedIn работает, но первое число нужно сверить: на странице профиля есть и счётчики других "
    "профилей.":
        "Automatic LinkedIn collection works, but the first number needs checking: the profile page carries other "
        "profiles' counters too.",
    "так всегда бывает с первым числом по cookie": "how it always goes with the first number read by cookie",
    "Открыть свой профиль LinkedIn и сверить число подписчиков.": "Open your LinkedIn profile and compare the follower count.",
    "Ввести верное число: ⚙️ → 🔌 Подключения → 💼 LinkedIn → «🔢 Ввести число вручную».":
        "Enter the right number: ⚙️ → 🔌 Connections → 💼 LinkedIn → «🔢 Enter count by hand».",
    "Число LinkedIn больше не собирается само — в отчёте останется последнее.":
        "The LinkedIn number is no longer collected by itself — the report keeps the last one.",
    "cookie живёт около года, а выход из LinkedIn в браузере или смена пароля обрывает его раньше":
        "a cookie lives about a year, and signing out of LinkedIn in the browser or changing the password ends it sooner",
    "Войти на linkedin.com и скопировать cookie li_at (DevTools → Application → Cookies).":
        "Sign in to linkedin.com and copy the li_at cookie (DevTools → Application → Cookies).",
    "Прислать его: ⚙️ → 🔌 Подключения → 💼 LinkedIn → «🔑 Прислать cookie». "
    "Или вводить число вручную.":
        "Send it: ⚙️ → 🔌 Connections → 💼 LinkedIn → «🔑 Send the cookie». Or enter the number by hand.",
    "Число Instagram и проверка профиля остановились.": "The Instagram number and the profile check have stopped.",
    "истёк срок токена, заданный в настройках приложения Meta, или Meta его отозвала: удалили приложение "
    "или тестировщика; реже — сбой у Meta":
        "the token's term set in the Meta app's settings ran out, or Meta revoked it: the app or the tester was "
        "removed; less often a failure at Meta",
    "Через несколько дней Instagram перестанет принимать токен — число и проверка профиля остановятся.":
        "In a few days Instagram will stop taking the token — the number and the profile check will stop.",
    "срок токена, заданный в настройках приложения Meta (бывает 60 дней); продлить такой токен без секрета "
    "приложения бот не может":
        "the token's term set in the Meta app's settings (it can be 60 days); the bot cannot renew such a token "
        "without the app secret",
    "developers.facebook.com → приложение → API setup with Unified login → Generate token.":
        "developers.facebook.com → the app → API setup with Unified login → Generate token.",
    "Прислать его: ⚙️ → 🔌 Подключения → 📸 Instagram → «🔑 Прислать токен».":
        "Send it: ⚙️ → 🔌 Connections → 📸 Instagram → «🔑 Send the token».",
    "Instagram подключён в .env, но число не собирается: токена нет.":
        "Instagram is connected in .env, but the number is not collected: there is no token.",
    "токен ещё не присылали или он не пережил восстановление из бэкапа — бэкап делается без секретов":
        "the token was never sent, or it did not survive a restore from a backup — backups are made without secrets",
    "В отчёте — последнее собранное число, свежих нет.": "The report has the last collected number, nothing fresh.",
    "сеть отвечает ошибкой или поменяла страницу или API; у YouTube — кончилась квота ключа или ключ отключён":
        "the network answers with an error or changed its page or API; for YouTube — the key's quota ran out or the key is disabled",
    "Открыть 🔌 Подключения — там видно, чего ждёт сеть.": "Open 🔌 Connections — it shows what the network waits for.",
    "Не прошло само за пару дней — посмотреть логи бота.": "Not gone by itself in a couple of days — look at the bot's logs.",
    "Так выглядит угон: новый хозяин меняет админов и ссылки, удаляет видео. Если это сделал ты — всё в порядке.":
        "This is what a hijack looks like: a new owner changes the admins and the links, deletes videos. "
        "If it was you — all is well.",
    "ты сам или другой админ; угон — после фишинговой ссылки, утёкшего пароля или чужого сеанса":
        "you or another admin; a hijack — after a phishing link, a leaked password or someone else's session",
    "Если это не ты — сменить пароль и завершить чужие сеансы.": "If it was not you — change the password and end other sessions.",
    "Проверить список админов и убрать лишних; включить 2FA (🛡 Безопасность).":
        "Check the list of admins and remove strangers; turn on 2FA (🛡 Security).",
    "Профиль изменился. С такой правки начинается и обычное обновление, и угон.":
        "The profile changed. An ordinary update and a hijack both start with an edit like this.",
    "ты сам или другой админ": "you or another admin",
    "Если это ты — ничего делать не нужно.": "If it was you — nothing to do.",
    "Если нет — сменить пароль, завершить чужие сеансы и проверить админов.":
        "If not — change the password, end other sessions and check the admins.",
    "Я не вижу профиль — ни числа, ни его изменений. Угонщик первым делом убирает чужих админов, и меня тоже.":
        "I cannot see the profile — neither the number nor its changes. A hijacker removes other admins first, me included.",
    "канал удалили, скрыли или сделали приватным, бота убрали из админов или отключили ключ; реже — сбой сети":
        "the channel was deleted, hidden or made private, the bot removed from the admins or the key disabled; "
        "less often a network failure",
    "Открыть канал: на месте ли он и его админы.": "Open the channel: is it there, and are its admins.",
    "Если бота убрали из админов — вернуть его (особые права не нужны).":
        "If the bot was removed from the admins — add it back (no special rights needed).",
    "Пока воркер молчит, о новом входе или смене пароля я не узнаю.":
        "While the worker is silent, I will not hear about a new sign-in or a changed password.",
    "Новые комментарии сейчас никто не смотрит — опасный я пропущу.":
        "Nobody is looking at new comments right now — I will miss a dangerous one.",
    "кончился баланс API, ключ отозван, или сбой у Anthropic": "the API balance ran out, the key was revoked, or a failure at Anthropic",
    "Проверить баланс и ключ на console.anthropic.com.": "Check the balance and the key on console.anthropic.com.",
    "Если всё в порядке — подождать: я напишу, когда проверка снова заработает.":
        "If all is well — wait: I will write when the check works again.",
    "До конца суток (UTC) новые комментарии не проверяю.": "Until the end of the day (UTC) I do not check new comments.",
    "волна спама или очень живое обсуждение": "a spam wave or a very lively discussion",
    "Посмотреть группу обсуждения: нет ли волны спама.": "Look at the discussion group: is there a spam wave.",
    # The monitors' own lines in that shape
    "порог — {abs} подписчиков или {pct}% за день": "threshold — {abs} followers or {pct}% a day",
    "порог — в {factor} раз больше обычного дневного прироста и не меньше {abs}":
        "threshold — {factor} times the usual daily gain and at least {abs}",
    "🟠 Ежедневный сбор не выполнился {streak} дн. подряд": "🟠 The daily collection has not run {streak} days in a row",
    "сбор падает целиком; повтор через час, подробности в логах": "the whole collection fails; retried in an hour, details in the logs",
    "✅ Ежедневный сбор снова выполняется": "✅ The daily collection runs again",
    "LinkedIn отправил на вход вместо профиля": "LinkedIn sent the sign-in page instead of the profile",
    "Graph API: ошибка авторизации": "Graph API: authorization error",
    "раз в день и два повтора через час; подробности в логах": "once a day and two retries an hour apart; details in the logs",
    "✅ {label}: данные снова собираются": "✅ {label}: data is collected again",
    "проверка профиля раз в {minutes} мин": "the profile is checked every {minutes} min",
    "Кто-то попросил сбросить пароль аккаунта.": "Someone asked to reset the account's password.",
    "ты сам; если нет — кто-то знает твою почту или логин и пробует войти":
        "you; if not — someone knows your email or login and tries to get in",
    "Пароль аккаунта сменили.": "The account's password was changed.",
    "ты сам; если нет — аккаунт уже уводят": "you; if not — the account is being taken over",
    "Сменили почту, на которую приходят входы и сброс пароля.": "The email for sign-ins and password resets was changed.",
    "ты сам; если нет — это главный шаг угона: дальше пароль сбросят на чужую почту":
        "you; if not — it is the main step of a hijack: next the password is reset to someone else's email",
    "Двухфакторную защиту выключили или сменили.": "Two-factor protection was turned off or changed.",
    "ты сам; если нет — угонщик убирает второй ключ": "you; if not — a hijacker removes the second key",
    "В аккаунт вошли с нового устройства или из нового места.": "Someone signed in from a new device or a new place.",
    "ты сам — новый телефон, браузер или VPN": "you — a new phone, browser or VPN",
    "Сервис прислал код для входа.": "The service sent a sign-in code.",
    "ты сам входишь; если нет — кто-то знает пароль и упёрся в код":
        "you signing in; if not — someone knows the password and hit the code",
    "Сервис заметил в аккаунте что-то необычное.": "The service noticed something unusual in the account.",
    "новый вход, смена настроек или подозрительная активность": "a new sign-in, changed settings or suspicious activity",
    "письмо от {domain}": "email from {domain}",
    "🔴 Почтовый воркер не отвечает ~30 мин — письма безопасности не доходят":
        "🔴 The mail worker has not responded for ~30 min — security emails are not getting through",
    "{n} опросов подряд, раз в 5 мин": "{n} polls in a row, every 5 min",
    "🟠 Комментарии: проверка не работает {n} раза подряд": "🟠 Comments: the check has failed {n} times in a row",
    "🟠 Комментарии: дневной лимит проверок ({limit}) исчерпан": "🟠 Comments: the daily check limit ({limit}) is used up",
    "«{subject}»": '"{subject}"',
    "Для разработчика":
        "For the developer",
    "упавший деплой, PR от Dependabot и уязвимости в пакетах: исправить это может только владелец кода":
        "a failed deploy, Dependabot PRs and vulnerabilities in the packages: only whoever owns the code can fix these",
    "слежение за обновлениями — его выключили в настройках хостинга":
        "the update watch — it was switched off in the hosting settings",
    "ключ Claude (⚙️ → 🔌 Подключения → 💬 Комментарии) и Telegram-канал с группой обсуждения":
        "a Claude key (⚙️ → 🔌 Connections → 💬 Comments) and a Telegram channel with a discussion group",
    "Поднять лимит — кнопкой на экране 💬 Комментарии (там же — «без лимита»).":
        "Raise the limit with the buttons on 💬 Comments (there is «no limit» too).",
    "✅ Ящик {address} снова принимает пароль приложения":
        "✅ The mailbox {address} takes the app password again",
    "✅ Ящик {address} снова отвечает, письма прочитаны":
        "✅ The mailbox {address} answers again, the mail is read",
    "Не отвечал":
        "Did not answer for",
    "🟠 Ящик {address} не принимает пароль приложения — письма безопасности не читаются":
        "🟠 The mailbox {address} does not take the app password — security emails are not read",
    "⚠️ Не смог проверить ящик {address} ~30 мин: сервер не отвечает":
        "⚠️ Could not check the mailbox {address} for ~30 min: the server does not answer",
    "Пока ящик не пускает, письма о новом входе или смене пароля лежат в нём непрочитанными — я о них не знаю.":
        "While the mailbox refuses me, mail about a new sign-in or a changed password lies there unread — I don't know about it.",
    "отозванный или удалённый пароль приложения; Gmail отзывает их сам при смене пароля аккаунта; у Яндекса — выключенный доступ почтовых программ":
        "a revoked or deleted app password; Gmail revokes them itself when the account's password changes; on Yandex — email clients not allowed",
    "Создать новый пароль приложения для этого ящика и прислать его: 🛡 Безопасность → ✉️ Письма безопасности → «📮 Отдельный ящик».":
        "Create a new app password for this mailbox and send it: 🛡 Security → ✉️ Security emails → «📮 A separate mailbox».",
    "Яндекс: проверить, что в настройках почты разрешены почтовые программы (IMAP).":
        "Yandex: check that the mail settings allow email clients (IMAP).",
    "Письма не теряются — они ждут в ящике, и я прочитаю их, когда сервер ответит.":
        "The mail is not lost — it waits in the mailbox, and I will read it when the server answers.",
    "сбой у почтового сервиса или у хостинга бота":
        "an outage at the mail service or at the bot's hosting",
    "Ничего делать не нужно, если это ненадолго.":
        "Nothing to do if it is short.",
    "Если так весь день — проверить, открывается ли ящик в браузере.":
        "If it lasts all day — check that the mailbox opens in a browser.",
    "сменился токен воркера, воркер удалён или не задеплоен, сбой Cloudflare":
        "the worker's token changed, the worker was deleted or not deployed, a Cloudflare outage",
    "Проверить адрес и токен воркера — у бота (🛡 Безопасность → ✉️ Письма безопасности) и у воркера они одни.":
        "Check the worker's address and token — the bot's (🛡 Security → ✉️ Security emails) and the worker's are the same.",
    "Обновить воркер: sh mail-worker/update.sh, потом с --deploy (mail-worker/README.md).":
        "Update the worker: sh mail-worker/update.sh, then with --deploy (mail-worker/README.md).",
    "почта — 🛡 Безопасность → ✉️ Письма безопасности":
        "email — 🛡 Security → ✉️ Security emails",
    # 🔓 Утечки почты — Have I Been Pwned (bot/monitors/leaks.py and its screen, alerts, steps)
    "Утечки почты": "Email breaches",
    "🔓 Утечки почты": "🔓 Email breaches",
    "<b>🔓 Утечки почты</b>": "<b>🔓 Email breaches</b>",
    "раз в неделю: есть ли твои почты в базах, слитых со взломанных сайтов, — по ключу Have I Been Pwned (платный); бесплатные письма HIBP — через ✉️ Письма безопасности":
        "once a week: whether your addresses are in databases leaked from hacked sites — with a Have I Been Pwned key (paid); HIBP's free emails — through ✉️ Security emails",
    "ключ не подходит — HIBP ответил 401": "the key does not fit — HIBP answered 401",
    "HIBP отказал в доступе (403)": "HIBP denied access (403)",
    "слишком частые запросы — HIBP просит подождать": "too many requests — HIBP asks to wait",
    "haveibeenpwned.com не отвечает": "haveibeenpwned.com does not answer",
    "HIBP ответил ошибкой": "HIBP answered with an error",
    ", с паролями": ", with passwords",
    "Have I Been Pwned, проверка раз в неделю": "Have I Been Pwned, weekly check",
    "🟠 Почта в утечке: {email} — {title}": "🟠 Email in a breach: {email} — {title}",
    "🟠 Почта в новых утечках: {n}": "🟠 Email in new breaches: {n}",
    "✅ Утечки почты: ни одного из адресов ({n}) нет в известных утечках. Проверяю раз в неделю.":
        "✅ Email breaches: none of the addresses ({n}) is in a known breach. I check once a week.",
    "🔓 Утечки почты — первая проверка: {n}": "🔓 Email breaches — first check: {n}",
    "Это утечки чужих сайтов, где ты заводил аккаунт на эту почту. Где утекли пароли — смени пароль там и везде, где он повторялся. О новых утечках скажу сразу.":
        "These are breaches of other sites where you had an account on this address. Where passwords leaked — change the password there and wherever you reused it. I'll tell you about new breaches right away.",
    "🟠 Утечки почты: HIBP не принимает ключ": "🟠 Email breaches: HIBP does not accept the key",
    "Сайт, где ты заводил аккаунт на эту почту, взломали, и почта попала в слитую базу.":
        "A site where you had an account on this address was hacked, and the address ended up in a leaked database.",
    "старый аккаунт на чужом сайте; если в базе были пароли — утёк и пароль от него":
        "an old account on someone else's site; if the database had passwords, its password leaked too",
    "Сменить пароль на этом сайте и везде, где он повторялся.":
        "Change the password on that site and wherever you reused it.",
    "Включить двухфакторную защиту там, где она есть.":
        "Turn on two-factor protection where the site has it.",
    "Проверить сохранённые пароли в менеджере паролей: у Google — passwords.google.com → «Проверка паролей».":
        "Check your saved passwords in your password manager: at Google — passwords.google.com → «Password Checkup».",
    "Пока HIBP не принимает ключ, утечки почты я не проверяю.":
        "While HIBP does not accept the key, I don't check email breaches.",
    "ключ отозвали или подписка HIBP закончилась":
        "the key was revoked or the HIBP subscription ended",
    "Проверить подписку на haveibeenpwned.com/Dashboard.":
        "Check the subscription at haveibeenpwned.com/Dashboard.",
    "Прислать действующий ключ: 🛡 Безопасность → 🔓 Утечки почты → «🔑 Ключ HIBP».":
        "Send a working key: 🛡 Security → 🔓 Email breaches → «🔑 HIBP key».",
    "почта в утечке данных": "email in a data breach",
    "Have I Been Pwned нашёл твою почту в базе, слитой со взломанного сайта.":
        "Have I Been Pwned found your address in a database leaked from a hacked site.",
    "Смени пароль на том сайте и везде, где он повторялся; проверь сохранённые пароли в менеджере паролей.":
        "Change the password on that site and wherever you reused it; check your saved passwords in your password manager.",
    "нет адресов — 🔓 Утечки почты → «📧 Почты»": "no addresses — 🔓 Email breaches → «📧 Addresses»",
    "утечек нет, проверено {when}": "no breaches, checked {when}",
    "в утечках: {n}, проверено {when}": "in breaches: {n}, checked {when}",
    "{icon} 🔓 Утечки почты — ключ HIBP задан": "{icon} 🔓 Email breaches — HIBP key set",
    "{icon} 🔓 Утечки почты — ключа HIBP нет (платный)": "{icon} 🔓 Email breaches — no HIBP key (paid)",
    "Есть ли твои почты в базах, слитых со взломанных сайтов, — по Have I Been Pwned.":
        "Whether your addresses are in databases leaked from hacked sites — by Have I Been Pwned.",
    "<b>Бесплатно</b>: подпиши почты на уведомления HIBP (haveibeenpwned.com/NotifyMe) и добавь отправителя noreply@haveibeenpwned.com в фильтр, который пересылает мне письма безопасности, — о новой утечке скажу, как о любом таком письме.":
        "<b>Free</b>: subscribe your addresses to HIBP's notifications (haveibeenpwned.com/NotifyMe) and add the sender noreply@haveibeenpwned.com to the filter that forwards security emails to me — I'll tell you about a new breach like about any such email.",
    "<b>С ключом</b> API HIBP (тариф Core 1 — от $4,39 в месяц): раз в неделю проверяю почты из списка и говорю о новых утечках, а старые — здесь.":
        "<b>With a key</b> of the HIBP API (the Core 1 plan — from $4.39 a month): once a week I check the addresses on the list and tell you about new breaches; the old ones are here.",
    "Пароли я не проверяю и не спрашиваю: их сверяет с утечками менеджер паролей — у Google это passwords.google.com → «Проверка паролей».":
        "I don't check passwords and don't ask for them: your password manager checks them against breaches — at Google it is passwords.google.com → «Password Checkup».",
    "🔑 Ключ: {state}": "🔑 Key: {state}",
    "📧 Почты: {addresses}": "📧 Addresses: {addresses}",
    "задан": "set",
    "не заданы": "not set",
    "🟠 Последняя проверка не удалась: {reason}": "🟠 The last check failed: {reason}",
    "<b>В утечках</b> · проверено {when}": "<b>In breaches</b> · checked {when}",
    "✅ Ни одной почты нет в известных утечках · проверено {when}":
        "✅ None of the addresses is in a known breach · checked {when}",
    "<i>Наружу уходят только адреса — на haveibeenpwned.com.</i> Пошагово: {guide}":
        "<i>Only the addresses leave — to haveibeenpwned.com.</i> Step by step: {guide}",
    "🔑 Ключ HIBP": "🔑 HIBP key",
    "📧 Почты": "📧 Addresses",
    "🔑 Ключ API Have I Been Pwned: haveibeenpwned.com/API/Key, хватает тарифа Core 1 (от $4,39 в месяц). Пошагово: {guide}\nПришли ключ одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A Have I Been Pwned API key: haveibeenpwned.com/API/Key, the Core 1 plan is enough (from $4.39 a month). Step by step: {guide}\nSend the key in one message — I'll check it and delete the message right away.",
    "📧 Пришли через запятую почты, которые проверять, — до 10. Наружу они уйдут только на haveibeenpwned.com.":
        "📧 Send the addresses to check, separated by commas — up to 10. They leave only to haveibeenpwned.com.",
    "Теперь пришли почты: «📧 Почты».": "Now send the addresses: «📧 Addresses».",
    "✅ Ключ HIBP принят.": "✅ HIBP accepted the key.",
    "⏳ Проверяю — по несколько секунд на почту": "⏳ Checking — a few seconds an address",
    "Для проверки нужны ключ HIBP и почты": "The check needs the HIBP key and the addresses",
    "❌ HIBP не принял ключ: {reason}. Пришли его ещё раз или нажми «✖️ Отмена».":
        "❌ HIBP did not accept the key: {reason}. Send it again or press «✖️ Cancel».",
    "Почты убраны": "Addresses removed",
    "✅ Почты для проверки: {emails}": "✅ Addresses to check: {emails}",
    # 🔗 Проверка ссылок (bot/linkcheck/, its screen, steps and answers)
    "🔗 Проверка ссылок": "🔗 Link check",
    "<b>🔗 Проверка ссылок</b>": "<b>🔗 Link check</b>",
    "🔗 Проверить ссылку": "🔗 Check a link",
    "{icon} 🔗 Проверка ссылок — баз подключено: {n} из {total}": "{icon} 🔗 Link check — databases connected: {n} of {total}",
    "Яндекс Safe Browsing": "Yandex Safe Browsing",
    "возраст домена": "domain age",
    "ключ не подходит": "the key does not fit",
    "Google не знает такого ключа — он скопирован не целиком, или новый ключ ещё не включился (это до 5 минут)":
        "Google doesn't know this key — it was copied in part, or a new key is not active yet (that takes up to 5 minutes)",
    "ключу запрещён Safe Browsing API — разреши его в «API restrictions» ключа":
        "the key is not allowed the Safe Browsing API — allow it in the key's «API restrictions»",
    "у ключа ограничение по сайтам, IP или приложениям — для бота в «Application restrictions» нужно «None»":
        "the key is restricted to sites, IPs or apps — the bot needs «None» in «Application restrictions»",
    "срок ключа истёк": "the key has expired",
    "в проекте Google не включён Safe Browsing API": "the Safe Browsing API is not enabled in the Google project",
    "лимит запросов": "request limit",
    "ответ не прочитался": "the answer could not be read",
    "ответил ошибкой": "answered with an error",
    "подозревается фишинг — страница выдаёт себя за другую, чтобы выманить пароль или деньги":
        "suspected phishing — the page poses as another to lure out a password or money",
    "подозревается вредоносная программа": "suspected malware",
    "подозреваются нежелательные программы": "suspected unwanted software",
    "подозревается опасное приложение": "suspected harmful app",
    "• Вместо имени сайта — IP-адрес: у настоящих сервисов так не бывает.":
        "• An IP address instead of a site's name: real services don't do that.",
    "ℹ️ Это сокращённая ссылка: настоящий адрес скрыт, а я её не открываю — базы проверили только сам сокращатель.":
        "ℹ️ This is a shortened link: the real address is hidden, and I don't open it — the databases checked only the shortener.",
    "ℹ️ Страница на бесплатном хостинге: такую может сделать кто угодно за минуту — доверяй ей не больше, чем тому, кто прислал.":
        "ℹ️ A page on free hosting: anyone can make one in a minute — trust it no more than whoever sent it.",
    "ℹ️ Без шифрования (http): что там вводишь, видно по дороге — не вводи пароли и коды.":
        "ℹ️ No encryption (http): what you type there can be read on the way — don't enter passwords or codes.",
    "Саму ссылку я не открывал.": "I did not open the link itself.",
    "• URLhaus: по этой ссылке раздают вредоносные программы.": "• URLhaus: this link spreads malware.",
    "• URLhaus: Spamhaus считает домен фишинговым или спамерским.": "• URLhaus: Spamhaus lists the domain for phishing or spam.",
    "• URLhaus: Spamhaus отмечает, что сайт взломан или им злоупотребляют.":
        "• URLhaus: Spamhaus marks the site as hacked or abused.",
    "• URLhaus: с этого сайта сейчас раздают вредоносные программы ({n}).":
        "• URLhaus: malware is being spread from this site right now ({n}).",
    "🔴 Опасная ссылка — не открывай": "🔴 Dangerous link — don't open it",
    "🟠 Подозрительная ссылка — лучше не открывать": "🟠 Suspicious link — better not to open it",
    "ℹ️ Это не ссылка на сайт": "ℹ️ This is not a link to a site",
    "ℹ️ Куда ведёт ссылка, не видно — она сокращённая": "ℹ️ Where the link leads can't be seen — it is shortened",
    "ℹ️ В самом адресе ничего подозрительного": "ℹ️ Nothing suspicious in the address itself",
    "✅ В базах опасных сайтов не найдено": "✅ Not found in the databases of dangerous sites",
    "Не открывай и ничего там не вводи. Если уже вводил пароль или код — смени пароль на настоящем сайте и везде, где он повторялся, и проверь, включена ли 2FA.":
        "Don't open it and don't enter anything there. If you already entered a password or a code — change the password on the real site and wherever you reused it, and check that 2FA is on.",
    "Если нужно на этот сервис — набери его адрес сам, не по ссылке. Если уже вводил там пароль — смени его.":
        "If you need that service — type its address yourself, not through the link. If you already entered a password there — change it.",
    "Это не гарантия: новые фишинговые страницы попадают в базы через часы. Если ссылка просит войти, ввести код или оплатить — открой сайт сам, набрав адрес.":
        "This is not a guarantee: new phishing pages reach the databases hours later. If the link asks you to sign in, enter a code or pay — open the site yourself by typing its address.",
    "Попроси у того, кто прислал, полную ссылку — и пришли её мне.": "Ask whoever sent it for the full link — and send it to me.",
    "Баз не подключено — проверил только сам адрес. Подключить: 🛡 Безопасность → 🔗 Проверка ссылок.":
        "No databases connected — I checked only the address itself. To connect: 🛡 Security → 🔗 Link check.",
    "Данные Google Safe Browsing: Google не гарантирует их полноту и точность.":
        "Google Safe Browsing data: Google does not guarantee its completeness or accuracy.",
    "• Это не адрес сайта, а код ({scheme}:) — он выполнится, если нажать.":
        "• This is not a site's address but code ({scheme}:) — it runs if you tap it.",
    "• Текст ссылки — {shown}, а ведёт она на {host}.": "• The link's text says {shown}, but it leads to {host}.",
    "• Перед «@» стоит «{userinfo}» — это для вида: откроется {host}.":
        "• «{userinfo}» before the «@» is just for show: {host} is what opens.",
    "• В имени смешаны буквы разных алфавитов: «{label}» — так подделывают адреса.":
        "• The name mixes letters of different alphabets: «{label}» — that is how addresses are faked.",
    "• Адрес выдаёт себя за {brand}, но это другой сайт. Настоящий — {official}.":
        "• The address poses as {brand}, but it is another site. The real one is {official}.",
    "• Домен зарегистрирован {age} назад — у фишинга почти всегда свежие домены.":
        "• The domain was registered {age} ago — phishing almost always uses fresh domains.",
    "ℹ️ Это не ссылка на сайт ({scheme}:) — базы опасных сайтов её не знают.":
        "ℹ️ This is not a link to a site ({scheme}:) — the databases of dangerous sites don't know it.",
    "• VirusTotal: {m} из {total} антивирусов считают сайт опасным.": "• VirusTotal: {m} of {total} antivirus engines flag the site.",
    "Проверено Яндексом": "Checked by Yandex",
    "Сайт: {site}": "Site: {site}",
    "Базы: {names}.": "Databases: {names}.",
    "⚠️ Не ответили: {names}.": "⚠️ Did not answer: {names}.",
    "домену {age}": "the domain is {age} old",
    "Авито": "Avito",
    "Т-Банк": "T-Bank",
    "Сбер": "Sber",
    "Госуслуги": "Gosuslugi",
    "ВКонтакте": "VK",
    "Это не похоже на ссылку.": "That doesn't look like a link.",
    "⏳ Проверяю — по самому адресу и по базам, без перехода по ссылке…":
        "⏳ Checking — the address itself and the databases, without opening the link…",
    "Ключ {source} убран.": "The {source} key removed.",
    "✅ {source} подключён: проверяю ссылки и по нему.": "✅ {source} connected: links are checked against it too.",
    "В этом сообщении нет ссылки. Пришли ссылку или перешли сообщение с ней — или нажми «✖️ Отмена».":
        "There is no link in this message. Send a link or forward a message with one — or press «✖️ Cancel».",
    "уходит не ссылка, а 4 байта её хеша": "not the link but 4 bytes of its hash leave",
    "адрес без части после «?», где бывают токены и почта": "the address without the part after «?», where tokens and emails sit",
    "только имя сайта": "only the site's name",
    "только домен: VirusTotal сохраняет всё, о чём его спросили": "only the domain — VirusTotal keeps everything it is asked about",
    "🔗 Пришли ссылку или перешли сообщение с ней — до трёх ссылок за раз. Открывать её я не буду.":
        "🔗 Send a link or forward a message with one — up to three links at a time. I won't open it.",
    "🔑 Ключ API Google: console.cloud.google.com → APIs & Services → включи «Safe Browsing API» → Credentials → «Create credentials» → «API key». Бесплатно, для некоммерческого использования. Пошагово: {guide}\nПришли ключ одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A Google API key: console.cloud.google.com → APIs & Services → enable «Safe Browsing API» → Credentials → «Create credentials» → «API key». Free, for non-commercial use. Step by step: {guide}\nSend the key in one message — I'll check it and delete the message right away.",
    "🔑 Ключ Яндекс Safe Browsing API: developer.tech.yandex.ru → «Подключить API» → «Safe Browsing API». Пошагово: {guide}\nПришли ключ одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A Yandex Safe Browsing API key: developer.tech.yandex.ru → «Connect API» → «Safe Browsing API». Step by step: {guide}\nSend the key in one message — I'll check it and delete the message right away.",
    "🔑 Auth-Key URLhaus: войди на auth.abuse.ch и скопируй ключ — он бесплатный. Пошагово: {guide}\nПришли ключ одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A URLhaus Auth-Key: sign in at auth.abuse.ch and copy the key — it is free. Step by step: {guide}\nSend the key in one message — I'll check it and delete the message right away.",
    "🔑 Ключ API VirusTotal: virustotal.com → войди → меню профиля → «API key». Бесплатный ключ — 4 запроса в минуту и 500 в сутки. Пошагово: {guide}\nПришли ключ одним сообщением — я проверю его и сразу удалю сообщение.":
        "🔑 A VirusTotal API key: virustotal.com → sign in → the profile menu → «API key». A free key gives 4 requests a minute and 500 a day. Step by step: {guide}\nSend the key in one message — I'll check it and delete the message right away.",
    "<i>Telegram сам открывает ссылку, чтобы показать её превью, когда ты её отправляешь. Чтобы не открывал — убери превью перед отправкой или перешли сообщение.</i>":
        "<i>Telegram itself opens a link to show its preview when you send it. To stop that — remove the preview before sending, or forward the message.</i>",
    "🔑 {source}": "🔑 {source}",
    "⏏ {source}": "⏏ {source}",
    # bot/monitors/__init__.py and bot/monitors/replies.py — comments without an answer
    "Комментарии без ответа": "Unanswered comments",
    "раз в день — комментарии в Telegram, YouTube, Instagram и GitHub, на которые ты не ответил и не "
    "поставил реакцию дольше 8 часов: одним сообщением, со ссылками": (
        "once a day — comments on Telegram, YouTube, Instagram and GitHub you have not answered or reacted to "
        "for more than 8 hours: one message, with links"
    ),
    "Telegram-канал с группой обсуждения, YouTube, Instagram или GitHub":
        "a Telegram channel with a discussion group, YouTube, Instagram or GitHub",
    # bot/monitors/__init__.py — the contact bot of 📥 Входящие
    "Бот для сайтов": "Contact bot",
    "раз в 5 минут: на связи ли бот, которому пишут люди с сайтов; перестал работать — одно сообщение, "
    "и ещё одно, когда снова работает": (
        "every 5 minutes: whether the bot people from your websites write to is working; one message when it "
        "stops, and one more when it works again"
    ),
    "токен бота — 📥 Входящие → 🔑 Подключить бота": "the bot's token — 📥 Inbox → 🔑 Connect the bot",
    "открыть": "open",
    "{icon} Без ответа дольше {hours} ч: {n} {comments}": "{icon} Unanswered for more than {hours} h: {n} {comments}",
    "И ещё {n} ждут с прошлых напоминаний.": "And {n} more are waiting since earlier reminders.",
    "Ответь или поставь реакцию — комментарий уйдёт из списка сам. Черновики ответов в твоём стиле — на экране «💬 Комментарии».": (
        "Reply or react — the comment leaves the list by itself. Reply drafts in your style are on the «💬 Comments» screen."
    ),
    # 1.35.0: a checklist problem as a sentence
    "{label} — нужен ключ: 🛡 Безопасность → {screen}":
        "{label} — needs a key: 🛡 Security → {screen}",
    " и ещё {n}":
        " and {n} more",
    "🔐 Включи 2FA и сохрани резервные коды: https://github.com/settings/security":
        "🔐 Turn on 2FA and keep the backup codes: https://github.com/settings/security",
    "🔐 Включи 2FA и сохрани резервные коды: https://accountscenter.instagram.com/password_and_security/two_factor/":
        "🔐 Turn on 2FA and keep the backup codes: https://accountscenter.instagram.com/password_and_security/two_factor/",
    "🔐 Включи 2FA — приложение-аутентификатор или SMS: https://www.linkedin.com/mypreferences/d/two-step-verification":
        "🔐 Turn on 2FA — an authenticator app or SMS: https://www.linkedin.com/mypreferences/d/two-step-verification",
    "🔐 Включи 2FA и сохрани резервные коды: https://myaccount.google.com/signinoptions/two-step-verification":
        "🔐 Turn on 2FA and keep the backup codes: https://myaccount.google.com/signinoptions/two-step-verification",
    "🔐 Включи облачный пароль и укажи почту для восстановления: Настройки → Конфиденциальность → Облачный пароль":
        "🔐 Turn on the cloud password and add a recovery email: Settings → Privacy and Security → Two-Step Verification",
    "• Чек-листа безопасности больше нет: при подключении сети даю один совет про 2FA и резервные коды. 🛡 Безопасность — события и откуда я о них узнаю.":
        "• The security checklist is gone: when a network is connected I give one tip about 2FA and backup codes. 🛡 Security has the events and where I learn about them.",
    # Hijack detection (bot/hijack.py), 1.37.0
    "это ты?": "was it you?",
    "Тревоги за {days} дн.: {total}, из них «✅ Это я» — {mine}": "Alarms over {days} days: {total}, of them «✅ It was me» — {mine}",
    "🔴 {network}: {hijack} — {title}": "🔴 {network}: {hijack} — {title}",
    "🔴 {network}: {hijack} — {before}, через {gap} {title}": "🔴 {network}: {hijack} — {before}, {gap} later {title}",
    "{head} (и ещё {n})": "{head} (and {n} more)",
    "У аккаунта {n} признака угона за {hours} ч.": "The account shows {n} signs of a takeover within {hours} h.",
    "угон: поодиночке так бывает у тебя самого, вместе — так уводят аккаунт":
        "a takeover: each alone happens to you too, together they are how an account is taken",
    "У канала сменился владелец.": "The channel has a new owner.",
    "угон: сам владелец канал так не отдаёт": "a takeover: an owner does not hand a channel over like this",
    "Похоже на твоё: такое же событие {ago} назад ты отметил «✅ Это я», поэтому без звука.":
        "Looks like yours: you marked the same event {ago} ago as «✅ It was me», so no sound.",
    "Что делать, если это не ты:": "If it wasn't you:",
    "Что делать сейчас:": "What to do now:",
    "Смени пароль — с выходом на всех устройствах.": "Change the password and sign out everywhere.",
    "Заверши чужие сеансы в настройках безопасности аккаунта.": "End unknown sessions in the account's security settings.",
    "Проверь почту, телефон и 2FA для восстановления — верни свои.":
        "Check the recovery email, phone and 2FA — put back your own.",
    "Смени пароль и проверь вход: myaccount.google.com/security.":
        "Change the password and check sign-in: myaccount.google.com/security.",
    "Выйди на чужих устройствах: там же → «Ваши устройства».": "Sign out unknown devices: same page → «Your devices».",
    "Проверь резервную почту, телефон и 2FA там же; в YouTube Studio → Настройки → Разрешения убери чужих.":
        "Check the recovery email, phone and 2FA there; in YouTube Studio → Settings → Permissions remove strangers.",
    "Заверши чужие сеансы: Настройки → Устройства → «Завершить все другие сеансы».":
        "End unknown sessions: Settings → Devices → «Terminate all other sessions».",
    "Включи или смени облачный пароль: Настройки → Конфиденциальность → Облачный пароль.":
        "Turn on or change the cloud password: Settings → Privacy and Security → Two-Step Verification.",
    "Проверь админов канала и убери чужих: канал → Управление каналом → Администраторы.":
        "Check the channel's admins and remove strangers: channel → Manage channel → Administrators.",
    "Смени пароль и выйди из чужих сеансов: Центр аккаунтов → Пароль и безопасность → Где выполнен вход.":
        "Change the password and end unknown sessions: Accounts Center → Password and security → Where you're logged in.",
    "Проверь почту и телефон: Центр аккаунтов → Личная информация.":
        "Check the email and phone: Accounts Center → Personal details.",
    "Включи 2FA через приложение-аутентификатор: Центр аккаунтов → Пароль и безопасность.":
        "Turn on 2FA with an authenticator app: Accounts Center → Password and security.",
    "Смени пароль: Настройки → Вход и безопасность → Смена пароля — с выходом на всех устройствах.":
        "Change the password: Settings → Sign in & security → Change password — signing out everywhere.",
    "Заверши чужие сеансы: там же → «Где выполнен вход».": "End unknown sessions: same place → «Where you're signed in».",
    "Проверь адреса почты и телефон там же и включи двухэтапную проверку.":
        "Check the email addresses and phone there and turn on two-step verification.",
    "Заверши чужие сеансы: github.com/settings/sessions.": "End unknown sessions: github.com/settings/sessions.",
    "Удали незнакомые ключи, токены и приложения: github.com/settings/keys, github.com/settings/tokens, github.com/settings/applications.":
        "Remove unknown keys, tokens and apps: github.com/settings/keys, github.com/settings/tokens, github.com/settings/applications.",
    "Проверь журнал безопасности и почту аккаунта: github.com/settings/security-log, github.com/settings/emails.":
        "Check the security log and the account's email: github.com/settings/security-log, github.com/settings/emails.",
    "🔴 {label}: новый админ {name}, {ask}": "🔴 {label}: new admin {name}, {ask}",
    "🔴 {platform}: двухфакторная защита выключена, {ask}": "🔴 {platform}: two-factor turned off, {ask}",
    "🔴 {platform}: новый SSH-ключ «{title}», {ask}": '🔴 {platform}: new SSH key "{title}", {ask}',
    "🔴 {platform}: новая почта в аккаунте {email}, {ask}": "🔴 {platform}: new email on the account {email}, {ask}",
    "🔴 {platform}: основная почта сменилась: {before} → {after}, {ask}":
        "🔴 {platform}: primary email changed: {before} → {after}, {ask}",
    "{icon} {platform}: {field} — «{before}» → «{after}», {ask}": '{icon} {platform}: {field} — "{before}" → "{after}", {ask}',
    "{icon} {network}: {title} — {ask}": "{icon} {network}: {title} — {ask}",
    "изменён профиль": "profile changed",
    "сменился владелец канала": "the channel's owner changed",
    "добавлен SSH-ключ": "SSH key added",
    "двухфакторная защита выключена": "two-factor turned off",
    "SSH-ключи": "SSH keys",
    "почта аккаунта": "account email",
    "двухфакторная защита": "two-factor",
    "• «Похоже на взлом» теперь пишу, только когда у одного аккаунта два признака за {hours} ч — например, новый вход и смена пароля. Один признак — смена пароля, почты, 2FA, новый ключ или админ — звонит как 🔴 «это ты?» с кнопкой «✅ Это я»; запрос сброса пароля — 🟠 без звука.":
        "• «Looks like a hijack» now only when one account shows two signs within {hours} h — say, a new sign-in and a changed password. One sign — a changed password, email or 2FA, a new key or admin — rings as 🔴 «was it you?» with a «✅ It was me» button; a password reset request is 🟠, silent.",
}

PLURALS: dict[str, tuple[str, str]] = {
    "год": ("year", "years"),
    "пункт": ("item", "items"),
    "месяц": ("month", "months"),
    "проверку": ("check", "checks"),
    "звезда": ("star", "stars"),
    "форк": ("fork", "forks"),
    "пост": ("post", "posts"),
    "реакция": ("reaction", "reactions"),
}
