# Setup

🇷🇺 [По-русски](SETUP.md) · [README](../README.md) · [Why](WHY.en.md) · [Every feature](FEATURES.en.md)

By the end of this page you will have a bot of your own in Telegram: it counts your followers, watches your channel for signs of a hijack, and sends you a report on the days you choose. About 15 minutes in the browser and in Telegram — no terminal, no code. Only the six steps are required; the rest can wait until you want it, or forever.

**The path:** 1. A bot in Telegram → 2. A GitHub account → 3. Railway → 4. The first `/start` → 5. The first network → 6. The first report.

Each step says what to do, what you should see, and what to do if you see something else. If you'd rather not do it alone, go through it with Claude: [Help from Claude](#help-from-claude).

## Before you start

**You need:**

- Telegram — on your phone or computer.
- A browser. A phone works, but a computer is easier: the token is simpler to copy and Railway's pages easier to read.
- An email address — for GitHub and Railway.
- After 30 days, a payment card for Railway ([details below](#what-it-costs)). On your own server no card is needed.

**You don't need:** a terminal, Docker, a server of your own, programming, or any knowledge of APIs.

**What this is.** A personal tool, shared as is: free and open source (MIT), and I use it every day. It is not a service: there is no support with a guaranteed answer. If you get stuck — [If something went wrong](#if-something-went-wrong), [Claude](#help-from-claude), or a question in [Issues](https://github.com/morgunovtech/social-tracker-bot/issues) (needs a GitHub account) — I read them, but can't promise when I'll answer. If enough people need the bot, I'll build a hosted version with nothing to install.

**Where your data goes.** The bot runs on your hosting and talks to Telegram. Other services get something only once you connect them yourself: each connection's page has a section «What the bot reads and where it goes». Two requests go out with nothing connected: rdap.org gets the domain of a link you send to check, for the site's age, and once a week each site your profile descriptions link to gets one request. The full table is in [FEATURES.en.md](FEATURES.en.md#privacy).

## What it costs

The bot itself is free, and there is no paid version. What costs money is hosting — the place where the bot runs around the clock — and you choose it:

- **Your own computer or server with Docker** — free on a machine you already have (a rented server costs what its provider charges). It takes a terminal: [Your own server](#your-own-server).
- **Railway** — the easiest to launch: everything in the browser, no terminal, and this guide follows it. The first 30 days are free: $5 of credit, no card needed. After that the Hobby plan: **$5 a month**, with $5 of usage included — enough for the bot.

Optional, on your own bill:

- **The AI comment check** (optional) — on your own Claude API key, billed by Anthropic: about $0.01 per comment. You set a daily limit, and the bot shows what the week cost.
- **The weekly email breach check** (optional) — a Have I Been Pwned API key, from $4.39 a month. HIBP's emails about new breaches the bot reads for free.
- **Everything else** — YouTube, Instagram, LinkedIn, GitHub, the watchdog, security emails, the reputation report, the link check — is free: it needs only free keys and accounts.

**Railway's terms** were checked against [its docs](https://docs.railway.com/reference/pricing/free-trial) on 30 Nov 2026 — check they haven't changed before you start:

- The trial lasts 30 days or until the $5 is spent, whichever comes first. It needs no card.
- When it ends, the bot **stops**, and nobody tells you in Telegram — except the ⏱ Watchdog, if you connected it. To keep the bot running, move to Hobby. Otherwise Railway deletes the volume with the bot's history 30 days after the trial ends. The free plan ($1 a month) may not be enough for a bot that runs all day.
- Hobby is paid by card only, and not a prepaid one. The card must work for payments abroad: cards of Russian banks usually don't. Railway may add your country's tax to the price.
- Railway publishes no list of countries where it is unavailable: in some, the site itself, the payment or GitHub may not work. If it doesn't work out, the free way is [your own server](#your-own-server).

**If you choose Railway, part of what you pay reaches me.** The Railway link in step 3 carries my referral code: under [Railway's affiliate program](https://railway.com/affiliate-program) I get 15% of what your account pays Railway in its first 12 months. As the template's author I also get a share of its usage from Railway ([template kickbacks](https://docs.railway.com/templates/kickbacks)), whichever link you use. Your price is the same either way. The template without the referral code: <https://railway.com/deploy/social-tracker-bot>. On [your own server](#your-own-server) nothing reaches me.

## Step 1. A bot in Telegram

Every Telegram bot has a token — a key that lets a program speak as that bot. You will paste it into Railway in step 3.

1. Open [@BotFather](https://t.me/BotFather) — Telegram's official bot for making bots, with a blue check mark — and press «Start».
2. Send `/newbot`.
3. Send the bot's name — what it is called in the chat, for example «My tracker».
4. Send a username — Latin letters ending in `bot`, for example `my_tracker_bot`.
5. Copy the token from the answer. In the Telegram app, tapping it copies it.

**You should see:** BotFather's answer starts with «Done! Congratulations on your new bot». It has the bot's link `t.me/<username>` and the token: digits, a colon and about 35 Latin letters and digits, like `123456789:AAH…`.

<p align="center"><img src="images/botfather-token.png" width="420" alt="The chat with BotFather: the bot's name, its username and the answer «Done! Congratulations on your new bot» with the bot's link and the token"></p>

The token in the picture is blurred, and that test bot was deleted long ago.

**If you see something else:**

- BotFather says the username is taken (`already taken`) or not valid (`invalid`) — send another one: Latin letters, digits and `_`, ending in `bot`.
- BotFather doesn't answer — check it is @BotFather with the blue check mark, not a lookalike.

The token is the key to the bot: don't show it to anyone. If someone else got it: at @BotFather, `/mybots` → your bot → **API Token** → **Revoke current token**, and paste the new token into Railway (the service → **Variables** → `BOT_TOKEN`).

## Step 2. A GitHub account: why Railway wants one

GitHub is the site that holds this bot's code. You won't write code or need to learn GitHub: the account is only for signing in to Railway. Reading this guide doesn't need one.

**Why.** Railway gives new accounts one of two trials. In the full one a service can reach the internet freely. In the limited one outbound connections are restricted — and the bot needs them all the time: it keeps talking to Telegram's servers. Railway decides which trial to give by the GitHub account you link: it looks at the account's age and activity. Without GitHub, Railway can't verify you, and the trial is limited.

**A brand-new GitHub account may not pass** that check, and Railway doesn't answer requests to verify. If your trial turns out limited (step 3 says how to tell), there are three ways out: move to Hobby at once ($5 a month, no limits), verify later at [railway.com/verify](https://railway.com/verify), or run the bot on [your own server](#your-own-server).

Already have a GitHub account? Go to step 3. If not, create one:

1. Open [github.com/signup](https://github.com/signup).
2. Enter your email, a password and a username in Latin letters. GitHub may ask you to solve a puzzle — a check that you are a person.
3. GitHub emails you a code — enter it.

**You should see:** you are signed in to GitHub, with your avatar at the top right.

**If you see something else:** no email with the code — check Spam and wait a couple of minutes; GitHub can send the code again.

## Step 3. Railway

Railway is the hosting: a computer on the internet where the bot runs around the clock, even when yours is off. The template is set up already; you fill in one field — the token.

1. Open the template: **[railway.com/deploy/social-tracker-bot](https://railway.com/deploy/social-tracker-bot?referralCode=7hTMqE)**. The link carries my referral code ([what that means](#what-it-costs)); without the code: <https://railway.com/deploy/social-tracker-bot>.
2. Press **Deploy Now** (in a narrow window and on a phone the button reads **Deploy SocialTracker**). Railway asks you to sign in — choose **GitHub** (step 2) and, if GitHub asks, let Railway access the account.
3. On the `social-tracker-bot` service, press **Configure** — until then the **Deploy** button stays grey, and the service says «1 variable value needed». The form has one field, `BOT_TOKEN`: paste the token from step 1 and press **Save Config**.

   ![Railway's Configure form: the repository, the /app/data volume and the only field, BOT_TOKEN, with the Save Config and Deploy buttons below](images/railway-configure.png)

4. Press **Deploy**. Railway creates the project; in a minute or two the service shows **Online**.
5. Check the log: click the service → the **Deployments** tab → **View Logs**.

**You should see:** the log has a line `Bot ready` — the bot is running.

**If you see something else:**

- `Telegram refused BOT_TOKEN` or `BOT_TOKEN is not a bot token` — the token was copied in part or with an extra space. Copy it again from @BotFather (`/mybots` → the bot → **API Token**) and replace it: the service → **Variables** → `BOT_TOKEN`. Railway restarts the bot by itself.
- After `Bot starting...`, a red error with `NetworkError`, `TimedOut` or `ConnectError` — the bot couldn't reach Telegram. Most often that is the limited trial (step 2): move to Hobby or verify at [railway.com/verify](https://railway.com/verify).
- The buttons are named differently or there is more than one field — Railway may have changed its interface. Look for the deploy button (Deploy) and the `BOT_TOKEN` field: no other field needs filling in.

## Step 4. The first /start

1. Open your bot — by the link `t.me/<username>` from BotFather's answer.
2. Press «Start».

**You should see:** the bot answers «✅ This bot is yours now: it answers only you.» and a greeting; if your Telegram isn't in Russian, a note that it speaks English, with a «🗣 Language» button; then a message that opens 🔌 Connections. The ☰ menu left of the input field has «🏠 Home» and «📖 How I work».

Do this right after step 3: the first person to press `/start` becomes the owner, and the bot answers nobody else.

The bot takes its language from your Telegram: Russian stays Russian (so do Uzbek, Kazakh, Kyrgyz, Tajik and Belarusian — then the time zone is set by the country too), any other becomes English. To change it: ⚙️ Settings → «🗣 Language».

**If you see something else:**

- The bot says «This is a personal bot» — someone pressed `/start` before you. Get your id from [@userinfobot](https://t.me/userinfobot), then on Railway: the service → **Variables** → **New Variable**, name `ADMIN_CHAT_ID`, value — your id. Railway restarts the bot, and it answers only you. Pick the language in ⚙️ Settings then.
- The bot is silent — open the Railway log (step 3, item 5): what to do when there is no `Bot ready` is said there.

## Step 5. The first network

One network is enough for the first report. The easiest is a Telegram channel: two minutes, nothing to copy.

1. Open your channel → its name at the top → «Edit» (the pencil) → «Administrators» → «Add Admin».
2. Find your bot by its username and add it. It needs no special rights: the bot only reads.
3. The bot writes that you made it an admin and offers the button «✅ Connect the channel» — press it.

<p align="center"><img src="images/connect-channel.png" width="420" alt="The bot's message: «You made me an admin of the channel «My channel». Connect it?» and the button «✅ Connect the channel»"></p>

**You should see:** the bot answers «✅ The Telegram channel «Name» is connected: 1 234 now.» — with your subscriber count. The network is connected.

**If you see something else:** no message with the button — in the bot, ⚙️ → 🔌 Connections → «➖ Telegram», and send the channel's @username or a `t.me/…` link; a private channel has neither — forward the bot any post from the channel. In detail, and where these buttons are in Telegram Web: [connect/telegram.en.md](connect/telegram.en.md).

No channel of your own? Start with what you have: LinkedIn — a minute, the number by hand ([connect/linkedin.en.md](connect/linkedin.en.md)); YouTube — 5 minutes and a free Google key ([connect/youtube.en.md](connect/youtube.en.md)); GitHub — a minute, no key ([connect/github.en.md](connect/github.en.md)).

Right after the first network the bot offers the ⏱ Watchdog: it tells you if the bot stops — say, when Railway's trial ends. Two minutes and free, but it can wait: [connect/watchdog.en.md](connect/watchdog.en.md).

## Step 6. The first report

1. Open «🏠 Home» in the ☰ menu, left of the input field.
2. In the «Left to set up» block, press «🌍 Choose the time zone» and pick yours — so the report comes in your morning.

**You should see:** on the home screen — your network's line with the follower count, «✅ Everything is fine» and ⏭ the time of the next report. That is your first statistics: the bot works and the network is connected. From now on it collects the data every day by itself and sends the report on the days you choose — Saturday at 08:00 by default.

<p align="center"><img src="images/first-home.png" width="300" alt="A new bot's home screen with one network: «Social networks · 2 followers», «✅ Everything is fine», «Telegram — 2», when the data was last collected, the time of the next report, and the buttons"></p>

This is the home screen on the first day with one network — a test channel with two subscribers. As you add networks, each gets a line of its own, and anything that needs you shows on top, above the «✅».

**What to expect:**

- On the first day — just the number. The day's change appears from the second day, the 30-day chart from the second day too, the week against the last one after a week.
- A report more often than once a week: ⚙️ Settings → 🔔 When to write → «📅 Report days» → «Every day». The time is there too, «🕗 Report time».
- To refresh right now — «🔄 Refresh» on the home screen.
- While all is well, the bot is silent. That is how it should be: it writes by itself when something breaks, and once more when it is fixed.

**If you see something else:** the home screen says there is no data yet — press «🔄 Refresh»; there is no line for your network — go back to step 5.

Done. Everything below is optional.

## The other connections

Connect what you need, when you feel like it: each is a button in ⚙️ → 🔌 Connections, the security emails, breaches and link check in 🛡 Security; each has a step-by-step page, and each page says what the bot reads and where it goes.

| What (step-by-step page) | How long |
|---|---|
| [⏱ Watchdog](connect/watchdog.en.md) | 2 minutes, free; I'd do it first |
| [▶️ YouTube](connect/youtube.en.md) | 5 minutes, a free Google key |
| [📸 Instagram](connect/instagram.en.md) | about 15 minutes in Meta's dashboard |
| [💼 LinkedIn](connect/linkedin.en.md) | a minute: the number by hand |
| [🐙 GitHub](connect/github.en.md) | a minute, no key: followers, stars, forks |
| [✉️ Security emails](connect/mail.en.md) | about 15 minutes, a separate mailbox |
| [🛡 Check for dangerous ones](connect/comments.en.md) | 5 minutes, a paid Claude key |
| [💬 Comments](connect/replies.en.md) | works at once for the connected networks; reply drafts with a Claude key |
| [📥 Inbox](connect/inbox.en.md) | 5 minutes: a second bot at @BotFather; mail through the security-email worker |
| [🔎 Reputation report](connect/reputation.en.md) | only for site owners |
| [🔗 Link check](connect/linkcheck.en.md) | works at once; databases — 5–10 minutes per free key |
| [🔓 Email breaches](connect/leaks.en.md) | 5 minutes, free, through security emails; weekly — with a paid HIBP key |

Good to know beforehand:

- **LinkedIn** offers no official way to read a personal profile's follower count. So by default you type the number in yourself, once a week or whenever it suits you. Automatic collection with a cookie is possible, but LinkedIn's User Agreement prohibits automated access: the account may be restricted — that is at your own risk.
- **Instagram** is the longest connection: it needs an app in Meta's dashboard. Meta's token can expire; the bot warns you a week ahead but cannot renew it by itself.
- **Comments** go to the Claude API for the check — the text, the picture and the text of the post or message it answers, without the authors' names or ids. The bot deletes nothing by itself, it only sends a card with buttons; deleting danger to children and newcomers' fraud at once is yours to switch on.
- **Networks change their APIs.** If a connection stops working, the bot tells you — but only a new version of the bot can fix it, and I can't promise when one comes out.

## If something went wrong

- **The bot says «This is a personal bot».** Someone pressed `/start` before you — see step 4.
- **The bot is silent.** Railway → the service → **Deployments** → **View Logs** — see step 3.
- **The bot stopped answering after a month.** Most likely Railway's trial ended: open Railway → **Usage** and move to Hobby. To hear about such a stop at once, connect the ⏱ Watchdog.
- **Railway doesn't open, refuses the card or says it is unavailable in your country.** The bot can't get around that: the free way is [your own server](#your-own-server).
- **The bot hasn't sent anything for a long time.** That is by design: while all is well, it doesn't write. To see that it is alive — «🏠 Home»: it shows the time of the last collection.
- **Nothing helped.** Go through the steps with [Claude](#help-from-claude) or describe the problem in [Issues](https://github.com/morgunovtech/social-tracker-bot/issues) — without tokens or keys. An answer is not guaranteed.

## Updates and removal

- **Updates.** The project doesn't move to a new version by itself. On Railway: the service → **Settings** → **Source** → **Upstream Repo** → **Check for updates**; when it says «New version of the upstream repo available!» — **Update** → **Yes**. The bot does not write about an update: the version that runs is the last line of ⚙️ Settings. The history stays.
- **Backup.** ⚙️ Settings → «📦 Backup now» sends the database file to the chat — without keys or tokens. The bot does not send it by itself: press it now and then, or let [a server of yours take the copy every night](FEATURES.en.md#railway). To bring the history back: `/restore`.
- **How to remove it.** Delete the project on Railway (the project's settings → delete; the database goes with it) and the bot at @BotFather with `/deletebot`. Delete the keys you made for the connections where you made them — each `connect/` page says how.

## Help from Claude

If you'd rather not go through the steps alone, Claude can: the «install-social-tracker» skill walks you through the setup right in the browser (Claude in Chrome or Cowork's built-in browser) — it says what to press and checks what happened. Signing in, paying, cards and passwords stay with you. Claude Code, Claude in Chrome and skills may need a paid Claude plan — check [claude.com/pricing](https://claude.com/pricing).

**Claude Code** — two commands in a session, then ask «set up SocialTracker»:

```text
/plugin marketplace add morgunovtech/social-tracker-bot
/plugin install social-tracker-setup@social-tracker-bot
```

**claude.ai and Cowork** — download `install-social-tracker.zip` from the [latest release](https://github.com/morgunovtech/social-tracker-bot/releases/latest), then Customize → Skills → «+» → «Create skill» → «Upload a skill» and pick the archive. Skills need code execution on: Settings → Capabilities → «Code execution and file creation». The menu path follows Claude's help as of 27 Nov 2026: if it has moved, look for uploading a skill under Skills.

## Your own server

For those at home with a terminal and Docker: the bot runs for free on any computer or VPS that stays on. One command asks for the token, writes `.env` and `docker-compose.yml` into `~/social-tracker-bot` and starts the bot; run it again to update:

```bash
curl -fsSL https://raw.githubusercontent.com/morgunovtech/social-tracker-bot/main/scripts/install.sh | sh
```

Read the script before you run it: [scripts/install.sh](../scripts/install.sh). By hand with `docker compose`, the variables and building your own image — in [FEATURES.en.md](FEATURES.en.md#docker-compose). The rest is the same: steps 4–6.
