# CLAUDE.md

General rules for every project (branches and PRs, worktrees, no twins, repos in `~`, secrets) live in `~/CLAUDE.md`; the rules shared by the owner's Telegram bots are in `~/BOT_PRINCIPLES.md` (short form: [CONTRIBUTING.md](CONTRIBUTING.md), «Principles»). This file holds only what is specific to this project.

## Commands

- Run: `cp .env.example .env` (fill in `BOT_TOKEN`; `ADMIN_CHAT_ID` is optional, the first `/start` is the owner), then `docker compose up -d`, or `python -m bot.main` in a venv with `requirements.txt` installed (the dev tools: `pip install --require-hashes --no-deps -r requirements-dev.txt` first, then the same for `requirements.txt` — both are hashed locks compiled from their `.in` files, see CONTRIBUTING.md, «Dependencies»).
- Test / lint (the same as CI): `ruff check .`, `pytest -q` (offline: a fake Telegram, a local HTTP server or a fake session for every API), `pip check`, `pip-audit -r requirements.txt --strict` and `pip-audit -r requirements-dev.txt --strict`; the mail-worker: `cd mail-worker && npm ci --ignore-scripts && npm test && npm audit --omit=dev`. CI also builds and runs the image (and builds arm64 on a PR).

## Deploy

Railway redeploys from `main` on every push (project «Social Tacker Bot», service `social-tracker-bot`, volume at `/app/data`); the Railway template `social-tracker-bot` is the one-click path for others. The mail-worker is a Cloudflare Email Worker deployed by hand, a merge never deploys it: the first time by `mail-worker/README.md`, «Setup»; an update with `sh mail-worker/update.sh` (a dry run) and then `--deploy`. Never run a plain `npx wrangler deploy` from a clean checkout: `wrangler.toml` is a template (placeholder KV id, empty `ALLOWED_SENDERS`), the real values live only on Cloudflare, and an empty `ALLOWED_SENDERS` makes the worker reject every mail. Verify a deploy by Railway's status and the last line of ⚙️ Settings (the version and the build); the bot does not write about an update.

## Release

A PR that ships a version carries the `CHANGELOG.md` entry `## x.y.z — YYYY-MM-DD` and the same `version` in `pyproject.toml`; every version gets the annotated tag `vX.Y.Z` on its squash commit and a GitHub Release with English notes and `install-social-tracker.zip` (`scripts/package_skill.py`) attached.

The tail is one command from the committed branch — `land --title "…" --body-file <pr.md> --notes <release-notes.md>` (`~/.local/bin/land`, the owner's tool shared with TofsDevOps and the site; `land --help`, `--dry-run` prints the steps). It runs the test / lint commands above in a venv built from the two locks the way CI installs them (the mail-worker's only when the branch touches `mail-worker/`; the image builds stay CI's), pushes, opens the PR, turns on squash auto-merge and waits for the five required checks in one blocking call — CI takes about five minutes, so run it in the background and wait for it to exit; never poll CI by hand (`gh pr checks`, `gh run …`, `sleep` loops). A red check comes back with its name and the tail of its log. After the merge it pulls `main`, removes the branch and its worktree (`--keep-worktree` when the session lives in it), puts the tag after checking that the number is still free on origin, creates the Release with the zip packed from the merged tree, and waits for Railway's deployment of the merged commit to reach `success` (Railway reports it to GitHub). That is the proof an agent can read; the bot's own word is the last line of ⚙️ Settings. A PR without a new CHANGELOG entry goes the same way and gets no tag; after a failure past the push, `land --pr <N>` picks up from the wait.

## Conventions

- User-facing text is Russian in the code and the lookup key; English lives in `bot/locales/en/`. Wrap new strings in `t()` and add the English entry — `tests/test_i18n.py` renders every screen in English and fails on the first Cyrillic letter.
- Text kept in the DB and shown later (the security log) is stored before translation: `humanize.phrase()` → `humanize.dump()`, drawn with `humanize.render()` — never as finished text, or a chat that changes `BOT_LANG` reads it in the old language. `tests/test_i18n.py` fills the log while Russian and draws it in English.
- Every menu screen is a function in `bot/ui.py` (text and buttons, no Telegram calls); `bot/handlers.py` routes to them; the callback ids live in `bot/callbacks.py`, which also builds the action rows under alerts (`notifier.send(actions=…, monitor=…)`), so a monitor can point at a screen without importing `ui`. A test walks every button from the home screen: a new button must answer once and lead back, or be a text-input entry listed in `CONVERSATION_ENTRIES`. A new network is one module in `bot/platforms/`; a new alert goes through a monitor in `bot/monitors/` that the user can switch off in 🩺 Проверки.
- Every proactive message goes through `bot/notifier.py` (priorities, quiet hours, «🔕 Помолчать…», the digest); nothing else reasons about silence.
- The comment monitor (`bot/monitors/comments.py`, the Claude call in `bot/classifier.py`) reports: a card with delete / ban / «all fine» buttons. It has two actions of its own, both off by default and picked on 🛡: deleting a `csam` comment (danger to children, recruiting teenagers included) at `auto_threshold`, and `fraud` from 80 % in an author's first message (`fraud_threshold`). It never bans by itself (the owner's decision of 2026-12-25) and asks Telegram for the admins afresh before it deletes. A deletion that worked gets no card, only «🧹 Удалил сам» and the weekly summary; one that failed or was cut off owes a card (`unreported_since`, `report_interrupted`). Every other flagged comment waits two minutes (`WAIT`) and gets a card only when it is still there, or when Telegram does not say: «could not check» is never «fine». The owner's taps are the labels (`comment_reviews.label`) that 💬 Комментарии turns into the accuracy table; any other automatic action must be calibrated on that table first. The classifier never receives the author's id, name or @username. `handlers.on_group_update` (group −2, a handler group of its own: python-telegram-bot runs one handler per group) stops every non-private update, so the owner-only handlers never answer in a group; a channel update goes to the channel monitor from there.
- The channel monitor (`bot/monitors/channel.py`) records what Telegram sends an admin bot — joins and leaves with the invite link, posts, reaction counts — for the 📣 Канал screen and one report line; it alerts nothing, and switched off it records nothing (a join names a person). `chat_member` and `message_reaction_count` arrive only because `handlers.ALLOWED_UPDATES` asks for them: add a new update type there. Views, forwards and citations are not in the Bot API — don't promise them.
- `scripts/clean_deleted.py` (Telethon, not in the bot's requirements) removes deleted accounts from the channel's subscribers; it runs from the owner's laptop, dry run by default. The Bot API cannot list members, so this never moves into the bot.
- Alerts are «silent when healthy»: one message when something breaks, one when it recovers, nothing in between. The bot does not write about itself: no update notices, no scheduled file, no «all is well».
- The weekly summary (`bot/summary.py`) is about eight lines on the chart: a new line needs an old one to go.
- Keep README.md and README.ru.md in step with the code in the same PR — and the guides under `docs/` (each `X.md` has its `X.en.md`, `tests/test_docs.py` checks links, button names and sections).
- The setup skill (`plugins/social-tracker-setup`, marketplace in `.claude-plugin/marketplace.json`) quotes the bot's buttons and the guides: change it with them, bump `version` in `plugin.json` and the marketplace entry together, check with `claude plugin validate ./ --strict`, and attach `python3 scripts/package_skill.py`'s zip to the release.

## The trial until 2027-01-29 (the owner's decision of 2026-12-29)

Two weeks of messages were audited: 76, half of them about the bot itself. Since then, until 2027-01-29:

- No new features, and at most one release a week. A breakage is fixed at once.
- On 2027-01-29 the owner decides what stays, from the bot's own count («🔕 Писал тебе…», «🧹 Удалил сам»). Prepare those numbers for that day; do not extend the trial by yourself.

In force for good: a release is tested in a separate test bot (a token of its own from @BotFather, a copy of the code run locally), never in the owner's chat with the live bot. Reading the live chat with `tg-bot social last` is fine; sending test commands and alerts there is not.

## Outside the repo

Keep the «What it creates outside the repo» section in README.md current whenever the project gains a bot, key, server, DNS record or hosted project.
