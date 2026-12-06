# Vastok v7 (Phase 3): Calendar, Sheets, Outlook via Apple Mail, Notion, GitHub

Do **Part 0** first. Then any part, in any order. Each part is optional.
To edit settings: `open -a TextEdit ~/vastok/.env` → change → **Cmd+S** → `~/vastok/restart-mac.sh`.

---

## Part 0: Update (3 min)

    cd ~ && unzip -o ~/Downloads/vastok-v7.zip && cd ~/vastok
    .venv/bin/python -m pip install -r requirements.txt
    ./restart-mac.sh

✅ 🟢 in Telegram, and `/status` lists `calendar`, `sheet_read`, `notion`, `github` (⚪️ until set up).
Gmail keeps working as before.

---

## Part A: Google Calendar + Sheets (5 min)

**A1. Turn on the two APIs** in the same Google Cloud project as before (**jarvis**):
console.cloud.google.com → search **Google Calendar API** → **Enable**. Then search **Google Sheets API** → **Enable**.

**A2. Log in again**, so the login includes Calendar and Sheets:

    cd ~/vastok && .venv/bin/python google_login.py

In the browser: pick your Gmail → **Continue** on the "not verified" screen → **tick every box** → Continue.

✅ Terminal prints `Connected: Gmail (read), Calendar, Sheets`. Then `./restart-mac.sh`.

**A3. Name your sheets (optional).** Copy each Google Sheet's link and add to `.env`:

    SHEETS=budget=https://docs.google.com/spreadsheets/d/XXXX/edit,gym=https://docs.google.com/spreadsheets/d/YYYY/edit

What you get:
- 📅 today's events in the 07:00 message, tomorrow's at 22:00, `/calendar` for the week
- 🎥 a ping with the Zoom/Meet/Teams link 10 minutes before online meetings
- "add gym on Saturday at 10 for 90 minutes": approval card, then it's in your calendar
- "how much did I spend this month (budget)?" · "add to budget: 28.11 | books | 120000" (approval card)

---

## Part B: Outlook through the Mac's Mail app (10 min)

Westminster blocks outside apps, but universities usually allow Apple's Mail app. Vastok then reads
the emails Mail has downloaded, on your Mac, with the local model only. Read-only: it never sends, moves or deletes.

**B1.** Open the **Mail** app → menu **Mail** → **Add Account…** → **Microsoft Exchange** → Continue →
enter your student email → **Sign In** → log in on the Westminster/Microsoft page → allow.

✅ Your uni emails appear in Mail. If Westminster blocks this too, the university's IT is the only way left. Tell me what you see.

**B2. Find the account's name.** In Mail's left sidebar, under **Mailboxes**, the account has a name (e.g. `Exchange`).
To rename it: Mail → **Settings** → **Accounts** → that account → **Description** → `Westminster`.

**B3.** In `.env`: `APPLE_MAIL_ACCOUNT=Westminster` (exactly as in the sidebar) → Cmd+S.

**B4. Test and allow access:**

    cd ~/vastok && .venv/bin/python -m tools.outlook test

If macOS asks "… wants access to control Mail", click **OK**.
✅ `Works. Found N recent email(s)` with your uni emails listed. Then `./restart-mac.sh`.

After the restart, say `check my uni email`. If macOS asks again (now for the background Vastok), click **OK**.
If Vastok says "macOS hasn't allowed Vastok to read Mail": System Settings → **Privacy & Security** → **Automation** →
turn on **Mail** under every python/caffeinate entry → `./restart-mac.sh`.

Keep the Mail app able to run. Vastok opens it by itself when needed. Every 10 minutes, new uni emails are checked for deadlines.

---

## Part C: Notion (5 min)

**C1.** Go to **notion.so/profile/integrations** → **New integration** → name `Vastok`, your workspace, type **Internal** → Save →
copy the **Internal Integration Secret**.

**C2.** In Notion, make a page called `Vastok` (new pages Vastok creates go inside it). Open it → **•••** (top right) →
**Connections** → add **Vastok**. Do the same for any other page you want Vastok to read (subpages are included).

**C3.** In `.env`:

    NOTION_TOKEN=the secret from C1
    NOTION_PARENT=the link of the Vastok page (••• → Copy link)

✅ `./restart-mac.sh`, then `/notion`. Your shared pages are listed.
Try: "what did I write in Notion about economics?" · "save my exam plan in Notion" (approval card).

---

## Part D: GitHub (3 min)

**D1.** Go to **github.com/settings/personal-access-tokens/new** (fine-grained token):
- Name `Vastok` · Expiration: 1 year · Repository access: **All repositories**
- Permissions → Repository: **Contents: Read-only**, **Issues: Read and write**, **Pull requests: Read-only**
  (Metadata: Read-only is added by itself) → **Generate token** → copy.

**D2.** In `.env`: `GITHUB_TOKEN=github_pat_...` → `./restart-mac.sh`.

✅ `/github` lists your repos. Try: "explain my vastok repo" · "open issues in vastok" ·
"create an issue in vastok: add voice notes" (approval card). The 22:00 report counts today's commits.

---

## Where your data goes

| Data | Processed by |
|---|---|
| uni emails (Apple Mail), Gmail, Telegram chats | the **local** model on the Mac only |
| sheet contents, Notion pages you ask about, repo code you ask to explain | Groq (`ROUTE_DOCS` / `ROUTE_CHAT` = cloud). Set `local` to keep them on the Mac |
| calendar events | only shown to you, not sent to any AI |

## If something goes wrong

| You see | Fix |
|---|---|
| "Your Google login doesn't include this yet" | Part A2 (tick every box) |
| `Error 403: access_denied` in the browser | add your Gmail under Audience → Test users (Google Auth Platform) |
| `Calendar API has not been used` / `Sheets API ... disabled` | Part A1 |
| `No Inbox found in Mail account` | `APPLE_MAIL_ACCOUNT` doesn't match the sidebar name exactly |
| `Notion said 404` | that page isn't shared with the Vastok connection (C2) |
| `GitHub said 403` | the token is missing that permission (D1) |
