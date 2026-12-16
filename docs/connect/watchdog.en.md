# ⏱ Watchdog

🇷🇺 [По-русски](watchdog.md) · [All connections](../SETUP.en.md#the-other-connections)

If the bot stops — the server goes down, the hosting runs out of money, the token is revoked — it can no longer tell you. A watchdog is a free service the bot checks in with after every daily collection. If it doesn't check in on time, the watchdog writes to you itself.

## How long it takes and what you need

2 minutes and a free account at [healthchecks.io](https://healthchecks.io). The bot offers the watchdog by itself as soon as the first network is connected, but you can connect it any time.

## Steps

1. Sign up at [healthchecks.io](https://healthchecks.io) and press «Add Check».
2. Set «Period» to 1 day and «Grace Time» to 3 hours: the watchdog waits 3 hours after a missed check-in and only then writes.
3. Under «Integrations», check where healthchecks.io sends an email or a message if the bot disappears (the account's email by default).
4. Copy the link that looks like `https://hc-ping.com/…`.
5. In the bot: ⚙️ → 🔌 Connections → ⏱ Watchdog → «🔗 Send the link», and send it in one message.
6. The bot checks in on it at once and tells you whether it got through. If the check was deleted on healthchecks.io, it notices: such a link answers «OK (not found)».

A link from [TofsDevOps](https://github.com/morgunovtech/Tofs_DevOps_bot) (a «once a day» job) works too — then TofsDevOps's home screen gets a line per network.

## What the bot sends and where

To healthchecks.io (hc-ping.com, or your own healthchecks server): `/start` when the daily collection begins; when it is done, a request with one line — how many networks were collected and which failed, by name (`platforms ok: 3, failed: 1 (instagram)`), no accounts, numbers or keys; if the run breaks, `/fail` with the error's type and text, masked like a log line (keys and tokens replaced, no URL query) and cut at 2 KB. healthchecks.io then shows how long the run took and writes to you at once on a failure instead of after the grace time. Plus one test request when you send the link. To TofsDevOps it also sends, with the check-in, a title with the total follower count, a line per network (the count and the change, or what is wrong), a «Security mail» line when the mail worker is connected and the «Security emails» monitor is on (does it answer, when the last mail came) and the bot's link; the lines are refreshed every 30 minutes too, after the profile check, without a check-in. The bot never shows the link on a screen, never writes it to the log and leaves it out of the backup: anyone with it could check in for the bot.

## How to switch it off

⚙️ → 🔌 Connections → ⏱ Watchdog → «⏏ Disconnect». Pause or delete the check itself on healthchecks.io, or it will write that the bot is gone.
