# Vastok v6 (Phase 2): Telegram, Outlook, Meta Ads

Do **Part 0** first. Then A, B and C in any order. Each one is optional and independent.
Websites move their buttons now and then. If a name doesn't match exactly, look for the closest one.

---

## Part 0: Update (3 min)

    cd ~ && unzip -o ~/Downloads/vastok-v6.zip && cd ~/vastok
    .venv/bin/python -m pip install -r requirements.txt
    ./restart-mac.sh

Your `.env`, files and logins are not in the zip, so nothing of yours is overwritten.

✅ Telegram shows 🟢 and `/status` lists `telegram_user`, `outlook`, `meta_ads` (as ⚪️ until set up).

---

## Part A: Your Telegram account, read-only (10 min)

What you get: deadline cards from your uni groups, a heads-up when a file is posted there,
and "💬 Waiting for your reply: …" in the 22:00 report (and `/replies` any time).
It **never** sends messages and **never** marks anything as read. Everything it reads is processed on the Mac.

**A1. API keys.** Go to **my.telegram.org** → log in with your phone number (the code arrives in the Telegram app)
→ **API development tools** → fill in: App title `Vastok`, Short name `vastok`, Platform `Desktop` → **Create application**.
Copy **App api_id** (a number) and **App api_hash** (letters and numbers).

**A2.** In Terminal:

    cd ~/vastok && open -a TextEdit .env

Fill in `TG_API_ID=` and `TG_API_HASH=` → Cmd+S → close.

**A3. Log in** (Vastok must be stopped for this):

    ./stop-mac.sh
    .venv/bin/python tg_login.py

Type your phone as `+998…` → Enter. Type the code Telegram sends you in the app → Enter.
If you have a 2-step password, type it (it stays invisible while typing) → Enter.

✅ `Connected as <your name>`. Then:

    ./install-mac.sh

**A4. Choose the uni groups.** Send `/tgchats` to Vastok. Copy the IDs of your uni groups (they look like `-1001234567890`).
Open `.env` again and put them in: `TG_WATCH=-1001234567890,-1009876543210` → Cmd+S → `./restart-mac.sh`.

✅ `/tgchats` shows 👀 next to those groups. When someone posts a deadline there, you get a card.

**Important:**
- The file `vastok_user.session` is a key to your whole Telegram account. Never send or upload it.
- In Telegram → Settings → Devices you'll see **Vastok (read-only)**. Ending that session there disconnects it instantly.

---

## Part B: Outlook student email (15 min)

**B1. Register the app.** Go to **portal.azure.com** and sign in with your **Westminster student account**.
Search **App registrations** → **New registration**:
- Name: `Vastok`
- Supported account types: **Accounts in any organizational directory (Multitenant)**
- Redirect URI: leave empty → **Register**

On the app page, copy the **Application (client) ID**.
Then left menu **Authentication** → at the bottom, **Allow public client flows** → **Yes** → **Save**.
Then **API permissions** → **Add a permission** → **Microsoft Graph** → **Delegated** → search `Mail.Read` → tick it → **Add**.

If Azure says you're not allowed to register apps, use **B4**.

**B2.** In `.env`: `MS_CLIENT_ID=` the ID you copied → Cmd+S.

**B3. Log in:**

    cd ~/vastok && .venv/bin/python outlook_login.py

It shows a code. Open **microsoft.com/devicelogin** (phone or Mac), type the code, sign in with your student account, accept.

✅ `Outlook connected`. Then `./restart-mac.sh` and say `check my uni email` (or `/uni`).
New uni emails are now checked every 10 minutes for deadlines (local model only).

**B4. If Westminster blocks it** ("Need admin approval" / AADSTS65001, or B1 not allowed):
1. In Outlook on the web: **Settings** → **Mail** → **Forwarding** → enable, forward to your Gmail, keep a copy → Save.
   (Some universities block forwarding too. If yours does, this fallback isn't possible.)
2. Make sure Gmail is connected (SETUP-v5.md, Part E).
3. In `.env`: `GMAIL_SCOUT_QUERY=from:wiut.uz` (use the part after @ in your uni emails) → `./restart-mac.sh`.
   Vastok then scouts those forwarded emails for deadlines the same way.

---

## Part C: Meta Ads, live (20 min)

What you get: `how are my ads doing this week?` with exact numbers and advice, a line in the 07:00 message,
`/ads` for your campaigns, and `pause <name>`, `turn on <name>`, `set <name> budget to 30`.
**Every** pause, turn-on and budget change shows an approval card first. Budgets can only go up to 2x per step,
and only in cent-based currencies like USD. For other currencies, Vastok sends you to Ads Manager.

**C1. A Meta app.** Go to **developers.facebook.com** → **My Apps** → **Create app** → name `Vastok` → choose the
**Other / Business** type when asked → connect it to your **business portfolio** → create.
In the app dashboard, add the **Marketing API** product if it's offered.

**C2. A system user** (a robot account that never logs out). Go to **business.facebook.com** → **Settings** → **Users** →
**System users** → **Add** → name `Vastok`, role **Employee** → create.
Click it → **Assign assets** → **Ad accounts** → your ad account → turn on **Manage campaigns** → Save.

**C3. The token.** Still on the system user → **Generate token** → app `Vastok` → expiration **Never** →
permissions **ads_read** and **ads_management** → Generate → copy it.

**C4. Your ad account ID.** In Ads Manager, the address bar shows `act=1234567890`. That number is it.

**C5.** In `.env`:

    META_TOKEN=the token from C3
    META_AD_ACCOUNT=1234567890

→ Cmd+S → `./restart-mac.sh` → send `/ads`.

✅ Your campaigns appear with 🟢/⏸. Ask `how are my ads doing this week?`

---

## Try these

| Send | What happens |
|---|---|
| (someone posts "CW1 due 4 Dec" in a watched group) | 📚 card → ✅ Add → deadline with reminders |
| `who haven't I replied to?` or `/replies` | chats waiting for your answer |
| `check my uni email` · `/uni` | uni emails summarized on the Mac |
| `how are my ads doing this week?` | live numbers + what to cut/scale/test |
| `pause promo video` | approval card → only then paused |
| `/status` | which connections are ✅ connected |

## Where your data goes

| Data | Processed by |
|---|---|
| Telegram chats, Outlook/Gmail emails | the **local** model on the Mac only |
| Meta ads numbers (for the advice) | Groq (`ROUTE_CHAT=cloud`) — set `local` to keep them on the Mac |

## If something goes wrong

| You see | Fix |
|---|---|
| `/status`: `telegram_user start: Telegram login expired` | `./stop-mac.sh && .venv/bin/python tg_login.py && ./install-mac.sh` |
| `database is locked` while running tg_login.py | Vastok was still running: `./stop-mac.sh` first |
| no cards from a group | check its ID in `TG_WATCH` (with the minus sign), and `./restart-mac.sh` |
| `Need admin approval` / `AADSTS65001` | Westminster blocks outside apps: use B4 |
| `Your Outlook login expired` | run `outlook_login.py` again |
| `Meta said: ... (code 190)` | token wrong or revoked: redo C3 |
| `Meta said: ... (code 200)` / permissions | the system user isn't assigned to the ad account (C2) |
