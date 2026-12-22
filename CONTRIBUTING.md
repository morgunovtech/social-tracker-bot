# Contributing

Thanks for looking. This is a small self-hosted bot; issues and pull requests are welcome.

## Before you open an issue

- **A bug**: say what you did, what the bot answered (or didn't), and the relevant log lines (`docker compose logs -f` or the Railway log). Never paste tokens, cookies or your `.env`.
- **A network you'd like**: the bot reads only public data of your own account through an official API where one exists, and never asks for a password. A proposal that needs a cookie or a password of another person is out of scope.
- **A security problem**: don't open an issue, see [SECURITY.md](SECURITY.md).

## Working on the code

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements-dev.txt   # ruff, pytest, pip-audit
.venv/bin/pip install --require-hashes --no-deps -r requirements.txt       # exactly what the image gets
.venv/bin/ruff check .
.venv/bin/pytest -q
```

The tests never touch the network: Telegram is a fake bot, every API is a local HTTP server or a fake session. CI runs the same on Python 3.12–3.15 (3.15 is the image's Python), plus `pip-audit`, a build of the production image and the mail-worker tests.

- A new network is one module in `bot/platforms/` (a `Platform` subclass) plus an entry in `PLATFORMS`.
- Monitors live in `bot/monitors/`; every alert goes through a monitor the user can switch off in 🩺 Проверки — the failed deploy and the weekly OSV/PR list too (monitor «Для разработчика», off by default on a new install: `Monitor.default_on`). Two messages are about the bot itself and have no switch: «🔄 Бот обновился» after a deploy and the one-time «ℹ️ После обновления я работаю иначе». Nor do the messages that are not alerts: the scheduled report, the monthly digest, the Sunday backup and the one-time watchdog offer.
- Every menu screen is a function in `bot/ui.py` (text and buttons, no Telegram calls); `bot/handlers.py` routes to them.
- User-facing text is Russian in the code and translated in `bot/locales/`: wrap new strings in `t()` and add the English entry (see `bot/i18n.py`).
- Text the bot stores and shows later (the security log) is stored before translation — `humanize.phrase()` and `humanize.dump()` — and drawn with `humanize.render()`, so it reads in the chat language of the day it is shown.
- Alerts are «silent when healthy»: one message when something breaks, one when it recovers, no repeats in between.

## Dependencies

Direct dependencies are pinned in `requirements.in`; `requirements.txt` is the lock compiled from it with hashes, and the image installs exactly that (`--require-hashes --no-deps`). Changed a pin? Recompile the lock with `uv pip compile requirements.in --universal --python-version 3.12 --generate-hashes --no-header -o requirements.txt` (Dependabot does it in its own PRs).

[botkit](https://github.com/morgunovtech/botkit) — what this bot shares with TofsDevOps: `t()` and `plural()` behind `bot/i18n.py`, the masking of secrets in logs — is installed from PyPI as `morgunov-botkit` (the import stays `botkit`), pinned in `requirements.in` and hashed in the lock like every other package: `pip-audit` checks it and Dependabot opens its bumps. A change to what both bots share goes to botkit first, then here as that bump.

The dev tools (ruff, pytest, pytest-asyncio, pip-audit) are locked the same way: pins in `requirements-dev.in`, the hashed lock in `requirements-dev.txt`, one lock for Python 3.12–3.15, installed by CI with the same flags. Its `-c requirements.txt` line keeps a package the bot uses too (certifi, packaging…) at the bot's version, so recompile it after the main lock: `uv pip compile requirements-dev.in --universal --python-version 3.12 --generate-hashes --no-header -o requirements-dev.txt`. Install the dev lock first and `requirements.txt` second, as above: if the two ever disagree, the image's version wins and `pip check` says so. `tests/test_lock.py` fails when a lock is behind its `.in` file.

## Principles

The bot follows the same rules as the owner's other Telegram bots ([TofsDevOps](https://github.com/morgunovtech/Tofs_DevOps_bot)). The short version, so a change fits in:

- **Silent when healthy.** An alert only when a state changes, once until it recovers; the recovery is one message with how long it was down. Nothing repeats while nothing changed. What the bot sends out by itself — the counts to the site, the lines to TofsDevOps, the watchdog's mark — is watched the same way (`bot/monitors/outgoing.py`): a day without a delivery that landed is one 🟠, a log line is not a notification.
- **Two problem levels, one icon dictionary** (`LEVEL_ICONS` in `bot/monitors/__init__.py`). 🔴 act now — rings, passes mute and quiet hours; a likely hijack is 🔴 with «похоже на взлом» said in the headline, there is no icon of its own for it. 🟠 act later — silent at once; during quiet hours or a mute it waits for the digest; a half-configured integration (a missing token) is 🟠 too. ⚠️ means «could not check» only, not an incident. The icon says how urgent, the text says what.
- **One alert shape** (`bot/humanize.py`: `alert()`, the `EXPLANATIONS` dictionary). Headline (icon · what · what happened) → what it means for the person → what it usually is → what to do (steps or buttons) → the technical line last; one message per problem. A 🟠 is short (BOT_PRINCIPLES §3): `alert()` returns a `humanize.Brief` — the whole alert with `.short`, the finding lines and «Что делать» —, and `notifier.send` sends the short form with «ℹ️ Подробнее» (`more:<id>:<tag>`) that grows the same message to the whole, kept in `alert_details` (the newest 500, not in the backup); a 🔴 and anything that rings go whole. A digest shows the headlines only, «ℹ️ N» under it sends one message whole (`notifier.flush_queue`, `held_item`). A recovery says how long it lasted, from the first failed check of the series (`humanize.recovery`, `lasted`). Numbers, not adjectives: «0.12 s», not «fast».
- **No buttons under the input field.** The ☰ menu holds exactly two lines, 🏠 Главная (`/menu`) and 📖 Как я работаю (`/how`), in the owner's chat alone (`publish_menu` in `bot/handlers.py`); «🏠 Главная» is last under every message the bot sends by itself (`actions_markup`; `with_home` when the message has buttons of its own), except the comment and inbox cards. Nothing else is typed but `/start` and `/restore`. A refresh and «🔕 Помолчать…» are on the home screen. The menu is the dashboard; screens are edited in place; the way home is «🏠 Главная», the way out of a step «✖️ Отмена»; a value (a token, a cookie) is asked for as a step, the command with it is a shortcut.
- **Chat beats `.env`.** Only the bot token is required; the owner is the first `/start`. The networks, the watchdog, the reputation keys, the schedule, quiet hours and the language are set from the chat, and a value set there beats the variable. The comment check's Claude key and daily limit and the security emails (a separate mailbox, or the mail-worker) are set from the chat too. A few things are variables only: the comment check's model and group (`COMMENTS_MODEL`, `COMMENTS_CHAT_ID`), the site push (`SITE_INGEST_URL`, `SOCIALBOT_INGEST_TOKEN`), the update watch (`UPDATE_WATCH`, `GITHUB_*`), `LINKEDIN_STALE_DAYS`, `ADMIN_CHAT_ID` and `DB_PATH` — `.env.example` documents each.
- **Self-service.** Sunday backup without secrets, restore by sending the file back, «🔄 Бот обновился» after an update to a new version, and once «ℹ️ После обновления я работаю иначе» when an update moved the schedule, a default or a level while the owner changed nothing (`bot/behavior.py` — a new item there when you add such a setting), a watchdog ping only while the bot actually does its job — the watchdog is set from the chat with a live test ping that reads the answer (`bot/watchdog.py`), `HEALTHCHECK_URL` is the fallback.
- **Engineering.** Branch + PR, CI matrix with `pip-audit` and a run of the built image, grouped Dependabot with auto-merge of minor/patch and of a new build of the base image, root dropped in `entrypoint.sh`, secrets never in logs, tests offline, README in English and Russian.

- **Someone else's text is data.** A display name, a description, a mail subject goes through `defang()` (links not clickable) and `clean()` (no direction overrides or zero-width marks); every screen value through `ui.esc()`, which cleans too.

The source of truth is the owner's `BOT_PRINCIPLES.md`, kept with the playbook outside the repositories; it ends with the list of what this repository still has to change to match. A principle changes there first, then here.

Open the pull request against `main`; CI must be green. Keep the README (both languages) in step with what you change.

## Social preview

`docs/images/social-preview.png` (1280×640) is the source of the repository's social preview, the picture a link to this repo shows in a feed. GitHub takes it only by hand: Settings → General → Social preview → Upload an image; no code refers to the file, so after changing it, upload it there again. The picture is a render of the morgunov.tech share-card template (the design system, `templates/share-card`, card `social-tracker-repo` at `?size=github`), so a link to this repo looks like the family's other links. Its mark is the SocialTracker pictogram, `docs/images/mark.svg` — a bubble outline with an orange dot, in the style of Found You's eye — registered in the template as `bubble`. To change the picture, change the card in the template and render it there; don't draw it by hand. The Railway listing's icon, `docs/images/template-icon.png`, and the service icon inside the template, `docs/images/template-icon-transparent.svg` (a light outline for Railway's dark canvas), are the same pictogram; Railway reads both from `main` by their raw.githubusercontent.com addresses, so a merge here is all it takes to change them.
