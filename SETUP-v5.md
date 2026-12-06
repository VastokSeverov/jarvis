# Vastok v5 on your Mac: setup

Go in order. Each part ends with a ✅ check. If a check fails, stop and send me exactly what you see.
Your tasks, birthdays and notes live in Supabase, so they come along automatically. Nothing to copy.

Commands go in **Terminal** (press Cmd+Space, type `Terminal`, press Enter).
Paste each line, press Enter, wait for it to finish.

---

## Part A: Turn off JARVIS on the Victus (2 min) ⚠️ don't skip

Two copies with the same bot token fight each other and both break.

1. On the Victus, close the JARVIS window.
2. Press **Win+R**, type `shell:startup`, Enter. Delete the **JARVIS** shortcut there.

✅ Send `/start` to your bot. It should **not** answer anymore.

---

## Part B: Install Vastok on the Mac (15 min)

**B1. Python.** Go to **python.org/downloads/macos**, download the latest **Python 3.12.x** macOS installer, and install it.
Then in Terminal:

    python3.12 --version

✅ It prints `Python 3.12.something`.

**B2. Ollama (the local AI).** Download from **ollama.com/download**, drag it into Applications, open it once
(a llama icon appears in the top menu bar). Then:

    ollama pull gemma4:12b

It downloads about 8 GB. With 32 GB of memory, your Mac runs this model at a good speed.

✅ `ollama list` shows `gemma4:12b`.

**B3. The Vastok files.** Download `vastok-v5.zip`, then:

    cd ~ && unzip ~/Downloads/vastok-v5.zip && cd ~/vastok && ls

✅ You see `bot.py`, `install-mac.sh` and the other files. (Keep it in your home folder, not in Desktop or Documents,
so macOS doesn't block it when it runs in the background.)

**B4. Libraries:**

    cd ~/vastok
    python3.12 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt

✅ It ends with `Successfully installed ...` and no red errors.

---

## Part C: Settings (10 min)

**C1. New bot token (recommended).** Your old token was exposed in the old `.env.example`. The new Mac is the perfect
moment to replace it: in Telegram, open **@BotFather** → `/mybots` → your bot → **API Token** → **Revoke current token**.
Copy the new token. (This also guarantees the Victus can never interfere again.)

**C2. Groq key (fast brain).** **console.groq.com** → **API Keys** → **Create API Key** → copy it (starts with `gsk_`).

**C3. Create the settings file:**

    cd ~/vastok && cp .env.example .env && nano .env

Fill in, with no quotes and no spaces around `=`:

- `BOT_TOKEN=` the new token from C1
- `OWNER_ID=` your Telegram ID (same as before; on the Victus it's in `C:\jarvis\.env`)
- `DATABASE_URL=` your Supabase string (same as in `C:\jarvis\.env`)
- `LLM_API_KEY=` your Groq key
- `OLLAMA_MODEL=gemma4:12b`

All other lines already have your answers (07:00 / 22:00, uni days, prayers, 174.5 cm → 80 kg, Saturday gym).
Save in nano: **Ctrl+O**, Enter, then **Ctrl+X**.

✅ `grep -c "=" .env` prints a number above 20, and `grep BOT_TOKEN .env` shows your new token.

---

## Part D: First start, then auto-start (5 min)

**D1. Test run:**

    cd ~/vastok && .venv/bin/python bot.py

✅ The log says `Vastok is running`, and Telegram shows **🟢 Vastok online, Boss.**
Send `/start`, then `Yo Vastok!`, then `/status`. Then press **Ctrl+C** in Terminal to stop it.

**D2. Make it run by itself, always:**

    ./install-mac.sh

✅ It says `Vastok installed and started`, and you get 🟢 in Telegram again.
From now on it starts when the Mac starts, restarts itself if it ever crashes or freezes,
and keeps the Mac awake while it's **plugged in**.

**D3. Mac settings for 24/7:**

- Keep it **plugged in** with the **lid open** (a closed lid makes a MacBook sleep, whatever any app does).
- System Settings → **Battery** → **Options…** → turn on **Prevent automatic sleeping on power adapter when the display is off**.
- System Settings → **Users & Groups** → **Automatically log in as** → your user (so Vastok comes back after a power cut).
  If FileVault is on, macOS may not offer this. That's fine: just log in after a restart.

**Useful commands** (run them inside `~/vastok`):

| What | Command |
|---|---|
| see the live log | `tail -f logs/vastok.log` (Ctrl+C to stop watching) |
| restart after changing `.env` | `./restart-mac.sh` |
| stop Vastok completely | `./stop-mac.sh` |
| start again | `./install-mac.sh` |
| run the tests | `.venv/bin/python -m pip install pytest && .venv/bin/python -m pytest` |

---

## Part E: Gmail, read-only (optional, 15 min)

Same steps as before (Google Cloud project → enable Gmail API → consent screen → you as test user →
Desktop client → download JSON). Save the file as `~/vastok/credentials.json`, then:

    cd ~/vastok && ./stop-mac.sh && .venv/bin/python gmail_login.py && ./install-mac.sh

A browser opens. "Google hasn't verified this app" is normal for your own app: click **Continue**.

✅ It prints `Gmail connected.` Then say `check my email`.
Email summaries always run on the **local** model. Your mail never goes to Groq.

---

## Part F: Miro (optional, 10 min)

miro.com → Settings → **Your apps** → Create new app → untick "Expire user authorization token" → tick
`boards:read` + `boards:write` → **Install app and get OAuth token** → copy. Put `MIRO_TOKEN=...` in `.env`,
run `./restart-mac.sh`, send `/miro`, copy the board ID into `MIRO_BOARD_ID=...`, then `./restart-mac.sh` again.
Every Miro change shows an approval card first.

---

## Try these

| Send | What happens |
|---|---|
| `Yo Vastok!` | a greeting that knows your open items |
| `java coursework due next Thursday` | deadline + reminders (day before at 9:00 and on the day) |
| `rule: always answer short` | a standing rule, followed in every reply (`/memory` to see, `/forget 3` to remove) |
| `my exam room is 204`, later `where's my exam room?` | it remembers, `/recall exam` searches everything |
| a coursework brief (PDF/Word) | summary + an approval card to add every deadline it found |
| then `what's the word limit?` | answer from the document |
| `edit it: make the intro more formal` | an edited Word file back (your original stays untouched) |
| `make me an Excel budget for a month` | an .xlsx file |
| an Ads Manager export (CSV/Excel) | exact CTR/CPC/CPM/cost per result + what to cut and test |
| `write 3 Instagram ad texts in Uzbek for a dental clinic` | marketing mode |
| `ate plov and salad`, `did 40 push-ups`, `weight 73.2` | coach logs, totals in the 22:00 report, weekly summary on Sunday |
| `🔒 ...` (start with the lock emoji) | that message stays on the Mac (local AI only) |
| `/prayer` | today's Maghrib and Isha. If they're off from your usual app, set `MAGHRIB_OFFSET` / `ISHA_OFFSET` |

**Automatic messages:** 07:00 (greeting, quote, today, prayer times, gym day) · 08:15 Mon/Wed/Thu (card, keys,
charger, ID) · Maghrib and Isha · 22:00 (done today, your day, health, tomorrow).

## Where your data goes

| Data | Goes to |
|---|---|
| tasks, memory, documents' text, health logs | your Supabase database |
| original files you send | `~/vastok/files` on the Mac |
| normal chat, documents, marketing (`ROUTE_CHAT`, `ROUTE_DOCS` = cloud) | Groq, to be answered. Set to `local` to keep it on the Mac (slower) |
| emails, and messages starting with 🔒 | local model only. Never leaves the Mac |

## If something goes wrong

| You see | Fix |
|---|---|
| `Missing BOT_TOKEN in .env` (or similar) | that line is empty in `.env` |
| `TelegramConflictError` | another copy runs somewhere (the Victus?): do Part A |
| `TelegramUnauthorizedError` / `Not Found` | wrong bot token: copy it again from BotFather |
| connection/password error at start | `DATABASE_URL` is wrong: copy it from `C:\jarvis\.env` again |
| `cloud API 401` | wrong Groq key |
| `cloud API 429` | Groq's free limit hit: it uses the Mac's model until the limit resets |
| `model "gemma4:12b" not found` | run `ollama pull gemma4:12b`, or set `OLLAMA_MODEL` to a name from `ollama list` |
| no replies at all | `/status` doesn't answer either? → `tail -50 logs/vastok.log` and send me the end |
