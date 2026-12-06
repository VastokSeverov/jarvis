"""Outlook student email (Microsoft 365), READ-ONLY, via Microsoft Graph.

- checks new emails every 10 minutes and proposes deadlines from uni emails (local model only)
- "check my uni email" / "outlook: anything from my module leader?" -> summary (local model only)
- unread count in the 07:00 message
Never sends, deletes, moves or marks anything.

Two ways to connect (SETUP-v7.md, Part B):
  1. Microsoft Graph: MS_CLIENT_ID + outlook_login.py (blocked if the university requires admin approval)
  2. Apple Mail: add the student account to the Mac's Mail app and set APPLE_MAIL_ACCOUNT.
     Vastok reads what Mail already downloaded (via AppleScript). No university approval needed.
Test the Apple Mail way:  .venv/bin/python -m tools.outlook test
"""
import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import aiohttp
from aiogram import F, Router
from aiogram.filters import Command

import config
import scout
from tools import add_router, briefing, on_start, tool

log = logging.getLogger("vastok.outlook")
CLIENT_ID = os.getenv("MS_CLIENT_ID", "")
AUTHORITY = "https://login.microsoftonline.com/" + os.getenv("MS_TENANT", "organizations")
SCOPES = ["Mail.Read"]
CACHE = config.HERE / "outlook_token.json"
GRAPH = "https://graph.microsoft.com/v1.0"
POLL_MINUTES = int(os.getenv("OUTLOOK_POLL_MINUTES", "10"))
STATE = {"last_check": None}


class NotConnected(Exception):
    pass


def connected():
    """Microsoft Graph login present."""
    return bool(CLIENT_ID) and CACHE.exists()


# ---- Apple Mail backend -------------------------------------------------------------------------
APPLE_ACCOUNT = os.getenv("APPLE_MAIL_ACCOUNT", "").strip()
SCRIPT = config.HERE / "tools" / "apple_mail.applescript"
FS, MS = "\x1e", "\x1d"   # field / message separators that never appear in emails


def apple_ready():
    return bool(APPLE_ACCOUNT) and sys.platform == "darwin"


def ready():
    return connected() or apple_ready()


def parse_apple(out):
    """osascript output -> mail dicts (pure, tested)."""
    mails = []
    for chunk in out.split(MS):
        parts = chunk.strip("\n").split(FS)
        if len(parts) < 6:
            continue
        mid, subject, sender, received, read, content = parts[:6]
        name = sender.split("<")[0].strip().strip('"') or sender
        mails.append({"id": mid.strip(), "subject": subject or "(no subject)", "from": name, "received": received,
                      "unread": read.strip().lower() == "false", "body": content, "snippet": content[:200], "link": ""})
    return mails


async def _apple(minutes, limit=30):
    proc = await asyncio.create_subprocess_exec(
        "osascript", str(SCRIPT), APPLE_ACCOUNT, str(int(minutes)), str(limit),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=90)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError("Apple Mail took too long to answer")
    if proc.returncode:
        msg = err.decode(errors="ignore").strip()
        if "-1743" in msg or "not allowed" in msg.lower():
            raise NotConnected("macOS hasn't allowed Vastok to read Mail yet. Run:  .venv/bin/python -m tools.outlook test")
        raise RuntimeError(f"Apple Mail: {msg[:200]}")
    return parse_apple(out.decode("utf-8", errors="ignore"))


def _matches(m, query):
    words = [w for w in query.lower().split() if len(w) > 2]
    hay = f"{m['subject']} {m['from']} {m['body']}".lower()
    return all(w in hay for w in words)


def _app():
    import msal
    cache = msal.SerializableTokenCache()
    if CACHE.exists():
        cache.deserialize(CACHE.read_text())
    return msal.PublicClientApplication(CLIENT_ID, authority=AUTHORITY, token_cache=cache), cache


def _token_sync():
    if not connected():
        raise NotConnected("Outlook isn't connected yet (SETUP-v6.md, Part B).")
    app, cache = _app()
    accounts = app.get_accounts()
    result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
    if cache.has_state_changed:
        CACHE.write_text(cache.serialize())
    if not result or "access_token" not in result:
        raise NotConnected("Your Outlook login expired. Run outlook_login.py again (1 minute).")
    return result["access_token"]


async def _get(path, params=None):
    token = await asyncio.to_thread(_token_sync)
    headers = {"Authorization": f"Bearer {token}", "Prefer": 'outlook.body-content-type="text"'}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.get(GRAPH + path, params=params, headers=headers) as r:
            data = await r.json(content_type=None)
            if r.status >= 300:
                raise RuntimeError(f"Outlook said {r.status}: {(data or {}).get('error', {}).get('message', '')[:200]}")
            return data


def _mail(m):
    sender = (m.get("from") or {}).get("emailAddress", {})
    return {
        "id": m["id"], "from": sender.get("name") or sender.get("address", "?"),
        "subject": m.get("subject") or "(no subject)", "snippet": m.get("bodyPreview", ""),
        "body": (m.get("body") or {}).get("content", ""), "received": m.get("receivedDateTime", ""),
        "link": m.get("webLink", ""),
    }


SELECT = "id,subject,from,receivedDateTime,bodyPreview,isRead,webLink"


async def search(query="", limit=6, with_body=False):
    if not connected() and apple_ready():
        mails = await _apple(minutes=14 * 24 * 60 if query.strip() else 3 * 24 * 60, limit=80)
        mails = [m for m in mails if _matches(m, query)] if query.strip() else [m for m in mails if m["unread"]]
        return mails[:limit]
    sel = SELECT + (",body" if with_body else "")
    if query.strip():
        params = {"$search": f'"{query.strip()}"', "$top": str(limit), "$select": sel}
        data = await _get("/me/messages", params)
    else:
        params = {"$filter": "isRead eq false", "$top": str(limit), "$select": sel, "$orderby": "receivedDateTime desc"}
        data = await _get("/me/mailFolders/inbox/messages", params)
    return [_mail(m) for m in data.get("value", [])]


async def unread_count():
    if not connected() and apple_ready():
        return sum(1 for m in await _apple(minutes=3 * 24 * 60, limit=100) if m["unread"])
    data = await _get("/me/mailFolders/inbox", {"$select": "unreadItemCount"})
    return data.get("unreadItemCount", 0)


async def poll(bot):
    """New emails since the last check -> deadline scout."""
    since = STATE["last_check"] or (datetime.now(timezone.utc) - timedelta(hours=24))
    STATE["last_check"] = datetime.now(timezone.utc)
    if not connected() and apple_ready():
        minutes = (STATE["last_check"] - since).total_seconds() / 60 + 5  # small overlap; duplicates are skipped
        try:
            mails = await _apple(minutes=minutes, limit=40)
        except NotConnected as e:
            log.warning("apple mail poll: %s", e)
            return
        for m in mails:
            posted = None
            try:
                posted = datetime.fromisoformat(m["received"][:10]).date()
            except ValueError:
                pass
            await scout.check(bot, f"Subject: {m['subject']}\nFrom: {m['from']}\n\n{m['body']}",
                              source=f"Uni email · {m['from']}", ref=f"am:{m['id']}", posted=posted)
        return
    try:
        data = await _get("/me/mailFolders/inbox/messages", {
            "$filter": f"receivedDateTime ge {since.strftime('%Y-%m-%dT%H:%M:%SZ')}",
            "$top": "25", "$select": SELECT + ",body", "$orderby": "receivedDateTime desc"})
    except NotConnected as e:
        log.warning("outlook poll: %s", e)
        return
    for raw in data.get("value", []):
        m = _mail(raw)
        received = datetime.fromisoformat(m["received"].replace("Z", "+00:00")).astimezone(config.TZ).date() if m["received"] else None
        text = f"Subject: {m['subject']}\nFrom: {m['from']}\n\n{m['body'] or m['snippet']}"
        await scout.check(bot, text, source=f"Outlook · {m['from']}", ref=f"ol:{m['id']}", posted=received, link=m["link"])


def inbox_text(mails):
    if not mails:
        return "🎓 No matching uni emails."
    return "🎓 Uni email\n" + "\n".join(f"{i}. {m['from'][:30]}: {m['subject'][:80]}" for i, m in enumerate(mails, 1))


@tool(
    "outlook",
    'read and summarize Boss\'s Westminster/Outlook student email. query = search words ("coursework", "module leader"), '
    '"" = latest unread. For "check my uni email", "any emails from uni?", "outlook ..."',
    ready=ready, setup_hint="Connect it through Apple Mail (SETUP-v7.md, Part B).",
)
async def outlook_tool(action, ctx):
    import brain
    try:
        mails = await search(action.get("query") or "", limit=5, with_body=True)
    except NotConnected as e:
        return f"🎓 {e}"
    if not mails:
        return "🎓 No new uni emails."
    digest = "\n\n---\n\n".join(f"EMAIL {i}\nFrom: {m['from']}\nSubject: {m['subject']}\n\n{(m['body'] or m['snippet'])[:1500]}"
                                for i, m in enumerate(mails, 1))
    summary = await brain.summarize(digest, what="university emails", route="private",
                                    extra="\nGo email by email (number + sender). Deadlines and actions first.")
    return inbox_text(mails) + "\n\n" + summary


@briefing
async def unread_line(now):
    if not ready():
        return None
    n = await unread_count()
    return f"🎓 {n} unread uni email{'s' if n != 1 else ''}" + (" (say 'check my uni email')" if n else "")


@on_start
async def start(bot, scheduler):
    if not ready():
        log.info("Outlook not set up")
        return
    scheduler.add_job(poll, "interval", minutes=POLL_MINUTES, args=[bot], id="outlook-poll",
                      max_instances=1, coalesce=True, replace_existing=True, next_run_time=datetime.now(config.TZ) + timedelta(seconds=30))


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("uni"))
async def cmd_uni(m):
    try:
        await m.answer(inbox_text(await search(limit=10)))
    except NotConnected as e:
        await m.answer(f"🎓 {e}")


add_router(router)


if __name__ == "__main__" and sys.argv[1:] == ["test"]:
    async def _test():
        if not apple_ready():
            raise SystemExit("Set APPLE_MAIL_ACCOUNT in .env to the account name shown in Mail (e.g. Westminster).")
        print("Asking Mail for the last 3 days of email... (macOS may ask you to allow this: click OK)")
        mails = await _apple(3 * 24 * 60, limit=5)
        print(f"✅ Works. Found {len(mails)} recent email(s):")
        for m in mails:
            print(f"  • {m['from']}: {m['subject']}")
    asyncio.run(_test())
