"""Miro: put sticky notes and your week's plan on a Miro board (REST API v2)."""
import logging
from urllib.parse import quote

import aiohttp

import config

log = logging.getLogger("vastok.miro")
API = "https://api.miro.com/v2"
COLORS = {"birthday": "pink", "deadline": "red", "event": "light_blue", "task": "light_yellow"}
STEP = 260  # distance between notes on the board
PER_ROW = 6


class MiroError(Exception):
    pass


def ready():
    return bool(config.MIRO_TOKEN)


async def _req(method, path, **kwargs):
    if not config.MIRO_TOKEN:
        raise MiroError("Miro isn't connected. Add MIRO_TOKEN to .env (SETUP-v5.md, Part F).")
    headers = {"Authorization": f"Bearer {config.MIRO_TOKEN}", "Accept": "application/json"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20), headers=headers) as s:
        async with s.request(method, API + path, **kwargs) as r:
            data = await r.json(content_type=None)
            if r.status >= 300:
                msg = (data or {}).get("message", "") if isinstance(data, dict) else ""
                raise MiroError(f"Miro said {r.status}: {msg or 'error'}")
            return data


def _board():
    if not config.MIRO_BOARD_ID:
        raise MiroError("No board chosen. Send /miro to see your boards, then put one ID in MIRO_BOARD_ID in .env.")
    return quote(config.MIRO_BOARD_ID, safe="")


async def boards():
    data = await _req("GET", "/boards", params={"limit": "20", "sort": "last_modified"})
    return [{"id": b["id"], "name": b.get("name", "(no name)"), "link": b.get("viewLink", "")} for b in data.get("data", [])]


async def _next_slot():
    """Grid position for the next note, so notes don't pile on top of each other."""
    data = await _req("GET", f"/boards/{_board()}/items", params={"type": "sticky_note", "limit": "50"})
    n = data.get("total", len(data.get("data", [])))
    return n


def _pos(n):
    return {"x": (n % PER_ROW) * STEP, "y": (n // PER_ROW) * STEP}


async def add_note(text, color="light_yellow", slot=None, html=False):
    if not html:
        text = _esc(text)
    if slot is None:
        slot = await _next_slot()
    body = {
        "data": {"content": text[:6000], "shape": "square"},
        "style": {"fillColor": color},
        "position": _pos(slot),
    }
    return await _req("POST", f"/boards/{_board()}/sticky_notes", json=body)


async def push_week(items, today):
    """One sticky per open item due in the next 7 days (or overdue), colored by kind."""
    week = [it for it in items if it["due_date"] and (it["due_date"] - today).days <= 7]
    if not week:
        return 0
    slot = await _next_slot()
    slot += (-slot) % PER_ROW  # start on a fresh row
    await add_note(f"<p><strong>Week of {today:%d %b %Y}</strong></p>", "gray", slot, html=True)
    for i, it in enumerate(week, 1):
        when = f"{it['due_date']:%a %d %b}" + (f" {it['due_time']:%H:%M}" if it["due_time"] else "")
        await add_note(f"<p><strong>{_esc(it['title'])}</strong></p><p>{when}</p>",
                       COLORS.get(it["kind"], "light_yellow"), slot + i, html=True)
    return len(week)


def board_link():
    return f"https://miro.com/app/board/{config.MIRO_BOARD_ID}/" if config.MIRO_BOARD_ID else ""


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---- Vastok plug-in parts (every write asks Boss first) -----------------
from aiogram import F, Router  # noqa: E402
from aiogram.filters import Command  # noqa: E402

import db  # noqa: E402
from tools import add_router, tool  # noqa: E402


@tool(
    "miro_note", "put an idea/note on Boss's Miro board. text = the note. For 'add to miro ...', 'miro: ...'",
    approval=True, preview=lambda a: f"🟨 Add this sticky note to Miro:\n“{(a.get('text') or '')[:300]}”",
    ready=ready, setup_hint="Add MIRO_TOKEN and MIRO_BOARD_ID to .env (SETUP-v5.md, Part F).",
)
async def miro_note(action, ctx):
    text = (action.get("text") or action.get("title") or "").strip()
    if not text:
        return "What should I put on the board?"
    await add_note(text)
    return f"🟨 Added to Miro: {text[:100]}\n{board_link()}"


@tool(
    "miro_week", "put this week's plan on the Miro board as sticky notes (no fields)",
    approval=True, preview=lambda a: "🟨 Put this week's items on your Miro board as sticky notes",
    ready=ready, setup_hint="Add MIRO_TOKEN and MIRO_BOARD_ID to .env (SETUP-v5.md, Part F).",
)
async def miro_week(action, ctx):
    n = await push_week(await db.open_items(), ctx.now.date())
    if not n:
        return "Nothing due this week to put on Miro."
    return f"🟨 Put {n} item{'s' if n != 1 else ''} from this week on your Miro board.\n{board_link()}"


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("miro"))
async def cmd_miro(m):
    try:
        bs = await boards()
    except MiroError as e:
        return await m.answer(f"🟨 {e}")
    if not bs:
        return await m.answer("No Miro boards found.")
    lines = [f"• {b['name']}\n  ID: {b['id']}" + ("  ✅ (current)" if b["id"] == config.MIRO_BOARD_ID else "") for b in bs]
    await m.answer("🟨 Your Miro boards:\n\n" + "\n".join(lines) + "\n\nPut the ID you want in MIRO_BOARD_ID in .env and restart.")


add_router(router)
