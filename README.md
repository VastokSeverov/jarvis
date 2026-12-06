# Vastok v7: Boss's personal AI agent on Telegram

Setup: **SETUP-v5.md** (install), **SETUP-v6.md** (Telegram, Meta Ads), **SETUP-v7.md** (Calendar, Sheets, Outlook via Apple Mail, Notion, GitHub). Runs on macOS (launchd) and anywhere Python 3.11+ runs.

## How a message flows
1. `fastpath.py`: "done 3 5", "delete 2", "what do I have today?" → instant, no AI.
2. `tldr.py`: a link or a long/forwarded text → TL;DR.
3. `brain.py`: everything else → ONE AI call returning actions + chat reply → `actions.py` runs them.
4. Anything outside Vastok (Miro, future connections) → `approvals.py` card, runs only after ✅.

## Files
| File | What it does |
|---|---|
| `bot.py` | Telegram handlers, commands, buttons, watchdog, startup |
| `brain.py` | personality and the prompt (persona, actions, memory, items, documents) |
| `llm.py` | the only place that calls an AI; routes chat/docs/private to Groq or Ollama |
| `actions.py` | everything Vastok can do |
| `memory.py` | rules, facts, /recall search |
| `docs.py` | read PDF/Word/Excel/CSV, answer questions, create .docx/.xlsx, edit .docx |
| `marketing.py` | Meta ads playbook + exact metrics from Ads Manager exports |
| `health.py` | meal/workout/weight logs, coach knowledge, daily and weekly summaries |
| `daily.py` | 07:00, 08:15 leave-home check, prayers, 22:00 |
| `prayer.py` | offline Maghrib/Isha calculation (Muslim World League) |
| `dates.py` | exact date maths for English/Russian/Uzbek date words |
| `reminders.py` | the reminder engine (every minute), snooze/done buttons |
| `scout.py` | finds deadlines in incoming uni messages/emails (local model) → approval card |
| `tools/` | plug-in connections: `gmail.py`, `gcalendar.py`, `gsheets.py` (shared login in `_google.py`), `outlook.py` (Graph or Apple Mail), `telegram_user.py` (read-only userbot), `meta_ads.py`, `notion.py`, `github.py`, `miro.py`; copy `_template.py` for new ones |
| `google_login.py` / `tg_login.py` / `outlook_login.py` | one-time logins |
| `schema.sql` | database tables; runs safely on every start |
| `install-mac.sh` / `stop-mac.sh` / `restart-mac.sh` | auto-start on the Mac |

## Adding a connection (Notion, GitHub, Meta, Netlify…)
Copy `tools/_template.py` to `tools/<name>.py`. Register actions with `@tool(...)`;
set `approval=True` for anything that sends, posts, spends or deletes. Restart. A broken
connection file is skipped and shown in `/status`; Vastok keeps running.

Never share `.env`, `credentials.json` or `token.json`.
