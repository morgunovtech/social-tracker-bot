# Step 2 — Railway: deploy the template

Goal: the bot runs on Railway from the official template, with the token in its only field.

Before you start, tell the user (in their language):
- Railway gives a 30-day trial with $5 of credit and no card; after it the Hobby plan is $5 a month and needs a regular (not prepaid) card that works for payments abroad. **You never enter card details** — if Railway asks for a card, the user does it.
- Why GitHub: Railway gives the full trial (unrestricted outbound network, which the bot needs to reach Telegram) only to an account it verifies through a linked GitHub account, by that account's age and activity. Without GitHub the trial is limited; a brand-new GitHub account may not pass either. Then: the Hobby plan, a later check at railway.com/verify, or their own server (point to the guide and stop).
- The link below carries the author's Railway referral code: under Railway's affiliate program the author gets 15% of what the account pays in its first 12 months; the user's price is the same. The same template without the code: https://railway.com/deploy/social-tracker-bot. The author also gets a share of the template's usage from Railway (template kickbacks), whichever link is used — say so if the user asks; on their own server nothing reaches the author.

1. Open https://railway.com/deploy/social-tracker-bot?referralCode=7hTMqE (or the link without the code if the user prefers).
2. If Railway asks to sign in, **the user signs in themselves** (recommend «Continue with GitHub»). Wait for them.
3. Press **Deploy Now** (in a narrow window and on a phone the same button reads **Deploy SocialTracker**), then **Configure** on the `social-tracker-bot` service (the Deploy button stays grey until then; the service says «1 variable value needed»). The form has one field, `BOT_TOKEN`. Either the user pastes the token, or — only if they said yes in step 1 — you paste it. Press **Save Config**.
4. Press **Deploy**. Wait until the service shows **Online** (a minute or two; refresh the page, don't click around).
5. Open the service → **Deployments** → the latest one → **View Logs** and look for the line `Bot ready`.
   - `Telegram refused BOT_TOKEN` or `BOT_TOKEN is not a bot token` → the token is wrong or partly copied: the user copies it again from @BotFather and replaces it under **Variables**.
   - `Bot starting...` followed by a red `NetworkError`, `TimedOut` or `ConnectError` → the service can't reach Telegram, most likely a limited trial (see «Why GitHub» above): tell the user the three ways out and let them choose.
   - Anything else red → stop and describe what you see.

Do not use the Railway CLI (network is restricted in some sandboxes). Do not open or change any other Railway project the user has. If the template's page or the Configure form doesn't match this description (more than one field, no deploy or Configure button), stop and describe what you see instead of guessing.
