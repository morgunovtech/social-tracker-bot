# 🛡 Check for dangerous ones

🇷🇺 [По-русски](comments.md) · [All connections](../SETUP.en.md#the-other-connections)

Telegram blocks a whole discussion group for drug sales, pornography, sexualization of minors, extremism and fraud in its comments. The bot looks at every new comment with a Claude model and sends you a card for such content with the buttons 🗑 delete, 🔨 delete and ban, ✅ all fine. The card comes two minutes after the comment: if another bot of the group has deleted it by then, you hear nothing. **It never deletes or bans anything by itself** — only when you tap; deleting two kinds of clear danger at once can be [switched on](#clear-danger-delete-at-once).

## What it costs and what you need

It is paid: every comment is a request to Claude on your key, and Anthropic bills you. About $0.01 per comment on the default model (Opus 5.5, at the prices of 27 Nov 2026): roughly $9 a month at 30 comments a day and up to $90 at 300. The bot shows the exact sum for the week on the «🛡 Check for dangerous ones» screen.

You need an account at [console.anthropic.com](https://console.anthropic.com) with a card for API billing, and a Telegram channel with a discussion group already connected to the bot (⚙️ → 🔌 Connections → «➖ Telegram»).

## Steps

1. **A Workspace of its own with a limit** (recommended). At console.anthropic.com → «Workspaces» → «Create Workspace», name it, for example, «SocialTracker». In its settings set a monthly spend limit — then a spam wave cannot become a big bill.
2. **The key.** «API Keys» → «Create Key», pick that workspace, copy the key — it starts with `sk-ant-`.
3. **In the bot:** ⚙️ → 🔌 Connections → 💬 Comments → «🔑 Send the Claude key» and send the key in one message. The bot deletes the message at once and checks the key with a free request: it says if the key was not accepted, has no access, or cannot use the model.
4. **Rights in the group.** Add the bot to the channel's discussion group as an admin with the rights «Delete messages» and «Ban users» — otherwise 🗑 and 🔨 won't work.
5. **The daily limit** is on the same screen: 100, 300 (the default), 1000 or no limit. When it is reached, the bot says so once and leaves the rest of the day's comments (UTC) unchecked.

When the model takes a comment for an ordinary one but is less than 70 % sure, the bot does not stay silent: it sends a quiet card, «🟠 Comments: not sure, have a look yourself», with the same buttons.

One more quiet card is «🟠 Comments: looks like an advertising account»: the author's name is an advertisement («I'll promote your channel») and the comment is a stock phrase («Cool, thanks!»). The bot checks the name itself and does not send it to Claude. Tap «✅ All fine», and there will be no more such cards about that author.

Comments of the group's admins and your own are never checked.

🔨 deletes this comment and bans its author from the group. The bot does not delete their other messages: only the Telegram app can delete everything one member wrote at once.

## Clear danger: delete at once

By default such a comment is a card too. On «🛡 Check for dangerous ones» you can switch on deleting it at once, without asking:

- **🧒 danger to children** — sexualization of minors, recruiting or luring teenagers. Pick «🧒 from 90%», «🧒 from 85%» or «🧒 from 80%»: that sure the model has to be. Whoever wrote it, except the group's admins. Under a channel's name it is not deleted: Telegram does not say whether an admin is behind it, so the card comes at once.
- **💸 fraud** — «💸 from 80%», and only in the author's first message in the group: a regular's comment stays a card, and so does one under a channel's name. It starts once the bot has noted for 30 days who writes in the group: before that a regular looks like a newcomer. Somebody who used to write as their channel and now writes as themselves is a new author to the bot. If for more than a day the check was off or the bot was not an admin of the group, the 30 days start anew. The screen shows the date.

There is no card about such a deletion. It is counted in the weekly summary and listed with its text on «💬 Comments» → «🧹 Deleted by me», where each has two buttons: ❌ a mistake and 🔨 ban. The bot never bans by itself. A deleted message cannot be restored, so at 80 % more may be removed by mistake. When the model declined to judge a message, the bot leaves it to you. A deletion Telegram refused is told at once.

Before deleting, the bot asks Telegram who the group's admins are now. When the author is one of them, or Telegram does not answer, it deletes nothing and sends the card, which says why. When a restart cuts a removal off halfway, the card comes within some ten minutes and says that the bot does not know whether the comment is gone; it does not try to delete it a second time. When Telegram does not take the card, the bot sends it again every few minutes until it does.

## Next to another antispam bot

Two minutes after a flagged comment the bot asks Telegram whether it is still there, with a request that cannot change anything in it. Gone — no card. Still there, or Telegram did not say — the card. The same screen, «🧹 Deleted by me», counts for the last 30 days what was gone before the bot: the dangerous ones, and those the model called fine. Telegram does not say who deleted a comment, so the author's own deletion counts there too. A month of these numbers shows whether the group still needs the other bot.

The bot cannot report to Telegram: bots have no such function. The card has what an email to stopCA@telegram.org needs: the author's id, the link to the message and, for a sticker, its set.

## What the bot sends and where

Every new comment in the discussion group goes to the Claude API (`api.anthropic.com`): the text, the picture or a video / sticker thumbnail, the group's title, whether it is the author's first message and whether it is a forward, and the text of the post or message the comment answers (the first 600 characters, @mentions in it replaced with `@…`). The authors' names, @usernames and ids are not sent. To know a first message, the bot keeps the ids of those who wrote in the group in its own database, without names or texts, until a year after their last comment. At most three comments at a time and no more than the daily limit. Anthropic's API data retention applies to what is sent. The key is kept in the bot's database and never reaches the backup or the log.

## How to switch it off and remove it

Switch the check off in ⚙️ Settings → 🩺 Checks. To remove the key from the bot: «✏️ Claude key» → send «-». Revoke the key itself at console.anthropic.com → «API Keys»; the workspace can be archived.
