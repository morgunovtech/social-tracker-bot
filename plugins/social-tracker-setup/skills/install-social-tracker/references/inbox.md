# 📥 Inbox — a bot for the user's sites

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/inbox.en.md (Russian: inbox.md). About 5 minutes for the bot, free. Only for someone who has a site with a «write to me» link: people write to a second bot, the user answers from the SocialTracker chat.

Say first: this is a **second** bot with its own token — anyone can write to it, and it can only take their text and pass on the user's answers. With a Claude key each message is sorted by a paid request (text and link label only; at most 100 a day); without a key everything comes at once, unsorted.

1. https://web.telegram.org → @BotFather → `/newbot` → a name people will see → an address ending in `bot`, as in [botfather.md](botfather.md). A new token — never SocialTracker's own: the bot refuses it.
2. In SocialTracker: «⚙️ Настройки» → «📥 Входящие» → «🔑 Подключить бота» (EN «⚙️ Settings» → «📥 Inbox» → «🔑 Connect the bot») → the token in one message. Prefer that the user pastes it; the bot deletes the message, starts the second bot and says its address.
3. Check: the user writes to the new bot from their own account — a card comes in the SocialTracker chat, marked «(это ты — проверка)» / «(that's you — a test)». A reply to the card goes back to them from the new bot.
4. The link for the site is `https://t.me/<the new bot>`; a label after `?start=` shows on the card: `consulting` and `collaborate` ring at once, `foundyou`, `fingerprint`, `tofsdevops`, `socialtracker` name the project, `thanks` is the feedback page. The user puts the link on the site themselves — you don't edit their site.

Mail to a public address can come to the same list, through the mail worker of [mail.md](mail.md) (the advanced path: a second Email Routing address, the worker's `INBOX_TO` variable, a forwarding rule in the mailbox, `sh mail-worker/update.sh --deploy` in a terminal). This skill doesn't set it up: give the guide's «Steps: mail» section and stop.

To switch it off: «🔑 Сменить токен бота» / «🔑 Change the bot token» → «-»; then `/deletebot` at @BotFather.
