# 💬 Comments

🇷🇺 [По-русски](replies.md) · [All connections](../SETUP.en.md#the-other-connections)

The bot makes sure no comment goes without your answer or reaction: in your Telegram channel, on YouTube, on Instagram and in your GitHub repositories. Once a day, with the daily check, one 🟠 message names the comments that have crossed 8 hours without an answer since the last reminder, with a link to each — never a message per comment. The same list is on the «💬 Comments» screen on the home screen, along with reply drafts in your style. **The bot publishes nothing itself**: you answer.

## What counts as an answer

- **Telegram** — your reply to the comment or your reaction on it in the channel's discussion group. A reply or reaction as the channel, as an anonymous admin or by another admin of the group counts too. The bot must be an admin of the group: then Telegram sends it every message and every reaction. It is the same group as for [🛡 Check for dangerous ones](comments.en.md), but no Claude key is needed for this. Until a first message comes from the group, the Telegram line on the screen is ⏳, not ✅: the bot does not hear the group yet.
- **YouTube** — the channel's reply in the comment's thread. The YouTube API shows neither likes nor the creator's ♥ to an API key: if that was your answer, mark it with «✅ All answered» or answer in words.
- **Instagram** — your account's reply to the comment. The API shows no likes either. The comments under a deleted post leave the list by themselves after a day.
- **GitHub** — open issues and pull requests in your repositories that you did not write: your comment, review or reaction is the answer; a closed issue leaves the list by itself. Discussions only with `GITHUB_TOKEN` in `.env`: they have only GraphQL, which does not answer without a token. Bots (Dependabot and others) are not counted.

A comment leaves the list by itself once you have answered: Telegram at once, the others at the next read, once an hour.

## How to connect

The monitor turns on by itself for the networks already connected to the bot: a Telegram channel with a discussion group, YouTube with an API key, Instagram with a token, GitHub. To switch it off or on: ⚙️ Settings → «🩺 Checks» → «Unanswered comments». It counts new comments from its first run; the past ones come with a button, see below.

**Instagram.** The token needs the `instagram_manage_comments` permission. Without it, the «💬 Comments» screen says so. Then open the Meta app's configuration (step «1. Configure your app» in the [Instagram guide](instagram.en.md#steps)), add the permission, press «Generate token» and send the new token with «📸 Instagram» → «🔑 Send the token».

**YouTube** reads the comments with the same API key as the followers, out of the same quota — 10,000 units a day, a unit a request. An hour takes one request for the latest 100 threads, one for every 50 waiting threads not among them, the titles of new videos, and one more for each thread that has more replies than the API sends with it and no reply from the channel among those. Usually that is a few units an hour; a hundred such threads make about a hundred an hour, 2,400 a day.

**GitHub** — up to five searches an hour (search has a limit of its own) and up to 15 reaction requests, taking turns so that every waiting issue gets checked. Without a token GitHub gives 60 requests an hour, which is enough. With more than 500 waiting issues, answered ones leave the list only once fewer are waiting.

## The reminder and the screen

Once a day, at the hour of the daily check — one message with every comment that has crossed 8 hours since the last reminder (the first 10 with their text and link, the rest as a number). A comment is named once; the count of all that wait is on the home screen and in the weekly summary. One the check for dangerous ones flagged as dangerous or spam is never named, and one deleted or banned leaves the list. No new late ones — no message. Quiet hours, «🔕 Mute…» and the digest apply as to any 🟠.

The «💬 Comments» screen shows the waiting comments, oldest first — as many as fit in one message, then the «Next →» button — and where the bot reads each network from: what was read and when, no access or no token. The home screen has a line «Unanswered for over 8 h» while there are such comments.

«✅ All answered» clears the whole list at once — for instance, if you answered with likes. The bot asks for confirmation first; a comment that comes while you read the question stays on the list.

## Reply drafts

With a Claude key (the same as for [🛡 Check for dangerous ones](comments.en.md#steps)) the screen has a «✍️ Reply drafts» button: the bot writes drafts for the six oldest comments in one request. It writes in your voice: the request carries your earlier replies with the comments they answered (the last 40 at most; the bot collects them itself as you answer). A draft is in the comment's language, short, with no invented facts: where the answer needs something only you know, there is a note in square brackets. Spam gets no draft. Tap a draft to copy it; edit it and answer yourself.

It is paid: one request to Claude for six comments, on your key. The spend shows on the «🛡 Check for dangerous ones» screen together with the comment checks.

## Past comments

The «🔎 Collect past ones» button reads the whole history of YouTube, Instagram and GitHub (within quotas: up to 2,000 YouTube threads, 500 Instagram posts, 1,000 issues) and adds everything you did not answer to the screen. What it finds does not go into the daily reminder: you have already seen it. Your earlier replies found along the way become examples for the drafts.

The bot cannot see Telegram's history: the Bot API does not keep it. For it there is the script `scripts/unanswered_history.py`. It reads the discussion group with your own account and prints the comments without an answer or a reaction. The script sends and marks nothing and is not part of the bot. It needs Python 3.12 or later and a copy of the repository on your computer:

```bash
git clone https://github.com/morgunovtech/social-tracker-bot.git
cd social-tracker-bot
pip install telethon
export TELEGRAM_API_ID=…      # https://my.telegram.org → API development tools
export TELEGRAM_API_HASH=…
python scripts/unanswered_history.py @your_channel             # the last 90 days
python scripts/unanswered_history.py @your_channel --days 365
```

The first run asks for your phone and the code and keeps the session in `~/.social-tracker-history-user.session`. That is full access to your account: keep the file to yourself, and when you no longer need the script, delete the file and end the session in Telegram → Settings → Devices.

## What the bot keeps and where it sends it

While a comment waits, the queue stores its network, identifiers, author, text up to 1,000 characters, context, link and timestamps. After an answer, bulk dismissal or 90 days of waiting, the bot keeps a row ID, network, comment ID, status and closure time for deduplication. The mark expires 365 days after closure. Upgrading cleans previously closed rows too. The channel moderation log has separate retention rules.

The bot keeps up to 40 comment and reply pairs locally for drafts. Examples have no separate author field, although their text may contain names. They have no time limit. In «💬 Comments», choose «Delete reply examples» and confirm. The bot pauses collection until you choose «Resume saving examples». Waiting comments stay in the queue.

The pause is stored separately from the examples. If saving was paused on the server or in the backup, it stays paused after a restore.

New chat backups include waiting comments, marks and the pause preference. The bot excludes examples from these copies and skips them when restoring older backups. Previously sent files remain unchanged in the chat.

Only what reading needs goes out: requests to the YouTube API, the Instagram Graph API and the GitHub API with your keys. Drafts only on a press of «✍️ Reply drafts»: then the texts of up to six comments, their network, where they are and your earlier replies go to the Claude API (`api.anthropic.com`). The author's name, @username and id do not, and an @mention inside a text is replaced with `@…`.

## How to switch it off

⚙️ Settings → «🩺 Checks» → «Unanswered comments». New comments are no longer recorded and the reminder stops. Those already recorded stay on the screen; to clear them — «✅ All answered».
