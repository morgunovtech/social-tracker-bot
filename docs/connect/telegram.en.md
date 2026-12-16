# 📣 Telegram channel

🇷🇺 [По-русски](telegram.md) · [All connections](../SETUP.en.md#the-other-connections)

The simplest connection: the bot becomes an admin of your channel and sees the rest by itself — the subscriber count, who joined and left and through which link, every post and its reactions — and every half hour it compares the title, description, avatar and the list of admins. A stranger among the admins or a stranger's link in the description is a sign of a hijack; the bot tells you with a sound, even at night.

## How long it takes and what you need

Two minutes. You need a channel where you are the owner or an admin who can add admins.

## Steps

1. Open the channel → its name at the top → «Edit» (the pencil) → «Administrators» → «Add Admin». In Telegram Web it is a round button with a person and a plus at the bottom right, with no label.
2. Find your bot by its @username and add it. It needs no special rights — the bot only reads. You can untick the extra rights; if a switch won't turn off, leave it.
3. The bot writes at once that it was made an admin of the channel and offers the button «✅ Connect the channel» — press it. A private channel connects this way too.
   If there is no such message — say, the bot was added to the channel before the first `/start`: in the bot, ⚙️ → 🔌 Connections → «➖ Telegram», and send the channel's @username or a `t.me/…` link. A private channel has neither — forward the bot any post from the channel. An invite link `t.me/+…` won't do: the bot can't tell from it which channel it is.
4. The bot reads the subscriber count at once and says the channel is connected. The channel's report is the «📣 Channel» screen on the home screen.

## What the bot reads and where it goes

Everything comes through the Telegram Bot API, and only what Telegram shows any admin bot: the subscriber count, the title, description, avatar, the list of admins; joins and leaves — with the name and the invite link; posts and their reaction counts. Views, forwards and citations are not in the Bot API — they stay in Telegram's own statistics. None of it leaves your server. Joins and leaves with names are kept for 90 days.

Once a week the bot also opens the links in the profile's description — one request per hop, sending nothing of yours (the «Profile links» check, switched off in ⚙️ Settings → 🩺 Checks).

## How to switch it off and remove it

⚙️ → 🔌 Connections → «✅ Telegram» → send «-». Then remove the bot from the channel's admins. To stop recording joins and posts without disconnecting the channel: ⚙️ Settings → 🩺 Checks → «Life of the channel».
