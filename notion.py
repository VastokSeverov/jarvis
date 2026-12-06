"""Notion: search and read your pages; create new pages only after you tap ✅.

Setup: an internal integration token (NOTION_TOKEN) and the page where new pages go (NOTION_PARENT).
Notion only shows Vastok the pages you share with the integration (page ••• → Connections → Vastok).
"""
import logging
import os
import re

import aiohttp
from aiogram import F, Router
from aiogram.filters import Command

import config
import llm
from tools import add_router, tool

log = logging.getLogger("vastok.notion")
TOKEN = os.getenv("NOTION_TOKEN", "")
VERSION = os.getenv("NOTION_VERSION", "2026-03-11")
API = "https://api.notion.com/v1"


def page_id(text):
    """A Notion page ID from a link or an ID (with or without dashes)."""
    t = text or ""
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", t, re.I)
    if m:
        return m.group(0).replace("-", "")
    m = re.search(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", t, re.I)
    return m.group(0) if m else None


PARENT = page_id(os.getenv("NOTION_PARENT", ""))


def ready():
    return bool(TOKEN)


class NotionError(Exception):
    pass


async def _call(method, path, body=None):
    headers = {"Authorization": f"Bearer {TOKEN}", "Notion-Version": VERSION, "Content-Type": "application/json"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.request(method, API + path, json=body, headers=headers) as r:
            data = await r.json(content_type=None)
            if r.status >= 300:
                raise NotionError(f"Notion said {r.status}: {(data or {}).get('message', '')[:200]}")
            return data


# ---- pure helpers (tested) -----------------------------------------------------------------
def plain(rich):
    return "".join(t.get("plain_text") or t.get("text", {}).get("content", "") for t in rich or [])


def title_of(obj):
    if obj.get("object") == "data_source" or isinstance(obj.get("title"), list):
        return plain(obj.get("title")) or "(untitled)"
    for prop in (obj.get("properties") or {}).values():
        if prop.get("type") == "title":
            return plain(prop.get("title")) or "(untitled)"
    return "(untitled)"


def blocks_to_text(blocks):
    out = []
    for b in blocks:
        t = b.get("type")
        body = b.get(t) or {}
        text = plain(body.get("rich_text"))
        if t and t.startswith("heading"):
            out.append("#" * int(t[-1]) + " " + text)
        elif t in ("bulleted_list_item", "numbered_list_item"):
            out.append("- " + text)
        elif t == "to_do":
            out.append(("[x] " if body.get("checked") else "[ ] ") + text)
        elif t in ("paragraph", "quote", "callout", "toggle") and text:
            out.append(text)
        elif t == "code":
            out.append("```\n" + text + "\n```")
        elif t == "child_page":
            out.append("📄 " + body.get("title", ""))
    return "\n".join(out)


def _rich(text):
    # Notion allows max 2000 characters per text piece
    return [{"type": "text", "text": {"content": text[i:i + 2000]}} for i in range(0, len(text), 2000)] or [
        {"type": "text", "text": {"content": ""}}]


def markdown_to_blocks(md):
    blocks = []
    for raw in (md or "").replace("\r", "").split("\n"):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", s)
        if m:
            kind = f"heading_{len(m.group(1))}"
            blocks.append({"type": kind, kind: {"rich_text": _rich(m.group(2))}})
        elif re.match(r"^[-*•]\s+\[( |x)\]\s+", s, re.I):
            checked = s[3].lower() == "x"
            blocks.append({"type": "to_do", "to_do": {"rich_text": _rich(s[6:].strip()), "checked": checked}})
        elif re.match(r"^[-*•]\s+", s):
            blocks.append({"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": _rich(re.sub(r"^[-*•]\s+", "", s))}})
        elif re.match(r"^\d+[.)]\s+", s):
            blocks.append({"type": "numbered_list_item", "numbered_list_item": {"rich_text": _rich(re.sub(r"^\d+[.)]\s+", "", s))}})
        else:
            blocks.append({"type": "paragraph", "paragraph": {"rich_text": _rich(s.replace("**", ""))}})
    return blocks[:100]  # Notion's limit per request


# ---- API -----------------------------------------------------------------------------------------
async def search(query, limit=8):
    data = await _call("POST", "/search", {"query": query or "", "page_size": limit})
    return data.get("results", [])


async def read_page(pid):
    blocks, cursor = [], None
    for _ in range(5):  # up to ~500 blocks
        path = f"/blocks/{pid}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else "")
        data = await _call("GET", path)
        blocks += data.get("results", [])
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return blocks_to_text(blocks)


SETUP = "Add NOTION_TOKEN (and NOTION_PARENT) to .env (SETUP-v7.md, Part C)."


@tool("notion", "search Boss's Notion and answer from a page. query = what to look for / the question. "
      "For 'find my notes about X in Notion', 'what did I write in Notion about Y?'", ready=ready, setup_hint=SETUP)
async def notion_tool(action, ctx):
    q = action.get("query") or action.get("text") or ctx.text
    results = await search(action.get("name") or q)
    if not results:
        return "📓 Nothing found in Notion. (Only pages shared with the Vastok connection are visible.)"
    top = results[0]
    listing = "\n".join(f"• {title_of(r)} {r.get('url', '')}" for r in results[:5])
    if top.get("object") != "page":
        return "📓 Found in Notion:\n" + listing
    text = await read_page(top["id"])
    if not text.strip():
        return "📓 Found in Notion:\n" + listing
    answer = await llm.complete(
        [{"role": "system", "content": "Answer Boss from his Notion page only. Short, plain text, his language. "
          "If the page doesn't answer it, give a 2-line summary of what the page is about."},
         {"role": "user", "content": f"Page: {title_of(top)}\n\n{text[:14000]}\n\nBoss asks: {q}"}],
        route="docs", temperature=0.2, max_tokens=600)
    return f"📓 {title_of(top)}\n{top.get('url', '')}\n\n{answer.strip()}" + (f"\n\nOther matches:\n{listing}" if len(results) > 1 else "")


async def _prepare_create(action, ctx):
    if not PARENT:
        return "📓 Set NOTION_PARENT in .env (the page where new pages should go), then ./restart-mac.sh."
    title = (action.get("title") or "New page").strip()
    content = action.get("text") or ""
    if len(content) < 40 and ctx.history is not None:
        # a short instruction ("notes about today's lecture") -> let the AI write the content
        content = await llm.complete(
            [{"role": "system", "content": "Write the Notion page Boss asked for, in Markdown (# headings, - bullets, - [ ] to-dos). "
              "Only the page content, in his language."}, {"role": "user", "content": f"{title}\n{content or ctx.text}"}],
            route="docs", temperature=0.4, max_tokens=1500)
    blocks = markdown_to_blocks(content)
    preview = "\n".join(content.strip().splitlines()[:8])
    return ({"title": title, "blocks": blocks},
            f"📓 Create a Notion page “{title}” ({len(blocks)} blocks):\n\n{preview}{'…' if len(content.splitlines()) > 8 else ''}")


@tool("notion_create", "create a new Notion page. title, text (the content, or what it should contain). "
      "For 'save this in Notion', 'make a Notion page for my lecture notes'", approval=True, ready=ready, setup_hint=SETUP,
      prepare=_prepare_create)
async def notion_create(p, ctx):
    page = await _call("POST", "/pages", {
        "parent": {"page_id": PARENT},
        "properties": {"title": {"title": _rich(p["title"])}},
        "children": p["blocks"],
    })
    return f"📓 Created in Notion: {p['title']}\n{page.get('url', '')}"


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("notion"))
async def cmd_notion(m):
    if not ready():
        return await m.answer("📓 " + SETUP)
    q = (m.text or "").partition(" ")[2].strip()
    results = await search(q, limit=10)
    await m.answer("📓 Notion" + (f" · '{q}'" if q else " · recent") + "\n" + (
        "\n".join(f"• {title_of(r)}" for r in results) or "Nothing shared with Vastok yet."))


add_router(router)
