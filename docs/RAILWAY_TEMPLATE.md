<!-- The listing of the Railway template social-tracker-bot (railway.com/deploy/social-tracker-bot).
     Railway keeps its own copy: after editing this file, paste the part below
     the line into Workspace → Templates → SocialTracker → Marketplace →
     Overview. Category: Bots. Icon: docs/images/template-icon.png
     (the listing); the service icon inside the template is
     docs/images/template-icon-transparent.svg. Railway links both by their
     raw.githubusercontent.com address on main, so they follow a merge.
     Description (25–75 characters):
     Run your social media without getting stuck in it: free, self-hosted
     The service has one variable, BOT_TOKEN, and a volume at /app/data. The
     variable's description:
     The token from @BotFather: digits, a colon and about 35 letters (123456789:AAH…). The only field you fill in — the networks are connected in the chat.
     DB_PATH is not a variable: the default, data/followers.db under WORKDIR
     /app, is already the volume. -->

---

# Deploy and Host SocialTracker on Railway

SocialTracker is a free, self-hosted Telegram bot for people who want to run their social media without getting stuck in it. It takes over what isn't the content but needs regular attention: your audience on Telegram, YouTube, Instagram, LinkedIn and GitHub in one report, signs of a hijack, your security emails and your address in data breaches, the links in your profiles and any link you send it to check, risky comments in your channel's discussion, and how people and AI assistants find you. It never writes or publishes anything, and it stays quiet while things are fine.

It is a personal tool, shared as is: free and open source (MIT), and its author uses it every day. It is not a supported service — you set it up yourself, and the repository has a step-by-step guide for that. If enough people need it, a hosted version with nothing to install may follow.

## About Hosting SocialTracker

The template deploys one service built from the open-source repository, with a volume at `/app/data` for its SQLite database. You fill in one field: the bot token from @BotFather. Then you send the bot `/start` in Telegram — the first person to do so becomes its owner, and the bot answers nobody else. Every network is optional and is connected in the chat with buttons: the bot checks each value and starts collecting without a restart. The bot speaks English or Russian and picks the language from your Telegram at the first `/start`. It needs no public domain.

Three parts need more than the token: the comment check uses your own Claude API key, billed by Anthropic for every comment it checks; the weekly email breach check needs a paid Have I Been Pwned key (from $4.39 a month); and the security-email alerts need a separate setup described in the guide. The link check works with no key at all, and asks Google's, Yandex's, URLhaus's and VirusTotal's databases with free ones.

What it costs: the bot is free; only the hosting costs money, and where it runs is your choice. On your own server it runs for free from the Docker image below; Railway is simply the easiest to launch. Railway's trial gives $5 for 30 days without a card — the full trial needs a GitHub account Railway can verify, and in the limited one the bot can't keep its connection to Telegram (the [setup guide](https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/SETUP.en.md) says what to do). After the trial the Hobby plan is $5 a month with $5 of usage included and needs a payment card.

## Common Use Cases

- One daily collection and one short weekly report — on schedule, or on a button whenever you like — of everything the bot saw: who wrote and who waits for your answer, followers on Telegram, YouTube, Instagram, LinkedIn and GitHub, the channel, security, reputation, on a 30-day chart
- An alert within half an hour when a profile is renamed, gets a new admin or a strange link — the first signs of a hijacked account
- The life of your Telegram channel: who joined and left, through which invite link, every post and its reactions
- Reputation in the weekly report: how often your name was searched for, and how often AI assistants opened your pages
- A weekly check that the links in your profile descriptions still open — a broken booking link, say
- Send or forward a link to learn if it is safe to open: checked by its address and in phishing databases, never opened
- An alert when your email address turns up in a data breach, by Have I Been Pwned
- A card on a comment that can get your channel's discussion group blocked, with delete and ban buttons; nothing is deleted without your tap, except danger to children and newcomers' fraud if you switched that on
- One reminder a day of the comments you have neither answered nor reacted to for more than 8 hours — in your channel, on YouTube, on Instagram and in your GitHub repositories — and, with the Claude key, reply drafts in your voice; the bot never posts them
- One tip on connecting a network — turn on 2FA and keep the backup codes — and a weekly backup of the database sent to your chat without secrets

## Dependencies for SocialTracker Hosting

- A Telegram bot token from [@BotFather](https://t.me/BotFather) — the only field you fill in
- A Railway volume at `/app/data` (already in the template) — without it the history is lost on every deploy

### Deployment Dependencies

- Source code, the setup guide, changelog, privacy and security notes: [github.com/morgunovtech/social-tracker-bot](https://github.com/morgunovtech/social-tracker-bot)
- Optional, connected later from the chat or explained in the [setup guide](https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/SETUP.en.md): a YouTube Data API key, an Instagram token of your own Meta app, the LinkedIn count typed in by hand, a GitHub login (no key), a Claude API key for the comment check (paid), a Have I Been Pwned key for the weekly breach check (paid), free keys of Google Safe Browsing, Yandex Safe Browsing, URLhaus and VirusTotal for the link check
- Prefer your own server? The same bot runs from a published Docker image: `ghcr.io/morgunovtech/social-tracker-bot`

### Implementation Details

Updates: the project doesn't move to a new version by itself. Open the service → Settings → Source → Upstream Repo → «Check for updates», then «Update» — the bot redeploys; the version that runs is the last line of ⚙️ Settings. Removing it: delete the Railway project (the volume goes with it) and the bot at @BotFather.

## Why Deploy SocialTracker on Railway?

<!-- Recommended: Keep this section as shown below -->
Railway is a singular platform to deploy your infrastructure stack. Railway will host your infrastructure so you don't have to deal with configuration, while allowing you to vertically and horizontally scale it.

By deploying SocialTracker on Railway, you are one step closer to supporting a complete full-stack application with minimal burden. Host your servers, databases, AI agents, and more on Railway.
<!-- End recommended section -->
