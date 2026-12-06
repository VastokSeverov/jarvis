"""Your own Telegram account, READ-ONLY (a "userbot", via Telethon).

What it does:
  - watches the uni groups you choose (TG_WATCH) and proposes deadlines on approval cards
  - tells you about new files posted there
  - lists private chats still waiting for your reply (22:00 report and /replies)
What it never does: send messages, mark messages as read, join/leave chats, or change anything.
Everything it reads is processed by the LOCAL model only.

Setup: TG_API_ID and TG_API_HASH from my.telegram.org in .env, then run  .venv/bin/python tg_login.py once.
The session file it creates (vastok_user.session) is a key to your whole Telegram account: never share it.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.filters import Command

import config
import scout
from tools import add_router, evening, on_start, tool

log = logging.getLogger("vastok.telegram_user")
API_ID = os.getenv("TG_API_ID", "")
API_HASH = os.getenv("TG_API_HASH", "")
SESSION = str(config.HERE / "vastok_user")  # Telethon adds ".session"
WATCH = [int(x) for x in os.getenv("TG_WATCH", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()]
REPLY_WINDOW_HOURS = int(os.getenv("TG_REPLY_WINDOW_HOURS", "72"))
CLIENT = None
BOT = None


def configured():
    return bool(API_ID and API_HASH and os.path.exists(SESSION + ".session"))


def make_client():
    from telethon import TelegramClient
    # receive_updates stays on; Telethon never marks anything read unless asked (we never ask)
    return TelegramClient(SESSION, int(API_ID), API_HASH, device_model="Vastok (read-only)", app_version="vastok")


# ---- unanswered private chats (pure logic, tested) ------------------------------------
def waiting_for_reply(dialogs, now, window_hours=REPLY_WINDOW_HOURS):
    """dialogs: dicts with name, is_user, is_bot, is_self, muted, last_out (bool), last_date (aware datetime).
    Returns [(name, hours_ago)] for chats where the other person wrote last, newest first."""
    out = []
    for d in dialogs:
        if not d["is_user"] or d["is_bot"] or d["is_self"] or d["muted"] or d["last_out"] or not d["last_date"]:
            continue
        hours = (now - d["last_date"]).total_seconds() / 3600
        if 0 <= hours <= window_hours:
            out.append((d["name"], hours))
    return sorted(out, key=lambda x: x[1])


def ago(hours):
    if hours < 1:
        return f"{max(1, int(hours * 60))} min"
    if hours < 24:
        return f"{int(hours)} h"
    return f"{int(hours // 24)} d"


async def _dialog_facts(limit=80):
    now = datetime.now(timezone.utc)
    facts = []
    async for d in CLIENT.iter_dialogs(limit=limit, archived=False):
        ent = d.entity
        ns = getattr(d.dialog, "notify_settings", None)
        mute_until = getattr(ns, "mute_until", None)
        muted = bool(mute_until and (mute_until.replace(tzinfo=timezone.utc) if mute_until.tzinfo is None else mute_until) > now)
        msg = d.message
        facts.append({
            "name": d.name or "someone", "is_user": d.is_user, "is_bot": bool(getattr(ent, "bot", False)),
            "is_self": bool(getattr(ent, "is_self", False)), "muted": muted,
            "last_out": bool(msg and msg.out), "last_date": msg.date if msg else None,
        })
    return facts


async def replies_text(limit=8):
    waiting = waiting_for_reply(await _dialog_facts(), datetime.now(timezone.utc))
    if not waiting:
        return None
    names = ", ".join(f"{n} ({ago(h)})" for n, h in waiting[:limit])
    more = f" +{len(waiting) - limit} more" if len(waiting) > limit else ""
    return f"💬 Waiting for your reply: {names}{more}"


# ---- watching uni groups ----------------------------------------------------------------
async def _on_message(event):
    try:
        chat = await event.get_chat()
        title = getattr(chat, "title", None) or getattr(chat, "first_name", "") or "a chat"
        msg = event.message
        link = ""
        if getattr(chat, "username", None):
            link = f"https://t.me/{chat.username}/{msg.id}"
        if msg.file and msg.file.name and msg.file.name.lower().endswith((".pdf", ".docx", ".pptx", ".xlsx")):
            await BOT.send_message(config.OWNER_ID, f"📎 New file in {title}: {msg.file.name}\n"
                                   "Forward it to me and I'll read it and find the deadlines.")
        text = msg.message or ""
        if text:
            posted = msg.date.astimezone(config.TZ).date()
            await scout.check(BOT, text, source=f"Telegram · {title}", ref=f"tg:{event.chat_id}:{msg.id}",
                              posted=posted, link=link)
    except Exception:
        log.exception("could not process a watched message")


@on_start
async def start(bot, scheduler):
    global CLIENT, BOT
    if not configured():
        log.info("Telegram userbot not set up (TG_API_ID/TG_API_HASH/tg_login.py)")
        return
    from telethon import events
    BOT = bot
    CLIENT = make_client()
    await CLIENT.connect()
    if not await CLIENT.is_user_authorized():
        CLIENT = None
        raise RuntimeError("Telegram login expired: run tg_login.py again")
    if WATCH:
        CLIENT.add_event_handler(_on_message, events.NewMessage(chats=WATCH, incoming=True))
    me = await CLIENT.get_me()
    log.info("Telegram userbot connected as %s, watching %d chat(s)", me.first_name, len(WATCH))


@evening
async def evening_line(now):
    if CLIENT:
        return await replies_text()
    return None


@tool("tg_replies", "list Telegram chats where someone is waiting for Boss's reply. For 'who haven't I replied to?', "
      "'did I miss any messages?'", ready=lambda: CLIENT is not None, setup_hint="Connect it with tg_login.py (SETUP-v6.md, Part A).")
async def tg_replies(action, ctx):
    return await replies_text(limit=20) or "💬 Nobody is waiting for your reply. 🎉"


# ---- commands ---------------------------------------------------------------------------
router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("replies"))
async def cmd_replies(m):
    if not CLIENT:
        return await m.answer("💬 Your Telegram account isn't connected yet (SETUP-v6.md, Part A).")
    await m.answer(await replies_text(limit=20) or "💬 Nobody is waiting for your reply. Inbox zero! 🎉")


@router.message(Command("tgchats"))
async def cmd_tgchats(m):
    """List your groups/channels with their IDs, to choose which ones to watch."""
    if not CLIENT:
        return await m.answer("💬 Your Telegram account isn't connected yet (SETUP-v6.md, Part A).")
    lines = []
    async for d in CLIENT.iter_dialogs(limit=150):
        if d.is_group or d.is_channel:
            mark = "👀 " if d.id in WATCH else ""
            lines.append(f"{mark}{d.name[:40]}\n   {d.id}")
    text = "📋 Your groups and channels (👀 = watched):\n\n" + "\n".join(lines[:60])
    text += "\n\nPut the IDs of your uni groups in TG_WATCH in .env, separated by commas, then ./restart-mac.sh"
    for i in range(0, len(text), 4000):
        await m.answer(text[i:i + 4000])


add_router(router)
