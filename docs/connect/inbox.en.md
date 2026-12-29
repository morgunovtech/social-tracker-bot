# 📥 Inbox

🇷🇺 [По-русски](inbox.md) · [All connections](../SETUP.en.md#the-other-connections)

Everything people write to you from your sites — «found a bug», «I'd like to order», «thanks» — in one list in the bot's chat, not mixed with your personal messages. There are two ways in:

- **A bot for your sites** — a separate Telegram bot (say, `@yourname_bot`) that the «Write in Telegram» button on your site leads to. People write to it, you answer from the SocialTracker chat, and the answer reaches them from that bot.
- **Mail** — copies of people's mail to your address come as cards into the same list. You answer from your mail, as usual.

The bot does not see or read the personal messages of your Telegram account.

## What it looks like

Each message gets a card:

```
🐞 Bug · FoundYou · from /thanks
«photos won't load in FoundYou, iPhone, Safari»
Anna (@anna_k) · Telegram · 14:02

[✍️ Reply]  [💬 Draft]
[👤 Write directly]  [✅ Done]  [🚫 Spam]
```

- **✍️ Reply** — the bot asks for the text; a reply to that request, or simply a reply to the card, goes to the person, and the card is marked «✅ Answered».
- **💬 Draft** — a draft answer in your voice (needs a Claude key); edit it and send it as a reply to the draft.
- **👤 Write directly** — the person has a @username: opens a chat with them. If not — **🤝 Invite to DM**: the bot sends them «If it's easier, write to me directly: @yourusername» (your account needs a @username).
- **✅ Done** — no answer needed. **🚫 Spam** — after a confirmation closes the card, and whatever that person writes next the bot sets aside silently.

When the person writes again, the message comes as a reply to the same card (marked ↪️), not a new card. If you answered and they write again within days, the card opens again. Over 5 messages in 10 minutes from one person are kept but not posted one by one.

## When it comes

With a Claude key the bot sets a category and guesses the project:

| Category | When it comes |
|---|---|
| 🤝 Order / collaboration | at once, with sound |
| 🐞 Bug | at once, silently |
| ❓ Question, 🙏 Thanks | as a line in the daily «unanswered» message |
| 📨 Service mail, 🚫 Spam | never as a card: a count on the «📥 Inbox» screen, and mail also as a line in the daily message, once |

Everything that came by a link labelled `consulting` or `collaborate` (below) also comes at once and with sound. When Claude takes such a message for spam or service mail, the card still comes — silently, marked «looks like spam».

Claude can be wrong about mail too, so the bot names the mail it filed once in the daily message: address and subject, a line per sender, over the last 30 days. If one of them is a person, answer from your mailbox. Mail from anyone you marked «🚫 Spam» yourself is not named.

In quiet hours and under «🔕 Mute» cards wait and come when allowed.

Without a Claude key everything comes at once marked «📥 New» — silently, except for the `consulting` and `collaborate` labels; no drafts.

**How many requests.** Anyone can write to the bot for your sites, so the requests to Claude are bounded. A sender the bot filed as spam or service mail twice in a row is not asked about for the next day: what they send is filed with the rest, without a request (a message from a `consulting` or `collaborate` link is always looked at). A new conversation that starts past 5 messages in 10 minutes is not sent to Claude. And at most 100 messages a day (UTC) are sorted — `INBOX_DAILY_LIMIT` in the hosting settings, 0 = no limit. A message these two limits leave unsorted comes marked «📥 New», as without a key — none is lost — and the bot says once a day that the day's limit is used up.

**Reminder.** A message unanswered for over a day is one line in the same daily 🟠 message as the unanswered comments. Each once.

**The «📥 Inbox» screen** (on the home screen once the bot is connected, and in ⚙️ Settings): what waits for an answer — urgent first, a number brings the card — and how much went to spam and service mail over 30 days.

**If the bot for your sites stops working.** Every 5 minutes SocialTracker checks that it is there. Telegram refuses the token — a 🟠 message at once; no connection for over 10–15 minutes, or another program with the same token taking the messages — a message too. One message until it is fixed, and a ✅ when the bot works again; all that time the home screen and the «📥 Inbox» screen say so. Telegram keeps people's messages for a day. If you don't want these messages, switch off «Contact bot» in ⚙️ Settings → «🩺 Checks»: the check and the restarts go on.

## Steps: the bot for your sites

1. **Create the bot.** In Telegram open [@BotFather](https://t.me/BotFather) → `/newbot` → a name (people will see it, e.g. «Semyon Morgunov») → an address ending in `bot`. BotFather sends a token like `123456:AA…`. Don't use SocialTracker's own token — the bot refuses it.
2. **Optional:** in BotFather → `/setuserpic`, `/setdescription` — a photo and a line like «Write to me — I'll answer here».
3. **In SocialTracker:** ⚙️ Settings → 📥 Inbox → «🔑 Connect the bot», send the token in one message. The bot deletes the message at once, starts the second bot and tells you its address. The token is kept in the database and never reaches the backup or the log.
4. **Check:** write to your new bot from your own account — a card comes marked «(that's you — a test)».
5. **Links on your site:** `https://t.me/yourname_bot`. A label after `?start=` says where the person came from and shows on the card:
   - `consulting`, `collaborate` — orders: they come at once and with sound;
   - `foundyou`, `fingerprint`, `tofsdevops`, `socialtracker` — the project;
   - `thanks` — the general feedback page.

   For example: `https://t.me/yourname_bot?start=consulting`.

To switch it off — ⚙️ → 📥 Inbox → «🔑 Change the bot token» → send «-». To delete the bot for good — @BotFather → `/deletebot`.

## Steps: mail

You need a working [mail worker](mail.en.md#for-the-advanced-your-own-cloudflare-worker) — the same one the security emails use. People's mail comes even while the «Security emails» check is switched off in ⚙️ Settings → 🩺 Checks: the switch is only about the security alerts.

1. **A second address for the worker.** Cloudflare → your domain → Email → Email Routing → Routing rules → Create address, e.g. `inbox@your-domain` → Send to a Worker → the same worker.
2. **Tell the worker this address:** Cloudflare → Workers & Pages → `socialbot-mail` → Settings → Variables and Secrets → the variable `INBOX_TO` = this address. Mail to it becomes inbox messages, not security mail.
3. **Forwarding in your mail.** In the mailbox people write to, a rule: forward a copy of people's mail to this address. Don't forward newsletters and service notices — the bot would set them aside as service mail, but better not spend requests and lines of the daily message on them. Add the address your mail forwards from (the envelope sender) to the worker's `ALLOWED_SENDERS` if it isn't there; if mail doesn't arrive, `npx wrangler tail` shows the rejected sender.
4. **Update the worker:** `sh mail-worker/update.sh --deploy` (why not `wrangler deploy` — [mail-worker/README.md](../../mail-worker/README.md#updating-a-deployed-worker)).

The bot can't answer mail: the card has the person's address in `<code>` — a tap copies it — «💬 Draft» and «✅ Answered». The address is the mail's `Reply-To`, or the sender's when there is none.

## What the bot sends and where

- **Claude** (only with a key): the message text (the first 4,000 characters), the mail subject and the label — to set the category and the project — and on «💬 Draft», to write the draft. The name, @username, Telegram id and mail address are not sent. Anthropic's API data retention policy applies to what is sent; the spending is on the «💬 Comments» screen with the other requests.
- **Telegram**: your answer and the invitation to DM go to the person from the bot for your sites — only on your action. By itself the bot only says «got it» (at most once an hour), the greeting on `/start`, and «for now I can only take text» to photos and files. It downloads nothing.
- **In the bot's database**: who (a Telegram id or an address), @username and name, language, label, category, text. After 90 days without activity the text, name and subject are wiped, after a year the record is deleted. The database backup leaves the inbox out entirely; the copy the bot makes next to the database before an update holds it and is deleted after 30 days. When you answer from the bot, an excerpt of the message and your answer are kept as an example for drafts — together with those from comments; delete them on «💬 Comments» → «Delete reply examples».

## How to switch it off and remove it

- The bot for your sites: «-» instead of the token (above); if the token is set in the hosting settings (`INBOX_BOT_TOKEN`), delete the variable there and restart the bot. Then @BotFather → `/deletebot`.
- Mail: delete the forwarding rule in your mailbox, the address in Cloudflare Email Routing and the `INBOX_TO` variable.
- Remove the `t.me/…` links from your site yourself.
