# 🔎 Reputation report — only for site owners

Guide for people: https://github.com/morgunovtech/social-tracker-bot/blob/main/docs/connect/reputation.en.md (Russian: reputation.md).

Ask first whether the user has a site of their own in Google Search Console, Yandex Webmaster or Cloudflare. No site — skip this step entirely.

In the bot: «⚙️ Настройки» → «🔌 Подключения» → «🔎 Репутация» → «🏷 Брендовые слова» (the user's name and product names, comma-separated), then «🔑» per source the user has. Follow the guide page for each key (a Google service account added to Search Console; a Yandex OAuth token from an app with both `webmaster:hostinfo` and `webmaster:verify` — with hostinfo alone the bot refuses the token; a Cloudflare token with Zone Read and Analytics Read). The Google and Cloudflare keys are read-only; the Yandex token can also add sites to Webmaster, which the bot never does; the user creates it under their own sign-in. Stop and describe the screen when a console's labels don't match the guide.
