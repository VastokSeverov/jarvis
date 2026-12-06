"""Gmail connection, READ-ONLY. Vastok can list and read your emails, never send, delete or change them.

One-time setup: put credentials.json in the vastok folder and run  .venv/bin/python google_login.py
That creates token.json, which is used from then on. Email summaries run on the LOCAL model only.
"""
import asyncio
import base64
import logging
from email.utils import parseaddr

from tldr import html_to_text
from tools import _google
from tools._google import CREDENTIALS, TOKEN, NotConnected  # noqa: F401  (re-exported for older imports)

log = logging.getLogger("vastok.gmail")
SCOPES = _google.SCOPES
DEFAULT_QUERY = "is:unread in:inbox newer_than:3d -category:promotions -category:social"


def connected():
    return _google.has(_google.GMAIL)


def _service():
    return _google.service("gmail", "v1", _google.GMAIL)


def _header(msg, name):
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _decode(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="ignore")


def body_text(payload):
    """Plain text of an email: prefers text/plain, falls back to cleaned-up HTML."""
    plain, html = [], []

    def walk(part):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            html.append(_decode(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    if html:
        return html_to_text("\n".join(html))[1]
    return ""


def _list_sync(query, limit, with_body):
    svc = _service()
    found = svc.users().messages().list(userId="me", q=query, maxResults=limit).execute()
    out = []
    for ref in found.get("messages", []):
        if with_body:
            msg = svc.users().messages().get(userId="me", id=ref["id"], format="full").execute()
        else:
            msg = svc.users().messages().get(
                userId="me", id=ref["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"]
            ).execute()
        name, addr = parseaddr(_header(msg, "From"))
        out.append({
            "id": ref["id"],
            "from": name or addr,
            "subject": _header(msg, "Subject") or "(no subject)",
            "snippet": msg.get("snippet", ""),
            "body": body_text(msg.get("payload", {})) if with_body else "",
        })
    return out


async def search(query="", limit=8, with_body=False):
    """Emails matching a Gmail search (same syntax as the Gmail search box)."""
    q = query.strip() or DEFAULT_QUERY
    return await asyncio.to_thread(_list_sync, q, limit, with_body)


def _count_sync(query):
    svc = _service()
    return svc.users().messages().list(userId="me", q=query, maxResults=50).execute().get("resultSizeEstimate", 0)


async def unread_count():
    return await asyncio.to_thread(_count_sync, DEFAULT_QUERY)


def inbox_text(mails):
    if not mails:
        return "📭 No matching emails."
    return "📧 Emails\n" + "\n".join(
        f"{i}. {m['from'][:30]}: {m['subject'][:80]}" for i, m in enumerate(mails, 1)
    )


def digest_for_ai(mails, per_mail=1500):
    """All emails in one block of text for a single summary call."""
    return "\n\n---\n\n".join(
        f"EMAIL {i}\nFrom: {m['from']}\nSubject: {m['subject']}\n\n{(m['body'] or m['snippet'])[:per_mail]}"
        for i, m in enumerate(mails, 1)
    )


# ---- Vastok plug-in parts ------------------------------------------------
from aiogram import F, Router  # noqa: E402
from aiogram.filters import Command  # noqa: E402

import config  # noqa: E402
from tools import add_router, briefing, on_start, tool  # noqa: E402
import os  # noqa: E402

# Deadline scout on Gmail: for uni emails forwarded from Outlook (the fallback in SETUP-v6.md, Part B4).
SCOUT_QUERY = os.getenv("GMAIL_SCOUT_QUERY", "")   # e.g.  from:westminster  or  label:uni ; empty = off


async def scout_poll(bot):
    import scout
    try:
        mails = await search(f"({SCOUT_QUERY}) newer_than:1d", limit=15, with_body=True)
    except NotConnected as e:
        log.warning("gmail scout: %s", e)
        return
    for m in mails:
        await scout.check(bot, f"Subject: {m['subject']}\nFrom: {m['from']}\n\n{m['body'] or m['snippet']}",
                          source=f"Email · {m['from']}", ref=f"gm:{m['id']}")


@on_start
async def start(bot, scheduler):
    if connected() and SCOUT_QUERY:
        from datetime import datetime, timedelta
        scheduler.add_job(scout_poll, "interval", minutes=10, args=[bot], id="gmail-scout", max_instances=1,
                          coalesce=True, replace_existing=True, next_run_time=datetime.now(config.TZ) + timedelta(seconds=45))


@tool(
    "email",
    'read and summarize Gmail. query = Gmail search words ("from:university", "invoice", "is:unread"), '
    '"" = latest unread. For "check my email", "any new mail?", "emails from X?"',
    ready=connected,
    setup_hint="Run google_login.py once (SETUP-v7.md, Part A).",
)
async def email_tool(action, ctx):
    import brain
    try:
        mails = await search(action.get("query") or "", limit=5, with_body=True)
    except NotConnected as e:
        return f"📧 {e}"
    if not mails:
        return "📭 No new emails (last 3 days, promotions/social skipped)."
    summary = await brain.summarize(
        digest_for_ai(mails), what="emails", route="private",
        extra="\nGo email by email: start each with its number and the sender. Point out anything urgent first.",
    )
    return inbox_text(mails) + "\n\n" + summary


@briefing
async def unread_line(now):
    if not connected():
        return None
    n = await unread_count()
    return f"📧 {n} unread email{'s' if n != 1 else ''}" + (" (say 'check my email')" if n else "")


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("inbox"))
async def cmd_inbox(m):
    try:
        await m.answer(inbox_text(await search(limit=10)))
    except NotConnected as e:
        await m.answer(f"📧 {e}")


add_router(router)
