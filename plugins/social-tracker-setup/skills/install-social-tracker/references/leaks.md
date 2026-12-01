# 🔓 Email breaches — free, or paid for the weekly check

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/leaks.en.md (Russian: leaks.md). Data from Have I Been Pwned (HIBP).

Say first: the bot never checks or takes passwords — that is the password manager's job (Google: «Password Checkup»). Two ways, both optional:

**Free** — needs ✉️ Security emails connected first ([mail.md](mail.md)). Only breaches that appear after subscribing.

1. https://haveibeenpwned.com/NotifyMe — the user enters each address and confirms it with the link in HIBP's email.
2. In the user's main mailbox: add `noreply@haveibeenpwned.com` to the filter that forwards security emails to the bot's separate mailbox.

**With a key** — paid: the Core 1 plan, from $4.39 a month. **You never pay or enter card details** — the user does that. Up to 10 addresses once a week; the first check shows the breaches of all years.

1. https://haveibeenpwned.com/API/Key — the user signs in with their email, chooses Core 1 and pays. The key is in their dashboard.
2. In the bot: «🔌 Подключения» → «🔓 Утечки почты» → «🔑 Ключ HIBP» (EN «🔌 Connections» → «🔓 Email breaches» → «🔑 HIBP key»). Prefer that the user pastes it; the bot deletes the message and tries the key.
3. «📧 Почты» (EN «📧 Addresses») → the addresses, comma-separated, up to 10. «🔄 Проверить сейчас» (EN «🔄 Check now») runs the first check at once.
