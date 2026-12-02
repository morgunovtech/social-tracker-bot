# 🔓 Email breaches

🇷🇺 [По-русски](leaks.md) · [All connections](../SETUP.en.md#the-other-connections)

The bot tells you when your address turns up in a database leaked from a hacked site. The data comes from [Have I Been Pwned](https://haveibeenpwned.com) (HIBP), the largest open catalogue of breaches. What leaked is not your Google or Yandex account but some other site where you once had an account on this address. If the database held passwords, that site's password leaked too — change it and every password like it.

## How long it takes and what you need

Two ways, and you can use both:

- **Free** — 5 minutes if [✉️ Security emails](mail.en.md) are already connected. HIBP writes to you about a new breach itself, and the bot gets that email with your other security notifications. Old breaches don't show up this way — only those that appear after you subscribe.
- **With an HIBP API key** — paid, the Core 1 plan from $4.39 a month, about 10 minutes. Once a week the bot checks up to 10 addresses: the first check shows the breaches of all years, after that it tells you about new ones.

## Steps

### Free: HIBP notifications

1. Open [haveibeenpwned.com/NotifyMe](https://haveibeenpwned.com/NotifyMe), enter the address and confirm it with the link in HIBP's email. Do this for each address.
2. In your main mailbox, add the sender `noreply@haveibeenpwned.com` to the filter that forwards security emails to the bot's separate mailbox ([✉️ Security emails](mail.en.md), step 3).

The bot reports a new breach as 🟠 «email in a data breach» — what it means and what to do. The email confirming your subscription is not taken for a breach.

### With a key: a weekly check

1. Open [haveibeenpwned.com/API/Key](https://haveibeenpwned.com/API/Key), sign in with your email address, choose the Core 1 plan and pay. The key appears in your dashboard.
2. In the bot: 🔌 Connections → 🔓 Email breaches → «🔑 HIBP key» → send the key. The bot deletes the message right away and tries the key with a test request.
3. «📧 Addresses» → send the addresses to check, separated by commas — up to 10.

The first check comes with the next daily collection, or right away with «🔄 Check now». The breaches found are on the 🔓 Email breaches screen; the bot reports new ones as 🟠 with the site's name, the year and whether the database held passwords. An address added to the list later gets a quiet first check too: its old breaches come as a list, without 🟠.

## What about passwords?

The bot does not check passwords and does not ask for them: a password should never go into a chat. Checking passwords against breaches is your password manager's job: at Google — [passwords.google.com](https://passwords.google.com) → «Password Checkup», at Apple — Passwords → Security Recommendations, in 1Password — Watchtower.

## What the bot reads and where it goes

With a key: once a week, at the daily collection, and on «🔄 Check now», each address on the list goes in a request to `haveibeenpwned.com` together with the key. The answer is the names of the breaches, their dates and what data they held. The addresses and the breaches found are stored in the bot's database; so is the key, but it never goes into a backup or the log. The free way sends nothing: HIBP's emails arrive the same way as your other security notifications.

## How to turn it off and delete it

⚙️ Settings → 🧩 Monitors → Email breaches. The link in every HIBP email cancels the notifications; the key ends when you cancel the subscription in your haveibeenpwned.com dashboard.
