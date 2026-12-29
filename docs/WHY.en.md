# Why

🇷🇺 [По-русски](WHY.md) · [Setup](SETUP.en.md) · [README](../README.md)

My relationship with social media is mixed. I like making content, sharing what I have learned and talking to interesting people, but I don't want to spend hours in the feed. Being public pays off, though: it makes hiring faster and better, keeps a network alive and brings new opportunities.

So I want to grow my presence on social media while spending as little time there as I can. Automating everything is not the answer: I don't want generated text in place of my own thoughts — there is no value in that for me or for the audience. So the bot takes over the tasks that are not the content itself but need regular attention. The posts stay yours: the bot never writes or publishes anything.

## What it takes off your hands

- **Audience growth.** No more opening five apps and copying the follower counts of Telegram, YouTube, Instagram, LinkedIn and GitHub into a spreadsheet: one message a week on your schedule, and on a button whenever you like — about eight lines on a 30-day chart: who wrote and who waits for you, the audience and its change, the channel, security, reputation. The first scheduled report after a month ends sums up that month too.
- **Account security.** Every half hour the bot compares your profiles: a new admin, a stranger's link in the description, vanished videos — the first minutes of a hijack look like this, and it tells you at once, with a sound even at night; a new title or avatar, silently. «New sign-in», «password changed», «key added» emails from the social networks, GitHub, Microsoft and Yandex reach Telegram within 5 minutes, not when you next open your mail. By [Have I Been Pwned](https://haveibeenpwned.com) it tells you when your address turns up in a database leaked from a hacked site. Send it a link, or forward a message with one, and it says whether to open it — without opening it.
- **The links in your profiles.** Once a week the bot follows every link in your profile descriptions and tells you when one stops opening or leads somewhere else. A broken booking link — you hear it from the bot, not from someone who could not book.
- **Open comments.** Anyone should be able to speak up in your channel, including someone who disagrees with you. But some comments get the whole group blocked by Telegram — with no discussion and no way back. Claude reads the text and images in your discussion group and sends a card on scams, sales of illegal goods and other dangerous content, with «delete» and «ban» buttons. The bot deletes nothing by itself until you switch it on, for two kinds only: danger to children, and fraud in an author's first message. It counts how accurate it was from your answers. It works next to anti-spam bots like Defensy: spam is their job, a comment they delete within two minutes never reaches you, and «🧹 Deleted by me» counts what was gone before the bot. It needs your own paid Claude key.
- **Your reputation.** How often people search for you and your products on Google and Yandex, how that interest changes, and how often AI assistants open your site for the people who ask them — in the weekly summary, for those who have a site.

## Principles

The same as those of [TofsDevOps](https://github.com/morgunovtech/Tofs_DevOps_bot), my bot for websites.

- **Free.** There is no paid version.
- **Self-hosted.** The bot runs on your own computer, a server or Railway (from $5 a month after the trial month). The database stays with you, and once a week the bot sends you a copy of it in Telegram.
- **Open source (MIT).** Build your own products on it, or read the whole code before you install it.
- **Privacy first.** No trackers, no telemetry, no data collected on my side. Keys stay on your server and never reach the logs or the backups.
- **Attention last.** Quiet while all is well. When it needs you, it says what happened and what to do. Only what can't wait until morning rings; everything else comes silently or waits for the end of your quiet hours.
- **In parts.** Every network and every feature is optional. The bot connects to TofsDevOps: a line per network appears on its home screen next to your sites, and TofsDevOps notices if this bot stops.

Social media pages and your own web services are digital assets like any other: they need to be kept working and protected. Both bots are there to free your time and attention from regular checks of things that should simply work.

## What it costs

The bot itself is free. It has to run around the clock somewhere: on Railway that is $5 a month after the trial (it needs a card that works abroad), on your own server it is free. The comment check is a paid Claude key on your own bill: about $0.01 per comment. The weekly email breach check is a paid Have I Been Pwned key, from $4.39 a month; HIBP's own emails about new breaches are read for free. Details are in [SETUP.en.md](SETUP.en.md#what-it-costs).

## What it does not do

- It never writes or publishes posts, and never bans or deletes anything without your tap — except deleting comments that endanger children and newcomers' fraud, if you switched that on.
- It does not see views, forwards or citations — Telegram does not give those to bots.
- LinkedIn offers no official way to read a personal profile's follower count, so by default its number is typed in by hand.
- It is not a supported service but my personal tool, shared as is: I use it every day. You set it up yourself — there is a step-by-step guide and a Claude skill that walks you through it in the browser. If enough people need it, I'll build a hosted version with nothing to install.

## Next

Setup step by step — [SETUP.en.md](SETUP.en.md). Every feature and the menu — [FEATURES.en.md](FEATURES.en.md).
