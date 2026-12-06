"""Everything Vastok can do, given an action from the brain (or from a fast-path shortcut)."""
import difflib
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from aiogram.types import BufferedInputFile

import approvals
import config
import dates
import db
import docs
import health
import marketing
import memory
import reminders as rem
import tldr
import tools

log = logging.getLogger("vastok.actions")
DEFAULT_OFFSETS = {"birthday": [1, 0], "deadline": [1, 0], "event": [1, 0], "task": [0]}


@dataclass
class Ctx:
    bot: object
    now: datetime
    text: str = ""
    single: bool = False
    history: list = None


def _date(value):
    try:
        return date.fromisoformat(value) if value else None
    except (ValueError, TypeError):
        return None


def _time(value):
    try:
        return time.fromisoformat(value) if value else None
    except (ValueError, TypeError):
        return None


def _find(items, query):
    q = (query or "").lower().strip()
    if not q:
        return None
    best, best_score = None, 0.0
    for it in items:
        title = it["title"].lower()
        score = 0.9 if (q in title or title in q) else difflib.SequenceMatcher(None, q, title).ratio()
        if score > best_score:
            best, best_score = it, score
    return best if best_score >= 0.5 else None


# ---- tasks, deadlines, birthdays ----------------------------------------------
async def add_item(a, ctx):
    title = (a.get("title") or "").strip()
    if not title:
        return "I couldn't tell what to add, Boss. Can you rephrase? 🤔"
    now, today = ctx.now, ctx.now.date()
    kind = a.get("kind") if a.get("kind") in DEFAULT_OFFSETS else "task"
    repeat = a.get("repeat") if a.get("repeat") in dates.REPEATS else None
    if kind == "birthday":
        repeat = "yearly"

    # the model copies Boss's date words into "when"; plain code does the calendar maths
    when = a.get("when") or ""
    due = dates.resolve_date(when, today, allow_today=bool(repeat)) or _date(a.get("due_date"))
    due_time = dates.resolve_time(when) or _time(a.get("due_time"))
    if due is None and not when.strip() and ctx.single and ctx.text:
        due = dates.resolve_date(ctx.text, today, allow_today=bool(repeat))
        due_time = due_time or dates.resolve_time(ctx.text)
    if due is None and (due_time or repeat == "daily"):
        due = today
        if due_time and datetime.combine(today, due_time, tzinfo=config.TZ) <= now:
            due = today + timedelta(days=1)
    if repeat and due:
        due = dates.roll_forward(due, repeat, today)

    raw = a.get("remind_days_before")
    offsets = [int(x) for x in raw if isinstance(x, (int, float)) and 0 <= x <= 60] if isinstance(raw, list) else []
    offsets = offsets or DEFAULT_OFFSETS[kind]
    if repeat == "daily":
        offsets = [0]
    if due is None:
        offsets = []

    item_id = await db.add_item(kind, title, due, due_time, repeat, offsets)
    rows = rem.build(due, due_time, offsets, now) if due else []
    await db.add_reminders(item_id, rows)

    out = f"Added #{item_id}: {rem.ICONS[kind]} {title} — {rem.when_text(due, due_time, today)}"
    if repeat:
        out += f" (repeats {rem.REPEAT_TEXT[repeat]})"
    if rows:
        out += "\n🔔 I'll remind you: " + ", ".join(f"{at:%a %d %b %H:%M}" for at, _ in rows)
    elif due and due < today:
        out += "\n⚠️ That date is already in the past, so no reminders."
    elif due:
        out += "\n⚠️ It's too close for an advance reminder."
    else:
        out += "\n(No date, so no reminder. Tell me a date if you want one.)"
    return out


async def finish(item, now):
    """Done. Repeating items move to their next date instead of disappearing."""
    if item["repeat"] in dates.REPEATS and item["due_date"]:
        new_date = dates.after_done(item["due_date"], item["repeat"], now.date())
        await rem.reschedule(item, new_date, now)
        await db.touch_done(item["id"])
        return f"✅ Done: {item['title']}. Next one: {rem.when_text(new_date, item['due_time'], now.date())} 🔁"
    await db.mark_done(item["id"])
    return f"✅ Done: {item['title']}. Great job, Boss! 🔥"


async def complete(a, ctx):
    item = _find(await db.open_items(), a.get("title"))
    if not item:
        return "I couldn't find that on your list. Try 'done 12' with the # number."
    return await finish(item, ctx.now)


async def delete(a, ctx):
    item = _find(await db.open_items(), a.get("title"))
    if not item:
        return "I couldn't find that on your list. Try 'delete 12' with the # number."
    await db.delete_item(item["id"])
    return f"🗑 Deleted: {item['title']}"


async def show_list(scope, now):
    scope = scope if scope in ("today", "week", "all") else "week"
    return rem.agenda(await db.open_items(), now.date(), scope) or "Nothing on the list. Free as a bird, Boss 🕊"


async def by_ids(ids, verb, now):
    out = []
    for item_id in ids:
        item = await db.get_item(item_id)
        if not item:
            out.append(f"No item #{item_id}.")
        elif verb == "done":
            out.append(await finish(item, now))
        else:
            await db.delete_item(item_id)
            out.append(f"🗑 Deleted: {item['title']}")
    return "\n".join(out)


# ---- documents ---------------------------------------------------------------
async def send_file(ctx, filename, data, caption=""):
    await ctx.bot.send_document(config.OWNER_ID, BufferedInputFile(data, filename=filename), caption=caption[:1000])


async def receive_document(ctx, name, mime, data):
    """A file Boss sent: keep it, read it, summarize it, offer its deadlines."""
    path = docs.save_file(name, data)
    if name.lower().endswith((".csv", ".xlsx", ".xlsm")):
        try:
            rows = docs.table_rows(name, data)
        except Exception:
            rows = []
        if marketing.is_ads_report(rows):
            m_rows, total, _ = marketing.metrics(rows)
            advice = await marketing.analyze(m_rows, total)
            summary = marketing.short_report(m_rows, total)
            await docs.store(name, mime, path, marketing.table_text(m_rows, total), summary)
            return f"{summary}\n\n{advice}"
    text = await docs.extract(name, data)
    if len(text) < 50:
        await docs.store(name, mime, path, text, "")
        return ("📄 Saved it, but I found almost no text inside. "
                "If it's a scanned PDF (photos of pages), I can't read those yet.")
    summary, deadlines = await docs.digest(name, text)
    await docs.store(name, mime, path, text, summary)
    if deadlines:
        lines = []
        for d in deadlines:
            when = dates.resolve_date(d.get("when", ""), ctx.now.date()) or _date(d.get("due_date"))
            d["due_date"] = when.isoformat() if when else ""
            lines.append(f"📌 {d['title']} — {when:%a %d %b %Y}" if when else f"📌 {d['title']} — {d.get('when') or 'no clear date'}")
        await approvals.ask(ctx.bot, "add_deadlines", {"items": deadlines},
                            "I found these deadlines in " + name + ":\n" + "\n".join(lines) + "\n\nAdd them with reminders?",
                            yes="✅ Add all", no="❌ Skip")
    return f"📄 {name}\n\n{summary}\n\n💬 Ask me anything about it, or say 'edit it: ...'"


async def doc_ask(a, ctx):
    doc = await docs.find(a.get("name"))
    if not doc:
        return "📄 You haven't sent me any documents yet, Boss."
    question = a.get("query") or a.get("text") or ctx.text
    return f"📄 {doc['name']}\n\n" + await docs.answer(doc, question)


async def doc_create(a, ctx):
    fmt = "xlsx" if (a.get("format") or "").lower() in ("xlsx", "excel", "sheet", "spreadsheet") else "docx"
    title = (a.get("title") or "Document").strip()
    instructions = a.get("text") or ctx.text
    await ctx.bot.send_chat_action(config.OWNER_ID, "upload_document")
    filename, data, text = await docs.create(fmt, title, instructions)
    path = docs.save_file(filename, data)
    await docs.store(filename, None, path, text, f"Created by Vastok: {title}", origin="created")
    await send_file(ctx, filename, data, f"📄 Here's your {fmt.upper()}, Boss. Want changes? Just tell me.")
    return None


async def doc_edit(a, ctx):
    doc = await docs.find(a.get("name"))
    if not doc:
        return "📄 Send me the document first, Boss, then tell me what to change."
    instruction = a.get("text") or ctx.text
    name = doc["name"]
    await ctx.bot.send_chat_action(config.OWNER_ID, "upload_document")
    if name.lower().endswith(".docx") and doc["path"]:
        try:
            data = open(doc["path"], "rb").read()
        except OSError:
            return "📄 I can't find the original file on the Mac anymore. Send it again, please."
        new, changed = await docs.edit_docx(data, instruction)
        if not changed:
            return "📄 I read it all and found nothing to change for that instruction."
        out_name, caption = docs.edited_name(name), f"✏️ Edited {changed} paragraph(s). Your original is untouched."
        content = await docs.extract(out_name, new)
    else:
        if not doc["content"]:
            return "📄 That file has no readable text for me to edit."
        content = await docs.edit_text(doc["content"], instruction)
        new = docs.markdown_to_docx("", content)
        out_name, caption = docs.edited_name(name.rsplit(".", 1)[0] + ".docx"), "✏️ Edited version (as Word)."
    path = docs.save_file(out_name, new)
    await docs.store(out_name, None, path, content, f"Edited from {name}: {instruction[:200]}", origin="edited")
    await send_file(ctx, out_name, new, caption)
    return None


async def do_tldr(kind, value):
    import brain
    if kind == "url":
        try:
            title, text = await tldr.fetch_page(value)
        except Exception as e:
            return f"🔗 I couldn't open that link ({e}). Some sites block bots or need a login; paste the text instead."
        if len(text) < 200:
            return "🔗 That page has almost no readable text (it may need a login). Paste the text instead."
        return (f"🔗 {title}\n\n" if title else "🔗 ") + await brain.summarize(text, what="web page")
    return "📝 " + await brain.summarize(value, what="text")


# ---- dispatch ------------------------------------------------------------------
async def handle(a, ctx):
    """Run one action. Returns reply text (or None when it already sent something itself)."""
    intent = a.get("intent")
    if intent == "add_item":
        return await add_item(a, ctx)
    if intent == "done_ids":
        return await by_ids(a["ids"], "done", ctx.now)
    if intent == "delete_ids":
        return await by_ids(a["ids"], "delete", ctx.now)
    if intent == "complete":
        return await complete(a, ctx)
    if intent == "delete":
        return await delete(a, ctx)
    if intent == "list":
        return await show_list(a.get("scope"), ctx.now)
    if intent == "remember":
        text = (a.get("text") or "").strip()
        if not text:
            return None
        kind = "instruction" if a.get("kind") == "instruction" else "fact"
        await memory.add(text, kind)
        return "📌 Rule saved, I'll always follow it." if kind == "instruction" else "🧠 Got it, I'll remember that."
    if intent == "recall":
        return memory.recall_text(await memory.recall(a.get("query") or ctx.text), config.TZ)
    if intent == "doc_ask":
        return await doc_ask(a, ctx)
    if intent == "doc_create":
        return await doc_create(a, ctx)
    if intent == "doc_edit":
        return await doc_edit(a, ctx)
    if intent == "marketing":
        return "📈 " + await marketing.advise(a.get("query") or ctx.text, ctx.history or [{"role": "user", "content": ctx.text}])
    if intent in ("log_meal", "log_workout", "log_weight"):
        return await health.handle(intent, a, ctx.now)
    if intent in tools.TOOLS:
        t = tools.TOOLS[intent]
        if not t.ready():
            return f"🔌 That connection isn't set up yet. {t.setup_hint}"
        if t.approval:
            payload = a
            if t.prepare:
                prepared = await t.prepare(a, ctx)
                if isinstance(prepared, str):  # nothing to approve (not found, not allowed...)
                    return prepared
                payload, preview = prepared
            else:
                preview = t.preview(a) if t.preview else f"Run {intent}"
            await approvals.ask(ctx.bot, f"tool:{intent}", payload, preview)
            return None
        return await t.run(a, ctx)
    return None


async def run_approved(kind, payload, ctx):
    """Boss tapped ✅ on an approval card."""
    if kind == "add_deadlines":
        out = []
        for d in payload.get("items", []):
            out.append(await add_item({"intent": "add_item", "kind": "deadline", "title": d["title"],
                                       "when": "", "due_date": d.get("due_date", "")}, ctx))
        return "\n\n".join(out) or "Nothing to add."
    if kind.startswith("tool:"):
        t = tools.TOOLS.get(kind[5:])
        if not t:
            return "That connection isn't loaded anymore."
        return await t.run(payload, ctx)
    return "I don't know how to do that one anymore."
