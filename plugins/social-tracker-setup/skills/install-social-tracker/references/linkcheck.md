# 🔗 Link check — free

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/linkcheck.en.md (Russian: linkcheck.md).

Works with nothing set up: the user sends the bot a link, or forwards a message with one, and the bot reads the address (a known service faked, a fresh domain, letters of two alphabets). It never opens the link, and its best answer is «not found in the databases», never «safe».

The database keys are free and optional, 5–10 minutes each; any of them is enough. In the bot: «🔌 Подключения» → «🔗 Проверка ссылок» → the «🔑» of the database (EN «🔌 Connections» → «🔗 Link check»). Prefer that the user pastes each key; the bot deletes the message and tries the key.

- **Google Safe Browsing** — https://console.cloud.google.com: a project → «APIs & Services» → «Library» → «Safe Browsing API» → «Enable»; «Credentials» → «Create credentials» → «API key». Its «Application restrictions» must stay «None»; «API restrictions» may name Safe Browsing. A YouTube key works too once the API is enabled in its project. Non-commercial use only.
- **Yandex Safe Browsing** — https://developer.tech.yandex.ru: «Подключить API» → «Safe Browsing API», the short form, copy the key.
- **URLhaus** — https://auth.abuse.ch: the user signs in (GitHub, Google, LinkedIn or X), copies the Auth-Key from the profile.
- **VirusTotal** — https://www.virustotal.com: the user signs up; the profile menu → «API key». Non-commercial use only.
