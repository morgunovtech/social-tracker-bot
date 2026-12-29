# SocialTracker

> Keep track of your audience, account security and comments in one Telegram bot, without opening every social network every day. It follows Telegram, YouTube, Instagram, LinkedIn and GitHub, points out signs of a hijack and your email in known breaches, checks comments and suspicious links, and stays quiet while all is well. Free and open source.

It takes over what isn't the content but needs regular attention. The posts stay yours: the bot never writes or publishes anything. Its principles are those of [TofsDevOps](https://github.com/morgunovtech/Tofs_DevOps_bot): free, self-hosted, open source, privacy first and attention last.

## 🇬🇧 Get started · 🇷🇺 Начать пользоваться

- 🇬🇧 **[Setup guide in English →](docs/SETUP.en.md)** In the browser, no terminal. Allow about 15 minutes, more if Railway asks you to verify your account.
- 🇷🇺 **[Инструкция по-русски →](docs/SETUP.md)** В браузере, без терминала. Около 15 минут, дольше — если Railway попросит подтвердить аккаунт. [Описание по-русски](README.ru.md).

Reading these pages needs no GitHub account. The bot itself speaks English or Russian — it takes the language from your Telegram.

## What it costs and what you need

- **The bot is free** and open source (MIT). There is no paid version.
- **Hosting is what costs money, and the host is your choice.** The bot has to run around the clock somewhere:
  - **your own computer or server with Docker** — free on a machine you already have (a rented server costs what its provider charges); it takes a terminal;
  - **Railway** — the easiest to launch: everything in the browser, and the guide follows it. A 30-day trial with $5 of credit and no card, then $5 a month on the Hobby plan, paid by card — not a prepaid one, and it must work for payments abroad.
- **The AI comment check is optional and paid:** about $0.01 per comment on your own Claude API key.
- **The weekly email breach check is optional and paid:** a Have I Been Pwned API key, from $4.39 a month. HIBP's emails about new breaches the bot reads without one, for free.
- **You need** Telegram, a browser (a computer is easier) and an email address; a [GitHub account](docs/SETUP.en.md#step-2-a-github-account-why-railway-wants-one) to sign up to Railway.
- **You don't need** a terminal, Docker, a server or any programming.

Railway's terms, the card, countries where it may not work, my referral link and the template author's share: [What it costs](docs/SETUP.en.md#what-it-costs).

A personal tool, shared as is: I use it every day. It is not a supported service — no answer is guaranteed if you get stuck. The guide says what to do at every step, and a [Claude skill](docs/SETUP.en.md#help-from-claude) can walk you through it in the browser. If enough people need it, I'll build a hosted version with nothing to install.

## What it looks like

<p align="center">
  <img src="docs/images/home.png" width="240" alt="Home: what needs you first, then the networks a line each, the channel, security and the next report">
  <img src="docs/images/security.png" width="240" alt="Security: what happened to the accounts in 7 days and where the bot learns it from">
  <img src="docs/images/week-chart.png" width="240" alt="The weekly summary: the 30-day chart, and under it who wrote, who waits for an answer, the audience, the channel, removed comments and security, a line each">
</p>

Home — what needs you first, then a line per network · Security — what happened in 7 days and where the bot learns it from · The weekly summary and the 30-day chart. The accounts and numbers in the pictures are made up.

## What it does

- **One report instead of five apps.** Once a week — on the day and at the hour you pick — and on a button at any moment: one message of about eight lines on the 30-day chart. What needs you, who wrote and who waits for your answer, the audience on Telegram, YouTube, Instagram, LinkedIn and GitHub, the channel, removed comments, security, reputation — and how often the bot wrote to you and how often you needed it. The first scheduled report after a month ends also sums up that month. And «🩺 Checks» shows every check, the green ones too, with its state and, for a connected one, its switch — to see for yourself that everything works.
- **Account security.** Every half hour the bot compares your profiles — a new admin or owner, a stranger's link in the description, a new title or avatar, vanished videos, a profile that stopped opening — and tells you at once. «New sign-in», «password changed», «key added» emails from the social networks, GitHub, Microsoft and Yandex reach Telegram within 5 minutes, forwarded to a separate mailbox the bot reads. «Looks like a hijack» means two signs of one account within 6 hours — a new sign-in, then a changed password; one sign alone asks «was it you?» with a «✅ It was me» button, and every 🔴 carries the network's recovery page and three steps. With your own GitHub token the bot also watches the account's SSH keys, email and 2FA. Connecting a network brings one tip — turn on 2FA and keep the backup codes — with a link to that network's settings. And, by [Have I Been Pwned](https://haveibeenpwned.com), whether your address is in a database leaked from a hacked site; the bot neither asks for passwords nor checks them. Send the bot a link, or forward a message with one, and it tells you whether the link is safe to open without opening it: by the address itself and, with free keys, against Google's, Yandex's, URLhaus's and VirusTotal's databases.
- **The links in your profiles.** Once a week the bot follows every link in your profile descriptions and tells you when one stops opening, redirects somewhere else or leads to a technical address — a broken booking link, say.
- **Your reputation.** How often people search for you and your products on Google and Yandex, how that interest changes, and how often AI assistants open your site — in the weekly summary, for those who have a site.
- **Open comments without risking the channel.** Claude reads the text and images in your discussion group and sends a card on scams, sales of illegal goods and anything else Telegram blocks a whole group for, with «delete» and «ban» buttons. The card waits two minutes: if another bot of the group has deleted the comment by then, you hear nothing. The bot deletes nothing by itself until you switch it on, for two kinds only: danger to children, and fraud in an author's first message. It never bans by itself, and it counts how accurate it was from your answers. Needs your own paid Claude key.
- **No comment left unanswered.** The bot keeps a list of the comments in your channel's discussion group, on YouTube, on Instagram and in your GitHub repositories that you have neither answered nor reacted to, and once a day sends one message with those that have crossed 8 hours since the last reminder, with links; a comment is named once, and one flagged as dangerous never is. With a Claude key it drafts replies in your own style from your earlier answers; you post them yourself. A button reads the past of YouTube, Instagram and GitHub; a script reads Telegram's.
- **One inbox for your sites.** People write to a separate bot of yours — the «Write in Telegram» button on your site — and their mail comes as copies; each message is a card in this chat, an order rings, and your reply to the card goes back to them from that bot. Your personal messages stay untouched.
- **The life of your channel.** Who joined and left and through which invite link, every post and its reactions.

Works with [TofsDevOps](https://github.com/morgunovtech/Tofs_DevOps_bot), the same author's bot for websites: a line per network on its home screen next to your sites, and it notices if this bot stops.

Every network and feature is optional: start with one and add the rest when you want. Every feature, the menu and the commands: [docs/FEATURES.en.md](docs/FEATURES.en.md). Why it exists: [docs/WHY.en.md](docs/WHY.en.md).

## Your attention

The bot is built to take things off your mind, not to add another feed.

- **Quiet while all is well.** One message when something breaks, one when it is fixed — nothing in between, nothing repeated.
- **Only what can't wait rings.** The icons are the same everywhere: 🔴 act now — it rings, even at night; 🟠 act, but not today — silent; ⚠️ couldn't check — it tries again by itself.
- **Quiet hours and mute.** What arrives at night or during a mute waits and comes as one digest of headlines; only 🔴 gets through.
- **The home screen starts with what needs you**, at most three lines; when nothing does, it says «✅ Everything is fine».
- **Everything is a button.** The home screen is in the ☰ menu and under the bot's messages, no commands to learn. The bot never posts, bans or deletes anything without your tap — except deleting comments that endanger children and newcomers' fraud, if you switched that on.

## Privacy

- Everything stays on your server: the history, the channel's events, the security log — in SQLite on your volume. No analytics, no trackers.
- The bot reads only data of your own accounts, through official APIs where they exist, and never asks for their passwords. The one password it takes is the app password of a separate mailbox made for it, if you choose that way to security emails — kept out of the backup and the logs.
- It talks to Telegram, and to other services only once you connect them: your network's API with your own key, the Claude API for the comment check (the text and what it answers, without the authors' names or ids), your separate mailbox, Have I Been Pwned (only the email addresses you gave it, with your key), the databases of dangerous sites you added keys for, when you send a link to check (Google gets only 4 bytes of the address's hash, Yandex the address without the part after «?», URLhaus the site's name, VirusTotal the domain). Two go out with nothing connected: rdap.org gets the domain of a link you send to check, for the site's age, and once a week each site your profile descriptions link to gets one request per hop, nothing of yours sent. What exactly goes where, request by request: [the full table](docs/FEATURES.en.md#privacy).
- Keys and tokens sent in the chat are deleted from it at once, never shown or logged, and left out of the backup the bot makes on a button.
- Security notes and how to report a vulnerability: [SECURITY.md](SECURITY.md).

## Limits

- **What was checked before this text.** On 2026-12-25 (versions 1.44.0 and 1.45.0), in a container with a stand-in for Telegram: a clean install by the script below, connecting a public GitHub account, the update, and restoring a backup into an empty bot. The rest is covered by automated tests. Not checked that day: the setup on Railway from start to finish, the other networks with real keys, and the deletion of a comment in a live group.
- **No promise of safety.** The bot notices the usual signs of a hijack and forwards security emails; it does not make an account impossible to take over, and it sees only what the networks show it.
- **Not everything is automatic.** LinkedIn has no official API for a personal profile's follower count, so by default you type the number in; collecting it with a cookie is against LinkedIn's User Agreement and at your own risk. Telegram gives bots no views, forwards or citations. The YouTube and Instagram APIs do not show your likes on comments: a like as an answer is marked by hand. Instagram's token can expire and needs a new one by hand.
- **Outside services can change or stop.** Railway, Telegram, Meta, Google, Yandex, LinkedIn, GitHub, Cloudflare, Anthropic, Have I Been Pwned, URLhaus and VirusTotal set their own terms and APIs; a connection can break until a new version of the bot fixes it.
- **No guaranteed support.** Issues are read, but an answer and its timing are not promised.

## For developers and self-hosting

Everything below is off the path of a first install.

- **Your own server with Docker**, in one command (it asks for the token, writes `.env` and `docker-compose.yml` into `~/social-tracker-bot` and starts the bot; run it again to update):

  ```bash
  curl -fsSL https://raw.githubusercontent.com/morgunovtech/social-tracker-bot/main/scripts/install.sh | sh
  ```

  By hand with `docker compose`, the published image (`ghcr.io/morgunovtech/social-tracker-bot`, amd64 and arm64), building your own: [FEATURES.en.md → Docker Compose](docs/FEATURES.en.md#docker-compose).
- **Configuration.** Only `BOT_TOKEN` is required; everything else is connected in the chat, and what is set in the chat wins over `.env`. Every variable, with a comment: [`.env.example`](.env.example); what each one does: [FEATURES.en.md → Setup](docs/FEATURES.en.md#setup).
- **Setup with Claude Code** in one line: `/plugin install social-tracker-setup --marketplace morgunovtech/social-tracker-bot`, then ask «set up SocialTracker»; claude.ai and Cowork: [Help from Claude](docs/SETUP.en.md#help-from-claude).
- **Updates and CI/CD.** Dependabot, CI (ruff, pytest on Python 3.12–3.15, pip-audit, the image build), auto-merge rules and the deploy watch: [FEATURES.en.md → Updates](docs/FEATURES.en.md#updates).
- **Development.** `ruff check .`, `pytest -q` (offline: a fake Telegram, a local HTTP server or a fake session for every API), `pip-audit -r requirements.txt --strict` — the venv, the layout and how to add a network: [FEATURES.en.md → Development](docs/FEATURES.en.md#development) and [CONTRIBUTING.md](CONTRIBUTING.md).

| Document | What is in it |
|---|---|
| [docs/SETUP.en.md](docs/SETUP.en.md) | Setup in clicks, costs, what to do when something goes wrong |
| [docs/connect/](docs/connect/) | One page per connection: Telegram, YouTube, Instagram, LinkedIn, GitHub, watchdog, security emails, email breaches, link check, comments, unanswered comments, inbox, reputation |
| [docs/WHY.en.md](docs/WHY.en.md) | What it is for, what it doesn't do |
| [docs/FEATURES.en.md](docs/FEATURES.en.md) | Every feature, the menu, the commands, the report, the schedule, when it writes, the icons, privacy, updates, development |
| [mail-worker/README.md](mail-worker/README.md) | The Cloudflare mail worker — the advanced way to security emails |
| [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) | Security, contributing, what changed |

### Rolling back a version

The bot copies its database before updating it, and an older version does not start on a newer database. The steps: [docs/FEATURES.en.md](docs/FEATURES.en.md#rolling-back-a-version).

## What it creates outside the repo

- A Telegram bot (@BotFather) and, if you use it, a YouTube Data API key in a Google Cloud project. The author's own instance, @mrgsoctrackbot, has its About and description in [docs/bot-profile.json](docs/bot-profile.json) (English by default, Russian for Russian Telegram); Telegram keeps its own copy.
- On Railway: a project with one service built from this repository and a volume at `/app/data` — the template (`social-tracker-bot`) creates them; delete the project to tear down. Its healthcheck path is `/health` (the service's settings on Railway). Optionally a public domain for the service (Settings → Networking), from which your own server takes the database copy; remove it there to close the address.
- A public package on GitHub, `ghcr.io/morgunovtech/social-tracker-bot` — the image CI publishes on every green `main`; delete it under the repository's Packages.
- For Instagram: a Meta app with the Instagram API use case, a business portfolio it belongs to, a «Facebook Login for Business» configuration (with `instagram_manage_comments` for the unanswered comments) and the Instagram Tester role on your account. Teardown: remove the app on [developers.facebook.com](https://developers.facebook.com/apps/) (Settings → Basic → Remove app), the portfolio in Meta Business Suite → Business settings → Business info, and the app under Instagram → Settings → Website permissions.
- Optionally a [healthchecks.io](https://healthchecks.io) check or a TofsDevOps heartbeat task (set in ⏱ Watchdog or `HEALTHCHECK_URL`; a healthchecks.io check also hears `/start` and `/fail` around the daily run; delete it there to tear down) and your own site's ingest endpoint (`SITE_INGEST_URL`).
- On GitHub, for this repository itself: the SonarQube Cloud GitHub App installed on the repo and its project on [sonarcloud.io](https://sonarcloud.io) (analysed from CI on every push and pull request: settings in `sonar-project.properties`, a SonarQube Cloud token in the Actions secret `SONAR_TOKEN`; Automatic Analysis is off) — teardown: delete the project on sonarcloud.io, revoke the token (sonarcloud.io → My Account → Security), delete the secret (`gh secret delete SONAR_TOKEN -R morgunovtech/social-tracker-bot`) and remove the repo from the app (Settings → GitHub Apps); and the «Sponsor» button, `.github/FUNDING.yml`, which points at the owner's GitHub Sponsors listing — delete the file to remove the button.
- Optionally a GitHub personal access token (`GITHUB_TOKEN`): it lifts the anonymous rate limit of the update watch and the GitHub connection, and a token of your own login with `read:user`, `user:email`, `read:public_key` lets the bot watch the account's SSH keys, email and 2FA ([docs/connect/github.en.md](docs/connect/github.en.md)); revoke it under Settings → Developer settings.
- Optionally, for security emails: a separate mailbox with an app password (delete the password in the account's settings and the forwarding filter in your main mailbox to tear down), or a Cloudflare Worker, a KV namespace, an Email Routing rule with its DNS records, and a forwarding address + filter in your mailbox — listed with teardown steps in [mail-worker/README.md](mail-worker/README.md).
- Optionally, for the reputation report: a Google Cloud project with a service account and its JSON key, added as a user of your Search Console properties (remove the user and delete the key to tear down); a Yandex OAuth app at oauth.yandex.ru and its token (delete the app); a Cloudflare API token with Zone Read and Analytics Read (delete it under My Profile → API Tokens).
- Optionally, for email breaches: a Have I Been Pwned API subscription (the Core 1 plan) and its key — cancel the subscription in your haveibeenpwned.com dashboard; a «Notify me» subscription of your addresses — the unsubscribe link in every HIBP email; the sender `noreply@haveibeenpwned.com` in your forwarding filter — remove it from the filter.
- Optionally, for the link check: a Google API key with the Safe Browsing API enabled (delete it in Google Cloud → Credentials), a Yandex Safe Browsing API key (Yandex's developer console), an Auth-Key at auth.abuse.ch, a VirusTotal API key (your virustotal.com profile).
- Optionally, for the comments: an API key in an Anthropic Console organization (sent in the chat or `ANTHROPIC_API_KEY`), billed per comment checked and per request for reply drafts; revoke it in the Console to tear down.
- Optionally, for 📥 Inbox: a second Telegram bot at @BotFather (its token sent in the chat or `INBOX_BOT_TOKEN`; `/deletebot` to tear down), and for mail a second Email Routing address to the mail worker, its `INBOX_TO` variable and a forwarding rule in your mailbox — remove all three ([docs/connect/inbox.en.md](docs/connect/inbox.en.md)).
- For `scripts/clean_deleted.py` and `scripts/unanswered_history.py`: an API id and hash of an application at [my.telegram.org](https://my.telegram.org) (API development tools) and a local session file on your laptop — `~/.social-tracker-clean-bot.session`, or with `--session user` `~/.social-tracker-clean-user.session`, and `~/.social-tracker-history-user.session` for the second script — a signed-in session of your own account. Teardown: delete the files and end that session under Telegram → Settings → Devices; the application stays at my.telegram.org.

## Built with

Designed and built by [Semyon Morgunov](https://s.morgunov.tech) with Claude Code as pair programmer.

## License

[MIT](LICENSE). Not affiliated with Telegram, YouTube, Meta, LinkedIn or GitHub. Security reports: see [SECURITY.md](SECURITY.md).
