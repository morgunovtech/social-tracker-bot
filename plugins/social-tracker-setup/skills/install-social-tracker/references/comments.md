# 🛡 Check for dangerous ones — paid

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/comments.en.md (Russian: comments.md).

Say first: every comment is a paid Claude API request on the user's own key — about $0.01 per comment on Opus 5.5 (~$9/month at 30 comments a day). **You never enter card details or buy credits** — the user does that on console.anthropic.com.

1. https://console.anthropic.com — the user signs in. Recommend «Workspaces» → «Create Workspace» («SocialTracker») with a monthly spend limit (the user sets the amount).
2. «API Keys» → «Create Key» in that workspace. The key starts with `sk-ant-` and is shown once.
3. In the bot: «⚙️ Настройки» → «🔌 Подключения» → «💬 Комментарии» → «🔑 Прислать ключ Claude» (EN «⚙️ Settings» → «🔌 Connections» → «💬 Comments» → «🔑 Send the Claude key»). Prefer that the user pastes it; the bot deletes the message and checks the key for free.
4. Telegram: add the bot to the channel's discussion group as an admin with «Delete messages» and «Ban users».
5. On the same screen pick the daily limit: 100 · 300 · 1000 · no limit.
6. Optional, only the user decides: deleting clear danger at once, without asking and without a card. «🧒 от 90%» / «🧒 от 85%» / «🧒 от 80%» (EN «🧒 from 90%» / «🧒 from 85%» / «🧒 from 80%») — danger to children; «💸 от 80%» («💸 from 80%») — fraud in an author's first message. The deleted ones are on «🧹 Удалил сам» («🧹 Deleted by me»), with a ban button each. The default is «🧒 не удалять» («🧒 don't delete») and «💸 не удалять» («💸 don't delete»).
