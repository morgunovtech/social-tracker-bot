# 💭 Unanswered comments — free; drafts paid

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/replies.en.md (Russian: replies.md).

Nothing to connect: the monitor «Комментарии без ответа» / «Unanswered comments» turns on by itself for the networks already connected (a Telegram channel with a discussion group, YouTube with an API key, Instagram, GitHub). Once a day it sends one message with the comments the user has neither answered nor reacted to for more than 8 hours.

1. Telegram: the bot must be an admin of the channel's discussion group (the same step as the comment check; no Claude key needed for this).
2. Instagram: the token needs the `instagram_manage_comments` permission. If «💭 Без ответа» / «💭 Unanswered» says it is missing, the user adds it to the Meta app's configuration, generates a new token and sends it with «📸 Instagram» → «🔑 Прислать токен» / «🔑 Send the token».
3. GitHub discussions are read only with `GITHUB_TOKEN` in the Railway variables; issues and pull requests need nothing.
4. Optional: «✍️ Черновики ответов» / «✍️ Reply drafts» needs the Claude key of the comment check — one paid request for six comments. The bot never posts a draft.
5. The past: «🔎 Собрать прошлые» / «🔎 Collect past ones» reads YouTube, Instagram and GitHub. Telegram's past needs `scripts/unanswered_history.py` on the user's own laptop with their own Telegram account — **you never run it and never sign in for them**; point them to the guide.
6. To remove draft examples, choose «Удалить примеры ответов» / «Delete reply examples» and confirm. This also pauses saving examples until explicitly resumed. Previously sent backups stay in the chat.
