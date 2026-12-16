# 🐙 GitHub

🇷🇺 [По-русски](github.md) · [All connections](../SETUP.en.md#the-other-connections)

Once a day the bot reads your GitHub profile's follower count, the stars and forks of your repositories and your achievements, and every half hour it compares your name, bio, profile link and the number of public repositories. New stars, forks and achievements come in one message on the day of the collection; a stranger's link in your bio and repositories vanishing at once (3 or more and at least 10 %) are signs of a hijack, and the bot warns you about them with 🔴. Vanished repositories are not called a hijack: the bot asks «was it you?», and if you hid or deleted them yourself, there is nothing to do.

## How long it takes and what you need

A minute and your GitHub login. No key: everything the bot reads is public on GitHub.

## Steps

1. **Login.** The one in your profile's address: `github.com/login`. The link itself works too.
2. **In the bot:** ⚙️ → 🔌 Connections → «➖ GitHub» → send the login or the link. The bot finds the profile with a live request, shows the follower count and remembers today's stars and achievements — from the next collection on it tells you about new ones.
3. **The news messages** switch off on their own: ⚙️ Settings → 🩺 Checks → «GitHub stars». GitHub followers stay in the report.

## What the bot reads and where it goes

Your profile's public data through the GitHub API (`api.github.com`): once a day, the followers and your repositories (your own, no forks of others'); every half hour, the name, bio, link and public repository count. Achievements have no API: once a day the bot opens your profile page `github.com/login?tab=achievements` and reads the badges from it. The bot doesn't know who starred a repository — only how many did. Without a key GitHub answers one address 60 times an hour and the bot needs about a dozen; `GITHUB_TOKEN` in `.env` lifts the limit but isn't needed.

In the weekly report, under GitHub: the stars over the week and new achievements.

## How to switch it off and remove it

⚙️ → 🔌 Connections → «✅ GitHub» → send «-». If the login is also set in `GITHUB_USERNAME`, «-» brings it back: remove the variable and restart the bot. There are no keys to delete: there were none.
