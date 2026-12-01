# 🔗 Link check

🇷🇺 [По-русски](linkcheck.md) · [All connections](../SETUP.en.md#the-other-connections)

Send the bot a link, or forward a message with one, and it tells you whether the link is safe to open. It checks plain links, links hidden under text, and the buttons under a forwarded message, where scammers often hide them. **The bot never opens the link.** A one-time link (a sign-in, a password reset) won't burn, and a scammer won't learn that it was tapped.

## How long it takes and what you need

It works right away, with nothing to set up: the bot reads the address itself. It checks whether the address poses as a known service («paypa1», a Cyrillic «раураl», «accounts.google.com.verify-login.ru»), mixes letters of different alphabets, or uses an IP address instead of a name or an «@» for show. It also checks the domain's age, since phishing almost always uses fresh domains.

For the bot to also check links against databases of dangerous sites, it needs keys. All four are free, each takes 5–10 minutes, and you can connect any of them:

| Database | What it knows | What it gets |
|---|---|---|
| Google Safe Browsing | phishing and malware — the same database that warns in Chrome | not the link, but 4 bytes of its hash |
| Yandex Safe Browsing | the same, with a better view of the Russian web | the address without the part after «?», where tokens and emails sit |
| URLhaus (abuse.ch) | links that spread malware, plus Spamhaus's list | only the site's name |
| VirusTotal | what ~90 antivirus engines think of the domain | only the domain |

## How to check a link

Send the link to the bot's chat or forward a message with it, up to three links at a time. Or use «🔗 Check a link» on 🔌 Connections → 🔗 Link check. The answer is one of:

- 🔴 **dangerous**: a database lists it, or it is code instead of an address;
- 🟠 **suspicious**: the address poses as a known service, the domain is less than a month old, the link's text shows one site while it leads to another, or a database doubts the site — URLhaus sees malware handed out from it right now, or VirusTotal's engines doubt the domain — one calls it malicious, or two call it suspicious. On a site anyone uploads to — GitHub, Dropbox, file hosts, shorteners — only the exact link counts: other people's files there say nothing about yours;
- ✅ **not found in the databases** — not "safe": new phishing pages reach the databases hours later;
- ℹ️ without keys, «nothing suspicious in the address itself»; for a shortened link (bit.ly, clck.ru) the real address can't be seen, and the bot asks for the full one.

Telegram itself opens a link to build its preview when you send it. To stop that, remove the preview above the input field before sending, or forward the message: a forwarded message's preview is usually built already.

## Steps

Keys go in on 🔌 Connections → 🔗 Link check, with the 🔑 button of the database you want. The bot deletes the message with the key right away and tries the key with a test request.

### Google Safe Browsing

1. Open [console.cloud.google.com](https://console.cloud.google.com/) and pick a project or create one.
2. «APIs & Services» → «Library» → «Safe Browsing API» → «Enable».
3. «Credentials» → «Create credentials» → «API key». It's worth restricting the key: «Edit API key» → «API restrictions» → «Safe Browsing API».
4. In the bot, press «🔑 Google» and send the key.

If you already have a YouTube key, enabling the Safe Browsing API in its project and sending the same key is enough, as long as the key isn't restricted to YouTube alone. Google allows free use for non-commercial purposes only. It does not guarantee its data is complete, and the bot says so under every warning that comes from Google.

### Yandex Safe Browsing

1. Open [developer.tech.yandex.ru](https://developer.tech.yandex.ru/), sign in and press «Подключить API» → «Safe Browsing API».
2. Fill in the short form and copy the key.
3. In the bot, press «🔑 Yandex» and send the key.

Yandex's terms make the API free for services people use for free, and require the note «Checked by Yandex» (in Russian, «Проверено Яндексом») by its answer — the bot adds it. Yandex may keep the addresses it is asked about, so the bot sends the address without the part after «?».

### URLhaus

1. Open [auth.abuse.ch](https://auth.abuse.ch/) and sign in with GitHub, Google, LinkedIn or X.
2. Copy the Auth-Key from your profile page.
3. In the bot, press «🔑 URLhaus» and send the key.

### VirusTotal

1. Sign up at [virustotal.com](https://www.virustotal.com/) and sign in.
2. The profile menu → «API key» → copy the key.
3. In the bot, press «🔑 VirusTotal» and send the key.

A free key gives 4 requests a minute and 500 a day, for non-commercial use only. VirusTotal adds everything it is asked about to its dataset, so the bot sends it only the domain, never the link.

## What the bot reads and where it goes

Only when you send a link, one request to each connected database:

- **Google** gets the four-byte starts of the SHA-256 hashes of a few forms of the address. The link can't be recovered from them; the full hash is compared by the bot.
- **Yandex** gets the address without the part after «?» and after «#».
- **URLhaus** gets the site's name.
- **VirusTotal** gets the domain.
- **rdap.org** (no key) gets the domain, for its registration date; with a VirusTotal key the date comes from VirusTotal too. For .ru and some other zones it doesn't know the date, and the age line is then left out.

The keys are stored in the bot's database and never go into a backup or the log. The bot writes down neither the links nor the answers; Google's answers stay in memory only as long as Google allows.

## How to turn it off and delete it

On the 🔗 Link check screen each connected database has a «⏏» button that removes its key from the bot. Delete the key itself where you created it: in Google Cloud, Yandex's developer console, auth.abuse.ch or your VirusTotal profile.
