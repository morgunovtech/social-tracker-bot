# 🐙 GitHub

🇷🇺 [По-русски](github.md) · [All connections](../SETUP.en.md#the-other-connections)

Once a day the bot reads your GitHub profile's follower count, the stars and forks of your repositories and your achievements, and every half hour it compares your name, bio, profile link and the number of public repositories. New stars, forks and achievements come in one message on the day of the collection; a stranger's link in your bio and repositories vanishing at once (3 or more and at least 10 %) are signs of a hijack, and the bot warns you about them with 🔴. None of these alone is called a hijack: the bot asks «was it you?», and if you set the link or hid the repositories yourself, press «✅ It was me». «Looks like a hijack» is two signs of one account within 6 hours — say, a new sign-in mail and a new SSH key.

## How long it takes and what you need

A minute and your GitHub login. No key: everything the bot reads is public on GitHub — except the account watch, which needs your token (below).

## Steps

1. **Login.** The one in your profile's address: `github.com/login`. The link itself works too.
2. **In the bot:** ⚙️ → 🔌 Connections → «➖ GitHub» → send the login or the link. The bot finds the profile with a live request, shows the follower count and remembers today's stars and achievements — from the next collection on it tells you about new ones.
3. **The news messages** switch off on their own: ⚙️ Settings → 🩺 Checks → «GitHub stars». GitHub followers stay in the report.

## What the bot reads and where it goes

Your profile's public data through the GitHub API (`api.github.com`): once a day, the followers and your repositories (your own, no forks of others'); every half hour, the name, bio, link and public repository count. Achievements have no API: once a day the bot opens your profile page `github.com/login?tab=achievements` and reads the badges from it. The bot doesn't know who starred a repository — only how many did. Without a key GitHub answers one address 60 times an hour and the bot needs about a dozen; `GITHUB_TOKEN` in `.env` lifts the limit but isn't needed.

In the weekly report, under GitHub: the stars over the week and new achievements.

## With your token: keys, email and 2FA

A hijacker first makes sure to stay in: adds their SSH key, their email or turns two-factor off. None of that shows on the public profile; with a token of **your** login in `GITHUB_TOKEN` the bot checks it every half hour too and writes 🔴 «was it you?» about a new SSH key, a new email address or a changed primary one, two-factor turned off. Without a token — or with a token of another login — nothing changes.

The token only reads. Each of the three is its own scope; what the token cannot read the bot simply does not compare (and never takes for «no keys left»):

| What | Classic token (github.com/settings/tokens) | Fine-grained token |
|---|---|---|
| SSH keys (`/user/keys`) | `read:public_key` | Account permissions → Git SSH keys: Read |
| Email addresses (`/user/emails`) | `user:email` | Account permissions → Email addresses: Read |
| Two-factor on (`/user`) | `read:user` | no: GitHub gives this field to a classic token only |

All three: a classic token with `read:user`, `user:email` and `read:public_key`. Revoke it in the same place, github.com/settings/tokens.

## How to switch it off and remove it

⚙️ → 🔌 Connections → «✅ GitHub» → send «-». If the login is also set in `GITHUB_USERNAME`, «-» brings it back: remove the variable and restart the bot. If you set `GITHUB_TOKEN`, remove the variable and revoke the token at github.com/settings/tokens.
