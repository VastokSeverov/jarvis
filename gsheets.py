"""Google Sheets: ask questions about a sheet, and add rows to your trackers (only after you tap ✅).

Name your sheets in .env so you can say "add to my budget sheet":
  SHEETS=budget=https://docs.google.com/spreadsheets/d/XXXX/edit,gym=https://docs.google.com/spreadsheets/d/YYYY/edit
You can also paste a sheet link in the chat.
"""
import asyncio
import logging
import os
import re

from aiogram import F, Router
from aiogram.filters import Command

import config
import llm
from tools import _google, add_router, tool

log = logging.getLogger("vastok.sheets")
ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]{20,})")


def sheet_id(text):
    m = ID_RE.search(text or "")
    if m:
        return m.group(1)
    t = (text or "").strip()
    return t if re.fullmatch(r"[a-zA-Z0-9-_]{30,}", t) else None


def named_sheets(spec=None):
    """SHEETS=name=url,name2=url2  ->  {"name": id}"""
    out = {}
    for part in (spec if spec is not None else os.getenv("SHEETS", "")).split(","):
        if "=" in part:
            name, url = part.split("=", 1)
            sid = sheet_id(url.strip())
            if name.strip() and sid:
                out[name.strip().lower()] = sid
    return out


def resolve(name_or_link, message=""):
    """Find which sheet Boss means: a link in the action or message, or a name from SHEETS."""
    for t in (name_or_link, message):
        sid = sheet_id(t or "")
        if sid:
            return sid, "that sheet"
    sheets = named_sheets()
    words = f"{name_or_link or ''} {message or ''}".lower()
    for name, sid in sheets.items():
        if name in words:
            return sid, name
    if len(sheets) == 1:
        return next(iter(sheets.items()))[::-1]
    return None, None


def parse_row(text):
    """'2026-11-28 | Gym membership | 300000' -> ['2026-11-28', 'Gym membership', '300000']"""
    sep = "|" if "|" in text else (";" if ";" in text else ",")
    return [c.strip() for c in text.split(sep) if c.strip() != ""]


def ready():
    return _google.has(_google.SHEETS)


def _read_sync(sid, limit=300):
    svc = _google.service("sheets", "v4", _google.SHEETS)
    meta = svc.spreadsheets().get(spreadsheetId=sid, fields="properties.title,sheets.properties.title").execute()
    title = meta["properties"]["title"]
    first = meta["sheets"][0]["properties"]["title"]
    vals = svc.spreadsheets().values().get(spreadsheetId=sid, range=f"'{first}'!A1:Z{limit}").execute().get("values", [])
    return title, first, vals


def _append_sync(sid, tab, row):
    svc = _google.service("sheets", "v4", _google.SHEETS)
    return svc.spreadsheets().values().append(
        spreadsheetId=sid, range=f"'{tab}'!A1", valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS", body={"values": [row]}).execute()


SETUP = "Run google_login.py to add Sheets (SETUP-v7.md, Part A)."
NAMES_HINT = "Say which sheet (a link, or a name from SHEETS in .env: " + (", ".join(named_sheets()) or "none set yet") + ")."


@tool("sheet_read", "answer a question about a Google Sheet. name = sheet name or link, query = the question. "
      "For 'how much did I spend this month (budget sheet)?', 'what's in my gym sheet?'", ready=ready, setup_hint=SETUP)
async def sheet_read(action, ctx):
    sid, label = resolve(action.get("name"), ctx.text)
    if not sid:
        return "📊 " + NAMES_HINT
    title, tab, vals = await asyncio.to_thread(_read_sync, sid)
    if not vals:
        return f"📊 “{title}” is empty."
    table = "\n".join("\t".join(r) for r in vals)[:14000]
    answer = await llm.complete(
        [{"role": "system", "content": "Answer Boss's question from this spreadsheet only. Do sums carefully, show the key numbers. "
          "Short plain text, same language as the question."},
         {"role": "user", "content": f"Sheet: {title} / {tab}\n{table}\n\nQuestion: {action.get('query') or ctx.text}"}],
        route="docs", temperature=0.1, max_tokens=600)
    return f"📊 {title}\n\n{answer.strip()}"


async def _prepare_append(action, ctx):
    sid, label = resolve(action.get("name"), ctx.text)
    if not sid:
        return "📊 " + NAMES_HINT
    row = parse_row(action.get("text") or "")
    if not row:
        return "📊 What should the new row contain? E.g. 'add to budget: 28.11 | Gym | 300000'"
    title, tab, vals = await asyncio.to_thread(_read_sync, sid, 1)
    header = vals[0] if vals else []
    shown = "\n".join(f"• {h or f'col {i + 1}'}: {v}" for i, (h, v) in enumerate(zip(header + [''] * len(row), row)))
    return {"sid": sid, "tab": tab, "row": row, "title": title}, f"📊 Add this row to “{title}” ({tab}):\n{shown}"


@tool("sheet_append", "add one row to a Google Sheet. name = sheet name or link, text = the row values separated by | in column order. "
      "For 'add to my budget: today | gym | 300000', 'log it in my gym sheet'", approval=True, ready=ready, setup_hint=SETUP,
      prepare=_prepare_append)
async def sheet_append(p, ctx):
    await asyncio.to_thread(_append_sync, p["sid"], p["tab"], p["row"])
    return f"📊 Added to {p['title']}: " + " | ".join(p["row"])


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("sheets"))
async def cmd_sheets(m):
    sheets = named_sheets()
    if not sheets:
        return await m.answer("📊 No named sheets yet. Add SHEETS=budget=<link>,gym=<link> to .env, or paste a sheet link in the chat.")
    await m.answer("📊 Your sheets: " + ", ".join(sheets) + "\nAsk: 'how much did I spend (budget)?' · 'add to budget: 28.11 | food | 50000'")


add_router(router)
