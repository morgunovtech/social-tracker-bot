# Changelog

The bot keeps itself updated (Dependabot, auto-merge, Railway); this file lists what changed for the person running it. Dates are merge dates.

## 1.49.1 — 2026-12-30

Rare cases, all of things happening in the same second.

### Fixed
- **An input you cancelled stays cancelled.** A key of Google sent as a file could open it again, if another input was opened and cancelled while the file was being read; your next message was then taken for a key and deleted.
- **A card of 📥 Inbox does not come twice** when the visitor writes while it is being sent and their words have already reached you under the old card.
- **A message that comes in the very second its card is sent is not missed** when Telegram did not take it at first: the card comes again with it.

## 1.49.0 — 2026-12-29

Nothing changes in what the bot says or when: it runs on another library for Telegram, [aiogram](https://github.com/aiogram/aiogram), the one TofsDevOps uses. What is fixed in one bot now fits the other.

### Changed
- **python-telegram-bot is replaced by aiogram**, in the bot and in the contact bot of 📥 Inbox. The database stays as it is: going back to 1.48.0 needs nothing but its image.
- **A button that asks for a value works while the bot waits for a LinkedIn number too.** Before, the first press only ended that wait, and the button had to be pressed again.

### Fixed
- **A message that waits in memory survives a restart.** When Telegram was away and the database refused the write at that very moment, the message was kept in memory only. It now moves to the database as soon as it takes writes again (botkit 0.7.1).

## 1.48.0 — 2026-12-29

Nothing new to look at: messages stop getting lost, and an update of the database can be undone. The way messages travel, the start and the updates of the database now come from [botkit](https://github.com/morgunovtech/botkit), the library this bot shares with TofsDevOps.

### Changed
- **The end of a silent problem is written into the message about it.** «✅» after a 🟠 used to be a message of its own. After a 🔴 it still is, and it still rings.
- **After quiet hours only the card of a comment comes apart.** Any other message with buttons is a line of the digest, and «ℹ️ N» brings it whole, buttons included.
- **A mistake in one variable no longer stops the bot.** It takes the default and names the variable in the chat, once. `BOT_TOKEN` and an `ADMIN_CHAT_ID` that is not a number still stop the start.

### Added
- **What Telegram did not take is sent again**, every minute, marked «⏳ Delayed since …». What came while you had the bot blocked waits too. Before, only the cards of comments waited; anything else could be lost.
- **A scheduled job that fails says so once.** It used to be a line in the server log only. The checks of mail, profiles and new comments, and the jobs of every minute, after three failures in a row. The daily collection says so too when a part of it broke, such as the report or the reminder. One that failed as a whole is told on the second day in a row, as before; the report of a day lost that way does not come.
- **A copy of the database before an update of its layout**, in `data/backups` (the last 3, none longer than 30 days). An older version refuses to start on a newer database instead of damaging it; «Rolling back a version» in the README has the steps.

### Fixed
- **A backup sent to the bot is checked harder before it replaces the database**: a file that holds triggers or views, or that comes from a newer version, is refused with the reason.
- **A deleted GitHub discussion no longer counts as your reaction** to the reminder that named it.
- **Your answer on GitHub counts even if somebody else then closed the issue.** The noise counter took it for a reminder of no use.
- **«✅ It was me» on a sign of a break-in is never forgotten early**, also when the same event comes by two mails.

## 1.47.0 — 2026-12-29

The quiet release. In two weeks the bot had sent its author 76 messages, and 39 of them were about the bot itself.

### Removed
- **Messages about the bot itself.** «🔄 The bot has been updated» and «ℹ️ Since the update I work differently» are gone; the version that runs is the last line of ⚙️ Settings.
- **The Sunday backup file.** «📦 Backup now» in ⚙️ Settings sends the same file, and a server of yours can fetch it every night (docs/FEATURES.en.md, «Railway»). **If you relied on the Sunday file, set one of the two up.**
- **GitHub achievements.** Stars and forks stay.

### Changed
- **The weekly summary is one message of about eight lines on the 30-day chart**, instead of some thirty lines and a picture. New in it: who wrote (from the site and in the comments), how many wait for your answer, how many comments were removed without you. The forecast, the best post, the price of the comment check and «How I worked» are gone; a fault is still named.
- **Clear danger in the comments can be deleted at once, without a card.** Danger to children now includes recruiting and luring teenagers, and is deleted whoever but an admin wrote it. New: «💸 from 80%», fraud in an author's first message; it starts 30 days after this update, or after you switch the check on: until then the bot only notes who writes in the group, so that a regular is not taken for a newcomer. A comment under a channel's name still gets a card at once: Telegram does not say whether an admin is behind it. Both are off until you switch them on; a threshold you had picked for 🧒 stays. What was deleted is on the new screen «🧹 Deleted by me», with «a mistake» and «ban» for each. The bot still never bans by itself, and a deletion that failed is told at once.
- **A card waits two minutes.** If another bot of the group has deleted the comment by then, you hear nothing. When Telegram does not say, the card comes. «🧹 Deleted by me» counts what was gone before the bot, so after a month you can see whether the group needs both.
- **The reminder names a comment once**, without «and N more are waiting». Comments that had been named over a week before this update leave the list, once.
- **Fewer GitHub repositories is a silent 🟠**, not a sign of a hijack: hidden and archived ones look the same.

### Added
- **The bot counts its own noise.** The weekly summary says how many messages it sent and how many you reacted to. A check with three or more messages in a month and no reaction is offered for switching off, once; the checks that guard your accounts, the group and the way people reach you never are.

### Fixed
- **An author stays known.** The bot forgot who had written in the group after 30 days, and never knew the authors of comments it had not checked (the daily limit, a failed call), so a regular could be called «first message in the group». Now it keeps the ids for a year.
- **A comment deleted or banned from its card no longer waits for your answer**, and one flagged as dangerous or spam is never in a reminder. One of the channel's group that somebody deleted later is dropped before the reminder names it.
- **Two security emails about one event are one alert.** LinkedIn writes about one sign-in twice, in different words; the time, the browser, the system and the place tell that it is the same one. An email that does not state all four always gets an alert of its own.
- **Google's security alert says what happened**: it quotes the first paragraph of the email, and an email in Russian also puts the device or the app in the headline.
- **The daily list of filed mail leaves out newsletters from no-reply addresses and your own test messages.**

## 1.46.0 — 2026-12-28

### Added
- **A client can no longer disappear into «spam» unseen.** A message from a `consulting` or `collaborate` link always gets a card: when Claude takes it for spam or service mail, the card comes without a sound, marked «looks like spam». So does an earlier question that goes on from such a link. Mail that was filed as spam or service mail is named once in the daily message — address and subject, a line per sender, ten senders a day. The first one after the update may list mail of the last 30 days. Senders you marked «🚫 Spam» yourself stay silent.
- **The bot says when the contact bot does not work.** It used to be a line in the server log only. Now SocialTracker checks it every 5 minutes: a refused token is reported at once, a lost connection or a token another program uses (people's messages go there) after three failed checks, each once, with a ✅ when it works again. The home screen and «📥 Inbox» show it meanwhile. A contact bot that did not start is started again by itself. The messages have a switch of their own in «🩺 Checks», «Contact bot»; the check itself goes on.

## 1.45.4 — 2026-12-27

### Fixed
- **Updating the mail worker no longer prints who may write to it.** `mail-worker/update.sh` promised that, but wrangler lists the variables it finds on Cloudflare before an upload, and `ALLOWED_SENDERS` went to the terminal with them. Their values are replaced by names now. The bot itself is unchanged.

## 1.45.3 — 2026-12-27

### Fixed
- **The bot no longer deletes a text the author has replaced while the newer one is still being checked.** Removing sexualization of children at once looked only at answers it already had. Now an edit counts from the moment it arrives: the older text is not deleted, and its card asks you to look at what is there now. The newer text is checked as any edit is.
- **Two edits within one second are told apart.** Telegram gives the time of an edit in whole seconds, so the second one could be dropped without a check. A restart between the two is the exception: the bot does not keep what the first one said.
- **A card about a removal can no longer be lost.** When Telegram did not take the card and the comment was edited meanwhile, the card waited in a queue that drops the oldest beyond a hundred; now it stays until Telegram takes it. And a comment to be removed no longer waits for the removal of another one before it is written down, so a restart leaves a trace of each.
- **«I don't know whether the comment is gone» stays on the card until it is known.** Pressing 🗑 without success used to take the warning away. A deletion that worked settles it, or an edit made after the try.
- **A dangerous edit that comes within five minutes after a restart cut off a removal gets its card.** It used to disappear.

## 1.45.2 — 2026-12-27

### Changed
- **The rule «a link leads only to the public internet» is now one for both bots.** It moved from this repository to the shared library (botkit 0.5.0), so a fix reaches SocialTracker and TofsDevOps together. What the weekly link check refuses is the same as in 1.45.1.

## 1.45.1 — 2026-12-27

### Fixed
- **A link in a profile can no longer lead the bot into its own server's network by changing its answer.** The weekly link check looked a name up, saw a public address, and then the connection looked the name up again and could get an internal one. Now the address is judged at the connection itself, on every redirect. Multicast and reserved addresses, and internal IPv4 addresses wrapped into IPv6 (NAT64, 6to4, Teredo), are refused too. Such a link is still «could not check»: no message.

## 1.45.0 — 2026-12-25

### Added
- **«From 85%» for removing sexualization of children at once.** A step between 90% and 80% on 🛡 Check for dangerous ones. Your choice stays as it was, and the default is still «don't delete».

### Fixed
- **Versions of one comment edited quickly are told apart by their time.** Answers of the model can come out of order. The bot could drop the last edit without a card, or act on a text the author had already replaced. Now the newest text decides, and an older one is never a reason to delete; if it was worse, you still get a card.

## 1.44.0 — 2026-12-25

### Changed
- **Removing sexualization of children at once no longer bans the author.** With «from 90%» or «from 80%» on 🛡 Check for dangerous ones the bot now only deletes the comment; «🔨 Ban the author» is a button on the card. Your choice on that screen stays as it was, and cards from before the update keep their «↩️ Wrong, unban».

### Fixed
- **An outdated list of admins no longer decides a removal.** The bot kept the group's admins for half an hour, and longer when Telegram did not answer, so the comment of a fresh admin could be deleted. Now it asks Telegram right before deleting; without an answer it deletes nothing, and the card says why. A comment under a channel's name is left to you too: Telegram does not say who wrote it.
- **A removal cut off by a restart no longer disappears.** The comment could stay, or be deleted, with no card about it, and a later edit was not looked at. Now the card comes within some ten minutes and says what is known; the bot does not delete a second time. Removals left hanging by 1.42.0 and 1.43.0 get their card after the update. A card Telegram did not take is sent again until it does.
- **No answer from Telegram is no longer called a refusal.** After a timeout the comment may be gone all the same, and the card and the 🗑 button now say so.

## 1.43.0 — 2026-12-22

### Added
- **A card for accounts that advertise with their name.** «I'll promote your channel» under a stock «Cool, thanks! 🔥»: the comment is harmless, so the model calls it fine. When the author's name is an advertisement and the comment is a stock phrase, the bot now sends a quiet card, «🟠 Comments: looks like an advertising account», with the usual buttons. The bot checks the name itself; names still never go to the Claude API. A name alone is not enough. «✅ All fine» settles it for that author. These cards have their own line in the table on 🛡 Check for dangerous ones and do not count toward the accuracy.

### Changed
- **The check knows the «read a great book, can send you the audiobook» bait.** Praise of a business or self-development book under a post about something else, ending in an offer to send it, is now fraud with more confidence.

## 1.42.0 — 2026-12-22

### Added
- **Sexualization of children can be removed at once, without asking.** New buttons on 🛡 Check for dangerous ones: «don't delete» (the default), «from 90%», «from 80%». Switched on, the bot deletes such a comment, bans its author and only then sends the ringing card, with «✅ Right» and «↩️ Wrong, unban». Everything else still waits for your tap, and so does a message the model declined to judge. The bot needs the rights to delete messages and ban members; if something could not be done, the card says what.
- **What a report to Telegram needs, on the card.** Bots cannot report a message to Telegram, so the card for such a comment names Telegram's address, stopCA@telegram.org, the author's id, the link to the message and, for a sticker, its set.

### Fixed
- **Without the right to delete, 🗑 no longer says «Deleted».** Telegram's «message can't be deleted» was taken for «already gone»; now the bot asks for the right. 🔨 says so too when the author is banned but the message stayed, and keeps 🗑.

## 1.41.0 — 2026-12-22

### Fixed
- **A comment the model is not sure about is no longer dropped in silence.** «Fine, 60 % sure» used to count as fine, and nobody heard of it. Below 70 % the bot now sends a quiet card, «🟠 Comments: not sure, have a look yourself», with the usual buttons. These cards have their own line in the table on 🛡 Check for dangerous ones and do not count toward the accuracy.

### Changed
- **The check knows the «free crypto material, write to me in private» bait.** Such a comment has no link and no price, because the scam starts in the private chat; one of these got past the check.
- **The model sees what a comment answers.** The text of the post or message it replies to goes to the Claude API with it (the first 600 characters, @mentions masked, without who wrote it): an offer to write in private that has nothing to do with the post looks different from an answer to a question.

## 1.40.0 — 2026-12-22

### Changed
- **No row of buttons under the input field.** «🏠 Home» and «📖 How I work» are in Telegram's ☰ menu, left of the input field; only the owner sees it. The old row goes at the first start after the update, with one quiet note; if a phone still shows it, its buttons work as before.
- **«🏠 Home» under every message the bot sends by itself.** The home screen comes as a new message, the alert stays where it was. Comment and inbox cards keep only their own buttons.
- Something the bot does not understand is answered with the home screen, not only a hint. Switching the language no longer sends an extra message.

## 1.39.1 — 2026-12-20

### Fixed
- **«✅ Everything is fine» no longer stands above a security event in «🧾 Weekly summary».** The top line left the week's security events out, so a report could open with «fine» and say «🔴 password changed — was it you?» further down. With a 🔴 or 🟠 in the 🛡 section the report now opens with «See «🛡 Security» below», with the icon of the worst line, and «✅ Everything else is fine» under it. The home screen always showed them and has not changed.

## 1.39.0 — 2026-12-19

### Added
- **The database copy for your own server.** Optional; nothing changes until you give the service a public domain (Railway: Settings → Networking → Generate Domain, then redeploy). Then «📦 Backup now» also sends an address from which a server can take the fresh database every night. It is the Sunday copy: no keys, tokens or messages from 📥 Inbox. The address is a key itself, so keep it private; a new bot token changes it. Without a domain there is no such address.

## 1.38.2 — 2026-12-19

### Fixed
- **The day's run is finished by its retry.** When the first attempt of the daily run broke on the way (not a network that failed — the run itself), the retry an hour later collected the numbers and stopped there: no weekly report on a report day, no «unanswered» reminder, no Sunday backup, nothing pruned, no closing ping to the watchdog — the next thing the owner heard was the «run did not finish» alarm. The rest of the day is now done by the first run of that day that gets through, whichever attempt it is, and only once: a second run on the same day (a retry for one network, the catch-up after a restart) collects the numbers and repeats nothing. A retry that lands after midnight still belongs to the day it was started for.
- **📥 Inbox: people's mail comes while «Security emails» is switched off.** The switch in 🩺 Checks stopped the whole poll of the mail worker, so mail forwarded to `INBOX_TO` waited there and was deleted after 14 days. The worker is now always asked; the switch decides only whether security notices are read. Switched off, they stay on the worker as before — except when a whole batch of 50 is security mail: that batch is dropped unread, or it would stand in front of people's mail for good.
- **📥 Inbox: a wave of messages no longer means a Claude request each.** Three bounds: a message past the contact bot's rate limit (over 5 in 10 minutes) is kept as before and not sent to Claude; someone whose last two messages Claude filed as spam (or whose last two mails as service mail) is filed the same way without a request for the next 24 hours — never a person you answered or whose card you closed with «✅ Done», never your own test message, and never a message from an order link (`consulting`, `collaborate`); and Claude sorts at most 100 new conversations a day (`INBOX_DAILY_LIMIT`, 0 — no limit). Past the limit nothing is lost: the rest come as «📥 New» cards, and the bot says so once, with what to do.
- **Comment check: two failures at once count as two.** The «check is not working 3 times in a row» alert counted failures by read-then-write, so two comments failing side by side could count as one and the alert came late.

Nothing else changes on the screens. For whoever runs or builds the bot:

- **Setup skill 1.4.0** knows 📥 Inbox: the second bot at @BotFather, the token in the chat, the link labels, the mail address — `references/inbox.md`, written from docs/connect/inbox.en.md. Take the new `install-social-tracker.zip` from this release.
- **Mail worker:** `npm test` found no tests on Node 22 and 24 (`node --test test/` takes the directory for a file there); it names the files now. CI was not affected — it runs the coverage script, fixed the same way. The worker's code is unchanged: nothing to deploy.
- **Tests are quiet for a reason.** The suite no longer hides every `DeprecationWarning`: three known ones from libraries are named one by one, anything new shows up. The backup check and the tests close the SQLite connections they open (about a thousand «unclosed database» warnings a run). `asyncio_default_fixture_loop_scope` is set.
- **CI:** the workflow's token reads the repository and nothing more unless a job asks (`permissions: contents: read`; the image job keeps its `packages: write`).
- Removed what nothing called: `_cap` and `_titled` in `bot/ui.py`, `_delta_str` in `bot/reporter.py`.

## 1.38.1 — 2026-12-17

### Fixed
- 📥 Входящие: the owner's own message to the contact bot always comes as a card at once (silent unless it is an order). Claude had filed a one-word «проверка» as spam, so the first live check showed nothing but «спам — 1»; any other non-urgent test would only have reached the daily line.

## 1.38.0 — 2026-12-17

**📥 Inbox: everything people write to you from your sites, in one list.** Optional; nothing changes until you connect it.

- **A bot for your sites.** Create a second bot at @BotFather and send its token in the chat (⚙️ Settings → 📥 Inbox → «🔑 Connect the bot») or set `INBOX_BOT_TOKEN`. People write to it — the «Write in Telegram» button on your site — and it greets them, says once an hour that it got the message, and takes text only. A link label, `t.me/yourname_bot?start=consulting`, says where the person came from: `consulting` and `collaborate` are orders, `foundyou`, `fingerprint`, `tofsdevops`, `socialtracker` name the project, `thanks` is the feedback page.
- **Cards.** With a Claude key each message gets a category and a project: a 🤝 order comes at once and rings, a 🐞 bug at once and silently, questions and thanks as a line in the daily «unanswered» message, spam and service mail only as a count. Without a key everything comes at once. Quiet hours and «🔕 Mute» hold the cards; they come when allowed. A follow-up comes as a reply to the same card; over 5 messages in 10 minutes are kept, not posted one by one.
- **Answering.** A reply to the card goes to the person from the bot for your sites and closes it; the card also has «💬 Draft» (in your voice, with a Claude key), «👤 Write directly» (opens their chat when they have a @username) or «🤝 Invite to DM» (the bot sends them your @username), «✅ Done» and «🚫 Spam» (after a confirmation; whatever they send next is set aside). Writing again within 14 days of your answer opens the card again. A message unanswered for over a day is one line in the same daily 🟠 message as the unanswered comments.
- **Mail.** The mail worker takes a second address, `INBOX_TO`: forward copies of people's mail there and they come as cards too, with the sender's address to copy, «💬 Draft» and «✅ Answered». The worker needs an update by hand — `sh mail-worker/update.sh --deploy`.
- **What is kept and sent.** Only the text and the label go to Claude — no name, @username, id or address. Texts are wiped after 90 days without activity, records after a year; the inbox and the bot's token never reach the Sunday backup. Step by step: docs/connect/inbox.en.md.

## 1.37.0 — 2026-12-16

«Looks like a hijack» means a hijack now: the bot writes it only when one account shows two signs within 6 hours and at least one is strong — say, a new sign-in and, 25 minutes later, a changed password: «🔴 Google: looks like a hijack — new sign-in to the account, 25 min later password changed». The signs are kept with their time, so a pair adds up across a restart; one event from two sources (a mail and the API) counts as one sign, in the pair and in «(and N more)». An account is a network: two accounts of one network whose mail goes to one mailbox add up together. One sign alone happens to you too: a strong one — a changed password, email, phone or 2FA, a new key, token or admin, a link in a description — rings as 🔴 «was it you?»; a password reset request is 🟠 and silent now, like a new sign-in. A new channel owner is still «looks like a hijack» alone. Single signs already logged as «looks like a hijack» read as «was it you?», on 🛡 Security and on the home screen. After the update the bot says once, in «Since the update I work differently», how the rule changed.

Every 🔴 security alert carries a «✅ It was me» button and what to do now: the network's account recovery page (only pages that opened when checked; none is guessed for LinkedIn, X or TikTok) and three steps there. «✅ It was me» marks the event as yours, its 🔴 partner too; the same event of this account comes without sound for the next day (a new channel owner always rings), and 🛡 Security shows how many 🔴 of the last 90 days were yours.

With a GitHub token of your own login (`GITHUB_TOKEN`) the profile check also watches the account itself every half hour: a new SSH key, a new email address or a changed primary one, two-factor turned off — each 🔴 «was it you?». Each needs its own scope: classic `read:public_key`, `user:email`, `read:user` (fine-grained tokens cannot read the 2FA state). What the token cannot read is not compared; without a token, or with a token of another login, nothing changes. Step by step: docs/connect/github.en.md.

## 1.36.0 — 2026-12-16

A 🟠 alert (needs doing, not today) is short now: the headline and what to do. Nothing new is collected and no new settings.

- **«ℹ️ Details»** under a 🟠 alert grows the same message to the whole: what it means, what it usually is, the quoted email subject, the link, the list of breaches, the technical line. The button goes after the tap, the others stay. This covers every 🟠 built the one alert way — a follower drop or a bot influx, a failed collection, a profile change, a new sign-in and other 🟠 security mails, a broken profile link, an email breach, the mailbox and the comment check, a push the site did not take.
- **A 🔴 alert is whole, as before**, and so is anything that rings, a recovery, a ⚠️ and an ℹ️.
- **In a digest** a held 🟠 is one line, as before; its «ℹ️ N» sends the whole.
- **The whole is kept** for the last 500 alerts (a new table, `alert_details`), never goes into the Sunday backup, and a button from before a restore never opens another alert. If the database cannot keep it, the alert comes whole.

## 1.35.0 — 2026-12-16

Plainer words and fewer screens. Nothing new is collected: the same facts read as sentences, and each thing has one place.

- **Home screen.** The Telegram line says who joined and who left over the week; the channel line keeps posts and reactions. Every line counts the week, never a month. The comments waiting for you say how many and where. The home buttons: «🔄 Refresh» / «🧾 Weekly summary» «🛡 Security» / «📣 Channel» «💬 Comments» «🩺 Checks» / «🔕 Mute…» «⚙️ Settings»; reputation and «📈» are no longer on it — reputation shows there only when a source needs you.
- **Reputation reads as sentences** in the report and on 🔎 Reputation: how many times AI assistants opened your pages and how many times people searched for your name and products, against the week before; zeros are left out.
- **The security checklist is gone.** It could never see most of what it asked about, so it filled up halfway and nagged. Connecting a network now brings one tip instead — turn on 2FA and keep the backup codes, with a link to that network's settings page (for LinkedIn, which has no backup codes, 2FA by an authenticator app or SMS; for Telegram, the cloud password and its recovery email). Security emails, breaches, the link check and the profile changes stay. A bot that had the checklist on says so once after the update; the old checklist buttons open 🛡 Security, and the stored answers are wiped.
- **🛡 Security is the security hub**: the last 7 days' events, one line per kind and network with a count, 🔴 first, then where the bot learns from — security emails, breaches, the link check — each with its button. Those three left 🔌 Connections. In the weekly report, the 🛡 section is the events.
- **📈 Trends is «📈 30 days»**, under the report: the chart and the by-day table.
- **The month rides with the week.** The first scheduled report after a month ends carries a «🗓 And for November» section (the quiet week's one line too); there is no message of its own on the 1st. The report on a button does not carry it.
- **One word for refresh**: «🔄 Refresh» on home, on 🔎 Reputation and on 🔓 Email breaches; the watchdog's test is «📡 Check the link».
- **«📖 How I work»** replaces «📖 What I do» and «❓ Icons»: two buttons under the input field now. The old buttons open the new screen.
- **🔌 Connections** (⚙️ Settings → 🔌 Connections) is one grid, two a row, with the state on each button: ➖ connects, ✅ 🟠 ⏳ change or remove.
- **⚙️ Settings.** «🔔 When to write» «🗣 Language» / «🔌 Connections» «🩺 Checks» / «📦 Backup now» «🏠 Home». Report days, time, time zone, the quiet week and quiet hours are on one screen, «🔔 When to write»; settings show it in one line. «Short when unchanged» is now «A quiet week in one line».
- **«🩺 Checks»** replaces «🩺 All statuses» and «🧩 Monitors»: every check with its state and its switch, from the home screen and from ⚙️ Settings.
- **«💬 Comments»** replaces «💭 Unanswered» and the channel comments screen: the comments waiting for your reply, then a line on the check for dangerous ones; that check's own screen is «🛡 Check for dangerous ones».

Buttons and links in old messages still open the right screen.

## 1.34.0 — 2026-12-16

A new sign-in to an account is 🟠 and silent now. It used to come as 🔴 «looks like a hijack», with sound even at night, for every sign-in from a new browser or phone. Such a mail cannot tell you from a stranger, and nearly always it is you. Like a login code, it comes at once without sound, and during quiet hours or a mute it waits for the digest. A changed password, email, phone or 2FA and a new key are still 🔴. Sign-ins already logged as «looks like a hijack» read as 🟠 too, on 🛡 Security and on the home screen. After the update the bot says once, in «Since the update I work differently», that the sign-in mail moved from 🔴 to 🟠.

Videos, posts or public repositories vanishing at once are still 🔴, but the line asks «was it you?» instead of saying «looks like a hijack»: hiding or deleting your own repositories is the usual cause.

The home screen shows the same security line once, with ×2, ×3 and the newest day, instead of repeating it.

## 1.33.1 — 2026-12-16

Site delivery and fresh counts are reported separately. A partial, deferred or undated delivery no longer certifies fresh numbers. Changing the receiving URL or rotating the Telegram bot token starts a new delivery history. The short weekly report no longer hides missing confirmations. Chat backups omit site delivery history. Existing receipts without a receiver identifier stay hidden until the next push.

The pause for reply examples is stored independently from the examples. A pause from an older backup is preserved. Only an explicit resume enables saving again.

## 1.33.0 — 2026-12-16

Weekly comparisons require two distinct, recent enough readings. An incomplete comparison shows the measurement date. Each count in a site delivery carries its own time, source and freshness. Settings show the site's per-network receipt. Update the receiving site before the bot.

Closing a waiting comment clears its content, context and link. You can delete draft examples and pause saving them in Unanswered. New chat backups omit examples, and restoring an older backup skips them. Restoring a backup in which saving was paused pauses it here too and deletes examples collected before the restore.

## 1.32.3 — 2026-12-15

Mail worker and IMAP outage notices retry on the next poll if Telegram refuses them. A queued notice counts once. Recovery messages retry too and keep the length of the outage they report, even if mail fails again before they get through. Logs omit message previews and malformed mail contents. The worker update script prints its diagnostics in UTF-8 locales on macOS.

## 1.32.2 — 2026-12-14

Maintenance; nothing changes on the screens, in the alerts or in the settings.

- **The Claude library is 2.17.0** (was 2.14.0): the comment check and the reply drafts talk to Claude through it.
- **Security mail worker: a mail is never lost when Cloudflare KV refuses to store it.** The worker already worked this way — a failed write (KV down, or the day's free-plan writes spent) makes Cloudflare answer the sender with a temporary error, and the sender delivers the mail again later. Now a comment in the code says why and a test fails if someone «fixes» it into accepting the mail; its README explains the limits. No change in behaviour: the deployed worker needs no update.

## 1.32.1 — 2026-12-09

**What TofsDevOps and SocialTracker each wrote for themselves now lives once, in botkit 0.2.0.** Nothing changes on the screens, in the alerts or in the settings.

- **A pull request title can no longer stall the weekly check.** The Dependabot title pattern tried every split of a long run of digits — a second per 20 000 of them, on text anyone can put into a pull request on a public repository. botkit's pattern (the one TofsDevOps already had) runs in linear time.
- **A new build of the same base image is named by its digests** in «Ждут твоего решения»: «python 9aaa474→22eafb3» instead of the cut title.
- **Internal:** escaping someone else's text (`clean`, `defang`, `esc`), the notification priorities and the rule of what waits for quiet hours and a mute, the quiet-hours and mute-duration parsers — botkit's now; `bot/monitors`, `bot/ui`, `bot/summary` and `bot/notifier` hand them out under the old names.
- **botkit comes from PyPI** (`morgunov-botkit==0.2.0`; the import is still `botkit`) instead of a release wheel's URL: `pip-audit` checks it with no exclusion, and Dependabot brings its new versions.

## 1.32.0 — 2026-12-09

**The reputation details are one tap from the line you see.** The home screen and «🧾 Итоги недели» showed one reputation line, and the details — the top queries, the AI assistants, the most visited site — came only as a message of their own from «📨 Отчёт сейчас», three screens deep in 🔌 Подключения. Now they live on the 🔎 Репутация screen, and both places lead there.

- **🔎 Репутация shows the last week in detail**: a line a source (queries with clicks and the top ones, the assistants by agent and the most visited site), why a source did not answer, and whose week is late; then the sources, the brand words and the keys as before. The bot keeps what each source found with its numbers (`rep_last`), so the screen asks nothing again; a record from before this version shows the totals until the next report day.
- **«🔄 Обновить цифры» replaces «📨 Отчёт сейчас»**: it asks the sources, redraws the screen in place and deletes its «⏳» message — no report of its own any more. The follower growth that message carried is on the home screen already.
- **Home screen**: while it shows the reputation line, a «🔎 Репутация» button sits beside «📈 Динамика» and «🛡 Безопасность»; a failed source no longer adds a second «⚠️ 🔎 Репутация» on top then.
- **«🧾 Итоги недели»**: while the report has a «🔎 Репутация» section, a button under it opens the details. More than three buttons under a message now go two a row — four in one were cut on a phone.

## 1.31.0 — 2026-12-09

**No comment left without your answer or reaction.** In the Telegram channel, on YouTube, on Instagram and in your GitHub repositories, the bot keeps a list of the comments you have neither answered nor reacted to, and once a day, with the daily check, one 🟠 message names those that have crossed 8 hours without an answer since the last reminder, with a count of the older ones still waiting — never a message per comment, and no message when nothing new is late. The bot publishes nothing itself ([how it works](docs/connect/replies.en.md)).

- **What counts as an answer**: Telegram — your reply or reaction in the discussion group (as the channel, an anonymous admin or another admin of the group too; the bot must be an admin there, no Claude key needed); YouTube — the channel's reply in the thread; Instagram — your account's reply; GitHub — your comment, review or reaction on an open issue or pull request you did not write, discussions with `GITHUB_TOKEN`. Bots are not counted. The YouTube and Instagram APIs show no likes or hearts: «✅ Всё отвечено» clears the list after a confirmation.
- **«💭 Без ответа»** on the home screen: the waiting comments, oldest first, with a link, a message's worth at a time («Следующие →»), and where each network was read from (when, no access, no token). The attention block has a line «Без ответа дольше 8 ч» while there are such comments; 🩺 Все статусы has the monitor's line.
- **«✍️ Черновики ответов»**: with the Claude key of the comment check, drafts for the six oldest comments in one request, in your voice — the request carries up to 40 of your earlier replies, which the bot collects as you answer. In the comment's language, short, a note in square brackets where only you know the answer, no draft for spam. The author's name, @username and id are never sent; an @mention inside a text goes as `@…`. The spend shows with the comment checks.
- **«🔎 Собрать прошлые»** reads the whole history of YouTube, Instagram and GitHub within the quotas (2,000 YouTube threads, 500 Instagram posts, 1,000 issues); what it finds goes to the screen, not to the reminder. Telegram's history is not in the Bot API: `scripts/unanswered_history.py` reads it with your own account (Telethon, on your computer, prints only).
- **Instagram** needs the `instagram_manage_comments` permission on the token; without it the screen says so and how to add it. A deleted post's comments leave the list after a day.
- **«Комментарии без ответа»** in 🧩 Мониторинги, on by default. A comment still waiting 90 days after the bot recorded it leaves the list with its text wiped; the backup and the restore carry the list.
- **No ceiling on lines of code**: the `botkit.loc` check is gone from CI, `land` and `pyproject.toml`.
- Setup skill 1.3.0: unanswered comments among the optional connections.

## 1.30.1 — 2026-12-09

Docs only; the bot is unchanged since 1.30.0. The Railway listing named «four networks» in its list of what the bot does: it now names all five — Telegram, YouTube, Instagram, LinkedIn and GitHub.

## 1.30.0 — 2026-12-09

**GitHub is a network of its own: followers in the report, new stars and achievements in the chat.** No more opening the profile to see whether a repository got a star or a new badge appeared. 🔌 Подключения → «➕ GitHub» → send your login or a `github.com/login` link: no key, everything the bot reads is public ([step by step](docs/connect/github.en.md)).

- **Followers** like every other network: the home screen, the weekly report, drops and milestones, 🩺 Все статусы, the site push (`"github": N`) and the TofsDevOps lines.
- **«Звёзды GitHub»** in 🧩 Мониторинги (on by default): one message on the day of the collection when something was added — «⭐ GitHub: +4 звезды — repo +3 (120), other +1 (8)», «🍴 GitHub: +1 форк — …», «🏅 GitHub: новое достижение — Pull Shark ×3». A star taken back is not news; connecting only remembers what there is. The bot knows how many starred, not who.
- **The weekly report** under GitHub: the stars with their change over the week, and the week's achievements.
- **Profile integrity** watches the name, bio, link and the number of public repositories: a new link in the bio and a mass drop of repositories (3 or more and at least 10 %) are 🔴 «похоже на взлом». The avatar is not watched: its address stays the same when it changes.
- **Achievements have no API**: they are read from the profile page once a day; a page GitHub redraws reads as unknown, never as «every badge is gone».
- **Security emails** from GitHub now count as GitHub's in its hygiene checklist (🛡 Безопасность).
- `GITHUB_USERNAME` in `.env` works too. `GITHUB_TOKEN` (already used by the update watch) only lifts the anonymous limit of 60 requests an hour; the bot needs about a dozen.
- Setup skill 1.2.0: GitHub among the networks.

Ceilings: code 12184 → 12416 (the network, its news monitor and the connection step), locales 1978 → 2008, tests 8659 → 8804.

## 1.29.0 — 2026-12-08

**The security mail worker has its own line next to the networks in TofsDevOps.** Before, a silent worker was told only in this chat; now the same screen that shows your sites and networks shows it too. Nothing to set up: the line appears when the worker is connected (🔌 Подключения → ✉️ Письма безопасности) and the watchdog address is a TofsDevOps one.

- **«Почта безопасности»**: «воркер отвечает, последнее письмо 3 дн. назад» (or «писем ещё не было»); 🟠 from the second failed poll in a row; 🔴 after six failed polls in a row (~30 minutes, polled every 5) — the same moment this bot rings about it. If no poll has run at all for 30 minutes (the bot's own polling stalled, not the worker), the line stays 🟠 and says how long. Only the worker's mail counts as «last mail», not the separate mailbox's.
- No worker connected, or its monitor switched off in 🧩 Мониторинги: no line.

Ceilings: code 12137 → 12184, locales 1969 → 1978 (the line and its English), tests 8600 → 8659.

## 1.28.1 — 2026-12-07

**The log says which build runs and how much to say.** What the bot collects, checks and writes to the chat does not change.

- **`LOG_LEVEL`**: `DEBUG`, `INFO` (the default), `WARNING` or `ERROR`. Anything else reads as `INFO` and does not stop the bot.
- **A start line with the version and the commit** (`Bot starting: SocialTracker 1.28.1 (commit …)`) and **a stop line**, so the Railway log shows which build came up and when it went down.
- **One line format with TofsDevOps**: `time [LEVEL] logger: message`.
- **Docker Compose caps the log**: three files of 10 MB (`logging:` in `docker-compose.yml`); before, Docker's json-file log grew without a limit.
- **mail-worker keeps its own lines in Workers Logs** (`[observability]` in `mail-worker/wrangler.toml`), so a rejected sender can be read back later, not only in a live `wrangler tail`. Invocation logs, a line per mail with its headers, stay off. It takes effect at the next `npx wrangler deploy` of the Worker.
- Two silent `except` blocks catch only what is expected: a failed IMAP `LOGOUT` and a bot that is not initialised yet.

Ceilings: code 12132 → 12137 (`LOG_LEVEL`, the stop line), tests 8596 → 8602.

## 1.28.0 — 2026-12-07

**Railway knows when the bot is up, and healthchecks.io knows how the daily run went.** No new settings for the bot; `PORT` is Railway's own.

- **`GET /health`** for the hosting's healthcheck: 503 while the bot starts, `{"status":"ok"}` once it polls Telegram, 503 again while it stops. Served only when `PORT` is set (Railway sets it); one route, nothing in the answer, nothing in the log per request.
- **⏱ Сторож on healthchecks.io** (hc-ping.com or a self-hosted server) hears `/start` before the daily collection and, after it, a ping with one line — `platforms ok: 3, failed: 1 (instagram)`: counts and the names of the networks that failed, no accounts or keys. A run that breaks sends `/fail` with the error masked like a log line, without any URL query, at most 2 KB — healthchecks.io writes at once instead of after the grace time. A retry an hour later closes its own `/start` with a ping. A TofsDevOps address keeps its protocol: no `/start`, no `/fail`.

Ceilings: code 12058 → 12132 (the health endpoint and the healthchecks.io signals), tests 8492 → 8596.

## 1.27.1 — 2026-12-02

A follow-up to 1.25.5. No new settings, keys or requests.

**🔗 Проверка ссылок**
- **A typo of a short brand is caught again.** 1.25.5 stopped comparing words shorter than six letters with a brand by one letter of difference, because that read mail.ru as Google and avto.ru as Авито — and with it went `gmial.com`, `appple.com`, `steaam.com`. For a word of four or five letters (gmail, apple, steam, avito, tbank, payme, ozon, uzum) two slips are 🟠 now: two neighbouring letters swapped, and one letter typed twice. Neither makes another real word, so mail.ru, avto.ru, stream.com and bank.ru stay clean. A letter dropped or replaced in a short word is still not judged.

## 1.27.0 — 2026-12-02

**Every screen by the rules of «🧾 Итоги недели».** The weekly report was rebuilt in 1.21–1.22: one fact once, a fact a line, what needs you first, nothing about what is off, one name for one thing, dates in words. The rest of the bot had not caught up; an audit of every screen found one bug and a list of places that broke those rules.

- **Fixed:** in 🧩 Мониторинги «Утечки почты — не подключено» pointed to «🔌 Подключения → 🔎 Репутация». It names its own screen, 🔓 Утечки почты.
- **«🔄 Бот обновился» is one line about the version** — «🔄 Бот обновился: 1.26.0 → 1.27.0» — and comes when the version changed. The commit hashes, Python and the packages that changed are for whoever keeps the code: listed, and told between versions, only while «Для разработчика» is on in 🧩 Мониторинги. Until now every owner got them after every merge.
- **One week everywhere.** 📈 Динамика counted from Monday, the home screen the last 7 days, the report 7 whole days. Now all three show the report's week and its numbers: «📅 Неделя · 25 ноя – 1 дек», a network a line with «+41 (+0,8%)».
- **The home screen:** a network's line is its number and the week's change (else the month's); the sparkline «▁▂▄█», which nothing explained and the report dropped in 1.21, and the day's change are gone. «✏️ Ввести число LinkedIn» is gone too: the number is typed in on 💼 LinkedIn, and the home screen leads there when it is missing or stale.
- **One button per thing.** 🔌 Подключения is on the home screen only (was also in ⚙️ Настройки); 🌍 Часовой пояс in ⚙️ Настройки only (was also inside 🕗 Время отчёта); 💬 Комментарии under 🔌 Подключения only (was also in 🛡 Безопасность, with two «←» buttons); «🔕 Помолчать…» on the home screen only (🔔 Когда писать keeps the quiet hours); a check is switched in 🧩 Мониторинги only (📣 Канал and 💬 Комментарии had a switch of their own). On 🔌 Подключения Instagram and LinkedIn have one button each: «✏️ Сменить аккаунт» / «✏️ Сменить профиль» moved to their screens.
- **✏️ changes a thing; a number typed in is 🔢** — «🔢 Ввести число вручную», «🔢 число вручную». ✏️ used to mean both.
- **One word for the mute:** the button «🔕 Помолчать…», the state «🔕 Молчу до 08:00», the way back «🔔 Снова писать», under an alert «🔕 Помолчать 8 ч» (were «Тишина до», «Снять тишину», «Тихо 8 ч», «пауза»). Pressing it says so once: a toast, and the home screen's own line — not a note above the screen as well.
- **🩺 Все статусы:** the first line counts in words — «✅ 8 в порядке · посмотреть: 1 · ждут: 2» — instead of four icons with numbers; «ℹ️ Версия» (it is in ⚙️ Настройки) and «ℹ️ Пишу сразу: паузы и тихих часов нет» are gone, and so is «➖ Отправки наружу — не заданы». A check that waits for its first run says when it will run («проверю при ежедневном сборе»).
- **🧩 Мониторинги** lists the checks alone — the networks are 🔌 Подключения's — and each state is on its button, not in the line above it as well. «Для разработчика» is not listed (here and in 🩺) where the hosting switched the update watch off: that was «нужно: слежение за обновлениями — его выключили в настройках хостинга».
- **«🗓 Итоги месяца»** lost «🏆 Лучшая платформа» and «🐌 Слабее всех», as the weekly report lost its leader line in 1.22.0: a network a line with «+100 (+11,1%)».
- **Plain words.** «проверка писем молчит» for «замолчавший почтовый воркер» (everyone read it, with or without a worker); «Telegram боту не сообщает» for «Bot API не отдаёт»; no double dashes in a line. 🔎 Репутация, 🔓 Утечки почты and ⏱ Сторож start with their state, the explanation follows and is shorter; «📖 Что я умею» no longer lists every button of the home screen, and the greeting no longer promises «все команды».
- **Dates in words on every screen and in every alert** — «сб 5 дек в 08:00», «проверено 30 ноя», «Действует до 11 янв 2027» — as the report writes them. The tables of «📋 По дням» keep «01.12»: a column of digits.
- **«✅ Сейчас всё в порядке»** is the report's first line when nothing needs you now but the week below says «⚠️ Пропускал сбор»: the two read as a contradiction.

Ceilings: code 12174 → 12058, locales 2042 → 1969, tests 8495 → 8492. Setup skill 1.1.9 (the LinkedIn number and the Claude key are reached through 🔌 Подключения).

## 1.26.0 — 2026-12-02

**Buttons only.** The bot was already run with buttons; the typed commands were a second way to do the same, and most of what they did had a button for months. They are gone, and so is the support for the menus of 1.0–1.4.

- **Two commands stay**: `/start` and `/restore` (a reply or a caption to a backup file). Anything else typed — `/now`, `/settime`, `/mute`, `/setcookie`… — gets the hint that points at the three buttons under the input field.
- **Every message that named a command now names the button.** «пришли новый через /igtoken» is «пришли новый: 🔌 Подключения → 📸 Instagram», the checklist is «🛡 Безопасность», a first LinkedIn number read by cookie is entered with «✏️ Ввести число вручную» instead of `/linkedin N`. «📖 Что я умею» no longer ends with the list of commands.
- **What only a command could do is gone with it**: a report time between the minute buttons (`/settime 08:37`), a mute of any length (`/mute 30m`, up to 7 days — the buttons offer 1, 4 and 8 hours and a day), `/history` with a number of days of your own (the table has 7, 14, 30 and 90).
- **Buttons of very old menus** (1.0–1.4: «📊 Меню», «🔄 Обновить», «🔕 Тихо 8 ч» under the input field, the inline «menu», «stats», «week», «history», «❓ Помощь») answer «Кнопка устарела — вот главная» or the hint, and bring the current keyboard.
- A secret typed after a command while the bot was down is no longer a case: secrets are sent only in a step opened by a button.

## 1.25.5 — 2026-12-01

What a review of 1.24 and 1.25 found, fixed. No new settings, keys or requests.

**🔗 Проверка ссылок**
- **mail.ru is not «a site dressed up as Google».** A site one letter from a brand's word read 🟠: mail.ru and email.com as Google («gmail»), avto.ru as Авито, stream.com as Steam, bank.ru as Т-Банк. The one-letter rule now needs a word of six letters or more; a short word still counts when it stands whole in the address («gmail-login.ru») or is written with look-alike letters.
- **A link's text that is a phrase is not an address.** «Читать на vc.ru» leading to vc.ru read 🟠 «текст ссылки — одно, а ведёт на другое»: any text with a dot in it was compared as a site. Now only a text without spaces is.
- **google.top is not Google's site.** A brand with country sites (Google, Яндекс, Amazon) had its word accepted in any zone, so `google.top` and `yandex.click` got no warning — and, counted as the brand's own platform, lost URLhaus's verdict as well. Only a country's zone counts now (`google.de`, `amazon.co.uk`); the rest read 🟠 like `paypal.xyz`.
- **VirusTotal on a shared site judges nothing.** Its verdict is about the whole domain, so a harmless link on a file host — catbox.moe, mediafire.com — could read 🔴 for other people's uploads. On a site anyone uploads to it no longer decides, as URLhaus since 1.25.3.

**🔓 Утечки почты**
- **A breach whose name holds an account word is still a breach.** HIBP's mail «…pwned in the Verifications.io data breach» was taken for its account mail («verification») and reached you as ℹ️. «pwned» in the subject now decides first, and the account words count as whole words only.
- **An address added later gets a quiet first check.** Its breaches of years ago came as «🟠 Почта в новых утечках». Now they come once as a list, like the first check; 🟠 is for a breach that appeared since the address was last looked up.
- **An address taken off the list leaves the screen at once**, not after the next weekly check.
- «🔄 Проверить сейчас» pressed on an older screen, with the key or the addresses gone, says so and shows the screen as it is.

## 1.25.4 — 2026-12-01

Docs and the setup skill only; the bot is unchanged since 1.25.3. What 1.24 and 1.25 added — 🔓 Утечки почты and 🔗 Проверка ссылок — was in the README's feature list and in its own guides, but not everywhere the bot is described.

- **The one sentence** (`README.md`, `README.ru.md`, the GitHub description) names the email breaches and the link check: «spots signs of a hijack and your email in data breaches, checks comments and suspicious links».
- **Privacy, said exactly** (`README*.md`, `docs/SETUP*.md`, `SECURITY.md`): Yandex gets the address without the part after «?», URLhaus the site's name, VirusTotal the domain; two requests go out with nothing connected — the domain of a link you send to rdap.org, and the weekly requests to the sites your profiles link to. `SECURITY.md` lists the HIBP key and the four link-check keys among the secrets and has a paragraph on what the two checks send.
- **What it costs** (`docs/SETUP*.md`, `docs/WHY*.md`, the Railway listing): the weekly breach check is a paid HIBP key, from $4.39 a month; HIBP's own emails and the link check are free.
- **`docs/FEATURES*.md`**: the secrets kept in the database include the Claude key, the mailbox password, the mail-worker token, the HIBP key and the link-check keys; «When it writes» has the breach alerts; the report example shows a password marked by a button as «больше года», as 1.22.2 reads it.
- **`docs/connect/linkcheck*.md`**: 🟠 also when URLhaus sees malware handed out from the site or VirusTotal's engines doubt the domain, and only the exact link counts on GitHub, Dropbox and other shared sites (1.25.3); the domain's age comes from VirusTotal too; Google's answers stay in memory as long as Google allows.
- **`docs/RAILWAY_TEMPLATE.md`**: both checks in the description, the use cases and the optional keys. Railway keeps its own copy — paste it into the template's Marketplace → Overview.
- **The setup skill 1.1.8** offers the email breaches and the link check after the first network, with a reference page for each.
- The tests fake HIBP and the link databases with a session object, not a local server: `README*.md`, `CLAUDE.md` and `CONTRIBUTING.md` say so.

## 1.25.3 — 2026-12-01

- **🔗 Проверка ссылок: github.com is not «suspicious».** URLhaus is asked about the host. For github.com it answered with 100 malware files of other users, so the owner's own GitHub link read 🟠 «с этого сайта сейчас раздают вредоносные программы». On a platform anyone uploads to, only the exact link counts now. That covers the brands' own sites, GitHub, Dropbox, Discord, Mega, file hosts and shorteners. A dedicated site with malware files online still reads 🟠.

## 1.25.2 — 2026-12-01

- **🔗 Проверка ссылок: Google Safe Browsing works with a real key.** 1.25.0 asked `hashes:search` for JSON (`$alt=json`). Google refuses that with «Unsupported Output Format» once the key is valid. A wrong key's error still comes back as JSON, which is the only case the release was checked against before shipping. The owner's real keys found it in the log 1.25.1 added. The bot now reads Google's protobuf answer: a few lines of wire-format reading, no new dependency, with the field numbers of `google/security/safebrowsing/v5/safebrowsing.proto`. It reads Google's protobuf errors too, so a refused key still says why. JSON is read as well, should Google ever send it.
- The tests use Google's real binary answer to a wrong key, and answers built from the published proto: packed attributes, and the empty message that means «nothing listed».

## 1.25.1 — 2026-12-01

- **🔗 Проверка ссылок: a Google key the bot refuses says why.** The owner's first Safe Browsing key came back «ключ не подходит» — the one answer for every refusal. The bot now reads the reason from Google's error (`google.rpc.ErrorInfo`), and each one says what to change:
  - a key Google doesn't know: copied in part, or too new — a key takes up to 5 minutes to work;
  - a key not allowed the Safe Browsing API in its «API restrictions»;
  - a key restricted to sites, IPs or apps (the bot needs «None»);
  - an expired key;
  - the API not enabled in the project.
- The refusal is also logged, without the key. So is any database that does not answer.
- Checked against Google itself: the v5 `hashes:search` answers JSON with `$alt=json`, and protobuf without it.

## 1.25.0 — 2026-12-01

**🔗 Проверка ссылок.** Send the bot a link, or forward a message with one, and it answers whether the link is safe to open (the owner's request, 2026-12-01). It checks plain links, links hidden under text, and the URL buttons under a forwarded message, where scams hide them — up to three at a time. Outside an input step, any message with a link is now a link to check; text without one still gets «Не понял».

**The bot never opens the link** (the owner's choice): a one-time link would burn, and a phisher would learn about the tap. So the answer never says «safe»:

- 🔴 a database lists it, or it is code (`javascript:`) instead of an address;
- 🟠 the address poses as a known service, the domain is under a month old, or the link's text shows another site;
- ✅ «not found in the databases», with the note that new phishing reaches them hours later;
- ℹ️ «nothing suspicious in the address itself» without keys, or «can't see where it leads» for a shortener.

**The address itself**, with no key (`bot/linkcheck/address.py`):
- 24 brands phishing dresses up as, from Google, Telegram and PayPal to Госуслуги, Сбер, Т-Банк, Uzum and Payme. It catches digits for letters («paypa1»), Cyrillic for Latin («раураl»), one letter off («gooogle»), the brand plus a word («telegram-premium»), and the brand as a subdomain of someone else's site («accounts.google.com.verify-login.ru»).
- Letters of two alphabets in one name, an IP instead of a name, an «@» for show.
- Shorteners and free hosting are noted. The domain's age comes from RDAP (`rdap.org`); under 30 days is 🟠.

**The databases**, all free, each on the owner's own key sent in the chat on 🔌 Подключения → 🔗 Проверка ссылок. Each key is tried with a test request and deleted from the chat; «⏏» removes it. Each database gets the least it needs:
- **Google Safe Browsing**, v5 `hashes:search`: only four-byte prefixes of the SHA-256 of the address's expressions. Canonicalization follows Google's spec, tested on its examples. Answers are cached for Google's `cacheDuration`. Details marked CANARY or FRAME_ONLY are disregarded, as the spec says. Under a Google warning: Google does not guarantee its data.
- **Yandex Safe Browsing**: the address without its query and fragment, with «Проверено Яндексом» as its terms require.
- **URLhaus**: the host only. Whether the exact link is among its malware links is compared in the bot. Its Spamhaus DBL listing counts too.
- **VirusTotal**: the domain only, since it adds whatever it is asked about to its dataset. 2+ engines is 🔴, 1 is 🟠.

A database that doesn't answer is named under the verdict (⚠️). The keys are secrets like the others, out of the backup and the log. Links and answers are not stored.

Also: «📖 Что я умею» names 🔓 Утечки почты (1.24.0) and the link check. New guide: [docs/connect/linkcheck.md](docs/connect/linkcheck.md) ([English](docs/connect/linkcheck.en.md)). The privacy table names the five hosts; the setup table, README and FEATURES name the feature.

## 1.24.0 — 2026-12-01

**🔓 Утечки почты — Have I Been Pwned.** Whether the owner's email addresses are in a database leaked from a hacked site, by [Have I Been Pwned](https://haveibeenpwned.com) (HIBP). Two ways in, and they work together:

- **Free:** subscribe the addresses at haveibeenpwned.com/NotifyMe and add `noreply@haveibeenpwned.com` to the filter that forwards security emails. A breach notice is 🟠 «почта в утечке данных» with what it means and what to do. It is recognised only from HIBP itself: «breach» and «pwned» from any other sender are not HIBP's finding, and HIBP's account mail (verifying an address, a subscription bought or ended — subjects taken from real mail) is not a breach. There is no sample of a breach notice yet, so it is matched by «pwned» or «breach» in its subject; anything else from HIBP still arrives as ℹ️.
- **With an HIBP API key** (the Core 1 plan, from $4.39 a month), sent in the chat on 🔌 Подключения → 🔓 Утечки почты → «🔑 Ключ HIBP»: deleted from the chat, tried on HIBP's test address, kept only when HIBP takes it. Up to 10 addresses («📧 Почты»), checked once a week with the daily collection or at once with «🔄 Проверить сейчас». The first check says once what is known — every breach with its site, year and whether passwords leaked; after that only a new breach is an alert. A key HIBP refuses (401 — revoked, or the subscription ended) is said once, 🟠, with where to send a new one; HIBP not answering is ⚠️ on 🩺 and the screen, and the next week tries again.

Passwords are not in the bot, by the owner's choice: it neither takes nor checks them. The screen sends that to the password manager — Google's «Проверка паролей» at passwords.google.com. Only the addresses leave the server, to `haveibeenpwned.com`; the key is a secret like the others — out of the backup and the log. 🩺 Все статусы has a row for it; 🧩 Мониторинги a switch. New guide: [docs/connect/leaks.md](docs/connect/leaks.md) ([English](docs/connect/leaks.en.md)); the privacy table, the setup table, the mail guide's senders and the mail worker's table name it.

## 1.23.0 — 2026-12-01

What a manual pass through every screen of the owner's live bot found (2026-12-01), fixed.

**What the bot said wrong**
- **An album is one post.** Telegram sends each photo of an album as a message of its own, and the bot counted each: one publication of 10 photos on 30.11 read «12 постов» for 24 hours, 7 and 30 days on 📣 Канал and in «🧾 Итоги недели». Posts are counted by their second, which an album's photos share — the stored history reads right without a migration.
- **«🧾 Итоги недели» counts comments for the days in its title.** «💬 Комментарии: 14, отмечено 4 … ≈ $0,04» was the last seven days up to the moment the report was built, not the week of its title — against 1.22.0's «each thing for the days in its title». The comments and their cost are now of the title's days.
- **«🗣 Язык / Language» is a choice, not a switch.** One tap turned the whole chat to the other language — that is how the owner's bot spoke English from 11:24 that day. The button opens the two languages, each by its own name («Русский», «English»), the current one marked; only picking the other one changes it.
- 💬 Комментарии opened from 🔌 Подключения led back to 🛡 Безопасность: it has a way back to both now.
- The 30-day chart's axis is whole numbers: a flat 180–181 of Instagram had ticks of 180.25, 180.50…
- On 📣 Канал, a post from before the bot watched (no date, among «Больше всего реакций» by its reactions of these days) reads «старый пост» instead of a bare «пост» — the weekly report skips such posts, which is why its best post differed.

**Where to look**
- 🩺 Все статусы: under the list, a button to where each line that is not green is looked into — 🛡 Безопасность for the checklist, ✉️ Письма безопасности, ⏱ Сторож, 🔎 Репутация, 💬 Комментарии, a network's own screen. Until now the screen had only 🏠 Главная.
- ✉️ Письма безопасности says whose mails have reached the bot («Последние письма: Google 30.11 · GitHub 28.11») and which connected network's never did («Ни одного письма: Instagram — если они пишут на другой ящик, перешли и его»). A mailbox that does not forward showed nowhere: the owner's Instagram writes to a second mailbox, and its login code of that day never arrived.
- «✏️ Telegram» (and every «✏️ <network>») says first what the next message would replace: «Сейчас: @channel».
- `/cancel` outside an input step answers «Отменять нечего: сейчас я ничего не жду» — it is listed in «📖 Что я умею», so «Такой команды нет» read as a mistake.
- 🏷 Брендовые слова: past twenty words the rest was dropped without a word — adding two to the owner's twenty lost «mrgsoctrackbot». Now the reply says which did not fit, and «семен …» after «семён …» is a repeat (matching counts ё and е as one letter), so it no longer takes a place.

**Words**
- ⏱ Сторож, once set, folds the how-to of a first connection to a link to the guide.
- «📦 Бэкап сейчас» sends «📦 Бэкап базы по кнопке», not «Еженедельный».
- 📸 Instagram with a working token: «Заменить токен — …», not «Когда токен готов…».
- 💬 Комментарии counts requests to Claude as requests («7 запросов»), not «проверок» next to «14 комментариев».
- 📅 Неделя: «+7 с понедельника» — the home screen's «за неделю» is the last seven days — and «±0» for no change, as the weekly report says it.
- «📨 Отчёт сейчас» says a zero of brand searches («🔍 Google: 0 показов по брендовым запросам») instead of leaving «Поиски — за …» over nothing.
- 🩺 Все статусы: «Пишу сразу: паузы и тихих часов нет» (was «без тишины»).
- 🔌 Подключения: the hint names only the buttons on the screen; LinkedIn is `linkedin.com/in/…`, not the whole address.
- English: one quote style («…», as the English docs), «7 days» in the day-by-day titles, no Russian «—,» in «📖 What I do».

**Tests:** `tests/test_handlers.py` (the language choice, `/cancel`), `tests/test_status.py` (the buttons), `tests/test_mailbox.py` (the senders), `tests/test_connections.py` (what «✏️» replaces), `tests/test_reputation.py` (the zero, the brand words over twenty), `tests/test_summary.py` and `tests/test_i18n.py` (comments of the title's week), `tests/test_comments.py`, `tests/test_buttons.py`, `tests/test_reporter.py`, `tests/test_claude_from_chat.py` follow.

## 1.22.3 — 2026-12-01

- **An undated password mark is read as its range too.** 1.22.2 read an old «около месяца / полугода / больше года» tap as its range only when the mark kept the day of the tap — marks have kept it since 1.19.0. One made earlier still showed days: the owner's Telegram said «пароль не менялся 394 дн.» after the update. Such a tap happened between 03.11.2026, when the password buttons came (#16), and 30.11.2026, when marks began keeping their day — fewer days than lie between any two buttons — so only one button fits the stored day, and the mark is read as that range from that day: the owner's Telegram is «больше года назад», tapped 03.11. A day no button fits stays a day.

**Tests:** `tests/test_monitors.py` — an undated «больше года» and «около полугода» are read as ranges, an undated «сегодня» and a day no button fits stay days.

## 1.22.2 — 2026-12-01

- **The password question's answer stays the range you picked.** «около месяца назад», «около полугода назад» and «больше года / не помню» were stored as a day — 30, 180 or 366 days before the tap — and every screen then counted days from it: «около полугода» read «180 дн. назад» and turned into the one-year advice only 185 days later; «больше года» read «366 дн.», and «394 дн.» a month on. Now such an answer is kept as its range — 1–90, 91–365 or over 365 days on the day of the answer — and shown as one: in the answer's words, after a month in months («4–14 мес. назад»), later «больше года назад». 🟠 «пароль, похоже, не менялся больше года» comes when the middle of the range passes a year, «пароль не менялся больше года» when all of it has. A date from a security mail, and «сегодня», are known to the day and still counted in days. Found while filling the checklist from the accounts' own security pages: a password changed 11 months before had only «около полугода» to answer, and the screens said «180 дн.».
- Marks made with 1.22.1 and earlier are read as their range, without asking again, and the question's buttons in old messages still work.
- `docs/FEATURES.md` / `.en.md` say how a password date is shown.

**Tests:** `tests/test_monitors.py` — a range is shown and warned about as a range, an old mark is read as its range, the buttons store a day or a range; `tests/test_handlers.py`, `tests/test_ui.py` and `tests/test_i18n.py` follow the new buttons.

## 1.22.1 — 2026-12-01

- **🎯 and ↳ are taught at the start.** The `/start` greeting says what «🧾 Итоги недели» is and what its two marks mean — 🎯 a network that passed a round number this week, ↳ the details of the line above — before the first report has them; the report still explains 🎯 once the first time it carries one, and «❓ Значки» keeps both. Asked by the owner: a mark is worth keeping only if the reader is taught it.
- The greeting and «📖 Что я умею» no longer call the report «сводка»: it is «🧾 Итоги недели», as the button.

**Tests:** `tests/test_handlers.py` checks the greeting teaches both marks; `tests/test_i18n.py` and `tests/test_plain_language.py` render it in English and plainly, as before.

## 1.22.0 — 2026-12-01

The owner read the English preview of «🧾 Итоги недели» and found what a reader trips on: one fact told three times by three methods, dates that disagree with the title, a sign whose meaning was a guess, a zero nobody could explain. This release makes the report say each thing once, by one method, for the days in its title.

**One week, said in words**
- The report covers seven whole days that ended yesterday, and the title says them in words: «🧾 Итоги недели · 24–30 ноя», «Nov 24–30» in English, where it is called «Weekly summary». Whatever carries a date — the best post, the security events — is of those days; an event of today waits for the next report.
- Dates are words everywhere the report and «🩺 Все статусы» show one: «24 ноя», «25 ноя – 1 дек» (`reporter.day_month`, `reporter.period`).

**👥 Аудитория: one group, one number per network**
- A network a line with its change and percent, the most grown first (by followers gained); «Всего» closes the group and «Неделей раньше» gives the week before for comparison. «🏆 Лидер недели» and the «⚡ … быстрее обычного» lines are gone: the order and the percent say it.
- 🎯 marks a network that passed a round number this week, on its line. The first report that has one explains it under the group, once; «❓ Значки» keeps the legend, with «↳».
- A forecast only when the round number is less than a month away (`reporter.FORECAST_WEEKS`).
- Under Telegram, «↳ пришли 3, ушли 7» and where they came from — counted between the same two follower counts the line compares, so the breakdown explains the number instead of telling another one. What the events do not explain (days the bot was not the channel's admin, or was down longer than Telegram keeps updates) is «ещё N без уведомления»: the breakdown adds up to the number. The separate «+3 подписки · −6 отписок» and «Пришли: …» lines are gone.

**📣 Канал**
- Posts, reactions and the best post of the title's days; the best post is one of the week's own (a post from before the bot watched has no date, and its reactions are not in the sum). «Постов не было» when there were none.
- The comment check moved here from security: the comments are the channel's.

**🔎 Репутация: in the weekly report, with the report's week**
- No separate weekly reputation message: its numbers are in «🧾 Итоги недели». On the report days the bot asks the sources right before the report, once a day at most (`reputation.refresh`); the detailed report stays on «📨 Отчёт сейчас».
- The AI assistants' week is the report's (Cloudflare gives yesterday); the searches' week ends three days ago, as the search engines give their data late, and the report says so under its line. The kept record holds each source's own week; a record of 1.21 still reads.
- A figure of zero is left out: a zero every week said nothing.
- Brand words match «е» and «ё» as one letter and joined or apart: a week of «семен моргунов» counted 0 because the word was «семён». The 🔎 Репутация screen says why a personal name can still show 0: Google hides queries fewer than a few dozen people asked in 2–3 months.
- The one-time offer says reputation lives in «🧾 Итоги недели».

**🛡 Безопасность, 🤖 Как я работал**
- Security a fact a line: «Чек-лист: 4 из 14, 1 проблема», «События: 1» with a dated line per event (or «Событий не было»), «Ссылки в профилях: все 5 открываются».
- «🤖 Бот» is «🤖 Как я работал», in plain words: «✅ Собирал данные каждый день», «✅ Если я остановлюсь, healthchecks.io напишет», «➖ Сторожа нет: мой сбой никто не заметит», «✅ Число подписчиков на сайте обновляется». The watchdog is «Сторож» there and on «🩺 Все статусы», as its button calls it.
- «🩺 Все статусы» names deliveries by what they carry and a failing one «сбой с …», which reads with any of them.

**English and numbers** (found on the same preview; unreleased as 1.21.2)
- Thousands with a comma in English: «6 493» is two numbers to an English reader. The bot groups digits by a no-break space in Russian and by a comma in English (`reporter._fmt`), on every screen and report; the reputation report's own number format, with a space a line could break at, is gone.
- One percent sign: «(+12%)» everywhere, no space.
- «4 из 14, 1 проблема» on «🩺 Все статусы», as in the report: the English said «problems 1».

**Tests:** `tests/test_summary.py` checks every section line by line, the one-time 🎯 explanation and the zero reputation figures; `tests/test_channel.py` that the joins and leaves count between the two follower counts and add up to the change, and that the posts are of the title's days; `tests/test_reporter.py` the order, the week before and the forecast; `tests/test_reputation.py` each source's week, the old record, the brand pattern and the once-a-day refresh; `tests/test_i18n.py` the English summary, the grouping and the percent sign.

## 1.21.1 — 2026-12-01

Found by the owner on the first live «🧾 Итоги недели»: it said everything and read like nothing. The facts were joined by «·» into lines of 70–85 characters, and a phone, which shows about 32 of them, broke the lines in the middle of a network and its number; the best post was an address two lines long, its seven reactions another line.

**The weekly report: a fact a line, sections in bold**
- The report is Telegram HTML: «👥 Подписчики», «📣 Канал», «🔎 Репутация», «🛡 Безопасность», «🤖 Бот» are bold titles, and every line under them holds one fact.
- The followers: the total, the week's change under it, then a line per network — «Telegram — 1 153 · −4».
- The channel: joins and leaves, posts and reactions, «Лучший пост 25.11 — 25 реакций» with the post behind the words (the emoji are on the 📣 Канал screen), «Пришли: 2 напрямую, 1 через папку».
- The reputation report a source a line; the checklist «4 из 14», the comments «40, отмечено 0»; «Без происшествий» closes the security section.
- The bot a state a line, its icon first: «✅ Сбор без пропусков», «✅ Сторож на связи», «✅ Цифры на сайт доходят».
- Shorter highlights: «⚡ LinkedIn: рост в 2,0 раза быстрее обычного», «🔮 Telegram: 1 000 через ~1 нед.».
- Names and quotes from others (an invite link's name, a changed profile description) are escaped, so they cannot change the message's markup.

**🩺 Все статусы: a status a line**
- Today's times are the time alone («05:10»), older ones the date; a network is its number with what expires («Instagram — 181 · токен до 15.01.27»), the collection time is the «Подписчики» line's; deliveries are named by what they carry («Цифры на сайт — 05:10»).
- Off and not connected checks are one line each for all of them: «⬜ Выключено: …», «➖ Не подключено: …».

**A held report comes back as it was**
- The notifier can send Telegram HTML (`html=True`) and keeps that with a held message: the digest after a mute shows the report's title without tags, and «ℹ️ N» brings it back as HTML (`notifier.held_item` now also says whether the text is HTML).

**Tests:** `tests/test_summary.py` checks every section line by line, that no line of the report runs past 48 characters, that other people's text is escaped and that a held report returns as HTML; `tests/test_status.py` that no status line runs past 40 characters but the list of what is not connected.

## 1.21.0 — 2026-12-01

Asked by the owner: the bot watches a dozen things, and the weekly report and the home screen showed a few of them. The rest — the week's best post, the security mails and profile changes, the links check, the comments, how the bot itself worked — was spread over separate messages and screens. Now the weekly report is all of it, short, and the owner can ask for it at any moment; and a screen of every status, the green ones too, lets the owner see for themselves that everything works.

**The weekly report is «🧾 Итоги недели»**
- It replaces «📊 Подписчики» on the report days, followed by the 30-day chart as before.
- «🧾 Итоги недели» on the home screen (under «🔄 Обновить данные», once there is data) and `/summary` send the same report now, chart included. A press is answered even during «🔕 Помолчать»: an answer to a press is not a notification.
- In order: what needs the owner (the home screen's problems, up to five — the cookie, the token, a failed collection, a delivery that does not land, which the old report put on top); the followers — the total and each network over the week, then the milestones, the leader, the pace and the nearest forecast; the channel — the week's line, the post with the most reactions with its link, where the joins came from; the last reputation report with its change against the week before; security — the checklist, the week's security mails and profile changes (🔴 first, up to three), the links in the profiles, the comments checked and flagged with what they cost; the bot — collection gaps per network, the watchdog, the lines to TofsDevOps, the counts to the site.
- A check with nothing to tell is a word in the last line, «✅ Без происшествий: …», not a line of its own: a quiet week is short and still says what was checked. A check that is off or not connected is not mentioned.
- Built from what the bot already keeps: no request to a network or an API, so the button answers at once. The best post's link unfolds into no preview.
- Before the first collection it says why there is no data when a check knows (no Instagram token, a failed collection), as the old report did.
- A collection gap is a day the network was already connected and has no row; today counts only once today's collection ran; a LinkedIn number typed by hand has no gaps.
- What the old report had and this one does not: each network's change for the day and the month, and the 14-day sparkline. They are in 📈 Динамика, `📋 По дням` and `/history`; the home screen keeps the day's change.

**🩺 Все статусы — to see for yourself that everything works**
- The report and the home screen name what is wrong and keep quiet about what is fine; from outside, a quiet check and a dead one look the same. «🩺 Все статусы» on the home screen (next to «🧾 Итоги недели»), under the weekly report and `/status` show every network, check and delivery, a line each, the green ones too, with when it last ran and what it saw.
- Green means «ran on time and found nothing», never only «on». A check past its time is ⚠️ with when it last ran: a profile check older than 1.5 h, the mailbox or the mail worker older than 30 min, a collection, a delivery or the watchdog's mark older than 26 h, the links check or the reputation report older than 8 days. Not run yet is ⏳, off ⬜, not connected ➖; those two are choices and are not counted.
- The first line is the count, «✅ 15 в порядке · 🟠 1», so the answer is there before the list. Networks say when the number was collected, when the Instagram token ends and how old the LinkedIn cookie is.
- Nothing is fetched: the screen reads what the checks keep. Two checks kept only their failures, so a quiet one could not be told from a dead one: the profile check now notes each profile it read (`profile_checked_<id>`), the mail worker each poll it answered (`mail_polled_at`).
- The weekly report's row is «🩺 Все статусы · 📈 Динамика · 🛡 Безопасность»: 📣 Канал left it for the new button (the channel is in the report and on the home screen). The quiet week's one line carries «🩺 Все статусы» too.

**«Коротко без изменений» means a quiet week**
- The one line «😴 Без изменений за неделю — всё стабильно ✅» used to replace the report when no network moved. Now the week must also have nothing that needs the owner and no security event: an open 🟠 would make «всё стабильно» untrue.
- It shortens the scheduled report only: the button and `/summary` send it whole.

**The reputation line shows the change**
- The reputation report now keeps the week before's totals next to this week's, so the home screen and the weekly report say «ИИ-ассистенты — 223 (+12 %)» without asking Cloudflare again (two minutes a zone). It shows from the next reputation report on. The line moved from `bot/ui.py` to `bot/reputation`, one function for both.

**Under the hood**
- `bot/summary.py` builds the report; `scheduler.send_report` sends it, on the report days and when asked. `bot/status.py` builds «🩺 Все статусы».
- `reporter.build_report` and `scheduler.build_stats` are gone, and `CollectOutcome` no longer carries a report: it was built at every collection and read only on the report days. The highlights (milestone, leader, pace, forecast) are `reporter.trend` / `reporter.highlights`.
- `db.events_since`, `db.first_collected_at(platform)`, `db.channel_last_activity`, `links.last_check`, `classifier.spent`, `channel.week_lines`, `reporter.week_lines`, `reporter.changed`, `summary.collection_gaps`; `attention.items(events=False)` leaves the security events to the report's own section.

**Docs:** `docs/FEATURES*.md` — the report, the button, the menu tree, `/summary`, `/setshort`, the example; both READMEs, `docs/WHY*.md` and the Railway listing (`docs/RAILWAY_TEMPLATE.md`; paste it into the listing by hand).

**Tests**
- `tests/test_summary.py`: a busy week, a quiet one, no data and why, collection gaps, the order and the cap of security events, a broken link and the comment check, the bot line, the nearest forecast, the button and `/summary` through a mute, the report day and «Коротко без изменений».
- `tests/test_status.py`: a healthy bot line by line, a late check, before the first run and off, deliveries and the mail worker, the screen, the button and `/status`; `test_mail.py` and `test_monitors.py` check the two new marks.
- `tests/test_reporter.py`: `week_lines` and `changed` take over the old report's checks of deltas, baselines, milestones and forecasts.
- `tests/test_i18n.py`: the report in English with every part filled, and «🩺 All statuses» in its states.
- Five scheduler tests counted the messages of a report day on the real clock and failed on every 1st of the month, when the job also sends the month's digest; a `mid_month` fixture pins the job's own clock.

## 1.20.5 — 2026-11-30

Docs and the setup skill only; the bot is unchanged since 1.20.4. The public description follows the launch post.

**Who it is for**
- The README, the GitHub description and the Railway listing called it «social media stats for creators»: a follower counter with alerts. The launch post says what it is: a free, open-source bot for people who want to run their social media without getting stuck in it. It takes over what isn't the content but needs regular attention, and never writes or publishes anything.
- `README.md` and `README.ru.md` open with that, name the principles shared with TofsDevOps, and list the features in the post's order: the report, account security, the links in profiles, reputation, comments, the channel.
- `docs/WHY*.md` tell the post's story: why the bot exists, what it takes off your hands, the principles (free, self-hosted, open source, privacy first, attention last, in parts).
- The «why» pages said a renamed profile rings at night. It does not: a new title or avatar comes silently, and only the signs of a hijack ring.
- `docs/RAILWAY_TEMPLATE.md`: the listing's description and first paragraph, plus two use cases — the links check and the comment cards.

**One name: SocialTracker**
- The launch post says SocialTracker; the README said «Social Tracker Bot», the site «Social Tracker». Every guide, the Railway listing, the setup skill and the install script now say SocialTracker; the repository, the template address and the skill's id stay `social-tracker-bot`, `railway.com/deploy/social-tracker-bot` and `install-social-tracker`.
- The Railway template is renamed with it, so its button reads «Deploy SocialTracker»; the guides say so.

**Setup skill 1.1.7:** the new name; it still answers to «Social Tracker».

**A pictogram instead of two bars**
- `docs/images/social-preview.png`, the repository's social preview, says SocialTracker and the new line, with the product's pictogram: a bubble outline with an orange dot (`docs/images/mark.svg`), in the style of Found You's eye. It is uploaded to the repo's settings by hand (CONTRIBUTING.md).

## 1.20.4 — 2026-11-30

Found by the owner: «📨 Report now» on 🔎 Reputation seemed to do nothing.

**«📨 Report now» says the report is coming**
- The press answered with a toast that is gone in a second, and the report came about two minutes later: Cloudflare is asked one assistant and one day per query, one query a second, two weeks for each zone. In between the chat showed nothing.
- Now the press writes a message that the report is being built and will come to the chat, with the two minutes per Cloudflare site when Cloudflare is connected.
- A second press while the report is being built starts nothing and says it is on the way.
- The report asked for by a press comes even during «🔕 Mute»: an answer to a press is not a notification and never waits, as the guide says. The weekly report still waits for the end of a mute.
- `docs/FEATURES*.md` and `docs/connect/reputation*.md` say how long the report takes.

**Tests**
- `tests/test_reputation.py`: the press says the report is coming, a second press starts nothing, and the report is sent during a mute.

## 1.20.3 — 2026-11-30

Docs and the setup skill only; the bot is unchanged. Found by the pre-launch walkthrough on a template install.

**Where a Railway install gets its updates**
- The guides, FEATURES, the Railway listing and the skill said Railway offers an update inside the project. In practice the project stays on its version, and its settings say «You're on the latest version of this repository» until asked. The new version shows only under the service → Settings → Source → Upstream Repo after «Check for updates» («New version of the upstream repo available!» → «Update» → «Yes»).
- All of them now give that path. The update was checked live: the test project went from 1.20.1 to 1.20.2, and the bot said «🔄 The bot has been updated: build bf27c4c → b739e67».

**Setup skill 1.1.6:** the same path in the wrap-up step.

## 1.20.2 — 2026-11-30

Found by the owner's pre-launch walkthrough of the guide on a fresh Railway install from the template.

**The report comes in your morning once you pick a zone**
- The greeting says «🌍 Time zone — so the report comes in your morning», and the guide says the report comes on Saturday at 08:00 by default. Yet picking a zone kept the report at the moment it had: 08:00 UTC for an English Telegram, which became 13:00 in Tashkent and 03:00 in New York.
- A schedule nobody set is now the time on the owner's clock: picking a zone keeps the report at 08:00 in that zone, and nothing about the schedule is stored.
- A schedule the owner set (`/settime`, the time grid, the days) still keeps its moment when the zone changes, as before.
- `docs/FEATURES*.md` say both rules.

**Tests**
- `tests/test_handlers.py`: a default schedule stays at 08:00 in the zone picked; a time the owner set keeps its moment in the next zone.

## 1.20.1 — 2026-11-30

Final pass before the public launch: a check of the README, the guides, FEATURES and the setup skill against what the bot does, screenshots for the first steps and in Russian, and one defect the check found in the bot itself.

**The time zone is asked for again when the bot chose it itself**
- At the first `/start` the bot stores a zone of its own so the schedule stays put: UTC for an English Telegram, the country's zone for Uzbek, Kazakh, Kyrgyz, Tajik and Belarusian. That stored zone counted as «chosen», so «🌍 Выбрать часовой пояс» never showed on the home screen. The guide's step 6 promises that button, and the report silently went out at 08:00 UTC.
- A zone the bot wrote is now marked (`report_tz_auto`) and doesn't count as chosen. The home screen asks until the owner picks one in ⚙️ Настройки or with a button; `TIMEZONE` on the host still counts as chosen.

**Docs**
- **READMEs:**
  - a line each on the profile-links check and on working with TofsDevOps;
  - the privacy line names the weekly requests to the links in your profiles;
  - the Russian README shows Russian screenshots (`docs/images/*.ru.png`);
  - the card is described the same way in both languages.
- **Guides, steps 5 and 6:** a screenshot of the bot's «✅ Connect the channel» offer, and a new user's home screen with one network instead of the owner's four-network one, in both languages, taken from a temporary test bot. Step 4 mentions the language note a non-Russian Telegram gets. The channel's name is quoted the way the bot writes it.
- **TofsDevOps:** `connect/watchdog*.md` and FEATURES say what goes there and how often: a title with the total, a line per network with its count or problem, and the bot's link, with each check-in and every 30 minutes after the profile check.
- **Network guides:** `connect/telegram*`, `youtube*` and `instagram*` add the weekly profile-links requests to «what the bot reads».
- **FEATURES:**
  - `/now` shows the refreshed home screen;
  - 💼 LinkedIn is among the screens that get a button on top;
  - the Russian menu tree has what the English one has;
  - the mail-worker button is quoted in full;
  - the Russian docs link the Russian mail-worker README;
  - `npm ci --ignore-scripts`, as CI runs it.
- **Railway template listing** (`docs/RAILWAY_TEMPLATE.md`, pasted into Railway): the bot is free and only the hosting costs money; the full trial needs a GitHub account Railway can verify.

**Setup skill 1.1.5:** step 4's language note.

**Tests**
- `tests/test_handlers.py`: a zone the bot wrote at the first `/start` is still asked for on the home screen, and stops being asked once the owner picks one.

## 1.20.0 — 2026-11-30

The home screen was the follower report with a few lines added under it, while the bot came to watch far more. A security mail of the day sat on 🛡 Безопасность, a push the site refused in ⚙️ Настройки, a reputation source that did not answer in a message a week old. The one problem it did show, the checklist's, was the eighth block down. The owner asked for the critical things to be seen at a glance.

**What needs you, first**
- `bot/attention.py` gathers the open problems every check already keeps, one line each, 🔴 above 🟠 above ⚠️. It decides nothing new: every level is the check's own.
  - Each network's status as TofsDevOps gets it (`tofs_status.platform_status`): a profile that cannot be read, a token or a cookie, a failed or stale collection, a drop.
  - A 🔴/🟠 security email of the last 7 days, until 🛡 Безопасность is opened (`security_seen_at`).
  - The checklist's worst known problem.
  - A delivery (site, TofsDevOps, watchdog) that has not landed for a day.
  - The mailbox refusing its app password.
  - A reputation source that failed in the last report, until its key is sent again.
- Three are shown, the rest are «…и ещё N». When the first is fixed on a screen the home screen's own buttons do not open, a button to it comes on top.
- No problem: one «✅ Всё в порядке». Before the first collection there is none, since nothing was checked.
- Left out on purpose: comment cards and alerts are messages of their own with their buttons; the home screen lists states.

**The rest, shorter**
- Each network is one line: the number, a week as a sparkline, and the day's and the week's change when they moved, else the month's. «Всего» goes out when nothing can be compared yet; «без изменений» is said only when something was compared.
- Below: the channel's 7 days, the last reputation report's numbers («🔎 Репутация 21.11–27.11: ИИ-ассистенты — 223 · поиски по бренду — 0») and «🛡 Безопасность: проверено 4 из 14». The problem itself is on top, not repeated.
- Milestones, the week's leader and forecasts stay in the scheduled report (`scheduler.build_stats`, unchanged), not on the dashboard.
- The title is the TofsDevOps one: «📊 Соцсети · 6 492 подписчика».

**Under the hood**
- Every collection remembers its problems (`tofs_status.remember_errors`), «🔄 Обновить данные» too, not only the daily run. The home screen reads them from there instead of the report text, so `ui.home` has no `report` argument any more.
- The reputation report keeps its last numbers and failed sources as codes (`rep_last`): read in the chat language of the day, and cleared for a source whose key is sent again.
- `hygiene.score_line` and `hygiene.worst` split the security headline, which the scheduled report keeps whole.

**Docs**
- `docs/FEATURES*.md`: the menu tree and the home screen's paragraph. «📖 Что я умею» says what the home screen starts with.
- The README's home screenshot shows the old screen until it is retaken from the deployed bot.

**Tests**
- `tests/test_home.py`:
  - nothing is called fine before the first collection;
  - a quiet day is one ✅ line and a line per network without highlights;
  - a security mail stays on top until 🛡 is opened, and one older than a week does not;
  - the checklist problem is on top with the score below;
  - 🔴 before 🟠, three at most and «…и ещё 1»;
  - a button only for a screen the home screen does not open;
  - a reputation failure is cleared when its key is sent again;
  - the mailbox's refused password is said.
- The old home screen's tests assert the new title.

## 1.19.2 — 2026-11-30

The follow-ups of 1.19.0: one more mail the checklist reads, one word for «unknown» everywhere, and screenshots of the bot as it is now.

**Google Authenticator added → 2FA by an app**
- Google sends «Оповещение системы безопасности» with «В качестве этапа аутентификации добавлено приложение Google Authenticator» in the body (three such mails in the owner's mailbox, 2022 and 2024). It was a 🟠 «оповещение безопасности»; it is now a 2FA change, 🔴 like the others (Google's own text: if you didn't add it, someone else may be using the account), and it marks YouTube's 2FA «приложение/ключ».
- Still no sample, so still no rule: 2FA turned off for Google, LinkedIn or Instagram, Google's new backup codes, any Instagram security mail. The owner's mailbox holds 2FA-off mails only from Yandex and GitHub, which have no checklist in the bot.

**«Не проверено» everywhere**
- The ❓ line of «❓ Значки» said «не отмечено — пункт чек-листа без ответа» while the screens say «не проверено». It now reads «не проверено — пункт чек-листа, о котором ещё нет ни письма, ни твоей отметки», in the bot, `docs/FEATURES*.md` and `~/BOT_PRINCIPLES.md` §1 (which also names SocialBot's icon dictionary, `LEVEL_ICONS` and `ICON_LEGEND` in `bot/monitors/__init__.py`, instead of saying it has none).

**Screenshots**
- `docs/images/home.png` and `security.png` retaken on the live bot (1.19.0, switched to English from ⚙️ Настройки for two minutes and back): the home line «🛡 Security: 4 of 14 checked, 🟠 Telegram · password unchanged for 393 days» and the 🛡 Security screen without a score. The alt texts in both READMEs say what they show.

**Tests**
- `tests/test_mail.py`: the Google Authenticator mail is a 2FA change and marks 2FA by an app.

## 1.19.1 — 2026-11-30

The reputation report's first live run, on the owner's bot, found two faults the tests could not: they checked the text the code builds and a Webmaster the tests imagined.

**The header without tags**
- The report began with «🔎 <b>Репутация за неделю</b>» shown as is: every proactive message goes out as plain text (`notifier.send` has no parse mode), and this header alone carried HTML. It is plain now, like the weekly and monthly reports.
- The fake Telegram of the tests (`tests/conftest.py`) now fails on an HTML tag in a message sent without a parse mode, so the next one is caught before a release.

**Yandex: the right Webmaster actually asks for**
- The guide asked for one right, `webmaster:hostinfo`. With it the list of sites answers, so the key was accepted, and the popular queries answer 403 (`ACCESS_FORBIDDEN`), so every report said «⚠️ Яндекс: не смог получить данные — отвечает ошибкой 403». [Yandex's guide](https://yandex.ru/dev/webmaster/doc/ru/tasks/how-to-get-oauth) asks for `webmaster:hostinfo` and `webmaster:verify`; the guide, the «🔑 Яндекс» step and the setup skill now say both.
- `webmaster:verify` also lets the token add sites to Webmaster. The bot only reads, and the 🔎 Репутация screen, the guide, `docs/FEATURES*.md` and `SECURITY.md` no longer call the Yandex token read-only: they say what it can do and that the bot never does it. The one-time offer of 1.18.0 says «ключ доступа к источнику» instead of «ключ только на чтение».
- The key check asks Webmaster for one row of queries, not only for the list of sites, so a token without the right is refused when it is sent: «у токена нет права на запросы — в приложении на oauth.yandex.ru нужны webmaster:hostinfo и webmaster:verify, потом выпусти токен заново». A revoked or expired token says so too (`INVALID_OAUTH_TOKEN`) instead of a bare status.
- A site Webmaster holds no queries for — not loaded yet, not indexed, not verified for this account (404 `HOST_NOT_LOADED`, `HOST_NOT_INDEXED`, `HOST_NOT_VERIFIED`) — is left out, and the other sites still count. Before, one new site failed the whole source.
- Checked on the owner's bot before this release: with a token issued after adding `webmaster:verify`, the 403 was gone and the report said «ошибкой 404» instead — Webmaster had no data yet for the new sites, the case this release leaves out.

**Setup skill** 1.1.3: the Yandex step names both rights.

**Tests**
- `tests/test_reputation.py`: the header in plain text; a site without data left out of the week and of the key check; `ACCESS_FORBIDDEN` refused at the key step with the rights named; `INVALID_OAUTH_TOKEN` said as a token to issue again; any other answer still fails the source with its status.

## 1.19.0 — 2026-11-30

The security checklist asked the owner to fill it in, and it stayed empty: on the production bot only Telegram had answers, so the home screen said «Безопасность: 2 из 10» for what was mostly not known. No network gives a third-party app the 2FA state or the password age. The security emails the bot already reads do say some of it, so the checklist now fills itself from them, and what is not known is no longer counted as a failure.

**Security emails mark the checklist**
- A mail that says plainly what changed sets the item in its account's checklist, and the alert ends with what it marked («✍️ Отмечено в чек-листе /security (LinkedIn): 2FA — приложение/ключ.»). Each rule rests on a real mail from the owner's mailbox: Google «Двухэтапная аутентификация включена» → 2FA on, «способ не назван» (Google doesn't name it); LinkedIn «you turned on two-step-verification … your authenticator app» → 2FA by an app; Google «Изменен номер телефона в аккаунте Google» and LinkedIn «a new email address was added to your account» → recovery contacts current; any password-changed mail → the password date, as before.
- A 2FA mail that doesn't say whether it was turned on or off (Google «2-Step Verification turned off» among them: there is no sample of an «off» mail for a connected network) takes the old 2FA mark away and sets nothing, since that mark no longer describes the account. Google's mails about another account that names your address as its recovery one mark nothing.
- No rule without a sample: 2FA turned off, Google's new backup codes, anything from Instagram.
- Every mark keeps its source and day (`hygiene_<network>_<item>_by` = `mail:` or `you:` and the date); the account's checklist and each question show it: «из письма от 30.11», «отмечено тобой 12.11». A mark made before this version reads «отмечено тобой».

**Score only what is known**
- An item with neither a mail nor a mark is «не проверено», not 0 points. The report and the home screen say «🛡 Безопасность: проверено 4 из 14, проблем нет» or the worst known problem («🟠 Instagram · 2FA: SMS и ещё 1»); the score out of 10 (`MAX_SCORE`) is gone. 🛡 Безопасность says how many items are unchecked and how they get checked: by the next security mail, or connect security emails first.
- What neither a network nor a mail can ever show is advice given once, not an item: a unique password everywhere, and backup codes outside Google (they stay an item for YouTube, marked by hand until a sample of Google's mail arrives). The checklist shows it under «💡», and the first reminder says it once.
- The reminder still comes at most once a month, now only for a known problem, the one-time advice, or the owner's own marks unreviewed for 90 days. Unchecked items alone are no reason to write.
- Telegram's list stays the owner's marks: Telegram sends no such mails and the Bot API shows none of it. `docs/FEATURES*.md` notes that a laptop-only Telethon script, like `scripts/clean_deleted.py`, could read `account.getPassword` and `account.getAuthorizations`; a user session is full access to the account, so it never goes into the bot, and such a script waits for the owner's yes.

**Docs**
- `docs/connect/mail*.md`: «Что письма отмечают в чек-листе», the table of mails and marks. `docs/FEATURES*.md`, `docs/WHY*.md`, both READMEs, `SECURITY.md` and `docs/RAILWAY_TEMPLATE.md` say the checklist is filled from security emails and the owner's marks, without a score.

**Tests**
- `tests/test_mail.py`: every rule on its real mail (names and addresses replaced), the other-account and passkey mails marking nothing, a direction-less 2FA mail dropping the mark, a mark only where the account's checklist has that item, the alert's line and the stored source. `tests/test_monitors.py`: unknown is not a failure, what is counted per network, the report line, the order of problems, the once-only advice and silence without a known problem, marks from before 1.19.0. `tests/test_i18n.py` renders the marks, their sources and the alert lines in English.

## 1.18.0 — 2026-11-30

The weekly reputation report runs only once a source is connected in the chat. Until then the daily job skipped it without a word, so a feature the README lists could stay unseen for weeks: the owner's own bot never sent one.

**The report says once that it exists**
- A week after the first collection, while no source (Google, Yandex, Cloudflare) has a key, one silent message in the digest: what the report shows, that it needs a site of your own, brand words and a read-only key, and a «🔎 Репутация» button. No site: it is not said again. It waits a week so a fresh install hears about the networks and the watchdog first.
- Never to someone who has already sent a key, even one switched off in `/modules` or removed later. The mark (`rep_offered`) is set only once the message went out, so a Telegram failure means it is tried again the next day.
- `reputation.offer_once` runs from the daily job next to the report; `Database.first_collected_at` tells how long the bot has been collecting.

**Docs**
- `docs/FEATURES.md` / `.en.md`: the reputation report's paragraph and the digest row of the priorities table.

**Tests**
- `tests/test_reputation.py`: not before the first collection, not on a fresh install, once after a week with the button to 🔎 Репутация, never to someone who connected a source, the mark only after delivery. `tests/test_scheduler.py`: the daily job offers it once. `tests/test_i18n.py`: the message in English.

## 1.17.1 — 2026-11-27

The check of the feature list against the code turned up four places where the bot or its documents said more than they do.

**Secrets sent in the chat, masked by value**
- The log redactor masked by value only what came from `.env`. The Instagram token (`/igtoken`), the LinkedIn cookie (`/setcookie`) and the three reputation keys sent in the chat were caught only by the patterns (a key in a URL query, `li_at=…`), so a bare value in an error text would have reached the log. Every secret setting (`db._SECRET_SETTINGS`) now joins the redactor's list the moment it is stored or read, and the whole list is loaded from the DB at start. For the Search Console key, its private key and its id are masked too, line by line, so a traceback that prints them with escaped line breaks shows nothing.
- `watchdog.known_url()` kept the same list for the watchdog address alone; it is gone, the DB's list covers it.

**What 🔨 does, said precisely**
- The code said `revoke_messages=True` drops everything the author wrote. In a supergroup, which every discussion group is, Telegram ignores it (tdlib bans and nothing more), so the author's other messages always stayed. The flag is gone, the comment says what happens, and `docs/connect/comments*.md` and `docs/FEATURES*.md` say that 🔨 deletes this comment and bans its author, while the author's other messages stay: only the Telegram app can delete all of one member's messages at once.

**SECURITY.md**
- It promised a Sunday report of known vulnerabilities (OSV). That report comes only while the «Для разработчика» monitor is on, and it is off on a new install. The text now says so. It also says that the secrets sent in the chat are masked in the logs by value.

**`/setshort` instead of `/setquiet`**
- `/setquiet on|off` switches «Коротко без изменений» (one line instead of the report when a week brought no change), not the quiet hours. It is now `/setshort` in «📖 Что я умею» and `docs/FEATURES*.md`. The old name still works and is no longer listed (`handlers.ALIASES`).

**Tests**
- `tests/test_redact.py`: a token and a service-account key stored as settings are masked by value in a log line, the key's escaped lines too, a plain setting is not, and after a restart the list is filled from the DB. `tests/test_handlers.py`: `/setshort` switches the setting, `/setquiet` is registered as the same handler and is not listed.

## 1.17.0 — 2026-11-27

The 📸 Instagram screen called the token «бессрочный», and the guides said «may live 60 days». Per Meta's documentation, both are partly true. «API setup with Unified login» → «Generate token» issues a Business Integration System User access token. Its term is chosen in the app's login configuration: never by default, sometimes 60 days. The bot can't renew a 60-day one: Meta renews system-user tokens only with the app secret, which the bot never asks for. `graph.instagram.com/refresh_access_token` is for Instagram-login tokens, a path new apps no longer get. So the bot now reads the real term from Meta and says it, instead of promising one.

**The token's term**
- The daily collect and `/igtoken` ask Meta's `debug_token` when the token stops working (the earlier of `expires_at` and `data_access_expires_at`; 0 means no term) and keep the answer next to the token (`instagram_token_expires_at`, not a secret, restored from a backup only together with a live token). If Meta won't say, the date is unknown, not the token dead: that stays the collect's to report.
- 📸 Instagram says what Meta said: «По данным Meta, срока у токена нет», «Действует до DD.MM.YYYY… продлить токен сам я не могу. За неделю до срока напомню», or that Meta didn't tell the term and that it's set in the app's settings (no term by default). In the last week it shows «🟠 Токен истекает DD.MM.YYYY…» with what to do, and 🔌 Подключения shows «🟠 токен истекает DD.MM».
- A week before the end, one silent 🟠 «Токен Instagram истекает через N дн. — пришли новый через /igtoken» goes through the notifier, with the steps and the date. It's said once per token: a new token that works past the week re-arms it. The daily report and the TofsDevOps line carry the same until a new token arrives. A token that has already expired is still the «отклонил токен» alert, whose cause now names the configuration's term.

**Docs and the setup skill** (plugin 1.1.2)
- `docs/connect/instagram.md` / `.en.md`: which token «Generate token» issues, who sets its term, what the bot shows and says, why it can't renew it; step 2 suggests keeping the token without a term when the configuration offers a choice. `docs/FEATURES*.md`, `.env.example` and the skill's Instagram page say the same.

**Tests**
- `tests/test_instagram.py`: `debug_token` on the local Graph server (no term, a date, data access ending first, Meta refusing to inspect, a dead or odd answer, Meta unreachable — never an auth error, the token never in the log), the collect keeping the date and flagging the last week, a new token forgetting the old date, the once-per-token alert and its re-arming, every state of the screen and the 🔌 chip, `/igtoken` showing the date, the report and TofsDevOps lines. `tests/test_i18n.py` renders all of it in English.

## 1.16.2 — 2026-11-27

The pre-launch check: the documents and two lines of the bot say exactly what the code does. No behaviour changes.

**Passwords, said precisely**
- The 🛡 Безопасность screen and «📖 Что я умею» said «Пароли я не спрашиваю и не храню». Since 1.14.0 the bot does keep one: the app password of a separate mailbox made for security emails. They now say what is true of the checklist, «Сами пароли чек-листу не нужны».
- README (both languages), SECURITY.md and FEATURES: the bot never asks for the passwords of your accounts. The one password it takes is that mailbox's app password, kept out of the backup and the logs.

**README**
- The icon legend from `~/BOT_PRINCIPLES.md` §1 — 🔴 act now, it rings; 🟠 act, but not today, silent; ⚠️ couldn't check — is in both READMEs, as it is in «❓ Значки».
- The Claude Code install shows the commands checked today: `/plugin marketplace add …` and `/plugin install social-tracker-setup@social-tracker-bot`, or in a terminal `claude plugin install social-tracker-setup --marketplace morgunovtech/social-tracker-bot` (installed into a scratch config: 1.1.1, enabled).

## 1.16.1 — 2026-11-27

Two things a fresh install got slightly wrong, found in the second trial run.

**The first value and the watchdog, right when a network is connected**
- Connecting a Telegram channel or YouTube from the chat counts the subscribers to check the connection. That count is now today's value when the network has none yet. Before, 🔌 Подключения said «⏳ первый сбор ещё не был» right under «сейчас 2», and the home screen said «Данных пока нет» until the next daily collection. A count collected earlier is never overwritten.
- The watchdog is offered right below, once ever, as the greeting promises («предложу сам после первой сети»). Before, it came only after the first collection, which could be the next morning. Not offered when a watchdog is already set.

**The time zone set on the host**
- «🧭 Осталось настроить» no longer asks for a time zone when `TIMEZONE` (or `REPORT_TZ`) is set on the host. The greeting already took it as chosen; the home screen and the greeting now read the same check (`scheduler.zone_chosen`).

**Docs and the setup skill** (plugin 1.1.1)
- SETUP, FEATURES, `connect/watchdog` and the skill's watchdog page: the watchdog comes as soon as the first network is connected.

## 1.16.0 — 2026-11-27

What a trial install as a newcomer turned up: a private channel could not be connected without its `-100…` id, which no Telegram app shows. Now the bot offers the channel itself.

**A private channel in one tap**
- When the owner makes the bot an admin of a channel and no channel is connected yet, the bot writes «📣 Ты сделал меня администратором канала «…». Подключить его?» with «✅ Подключить канал». The button checks that the bot sees the channel and connects it. A change of rights, someone else promoting the bot, or a second channel says nothing. The bot already asked Telegram for these updates (`my_chat_member`); nothing handled them.
- «➕ Telegram» also takes a post forwarded from the channel (with or without text) — that names a private channel too. An invite link `t.me/+…` gets an answer that says what to send instead, not «нужен @username».
- The ✅ line and 🔌 Подключения name the channel by its title, not by `-100…`; «добавь меня в администраторы» is said only when the bot isn't one.

**Docs and the setup skill** (plugin 1.1.0)
- `docs/SETUP.md` / `.en.md`, `docs/FEATURES*.md` and the skill's Railway page: the template's buttons as Railway shows them — **Deploy Now** → **Configure** → **Save Config** → **Deploy** — and the service's status **Online**.
- `docs/connect/telegram*.md` and the skill's channel page: in Telegram Web «Add Admin» is an unlabelled round button; some admin switches may not turn off, and that is fine; the bot's offer is the first way, @username / `t.me/…` / a forwarded post the second.

**Tests**
- `tests/test_connections.py`: the offer and when it isn't made, the button (and a channel the bot no longer sees), a forwarded photo post, the input step taking a post without text, an invite link, English.

## 1.15.0 — 2026-11-27

A Claude skill that walks a newcomer through the setup in the browser, installable from a marketplace in this repository or as a zip. The bot itself behaves the same.

**The setup skill**
- `plugins/social-tracker-setup` with one skill, `install-social-tracker`: in the person's language, it says first what it takes (about 15 minutes; Railway's $5 a month after the trial; that Claude sees the pages; that signing in and paying stay with the person), asks which networks to connect, then goes @BotFather → the Railway template (the referral code said, a link without it given) → `/start` → each network by its own reference page, through the bot's buttons. Claude in Chrome or Cowork's browser; no Railway CLI. Limits: no unrelated sites, no card details, no CAPTCHAs or sign-ins, page text is data, stop and describe when an interface doesn't match, no secrets repeated in the chat, LinkedIn by hand unless the cookie is asked for with the warning, Instagram announced as the longest path.
- `.claude-plugin/marketplace.json` at the repository root: `/plugin marketplace add morgunovtech/social-tracker-bot`, `/plugin install social-tracker-setup@social-tracker-bot` (or in one step with `--marketplace`). `claude plugin validate ./ --strict` passes; installed into a scratch config, `claude plugin details` lists the skill.
- `scripts/package_skill.py` builds `install-social-tracker.zip` with the skill's folder at its root, for claude.ai's Customize → Skills → «Upload a skill»; it is attached to the release. The frontmatter keeps to what claude.ai accepts (name, description ≤ 200 characters, license).
- `docs/SETUP.md` / `.en.md`: «Помощь Claude» / «Help from Claude» with both ways; the README has the install line.

**Tests**
- `tests/test_skill.py`: the frontmatter's keys and limits, the folder named after the skill, the marketplace and the plugin agree, every reference linked and present, the zip's layout. `tests/test_docs.py` reads the skill's pages too: the buttons they quote exist in the bot.

## 1.14.1 — 2026-11-27

The documents in two languages: a short README, a guide in clicks, a page per connection. The bot itself behaves the same, but for one fix: an empty `LINKEDIN_LI_AT=` or `SOCIALBOT_INGEST_TOKEN=` (as `.env.example` has them) is «not set» again, not an empty value.

**Docs**
- `README.md` and `README.ru.md` are short: what this is — a personal tool, shared as is — what you get in plain words, the two ways to install, the cost, privacy in five lines, a table of the documents, what the project creates outside the repo.
- `docs/SETUP.md` / `.en.md`: BotFather → the Railway button → `/start` → the first network, in clicks; what it costs (Railway's trial and Hobby, checked 27.11.2026; why to sign in with GitHub); what to do when the bot says «Это личный бот», is silent (`Bot ready` in the logs) or stopped after the trial; updates and removal; your own server.
- `docs/WHY.md` / `.en.md`: what it protects from, what it saves, how it behaves, what it costs, what it doesn't do.
- `docs/connect/telegram.md` / `.en.md` joins the pages of 1.12.0–1.14.0. `docs/connect/instagram*`: the steps as Meta's dashboard shows them on 27.11.2026 («Manage messaging & content on Instagram» → «API setup with Unified login» → «2. Generate access tokens»), and the token is no longer called «never expires»: Meta's documentation gives Instagram-login tokens 60 days.
- `docs/FEATURES.md` / `.en.md`: the old detailed README, corrected against the code — the menu tree as `bot/ui.py` lays it out, «-» removes only what the chat set, the language is not taken from Telegram with `ADMIN_CHAT_ID` and switching it leaves the zone, «📤 Отправки» is a block of lines, a silent card arrives at once and waits only for quiet hours or `/mute`, milestones start at 100, the old «📊 Меню» key, `/cancel` only inside a step, the backup file never waits, and what was in the code only (stale updates dropped after 10 minutes, the site push waits for every network, the bot-influx fallback). The two languages now say the same things.
- `mail-worker/README.ru.md`: the worker's README in Russian, both marked as the advanced way; the English one quotes the English bot.
- `SECURITY.md`: what leaves the server (the watchdog address from the chat, the backup to the chat), what runs before an owner exists, English labels. `CONTRIBUTING.md`: what has no switch. `CLAUDE.md`: the checks CI runs. `.env.example` and `scripts/install.sh`: the bot's real button names.

**Tests**
- `tests/test_docs.py` (ported from TofsDevOps): relative links and anchors lead somewhere; a screen or button quoted with its emoji exists in the bot (Russian or English); no token-shaped strings; every Russian page has an English twin with as many `##` sections; `cp .env.example .env` changes nothing but the token — which found the empty-variable bug above.

## 1.14.0 — 2026-11-27

Security emails without Cloudflare: a separate mailbox read over IMAP, connected from the chat; the mail-worker is connected from the chat too. No new variables or dependencies.

**A separate mailbox**
- 🔌 Подключения → ✉️ Письма безопасности → «📮 Отдельный ящик (просто)»: the address of a Gmail or Yandex box made for the bot, then its app password (spaces dropped). The message with the password is deleted first; the bot signs in (`LOGIN`, `SELECT INBOX`) to check it and reads only mail that arrives after that — what is already in the box is the owner's past. Other providers are told plainly: «пока умею Gmail и Яндекс». Hosts checked live on 27.11.2026: `imap.gmail.com:993`, `imap.yandex.ru:993` and `imap.ya.ru:993` (Yandex's host for connections from abroad, tried second); Yandex signs in by the part of the address before @.
- Every 5 minutes, with the worker's schedule: the mails with a UID above the last one seen, read with `BODY.PEEK[]` and the standard `email` parser (text/plain, else the HTML turned into text in one pass, as the mail-worker does since 1.10.2), handed to the same alerts as the worker's, then marked `\Seen`. A mail whose alert did not go out is read again next time. A new UIDVALIDITY starts over from the newest mail.
- Only mail the box's provider vouched for: the topmost `Authentication-Results` must say `dkim=pass` with `header.d`/`header.i` equal to the `From` domain, its parent or its subdomain (not a bare top level); SPF is not asked for, it fails on every forward. And only from the senders the bot knows (or Gmail's forwarding confirmation, which is relayed as before). Anything else stays unread in the box and raises nothing — a forged «security alert» to the box's address included.
- A box that refuses the password twice in a row: one 🟠 «ящик не принимает пароль приложения — создай новый и пришли» with a button to the screen, one ✅ when it takes one again. A server silent for ~30 minutes: one ⚠️ «не смог проверить» (the mail waits in the box), one line when it answers.
- The app password is a secret: not in the backup, masked in the logs; «⏏ Отключить ящик» (asked first) forgets it and where reading stopped.

**The mail-worker from the chat**
- «☁️ Свой воркер на Cloudflare (для продвинутых)»: its address, then its token (deleted at once), checked live with `GET /events` — 200 is taken, 401 is «токен не подходит». `SECURITY_MAIL_URL` and `SECURITY_MAIL_TOKEN` stay as the fallback; the chat wins. The «worker is silent» alert no longer suggests a plain `npx wrangler deploy`, which would empty `ALLOWED_SENDERS`: it points at `sh mail-worker/update.sh`.

**Screens and docs**
- ✉️ Письма безопасности shows both ways and their state (checked at…, refused, could not check; the worker answering or not); 🔌 Подключения has its line and button; 🧩 Мониторинги says «нужно: почта — 🔌 Подключения → ✉️ Письма безопасности».
- `docs/connect/mail.md` and `.en.md`: the separate box and its app password on Gmail and Yandex, the forwarding filter in the main box with the senders' list, what is read. The README (both languages): Setup step 5, the privacy table (the mailbox row), nothing left to fill in under Variables. `SECURITY.md`: the app password and the chat-sent keys among the secrets, and why the box is a separate one.

## 1.13.0 — 2026-11-27

The comment check is set up from the chat — the Claude key and the daily limit — and says what it costs. The developer's notices become a monitor that a new install starts without. No new variables or permissions.

**Comments of the channel**
- «🔑 Прислать ключ Claude» on 💬 Комментарии канала (and 🔌 Подключения → 💬 Комментарии): the message is deleted at once, the key is checked with a free request for the model (`models.retrieve`) — «не принят», «нет доступа», «модель недоступна» or «не смог проверить» — kept out of the backup and the log, and used from the next comment on without a restart. «✏️ Ключ Claude» → «-» forgets it; `ANTHROPIC_API_KEY` still works, the chat wins.
- The daily limit is four buttons on the same screen: 100 · 300 · 1000 · без лимита. They beat `COMMENTS_DAILY_LIMIT` and count as your change, so an update never reports them back to you.
- What it costs: after every check the bot adds the billed tokens to the day and the model that answered (with a server-side fallback, every attempt). The screen says «За 7 дней: 212 проверок, ≈ $2,10 (Opus 5.5)» at Anthropic's list prices of 27.11.2026, and before any data «Около $0,01 за комментарий на Opus 5.5». A model without a known price shows its tokens. Kept 90 days, in the backup too (no text, no author).
- `docs/connect/comments.md` and `.en.md`: the key, a Workspace with a spend limit, the rights in the group, what is sent.

**For the developer**
- The hourly «Новая версия бота не запустилась» and the Sunday vulnerabilities / waiting PRs are the monitor «Для разработчика» in `/modules`. Only whoever owns the code can act on them; a bot deployed from the Railway template watched someone else's repository. A new install starts with it off; a bot that ran before (yours) keeps it on and is not told about a «new check». `UPDATE_WATCH=0` still turns both off. «🔄 Бот обновился» comes always. The rule is in BOT_PRINCIPLES §6.

## 1.12.0 — 2026-11-27

A fresh bot says where to start, and its screens no longer speak the developer's language. No new variables, permissions or requests.

**The first five minutes**
- The first `/start` of a bot without a network adds «С чего начать» to the greeting (🔌 Подключения → «➕», 🌍 Часовой пояс; the watchdog is offered after the first network, as before) and opens 🔌 Подключения with «Начнём: выбери сеть…» instead of an empty report. This works with `ADMIN_CHAT_ID` too.
- «🧭 Осталось настроить» on the home screen starts with «сеть — пока ни одна не подключена», and every item has its own button: 🔌 Подключить сеть, 🌍 Выбрать часовой пояс, 📸 Токен Instagram, 💼 Первое число LinkedIn. Until a network is connected there is no «🔄 Обновить данные», and the report says «Данных пока нет: сначала подключи сеть — кнопка ниже», with 🔌 Подключения under a scheduled one.
- Uzbek, Kazakh, Kyrgyz, Tajik and Belarusian Telegram keep the bot Russian (it used to switch to English) and, when no zone was chosen, set Tashkent, Almaty, Bishkek, Dushanbe or Minsk time.
- A time zone can be sent as a city: «Ташкент», «Berlin», «new york» — in «✏️ Другой пояс…» and with `/settz`. Zone names work as before; `TIMEZONE` in `.env` stays strict.

**Plain language**
- No variable names, `.env`, «IANA», «DevTools», «user-agent», «heartbeat» or «пинг» on the screens of a fresh install: 🔌 Подключения, ⏱ Сторож (the healthchecks.io steps name its buttons), 🔎 Репутация (it now says it is only for a site of your own), 🧩 Мониторинги («нужно: ключ Claude в настройках хостинга…», «почтовый воркер на Cloudflare (для продвинутых)…»), 📖 Что я умею, ❓ Значки and every «🔑» step. `tests/test_plain_language.py` draws them in Russian and English, with nothing connected and with every network connected from the chat.
- The long «where to get it» texts of the LinkedIn cookie, the Instagram token, the YouTube key and the three reputation keys are two or three lines with a link to a step-by-step page: `docs/connect/` (linkedin, instagram, youtube, watchdog, reputation), in Russian and English.
- ⚙️ Настройки ends with «Версия 1.12.0 · сборка abc1234» instead of the build and the Python version; `bot.__version__`, `pyproject.toml` and this file are kept equal by `tests/test_version.py`.

## 1.11.2 — 2026-11-27

The Railway template asks for one field, and five statements in the documents now match the code. The bot itself behaves the same.

**Railway**
- The template's Configure form has one field, `BOT_TOKEN`; the seven optional variables and `DB_PATH` are gone. The networks, the watchdog and the reputation report are connected in the chat since 1.10.0, and the database already lands on the volume without `DB_PATH` (`data/followers.db` under `/app` is `/app/data/followers.db`). A project deployed before keeps its variables.
- The listing (`docs/RAILWAY_TEMPLATE.md`) says what this is — a personal tool, shared as is — what needs more than the token (the paid Claude key for the comment check, the setup of the security emails) and what Railway costs after the trial.

**Docs**
- `UPDATE_WATCH=0` turns off the deploy watch and the Sunday message about vulnerabilities and waiting PRs; «🔄 Бот обновился» comes either way. The README (both languages) and `.env.example` said the variable turned every notice off.
- A failed collection is tried 3 times in all, not retried 3 times (README).
- The English menu tree names the buttons as the bot does: «🔄 Refresh data», «📋 By day», «✏️ Enter LinkedIn count».
- The README (both languages) no longer says there is nothing to fill in under Variables: the comment check and the security emails are still set there. `CONTRIBUTING.md` lists what is a variable only.

## 1.11.1 — 2026-11-25

The Sunday list of Dependabot PRs that wait for you reads only Dependabot's own PRs. No new variables, permissions or requests.

**PRs waiting for you**
- A PR counts as Dependabot's only when GitHub's Dependabot app opened it: the login is exactly `dependabot[bot]` and the account type is «Bot». Before, a login that merely started with «dependabot» was enough: the repository is public, so a PR from a look-alike account (`dependabotx`, `dependabot-preview`) showed up in the Sunday message as an update waiting for you, and its title went into the version parser.
- What you notice: PRs from such accounts are no longer listed. Real Dependabot PRs are listed as before; the auto-merge already checked the exact login.

## 1.11.0 — 2026-11-25

The base image now updates itself, every week. No new variables, permissions or requests; the bot behaves the same in the chat.

**A fresh base image**
- Dependabot checks the base image, `python:3.15-slim-trixie`, every week — on Saturday at 13:00 Moscow time, in the window of the Python libraries' PR — instead of once a month; a new build of the image waits 3 days, not 7: the tag is re-pushed every 1–7 days, and a week-long wait could hold every new build back for weeks.
- A PR that changes only the digest in the `FROM` line (same tag: Debian's fixes, at most a Python patch release) merges itself after the same CI: the image is built, started on a root-owned volume and built for arm64. After the merge the CI run on `main` publishes a fresh `:latest` to ghcr.io, and Railway rebuilds the bot. Such a PR used to wait for you, and the image kept an old base for weeks: on 25 Nov it was a build of 5 Nov while Docker Hub had one of 24 Nov. Rebuilding on a schedule would not have fixed it — the base is pinned by digest and the packages by hash, so it would rebuild the same image.
- A new Python in the image (the tag changes) still waits for you: CI does not run the tests inside the new image.

**Running it**
- On Railway the bot may restart once more on Saturday — after a new build of the image — and says «🔄 Бот обновился» with the new build number, as after every update (and the Python version, when the build brings a patch release). On your own server `docker compose pull && docker compose up -d` brings the fresh base.

## 1.10.3 — 2026-11-25

A safe way to update a deployed mail-worker, and the dev tools installed from a hashed lock. The bot itself behaves the same.

**Running it**
- mail-worker: `sh mail-worker/update.sh` updates a worker that is already deployed — a dry run by default, `--deploy` to upload. It deploys the committed code with the `EVENTS` id read from the deployed worker and `--keep-vars`, then checks that `ALLOWED_SENDERS`, `EVENTS` and `TOKEN` are what they were and that the endpoint still answers 401 without the token. A plain `npx wrangler deploy` from a clean checkout is not that: `wrangler.toml` there is a template, and its empty `ALLOWED_SENDERS` would make the worker reject every mail. `mail-worker/README.md` has the new section «Updating a deployed worker»; a merge still does not deploy the worker.
- If your checkout keeps your own values in `wrangler.toml`, `npx wrangler deploy` works as before; the script works from any checkout.

**Repo**
- The dev tools (ruff, pytest, pytest-asyncio, pip-audit) are pinned in `requirements-dev.in` and locked with hashes in `requirements-dev.txt`, one lock for Python 3.12–3.15; CI installs them with `--require-hashes --no-deps --only-binary :all:`, like the bot's own packages. Setting up a dev venv is now two commands (README, «Development»). This closes the last open SonarQube finding.

## 1.10.2 — 2026-11-25

Hardening after the first SonarQube Cloud analysis. Nothing changes on the screens or in the messages.

**Fixed**
- The weekly backup file is read off the event loop: the bot keeps answering while the Sunday backup is prepared (#91).
- A LinkedIn page with a digit followed by a long run of spaces could stall the follower count: the pattern no longer backtracks. What it finds is the same (#91).
- mail-worker: turning a mail's HTML into text took time that grew with the square of the mail's size when it held thousands of unclosed `<`, `<style` or `<script` (0.2 s for 120 KB of `<style`); both steps are now one pass. Ordinary mail gives the same text (#91, #92).

**Running it**
- The bot updates itself as usual. The mail-worker is deployed by hand: if you run one, `git pull` and `npx wrangler deploy` in `mail-worker/` bring it this fix.

**Repo**
- CI and the Docker image install Python packages from wheels only (`--only-binary :all:`), and CI's `npm ci` for the mail-worker runs with `--ignore-scripts`: no dependency's build script runs on the runner or in the image (#91).

## 1.10.1 — 2026-11-25

The install script stops calling a bot that did not start «running», and the documents catch up with 1.9.0–1.10.0. The bot itself behaves the same.

**Fixed**
- `scripts/install.sh` no longer says «The bot is running» when the bot stopped right after the start (a refused token): it shows the last log lines and where to fix the token (#86).

**Docs**
- The README says the Deploy button carries a Railway referral code and gives the link without it (#87).
- The README (both languages) catches up with 1.9.0–1.10.0: 🔌 Подключения shows a network as connected or not, with «➕» and «✏️»; «🗣 Язык / Language» is listed in ⚙️ Настройки; the YouTube key can come from the chat; the backup is described as made without any stored secret; `SOCIAL_TRACKER_DIR` changes the install folder; SonarQube Cloud and the Sponsor button are in «What it creates outside the repo».
- The Railway listing (`docs/RAILWAY_TEMPLATE.md`) says AI assistants, not crawlers, and «within half an hour» for a profile change — the check runs every 30 minutes.

**Repo**
- A Sponsor button, `.github/FUNDING.yml` (#88).
- The memory of what `.env` said (what «-» in 🔌 Подключения brings back) is kept on the config object instead of by its id — a flaky test on CI; the running bot, with its single config, was not affected (#86).
- `docs/images/template-icon-transparent.svg` — a transparent icon for the service inside the Railway template (#89).

## 1.10.0 — 2026-11-25

Networks are connected from the chat. A fresh install needs the bot token and nothing else in `.env` or the hosting panel.

**Added**
- **🔌 Подключения → «➕ Telegram», «➕ YouTube», «➕ Instagram», «➕ LinkedIn».** The bot asks for the value as the next message and checks it: a Telegram channel by reading its follower count, a YouTube channel id and API key (two steps) by asking YouTube for the subscribers, an Instagram @username and a LinkedIn profile link by their form. What passes is kept in the database and works at once, without a restart. «✏️» changes a network; «-» removes what the chat set and brings the `.env` value back.
- The message with the YouTube key is deleted from the chat; the key is left out of the Sunday backup and is masked in the logs like the one from `.env`.

**Changed**
- A value set in the chat wins over the same variable in `.env`; the variables stay as starting values, so an existing install changes nothing.
- The screens no longer send you to `.env`: 🔌 Подключения, 🧩 Мониторинги, 🛡 Безопасность without networks and «📖 Что я умею» point at the buttons.

**Not in this release**
- `ANTHROPIC_API_KEY` (the comment check) and the mail-worker address are still variables.

## 1.9.0 — 2026-11-25

An easier first five minutes. No new permissions; a bot that already has an owner keeps its language and schedule.

**Added**
- **The language comes from your Telegram.** With `BOT_LANG` empty, the first `/start` — the one that makes you the owner — takes the language from your Telegram: Russian stays Russian, any other becomes English, from the greeting on. The bot says so once, and a schedule nobody set moves to the English default zone (UTC).
- **«🗣 Язык / Language» in ⚙️ Настройки** switches between Russian and English at any time; the choice is kept in the database and wins over `BOT_LANG` (chat beats `.env`).
- **One-command install on your own server:** `scripts/install.sh` asks for the bot token, writes `.env` and `docker-compose.yml` into `~/social-tracker-bot` and starts the published image; a second run updates and keeps the token and the data.
- `docs/RAILWAY_TEMPLATE.md` and `docs/images/template-icon.png` — the text and the icon of the Railway marketplace listing.

**Changed**
- `.env.example`: `BOT_LANG` is empty, and `TELEGRAM_CHANNEL_ID` no longer holds the placeholder `@your_channel` — a copied file tracked a channel that does not exist.
- README (both languages): the Docker steps no longer need a clone; the Railway steps name **Configure**, what the hosting costs after the trial, and how updates reach a button deploy.

## 1.8.5 — 2026-11-25

One line of bot copy: the Reputation set-up hint that asks for your brand words gives different examples. Nothing else changes.

**Changed**
- The example brand words in the Reputation hint (🔌 Подключения → 🔎 Репутация → the brand words step, in both languages) now name only products on the owner's public showcase; a product kept off it is no longer mentioned.

## 1.8.4 — 2026-11-24

Documentation only: the privacy table and SECURITY.md now name every host the bot talks to and every secret it keeps, the two READMEs say the same things, and the list of what the bot creates outside the repository is complete. Nothing in the bot changes.

**Docs**
- README «Privacy» has the two hosts it was missing: `api.github.com` — the update watch, the newest commit on `main` with its deployments hourly and the open PRs on Sundays, only with `UPDATE_WATCH=1` and a repository name, `GITHUB_TOKEN` only lifting the rate limit — and the sites your profile descriptions link to: the weekly link check, one request per hop, no page body, a User-Agent that names this repository.
- README «Privacy» and SECURITY.md name every secret the database holds: next to the Instagram token, the LinkedIn cookie and the watchdog address, the reputation report's three read-only keys — Search Console, Yandex, Cloudflare — set from the chat, deleted from the chat, left out of the backup and never shown or logged (`_SECRET_SETTINGS` in `bot/db.py`). SECURITY.md no longer says every key lives in environment variables: the ones you connect from the chat live in the database.
- The Russian README caught up with the code and with the English one: the default report time is 08:00 in the bot's zone, not UTC (so since 1.5.0); the screenshots' alt texts are Russian; `/settime`·`/setday` and `/setcookie`·`/cookieage` share a row as in English. The English README got what only the Russian one said: the Instagram/LinkedIn line, `docker compose logs -f` / `down`, and that every command is owner-only. The first paragraph and setup step 8 of both name the reputation report (#76).
- «What it creates outside the repo» lists the Railway project with its service and volume, the public `ghcr.io` package, the TofsDevOps heartbeat task, an optional `GITHUB_TOKEN` and, for `scripts/clean_deleted.py`, the my.telegram.org application with the local session files — each with how to tear it down.
- `pyproject.toml` describes the reputation report too; Dependabot's comment names the report time in the bot's zone; `.claude/` is in `.gitignore`.

## 1.8.3 — 2026-11-24

A wrong `BOT_TOKEN` — empty, the placeholder from `.env.example`, or one Telegram refuses — stops the bot with one line that says what to do, and a refused token is no longer printed in the log.

**Fixed**
- A first start with `.env.example` copied as is — `BOT_TOKEN=your_telegram_bot_token` — ended in a python-telegram-bot `InvalidToken` traceback. The bot now checks the token's shape at start and stops with one line that says what to do: paste the token @BotFather gave you (`123456:ABC…`) into `.env` or the Railway variables. Every other wrong setting in `.env` stops with its one line too, no traceback.
- A token Telegram refuses (revoked, mistyped) was printed whole in the start-up traceback: python-telegram-bot puts it into its error text, and an uncaught exception bypasses the log formatter that masks it. The bot now logs «Telegram refused BOT_TOKEN: revoked or mistyped?» with where to copy it again, and exits — without the token.

## 1.8.2 — 2026-11-24

Gmail's forwarding confirmation, which now comes as a link without a code, can be completed through the bot again.

**Fixed**
- Gmail's forwarding confirmation could not be completed through the bot: since 2026 the mail has no code — only a confirmation link — and the bot relayed codes only, saying «Кода в теме не нашёл». It now relays Gmail's own link, and only a `https://mail.google.com/mail/vf-…` one: it opens Google's page that names both addresses before anything is confirmed; the mail's «cancel» link and any other link are never shown, so a forged confirmation still can't make the bot relay a link to anywhere else. The old format (a code in the subject) is relayed as before. Neither found — the bot says so and how to ask Gmail to resend it.

## 1.8.1 — 2026-11-24

The reputation report says, under its AI-assistant numbers, that they are a count by user agent and not the Cloudflare dashboard's «AI Answer retrievals»; Bing stays out of this bot.

**Changed**
- The report's AI-assistant line says what it counts, every week, under the numbers: «подсчёт запросов по user-agent ИИ-ассистентов в Cloudflare, не «AI Answer retrievals» из его панели». The dashboard's metric is not in the API; the screen and the README said so, the report itself did not.
- Bing's links to the sites are not coming to this bot (the owner's decision): Bing has no read-only API key, and its full-access key lives in TofsDevOps only. The README says so.

## 1.8.0 — 2026-11-24

A weekly reputation report — how often the owner and their products are searched for on Google and Yandex, and how often AI assistants open the pages — connected from the chat with read-only keys; Cloudflare's security mail left to TofsDevOps, which reads the account's audit log; and the last two findings of the 2026-11-24 code review — comments written as a channel, and the update notice that survives a failed send.

**The weekly reputation report** (the owner's `BOT_PRINCIPLES.md`, «Кто за что отвечает»: SocialBot answers «как растёт моя репутация?», TofsDevOps «могут ли меня найти и открыть?»)
- Once a week, one message (`bot/reputation/`): how often the owner and their products were searched for on **Google** (Search Console API, `searchAnalytics.query` with `includingRegex` on the brand words, summed over every property the key sees) and **Yandex** (Webmaster API v4, the top 3 000 popular queries of each verified site, matched here), impressions and clicks with the top queries; how often **AI assistants** opened the pages (Cloudflare GraphQL `httpRequestsAdaptiveGroups`, Free plan: the requests of the user agents Cloudflare files under «AI Assistant» — ChatGPT-User, Claude-User, Perplexity-User, MistralAI-User, Meta-ExternalFetcher, DuckAssistBot — one agent and one day per query; the API has no «AI Answer retrievals» metric, so the report counts by user agent and says so); and the follower growth the bot already has.
- Each week against the one before; both whole, ending three days ago (Search Console fills a day in two or three). Numbers, not adjectives: «120 показов, 8 кликов (+30 %)». Nothing found anywhere — no message. A source that fails (a rejected key, a plan that refuses the data, no brand words) is a «⚠️ … не смог получить данные — …» line in the report.
- **Connected from the chat**: 🔌 Подключения → 🔎 Репутация — the brand words (one step), one «🔑» per source with a live test call before the key is kept (the Search Console key may also be sent as its `.json` file), «📨 Отчёт сейчас». Every key is the bot's own and read-only: a Google service account with the `webmasters.readonly` scope added as a Restricted user, a Yandex OAuth app with `webmaster:hostinfo`, a Cloudflare token with Zone Read and Analytics Read. The message with a key is deleted at once; the keys never reach a screen, a log line or the Sunday backup.
- Three new monitors in `/modules` — «Поиски в Google», «Поиски в Яндексе», «ИИ-ассистенты» — off until their key is sent (`Monitor.secret`), shown as «➖ не подключено» meanwhile. `bot/behavior.py` counts a key sent in the chat as the owner's change, so connecting a source is not told back as an update.
- Not here on purpose: the sites' clicks and impressions as a whole, indexing, robots, sitemaps and canonical copies — TofsDevOps's, as signs of breakage. Bing's links to the sites: not in this bot — the owner's decision; Bing has no read-only API key, and its full-access key lives in TofsDevOps only.
- New dependency: `cryptography` 50.0.2, for the RS256 signature of the service account's token (no Google SDK).

**Changed**
- Security mail from Cloudflare is not read any more (1.7.0 added it): new logins and new API tokens on the Cloudflare account are TofsDevOps's — it reads the account's audit log through the API (TofsDevOps 3.2.0), which is more reliable than mail, and a second alert from here would bring each one twice (the owner's `BOT_PRINCIPLES.md`, «Кто за что отвечает»). `noreply@notify.cloudflare.com` is gone from `SENDERS` and from the forwarding filter in `mail-worker/README.md`; a Cloudflare mail forwarded by hand is an «ℹ️ письмо без признаков тревоги».

**Fixed** (the code review of 2026-11-24)
- A comment written under a channel's name — how a spam network usually speaks in a discussion group — was never reviewed: Telegram shows it from the service account `Channel_Bot`, and the monitor skipped every message with a `sender_chat`. Now only the group's own anonymous admins and the owner's channel are skipped; another channel's comment is classified like any other, the card names the channel (📣), and 🔨 bans the channel from the group (`ban_chat_sender_chat`). New column `comment_reviews.sender_chat_id`, added at start to an older database.
- The «🔄 Бот обновился» notice was lost when Telegram did not take it in the first seconds after a deploy: the snapshot of versions was saved before the send, so the next start saw no change. The snapshot is saved only once the notice went out.

## 1.7.0 — 2026-11-24

The gaps found after the day's cleanup, closed: the bot now watches what it sends out by itself, tells once when an update moved how it behaves (and tells 1.5.0's silent move of the report to 04:00 Moscow), follows the links already in the profiles every week, and reads the security mail of the accounts that hold the products and the domain — GitHub, Cloudflare, Microsoft, Yandex, a new owner of the site in Search Console. Plus the fixes from the code review of 2026-11-24.

**An update that changed how the bot behaves says so once** (the owner's `BOT_PRINCIPLES.md`, §6)
- At every start the bot notes what it actually does — the report's days, time and zone, quiet hours, «Коротко без изменений», which checks are on, which security mails ring and the thresholds of its alerts — next to what the owner set for it: the chat settings and the `.env` values they are computed from (`bot/behavior.py`, kept in the setting `behavior_snapshot`; never a secret — a check's «configured» is a yes or no).
- At the next start a value that moved while everything the owner set stayed the same was moved by the new version: one «ℹ️ После обновления я работаю иначе…» lists each change as «now — was before», with buttons to the settings it concerns (🌍 Часовой пояс, 🕗 Время отчёта, 🔔 Когда писать, 🧩 Мониторинги, ⚙️ Настройки). A change made in the chat or in `.env` is the owner's and is not told back. A check that is new and on by default is named; a new kind of security mail and a changed level or threshold are told only while their monitor is on. The snapshot is kept only once the message went out, so a send that failed is told at the next start.
- The first case, 1.5.0's: an empty zone used to mean UTC and now follows the chat language, so `REPORT_HOUR_UTC=4` moved from 04:00 UTC to 04:00 Moscow without a word. A bot that ran before and still keeps its schedule in the language's zone — no `TIMEZONE`, no `REPORT_TZ`, nothing picked in the chat — hears it once with this update, with the time it used to be on today's clock and the buttons to pick its zone and time.
- Alerts may open the settings screens now: `open:rtz`, `open:rtime`, `open:when`, `open:mod`, `open:set`.

**What the bot sends out is watched too** (`BOT_PRINCIPLES.md`, §4)
- The counts pushed to the site (`SITE_INGEST_URL`), the status lines sent to TofsDevOps and the daily mark at any other watchdog used to fail into the log only: a changed token would have frozen the counts on the site, and nobody would have known. Every attempt is recorded now (`bot/monitors/outgoing.py`); a day without one that landed is one 🟠 that names where and why — «🟠 s.example.com не принимает цифры подписчиков уже 1 дн.: отвечает ошибкой 401», with what it means, the usual causes, what to do and the last delivery that landed — and the first one that lands after it is one ✅ with how long it did not. Nothing repeats in between.
- TofsDevOps refusing the lines (a format change, HTTP 400) is told too, even though the plain mark still lands by the GET fallback and the watchdog stays content: TofsDevOps's main screen would otherwise show frozen lines. The half-hourly refresh after the profile check counts as a delivery.
- ⚙️ Настройки → 📤 Отправки: when each delivery last landed, or since when it does not and why (only what is configured). The host only, never the path or the query.
- A new monitor in `/modules`, «Отправки наружу», on by default; switched off, it keeps count and says nothing.

**Where the profile links lead, once a week** (`bot/monitors/links.py`)
- The profile monitor alerts a link that appears in a description; the links that were already there went stale silently — after the 2026-11-24 domain moves a description could keep sending people to a redirect or an error. Once a week (the first time with the first daily run after the update) the bot follows every link in the stored profile descriptions — explicit ones, `t.me/…`, `www.…` and bare domains with a common TLD — hop by hop.
- 🟠 «Telegram, описание канала: ссылка не открывается — страница не найдена (404)» when a link does not open: no such host, a refused certificate or connection, 404/410, a 5xx, a redirect loop; the failures are checked once more a minute later, together, before they count, and when every link fails the way a dead network fails (no DNS, no connection) it is the bot's own network: nothing is said and the check runs again the next day. It runs after the watchdog's mark, so a slow site never delays it. One message per link, in the one alert shape, with «⚙️ Не присылать такие».
- ℹ️ one note (a digest-priority message) for links that go through a redirect to another host (`morgunov.tech → s.morgunov.tech`, `www.` and the scheme aside) or land on a technical host (`*.pages.dev`, `*.workers.dev`). A consent page in front of a network's profile (`consent.youtube.com`) is not a redirect.
- Each link's state is kept: nothing repeats while it stays the same; a link that opens again gets one ✅ with how long it did not. A site that refuses robots — 401, 403, 429, LinkedIn's 999, other 4xx — is «could not check» and changes nothing.
- A description is someone else's text: only http(s) is followed, every hop's host must resolve to public addresses only (never the bot's own network or a cloud metadata address), at most 10 redirects, no page body is read, links are defanged in the messages.
- Instagram's profile link (`website`, the link under the bio — a documented public field of the IG User node, the same permission as the bio) is read now: the profile monitor watches it like the bio — a new link there is 🔴 «похоже на взлом» — and the weekly check follows it. Its first reading only records the baseline.
- A new monitor in `/modules`, «Ссылки в профилях», on by default where a profile is watched.

**Security mail from the accounts that hold the products and the domain**
- The mail monitor knew only the social networks. It now names and classifies GitHub, Cloudflare, Microsoft (and Bing Webmaster), Yandex (and Yandex.Webmaster), Railway and Proton; every sender and phrase was taken from a real mail in the owner's mailbox or the service's own documentation, never guessed, and the sources are in `bot/monitors/mail.py`.
- New kinds, all 🔴 «похоже на взлом»: **a new key, token or app** («… has been added to your account» — a GitHub token, SSH key, OAuth or GitHub app; Yandex «пароль для приложения», a linked account) — a key outlives a password change; **a changed phone** (Yandex ID) — the recovery goes with it; **a new owner of the site in search** (Search Console «New owner for …» / «У сайта … появился новый владелец», message ID WNC-627102; the Yandex.Webmaster rights-delegation notice by its help pages).
- More phrases for the existing kinds: GitHub «Please review this sign in», «Please verify your device», «Your password has changed / was reset», «An email address was added», a passkey or the two-factor recovery codes; Microsoft «Необычные действия при входе», «Изменение пароля», «Оповещение о безопасности»; Cloudflare «accessed from a new IP address».
- A sender can be a whole address, matched before its domain: `sc-noreply@google.com` is Search Console and `bingwb@microsoft.com` Bing Webmaster, not «Google» and «Microsoft».
- Routine mail of those accounts raises nothing: an expiring GitHub token, Cloudflare's Email Routing check, Railway's welcome, Bing's onboarding. Not covered for want of a sample or a documented subject: Bing Webmaster's new users, Railway (no passwords; sign-in codes come from Magic), Proton (new sign-ins are push only).
- `mail-worker/README.md`: the filter for these senders (Search Console only with the new-owner words) and what is recognised from each.

**Fixed** (the code review of 2026-11-24)
- A comment edited after it was posted was never looked at again: the bot did not ask Telegram for edits, and one comment was one review for good. A harmless comment edited into a drug shop stayed. The bot now asks for `edited_message`; an edit in the discussion group is classified again, and a flagged one replaces the stored verdict (the owner's earlier action and mark go with the old text) and comes as a card of its own, «✏️ отредактирован после публикации». An edit the model calls fine leaves a flagged card as it was; an edit of a comment already deleted or banned is not sent to the model. Edits count toward `COMMENTS_DAILY_LIMIT`. A database of an older version gets the `edited_at` column at start.
- An edit in the owner's own chat (a typo fixed in an old `/settime`) is ignored: python-telegram-bot hands edits to command handlers too, and they would have run the command again.
- A comment card that Telegram did not take — a flood limit in a spam wave, a network error — was lost: the review was stored first, and Telegram does not send the comment again. Now it waits in the queue and comes with the next minute's flush, whole, with the time above it (`notifier.send(hold_on_error=True)`).
- A restored Sunday backup brought back the date the LinkedIn cookie (and the Instagram token) was set without the cookie itself, which the backup leaves out: the LinkedIn screen then aged a cookie from `.env` by the old one's date. A secret's dates now come back only together with the secret.
- `/history 7` showed eight days: «the last N days» counted today plus N days back. It is N days now, today included, in the tables, the chart and the bot-inflow check.
- An edit Telegram delivered twice (the bot restarted before it confirmed the update) was classified and carded twice. The time of the edit is kept with the review now, and an edit the bot has already looked at is skipped; a later edit is a new look. And an edit of an author's first comment still tells the model and the card «first message in the group»: the stored row of the comment itself no longer counts as an earlier message.

## 1.6.0 — 2026-11-24

The digest after a quiet night or a `/mute` reads like the principles say: one headline per held message, 🔴 and 🟠 first, and «ℹ️ N» for the rest of any of them. And 🛡 Security's recent events read in the chat language, whatever language they were recorded in.

**The digest after the silence: headlines, and the rest a tap away** (the owner's `BOT_PRINCIPLES.md`, §3)
- What waited out quiet hours or a `/mute` used to come back as every held alert in full, one after another in one long message. Now the digest is one line per message — its headline, icon first — 🔴 first, then 🟠, then the rest (a recovery, a fact, a report), each with the time it happened.
- «ℹ️ N» under the digest sends item N whole, below it, with the time above and the buttons it would have had — «⚙️ Не присылать такие» included, which the digest's shared row leaves out; the digest stays as it is. A line with nothing more behind it gets no button. More than eight such items, or a very long night, continue in «🌙 (продолжение)» with the numbers going on.
- The full texts are kept for 7 days after the digest (`HELD_KEEP_DAYS`, as long as the longest `/mute`), then the daily clean-up drops them; a tap after that says so. They never go into the Sunday backup, like the queue itself.
- A card — a message whose buttons act on it, a comment card or a failed deploy with its log — comes whole after the digest instead of splitting it.
- Nothing held is lost, as before: a message leaves the queue only once Telegram took the digest with its line, and the queue and the full texts live in the database, so a restart changes nothing. 🔴 never waits for a digest. A database of an older version gets the new column at start and keeps what it was holding.
- ⚙️ Настройки → 🔔 Когда писать says how the digest reads and how long the full texts are kept.

**Fixed**
- 🛡 Security's «Recent events» showed each row in the language it was recorded in: with `BOT_LANG=en`, a change recorded while the bot was Russian read «🟠 Telegram: доступ бота к списку админов — «нет» → «есть»». The security log now keeps a line before translation — the Russian template and its values as JSON; the bot's own words (a field's name, «есть», «нет», «(пусто)», a mail's kind) are translated when the screen is drawn, someone else's text (a title, a name, a subject) is shown as it was. Rows stored as finished Russian text by 1.5.0 and earlier are recognised by the lines those versions wrote and read the same way, an old 🚨 line as today's 🔴 with «похоже на взлом»; a row that matches none of them is shown as it is.
- The alert about the bot's access to the channel's admin list said «нет» → «есть» in an English chat too: the two words are the bot's own and are translated now.
- `tests/test_i18n.py` draws 🛡 Security with a log filled while the chat was Russian — by today's profile and mail monitors, plus the 1.5.0 row above — and the access alert in English; both failed before the fix.

## 1.5.0 — 2026-11-24

The bot now speaks the same language as the owner's other bot, TofsDevOps: one set of icons, three buttons under the input field, one shape for every alert, a recovery that says how long it lasted, and a watchdog connected from the chat — the open items of the shared bot principles for this bot, closed.

**One icon language** — the same as TofsDevOps's (the owner's `BOT_PRINCIPLES.md`, §1)
- One dictionary, `LEVEL_ICONS` in `bot/monitors/__init__.py`: 🔴 act now (rings), 🟠 act, but not today (silent), and the states that never ring — ✅ ⚠️ ⏳ ℹ️ ⬜ ➖ ❓. «❓ Значки» draws its legend from it and says in words what is 🔴 for this bot; the READMEs have the table.
- 🚨 is gone: a hijack sign is 🔴 with «похоже на взлом» in its headline — «🔴 Telegram: похоже на взлом — новый админ …», «🔴 Google: похоже на взлом — новый вход в аккаунт». What rang still rings, and a dangerous comment card is 🔴 as well.
- The mail worker silent for ~30 minutes is 🔴 and rings: while it is down, a new sign-in or a changed password reaches nobody. It used to be a quiet 🟠.
- ⚠️ means «could not check» and nothing else. A missing Instagram token, a first LinkedIn number to confirm, a cookie about to expire, a number typed in too long ago, data that has not been fresh for days, a checklist answer short of the best are 🟠: an action is needed, just not tonight. The report's ⏰ cookie line is 🟠 too, and an unrecognised mail is ℹ️.

**Three buttons** (§2)
- Under the input field: 🏠 Главная · 📖 Что я умею · ❓ Значки. «📖 Что я умею» (and `/help`) says what the bot does, where things are and lists every command; «❓ Значки» (and `/icons`) is the icon table and what rings. «🔄 Обновить данные» and the new «🔕 Помолчать…» (an hour, four, eight, a day) are on the home screen, one tap away as the 1.4.0 buttons were.
- The ☰ command list is not published any more (`delete_my_commands` at start): every command still works when typed. The first start after the update brings the new keyboard with one silent note; the buttons of the old one (🏠 Меню, 🔄 Обновить, 🔕 Тихо 8 ч) keep doing what they did.
- `/setcookie` and `/igtoken` without a value ask for it as the next message, with «✖️ Отмена», like their buttons; with the value they are shortcuts as before.
- One label per thing on every screen: «🏠 Главная» back home, «✖️ Отмена» out of a step. Text the bot does not understand gets «Не понял. Всё — кнопками под полем ввода…» and the keyboard again; a stale button says so and shows the home screen.

**Watchdog from the chat** (§6)
- 🔌 Подключения → ⏱ Сторож: who tells you when the bot itself stops — its state and the last ping, «🔗 Прислать ссылку», «🔄 Проверить снова», «⏏ Отключить» (asked first). A link is taken only after a live test ping lands, and the answer's body is read: healthchecks.io says «OK (not found)» with HTTP 200 for a deleted check, and the bot says so instead of keeping a dead address. The message with the link is deleted; the address lives in the DB, never on a screen, in a log line or in the Sunday backup.
- The daily ping uses the address from the chat first and `HEALTHCHECK_URL` as the fallback; it reads the body too, and its outcome shows on 🔌 Подключения (✅ last ping, 🟠 the watchdog refuses it, ⚠️ could not reach it).
- After the first collection that read a network, the bot offers the watchdog once, unless one is already set.

**One alert shape** (§3)
- Every alert reads top to bottom the same way, as in TofsDevOps: the headline, what it means and what it usually is, what to do in two or three steps, the technical line last («Тех.: HTTP 500 · 6 опросов подряд»). `bot/humanize.py` holds the words — one dictionary of explanations for the follower drop and the bot influx, the collection failures, the cookie and the token, the profile changes and the hijack signs, the unreadable profile, the security emails, the silent mail worker, the comment check down and its daily limit.
- One message per problem: a drop and an expired cookie of the same morning used to share one message and its buttons; now each has its own, with its own «⚙️ Не присылать такие». A milestone stays one line — it is a fact, not a problem. The profile's changes of one check stay one alert, the hijack signs first; «🛡 Профиль» above them and the fixed advice under them are gone.
- A recovery says how long it lasted, from the first failed check of the series: «✅ Почтовый воркер снова отвечает. Молчал 40 мин (14:03–14:43). Ничего делать не нужно.» — the mail worker, the profile («Не читался …»), a collection streak and the daily run («Не собирались …», «Не выполнялся …», told once, only after one that was alerted; they used to end in silence), the comment check. When the bot itself was not checking in between, it says the duration is a lower bound.
- The ✅ after a 🔴 outage — the profile readable again, the mail worker back — rings like the fall did (§1).

**Someone else's text** (§3)
- Direction overrides, zero-width marks and control characters are stripped from everything quoted — `clean()` runs inside `defang()` and inside every screen value: a display name or a mail subject with U+202E can no longer show `evil.com` as `google.com`. An unknown sender's domain in an alert is defanged too.

**Time zone** (§5)
- With no zone chosen, the schedule follows the chat language: `Europe/Moscow` for `BOT_LANG=ru`, UTC for `en`. `TIMEZONE` sets it in `.env`; `REPORT_TZ` keeps working as its older name. A zone chosen in the chat wins as before, and a schedule already stored keeps its zone; a Russian install that never picked one and has no `REPORT_TZ` now reports at 08:00 Moscow time instead of 08:00 UTC (`TIMEZONE=UTC` keeps the old time). The home screen's «осталось настроить» line names the zone in use.

**Docs**
- The first paragraph of both READMEs is short again: it is the product card on s.morgunov.tech; the details live in «What you get».

## 1.4.0 — 2026-11-23

A code review, fixed end to end: what could give a wrong answer, what could cost money or leave a secret in the chat, and the small things. Then a walk through the owner's journeys: everything a command did is a button away, and the alerts carry the next step.

**Buttons**
- Three buttons at the bottom of the chat: 🏠 Меню, 🔄 Обновить, 🔕 Тихо 8 ч — one tap from anywhere; «🔕 Помолчать» used to be three taps deep from a home screen that twenty alerts had scrolled away.
- Under every alert and report, a row to where to look into it (🛡 Безопасность, 📈 Динамика, 📣 Канал, 💬 Комментарии); «🔕 Тихо 8 ч» under anything that may wait; «⚙️ Не присылать такие» under a 🟠 one switches its monitor off. The buttons open the screen as a new message, so the alert stays; a digest gets one row for all its items. The error notice carries «🏠 Главная».
- 🔌 Подключения, on the home screen and in ⚙️ Настройки: every network with its state — not in .env, collected, waiting for a token, a cookie or the first number — and the Instagram and LinkedIn screens under it, shown whether or not they are set up yet (they used to appear in the settings only once the platform was in .env). `/connections` does the same.
- «🔑 Прислать cookie» and «🔑 Прислать токен» ask for the secret as the next message, the way the LinkedIn number is asked for; the commands stay. «✏️ Другой пояс…» asks for a zone by name; Ташкент joined the presets; a row of minutes (:00 :15 :30 :45) under the hour grid.
- A `.db` file sent without a caption is offered for a restore with one button (it used to be ignored in silence); «📦 Бэкап сейчас» in ⚙️ Настройки, not only on Sunday.
- The 📣 Канал and 💬 Комментарии screens carry their monitor's switch instead of «выключено в /modules».
- The home screen shows when the data was last collected, «🔔 Снять тишину» while a mute lasts, and on a fresh install what is left to set up — the time zone, the token, the cookie — with a button for each.
- «Тихий режим» is «Коротко без изменений»: three different things were called «тихо» (the short report, the quiet hours, the mute).
- The `/` menu lists `/mute`, `/channel` and `/connections` too.

**Comments of the channel**
- At most three comments are classified at once, and at most `COMMENTS_DAILY_LIMIT` a day (300 by default, 0 = no limit): a spam wave of two hundred messages used to be two hundred parallel API calls with pictures. When the day's limit is reached the bot says so once and leaves the rest unchecked — in as many words.
- A comment the model called fine keeps only the author's id and the verdict; the name is stored for a card alone, as SECURITY.md said all along.
- `tests/test_classifier_live.py`: one real classification, opt-in (`LIVE_ANTHROPIC_API_KEY`), for the release checklist — a request shape the API refuses passes every fake.

**Retention**
- Once a day the bot drops what no screen reads any more: joins and leaves after 90 days, fine comments after 30, flagged ones with their card after 180. Both named a person and stayed for ever, and the Sunday backup carried all of it to the chat.

**LinkedIn**
- The first number read by cookie is confirmed by hand, not stored: the profile page carries other profiles' counters too, and without a stored value the bot picked the largest and then defended it against every later value. The report, a one-time 🟠 alert and `/setcookie` all say «/linkedin N» to confirm; the manual-entry button stays on the home screen until a number exists.

**Fixed**
- Comments: the classifier's `max_tokens` was 512, sized for the JSON alone; the model's thinking counts toward it and cannot be switched off, so a reply could end before any text and the check failed as if the API were down. Now 4096, and a cut-off answer is reported as such.
- Every command and button waited while a collection ran: python-telegram-bot handled one update after another by default, and `/now` takes as long as four networks with their timeouts. Updates are handled concurrently now; the collection itself has one lock, shared with the scheduler, so the daily run and a manual one never overlap.
- «🔄 Бот обновился» and the Sunday OSV check watched a hand-kept list of seven packages — `anthropic` and everything it brought were not on it. Every installed package is watched.
- A `/setcookie` or `/igtoken` that waited out a deploy longer than ten minutes was dropped with the secret left in the chat; now the message is deleted and the owner asked to send it again.
- A collection that raised as a whole (the DB, the HTTP session) was neither retried nor counted; now it is retried an hour later like a failed network, and alerted on the second day in a row.
- `REPORT_MINUTE=` or `LINKEDIN_STALE_DAYS=` left empty crashed on `int("")`; `REPORT_HOUR=25` crashed later in the scheduler. Every whole-number variable now has a range and a plain error with its name.
- YouTube requests had no timeout of their own (aiohttp's is five minutes); 20 seconds now, like the other networks.
- A changed `INSTAGRAM_USERNAME` kept collecting the old account: the stored id is now tied to the username it was resolved for.
- Display names and invite-link names in cards, alerts and the 📣 Channel screen are defanged: Telegram links a bare domain in plain text too.
- One missed collection erased the whole weekly delta, the leader and the forecast from the report; the week and month baselines now take the newest row up to 3 and 7 days earlier.
- The date in the report's title, the 1st of the month for the digest and the Sunday of the backup follow the report's time zone (an early-morning report in Tashkent was dated yesterday; the «Sunday» backup came on Monday).
- The chart is drawn without pyplot, whose global state is not thread-safe when the scheduled report and the 🖼 button render at the same time; a digest can no longer go out twice when `/unmute` meets the minute job; the 🛡 Security screen survives an event without a text.
- `scripts/clean_deleted.py`: no blocking sleep inside the event loop, a second FloodWait right after the first stops the run, the session file is named as the README names it.

**Deleted accounts among the subscribers**
- `scripts/clean_deleted.py`: remove deleted accounts from the channel's subscribers over MTProto (Telethon), by hand from a laptop, dry run by default; `--session bot` or `--session user`. Not part of the bot: the Bot API cannot list members.

**Fixed earlier in this version**
- Comments were never classified: the output schema asked the Claude API for an integer with `minimum`/`maximum`, which the API refuses (HTTP 400), so every check failed and, after three, the owner got the «проверка не работает» notice. The range is clamped in the bot instead.

## 1.3.0 — 2026-11-23

Life of the channel without TGStat in the admins, and the group router that #43 left unreachable.

**Life of the channel** — a new monitor, on by itself for a Telegram channel the bot is an admin of
- What Telegram sends an admin bot is kept on your volume: every join and leave (who, and the invite link it came through — the link's name, a join request, a chat folder, or directly), every post, and the reactions a post gathers (a snapshot per post, custom emoji summed, paid reactions as ⭐).
- `/channel`, also the 📣 Channel button on the home screen: joins · leaves · posts · reactions for 24 hours, 7 and 30 days; where the joins came from; the three most reacted posts of the month with links; the latest five events with names. The report gets one line: «📣 Channel, last 7 days: +14 joins · −3 leaves · 4 posts · 37 reactions».
- Nothing new is alerted (a drop in followers is still the followers monitor's job). Switched off in `/modules`, nothing is recorded — a join names a person. The Sunday backup carries the history and `/restore` merges it back.
- Views, forwards and the citation index are not in the Bot API; the screen says so and points at Telegram's own statistics.
- The bot now asks Telegram for `chat_member` and `message_reaction_count` updates explicitly: they are not delivered unless requested.

**Fixed**
- The handler that keeps group and channel traffic away from the owner-only handlers (#43) shared a handler group with the stale-message filter; python-telegram-bot runs one handler per group, so it never ran: comments were not reviewed and every stranger's message in the group got «⛔ Access denied». Each early handler now has a group of its own, and a test checks what runs first.

## 1.2.0 — 2026-11-23

Prohibited content in the channel's comments, reported with one-tap actions; the bot no longer talks to strangers in groups.

**Comments of the channel** — a new monitor, off without `ANTHROPIC_API_KEY`
- Made an admin of the channel's discussion group, the bot looks at every comment with a Claude model (`claude-opus-5-5`, `COMMENTS_MODEL` to change) and sends a card for anything the group can be blocked for — drug sales, pornography, sexualization of minors, extremism, fraud — and, quietly, for spam. The card: the text (links defanged), the author, first message or not, why it was flagged, a link to the message, and three buttons: 🗑 delete, 🔨 delete and ban (with ↩️ unban after), ✅ all fine.
- Report-only by design: nothing is deleted or banned without a tap. The taps are labels; `/comments` (also a button on 🛡 Security) shows how many comments were checked and, per category, flagged · confirmed · false, with the accuracy of the verdicts — the table any automatic action would be calibrated on.
- A dangerous category at ≥ 70 % rings; lower confidence, spam and a model refusal are quiet cards. The group's admins and the owner are never reviewed; a picture (or a video / sticker thumbnail) is judged together with the caption. The classifier gets the text, the picture, the group's title and two facts about the author — never an id, a name or a @username.
- Three failed checks in a row → one 🟠 notice; the first success after → ✅. A failure is never counted as «fine».
- Setup: `ANTHROPIC_API_KEY`, the bot as a group admin with the rights to delete messages and ban members; `COMMENTS_CHAT_ID` names the group when it is not the channel's linked one. Switch in `/modules`.

**Fixed**
- Added to a group, the bot used to answer «⛔ Доступ запрещён» to every message by a non-owner (every comment, once it was in the discussion group). Nothing from a group or a channel reaches the owner-only handlers any more.

**Under the hood**
- `anthropic` joins the hashed lock (with `httpx2`, `pydantic`, `jiter`, `opentelemetry-api`); `comment_reviews` table in the DB.

## 1.1.0 — 2026-11-23

Quiet hours and `/mute`, one required variable, and the supply chain hardened: hashed lock, pinned image and Actions, a public image on ghcr.io.

**When it writes** — the TofsDevOps notification model (#34)
- One door for every message to the owner (`bot/notifier.py`) with three priorities: 🚨 and 🔴 ring through everything (hijack signs, a new sign-in, a changed password, a vanished profile); 🟠 ⚠️ 🎯 messages are silent and wait during quiet hours or a mute; the weekly report, the monthly digest, the backup and the Sunday notices are silent and wait only during a mute.
- Quiet hours (off by default) with presets in ⚙️ Settings → 🔔 When to write, in your time zone; `/mute <time>` and `/unmute`, also as 🔕 buttons; «🔕 Тишина до …» on the home screen while a mute lasts.
- What was held arrives as one numbered digest with the time of each item when the silence ends.
- A rejected token or cookie, a failure streak, a bot influx and a mail worker that stopped answering are now 🟠 (they wait for the digest), so the icon and the way a message arrives agree.

**Setup** — one required variable (#40)
- The first `/start` after the deploy makes its sender the owner; `ADMIN_CHAT_ID` is optional and, when set, pins the owner or takes the bot over. Nothing is sent before an owner exists. The Railway template asks for `BOT_TOKEN` only.

**Running it**
- A public image on every green `main`: `ghcr.io/morgunovtech/social-tracker-bot` (`:latest`, `:sha-…`, amd64 and arm64); `docker-compose.yml` pulls it, building from source stays one line away (#36).
- Logs pass a redacting formatter: the bot token, keys in a URL, the LinkedIn cookie and every secret the bot was started with are masked, tracebacks included (#37).

**Under the hood** (#36)
- `requirements.txt` is a hashed lock compiled from `requirements.in`; the image and CI install exactly it. Base image pinned by digest, every Action by commit. Dependabot waits 7 days (30 for majors) before proposing a version; the auto-merge waits for the tests itself.

**Docs**
- README «Privacy»: every host the bot talks to and what stays on your volume; the English README quotes the English UI; `CONTRIBUTING.md` «Principles», `CLAUDE.md`, `AGENTS.md` (#33, #35).

## 1.0.0 — 2026-11-23

The first release worth a number: four networks, account protection, English, one-click deploy.

**Networks**
- Telegram channel, YouTube channel, LinkedIn profile (cookie or by hand) and, new, **Instagram** through the official Instagram API with Unified login: a non-expiring token of your own Meta app, pasted once with `/igtoken` (#27, #28).

**Account protection** (#9, #12, #16)
- Profile integrity every 30 minutes: name, @username, description and its links, avatar, Telegram admins and owner, a mass drop in videos or posts, a profile that stops being readable.
- Security emails through a Cloudflare Email Worker: new sign-ins, password and 2FA changes, login codes, within 5 minutes, with recovery links and defanged URLs.
- Hygiene checklist per account with a score out of 10 in every report and a reminder at most once a month.
- Every monitor can be switched off in `/modules`.

**Followers**
- Daily collection, a report on the days and at the time you pick in your own time zone (#18), 14-day sparklines, a 30-day chart, milestones, a forecast to the next one, the week's leader, a monthly digest.
- Alerts that need action: a drop, a bot influx, collection failing two days in a row, a revoked Instagram token or an expired LinkedIn cookie.
- A status line per network on the TofsDevOps main screen when the watchdog is a TofsDevOps heartbeat (#21–#24).

**Running it**
- `BOT_LANG=en` or `ru` for every screen, report and alert (#31).
- Deploy on Railway in one click from the template, or Docker Compose; the DB lives on a volume, the weekly backup lands in your chat without the secrets, `/restore` merges it back (#4).
- The bot updates itself and tells you about a deploy, a stuck deploy and known vulnerabilities in its packages (#6).
- Both READMEs and SECURITY.md describe exactly what the code does (#29).

## Before 1.0

- 2026-11-03: open-sourced under MIT with a test suite, CI (ruff, pytest, pip-audit, image build) and Dependabot (#3, #5, #6); the audit fixed a cookie leak into backups, lost `/now` alerts and missed runs (#2).
- 2026-07-29: proactive monitoring — instant alerts, watchdog, retries, forecasts, backups; the bot-influx detector; PTB 22.8 and Python 3.14.
- 2026-05-02: weekly schedule, LinkedIn cookie managed from the chat, the persistent menu button.
- 2026-03-30: the first version — Telegram, YouTube and LinkedIn counts with a weekly report.
