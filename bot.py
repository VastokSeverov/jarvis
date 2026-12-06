"""Vastok: Boss's personal AI agent on Telegram. Start:  .venv/bin/python bot.py"""
import asyncio
import contextlib
import logging
import logging.handlers
import os
import threading
import time as _time
from datetime import datetime, time, timedelta

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, ErrorEvent, Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import actions
import brain
import config
import daily
import db
import docs
import fastpath
import health
import llm
import memory
import prayer
import reminders as rem
import tldr
import tools
from actions import Ctx

log = logging.getLogger("vastok")
router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)  # everyone else is ignored
router.callback_query.filter(F.from_user.id == config.OWNER_ID)
STARTED = datetime.now(config.TZ)
PRIVATE_MARK = "🔒"


@contextlib.asynccontextmanager
async def typing(bot, action="typing"):
    """Keep 'typing…' visible for long jobs (Telegram hides it after 5 seconds)."""
    async def loop():
        while True:
            with contextlib.suppress(Exception):
                await bot.send_chat_action(config.OWNER_ID, action)
            await asyncio.sleep(4)
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()


async def context(now, text):
    items = rem.agenda(await db.open_items(), now.date(), "all")[:2500]
    recent_docs = await docs.recent(8)
    return {
        "items": items,
        "instructions": await memory.instructions(),
        "facts": await memory.facts(25),
        "related": await memory.related(text),
        "health": await health.context_line(now),
        "documents": "\n".join(f"- {d['name']} ({d['origin']}, {d['created_at'].astimezone(config.TZ):%d %b})" for d in recent_docs),
    }


async def reply(m, text):
    for i in range(0, len(text), 4000):  # Telegram's limit is 4096 characters per message
        await m.answer(text[i:i + 4000])


# ---- commands ----------------------------------------------------------------
@router.message(Command("start", "help"))
async def cmd_start(m: Message):
    await m.answer(
        "🤖 Vastok online, Boss! Just talk to me normally (Uzbek, Russian or English):\n\n"
        "📅 'java coursework due next Thursday' · 'gym every Saturday at 10' · 'done 3'\n"
        "🧠 'remember: my exam room is 204' · 'rule: always answer short' · /recall exam\n"
        "📄 send a PDF/Word/Excel, then ask about it or say 'edit it: fix grammar'\n"
        "📄 'make me a Word doc about…' · 'make an Excel budget for…'\n"
        "📈 'how should I structure a leads campaign for a clinic?' · send an Ads Manager CSV\n"
        "🍽 'ate 3 eggs and bread' · 'did 50 push-ups' · 'weight 73.4'\n"
        "🔗 send a link or a long text for a TL;DR\n"
        "🔒 start a message with 🔒 to keep it on the Mac (local AI only)\n\n"
        "Commands: /today /week /tasks /memory /recall /docs /health /prayer /status"
        + "".join(f" {cmd}" for mod, cmd in (("gmail", "/inbox"), ("outlook", "/uni"), ("telegram_user", "/replies /tgchats"),
                                              ("meta_ads", "/ads"), ("miro", "/miro"), ("gcalendar", "/calendar"),
                                              ("gsheets", "/sheets"), ("notion", "/notion"), ("github", "/github")) if mod in tools.LOADED)
    )


@router.message(Command("today"))
async def cmd_today(m: Message):
    await reply(m, await actions.show_list("today", datetime.now(config.TZ)))


@router.message(Command("week"))
async def cmd_week(m: Message):
    await reply(m, await actions.show_list("week", datetime.now(config.TZ)))


@router.message(Command("tasks"))
async def cmd_tasks(m: Message):
    await reply(m, await actions.show_list("all", datetime.now(config.TZ)))


@router.message(Command("memory"))
async def cmd_memory(m: Message):
    notes = await memory.all_notes()
    if not notes:
        return await m.answer("🧠 Nothing saved yet. Tell me things and I'll remember them.")
    rules = [f"#{n['id']} {n['content']}" for n in notes if n["kind"] == "instruction"]
    facts = [f"#{n['id']} {n['content']}" for n in notes if n["kind"] != "instruction"]
    text = ""
    if rules:
        text += "📌 Your rules\n" + "\n".join(rules) + "\n\n"
    if facts:
        text += "🧠 What I know\n" + "\n".join(facts) + "\n\n"
    await reply(m, text + "To remove one: /forget <number>")


@router.message(Command("forget"))
async def cmd_forget(m: Message):
    arg = (m.text or "").partition(" ")[2].strip().lstrip("#")
    if not arg.isdigit():
        return await m.answer("Send it like: /forget 12  (numbers are in /memory)")
    gone = await memory.forget(int(arg))
    await m.answer(f"🗑 Forgot: {gone}" if gone else "No note with that number.")


@router.message(Command("recall"))
async def cmd_recall(m: Message):
    q = (m.text or "").partition(" ")[2].strip()
    if not q:
        return await m.answer("What should I search for? Example: /recall exam room")
    await reply(m, memory.recall_text(await memory.recall(q, limit=10), config.TZ))


@router.message(Command("docs"))
async def cmd_docs(m: Message):
    rows = await docs.recent(15)
    if not rows:
        return await m.answer("📄 No documents yet. Send me a PDF, Word, Excel or text file.")
    icons = {"received": "📥", "created": "🆕", "edited": "✏️"}
    await m.answer("📄 Your documents (newest first)\n" + "\n".join(
        f"{icons.get(d['origin'], '📄')} {d['name']} · {d['created_at'].astimezone(config.TZ):%d %b}" for d in rows))


@router.message(Command("health"))
async def cmd_health(m: Message):
    now = datetime.now(config.TZ)
    await m.answer(await health.day_text(now.date()) + "\n\n" + await health.week_text(now))


@router.message(Command("prayer"))
async def cmd_prayer(m: Message):
    today = datetime.now(config.TZ).date()
    await m.answer(f"🕌 Today: {prayer.today_text(today, config)}\n"
                   f"Tomorrow: {prayer.today_text(today + timedelta(days=1), config)}\n\n"
                   "If these differ from your usual app, tell me by how many minutes (MAGHRIB_OFFSET / ISHA_OFFSET in .env).")


@router.message(Command("tldr"))
async def cmd_tldr(m: Message):
    arg = (m.text or "").partition(" ")[2].strip()
    src = m.reply_to_message
    target = arg or ((src.text or src.caption or "") if src else "")
    if not target:
        return await m.answer("Send /tldr with a link, or reply /tldr to a long message.")
    async with typing(m.bot):
        url = tldr.find_url(target)
        await reply(m, await actions.do_tldr("url", url) if url else await actions.do_tldr("text", target))


@router.message(Command("status"))
async def cmd_status(m: Message):
    t0 = _time.monotonic()
    try:
        await db.fetchval("select 1")
        db_ok = f"✅ {(_time.monotonic() - t0) * 1000:.0f} ms"
    except Exception as e:
        db_ok = f"❌ {type(e).__name__}"
    up = datetime.now(config.TZ) - STARTED
    tick = rem.STATS["last_tick"]
    jobs = {j.id: j.next_run_time for j in SCHEDULER.get_jobs()} if SCHEDULER else {}
    nxt = lambda k: f"{jobs[k]:%a %H:%M}" if jobs.get(k) else "-"  # noqa: E731
    conns = [f"{'✅' if t.ready() else '⚪️'} {name}" for name, t in tools.TOOLS.items()]
    await m.answer(
        f"🩺 Vastok status\n"
        f"Up for {up.days}d {up.seconds // 3600}h {up.seconds % 3600 // 60}m\n"
        f"Database: {db_ok}\n"
        f"Reminder check: {f'{tick:%H:%M:%S}' if tick else 'not yet'}\n"
        f"AI routes: " + ", ".join(f"{k}={v}" for k, v in config.ROUTES.items()) + "\n"
        f"Last AI answer: {llm.STATS['last_ok'] or '-'}\n"
        f"Last AI error: {llm.STATS['last_error'] or 'none'}\n"
        f"Next: morning {nxt('morning')} · evening {nxt('evening')}\n"
        f"Connections: {', '.join(conns) or 'none'}"
        + (f"\n⚠️ Failed to load: {'; '.join(tools.FAILED)}" if tools.FAILED else "")
    )


# ---- buttons ---------------------------------------------------------------------
@router.callback_query(F.data.startswith("snz:"))
async def on_snooze(c: CallbackQuery):
    _, rid, how = c.data.split(":")
    r = await db.get_reminder(int(rid))
    item = await db.get_item(r["item_id"]) if r else None
    if not item or item["done"]:
        return await c.answer("That item is gone or already done.")
    now = datetime.now(config.TZ)
    if how == "tom":
        at = datetime.combine(now.date() + timedelta(days=1), time(config.REMIND_HOUR, 0), tzinfo=config.TZ)
    else:
        at = now + timedelta(minutes=int(how))
    await db.add_reminders(item["id"], [(at, r["days_before"])])
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer(f"⏰ Snoozed: {item['title']}, I'll ping you {at:%a %H:%M}.")
    await c.answer()


@router.callback_query(F.data.startswith("done:"))
async def on_done(c: CallbackQuery):
    item = await db.get_item(int(c.data.split(":")[1]))
    if not item or item["done"]:
        return await c.answer("Already done.")
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer(await actions.finish(item, datetime.now(config.TZ)))
    await c.answer()


@router.callback_query(F.data.startswith(("ok:", "no:")))
async def on_approval(c: CallbackQuery):
    verb, pid = c.data.split(":")
    taken = await db.take_pending(int(pid), "done" if verb == "ok" else "rejected")
    await c.message.edit_reply_markup(reply_markup=None)
    if not taken:
        return await c.answer("This card was already used or has expired.", show_alert=True)
    if verb == "no":
        await c.answer("Cancelled")
        return await c.message.answer("❌ Cancelled. Nothing was done.")
    await c.answer("On it!")
    async with typing(c.bot):
        out = await actions.run_approved(*taken, Ctx(bot=c.bot, now=datetime.now(config.TZ)))
    if out:
        await c.message.answer(out[:4000])


# ---- files -----------------------------------------------------------------------
@router.message(F.document)
async def on_document(m: Message):
    doc = m.document
    name = doc.file_name or "file"
    if not name.lower().endswith(docs.READABLE):
        return await m.answer("I can read PDF, Word (.docx), Excel (.xlsx), CSV and text files. "
                              "Old .doc files: save them as .docx first.")
    if doc.file_size and doc.file_size > 20_000_000:
        return await m.answer("That file is over 20 MB, which is Telegram's limit for bots.")
    async with typing(m.bot):
        data = (await m.bot.download(doc)).read()
        ctx = Ctx(bot=m.bot, now=datetime.now(config.TZ))
        out = await actions.receive_document(ctx, name, doc.mime_type, data)
        if m.caption:  # "summarize this and tell me the word limit" sent with the file
            out += "\n\n" + await actions.doc_ask({"query": m.caption}, ctx)
    await db.add_message("user", f"[sent file: {name}] {m.caption or ''}".strip())
    await db.add_message("assistant", out[:2000])
    await reply(m, out)


# ---- normal messages -------------------------------------------------------------------
@router.message(F.text)
async def on_text(m: Message):
    text = m.text.strip()
    now = datetime.now(config.TZ)
    private = text.startswith(PRIVATE_MARK)
    if private:
        text = text[len(PRIVATE_MARK):].strip()
    await db.add_message("user", text)
    ctx = Ctx(bot=m.bot, now=now, text=text)

    # 1) simple messages: answered instantly by code, no AI
    quick = fastpath.match(text)
    if quick:
        out = await actions.handle(quick, ctx) or "Nothing on the list."
        await db.add_message("assistant", out)
        return await reply(m, out)

    # 2) links and long texts: TL;DR
    long = tldr.wants_tldr(text, forwarded=getattr(m, "forward_origin", None) is not None)
    if long:
        async with typing(m.bot):
            out = await actions.do_tldr(*long)
        await db.add_message("assistant", out[:2000])
        return await reply(m, out)

    # 3) everything else: ONE AI call returns both the actions and the chat reply
    async with typing(m.bot):
        info = await context(now, text)
        history = await db.recent_messages(8)
        ctx.history = history
        result = await brain.think(history, info, private=private)
        acts = result["actions"]
        ctx.single = sum(a.get("intent") == "add_item" for a in acts) == 1
        replies, want_chat = [], False
        for a in acts:
            if a.get("intent") == "chat":
                want_chat = True
                continue
            try:
                out = await actions.handle(a, ctx)
                if out:
                    replies.append(out)
            except Exception as e:
                log.exception("action failed: %s", a)
                replies.append(f"⚠️ One part failed ({a.get('intent')}): {type(e).__name__}: {str(e)[:200]}")
        if want_chat or not (replies or any(a.get("intent") != "chat" for a in acts)):
            answer = result["reply"] or await brain.chat(history, info, private=private)
            replies.insert(0, answer)
    final = "\n\n".join(r for r in replies if r)
    if final:
        await db.add_message("assistant", final[:4000])
        await reply(m, final)


# ---- errors anywhere are reported, never silent ------------------------------------------
@router.error()
async def on_error(event: ErrorEvent):
    log.error("handler failed", exc_info=event.exception)
    u = event.update
    target = u.message or (u.callback_query.message if u.callback_query else None)
    if target:
        e = event.exception
        hint = " (the AI took too long)" if isinstance(e, asyncio.TimeoutError) else ""
        with contextlib.suppress(Exception):
            await target.answer(f"⚠️ Something broke{hint}: {type(e).__name__}: {str(e)[:300]}\nCheck /status.")


# ---- stability -------------------------------------------------------------------
SCHEDULER = None
_beat = _time.monotonic()
RUN_FLAG = config.HERE / ".running"


async def heartbeat():
    global _beat
    while True:
        _beat = _time.monotonic()
        await asyncio.sleep(15)


def watchdog():
    """If the bot freezes for 5 minutes, exit so launchd starts a fresh copy."""
    while True:
        _time.sleep(30)
        if _time.monotonic() - _beat > 300:
            log.critical("Vastok froze for 5 minutes, restarting")
            os._exit(3)


def setup_logging():
    config.LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file = logging.handlers.RotatingFileHandler(config.LOG_DIR / "vastok.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[file, console])
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def main():
    global SCHEDULER
    setup_logging()
    crashed = RUN_FLAG.exists()
    RUN_FLAG.write_text(str(os.getpid()))
    await db.init(config.DATABASE_URL)
    tools.load()
    bot = Bot(config.BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    for r in tools.ROUTERS:
        dp.include_router(r)

    SCHEDULER = AsyncIOScheduler(timezone=config.TZ)
    SCHEDULER.add_job(rem.tick, "interval", minutes=1, args=[bot], max_instances=1, coalesce=True, id="tick")
    daily.setup(SCHEDULER, bot)
    SCHEDULER.start()
    for fn in tools.STARTUPS:  # connections that need to log in or poll (Telegram, Outlook...)
        try:
            await fn(bot, SCHEDULER)
        except Exception as e:
            tools.FAILED.append(f"{fn.__module__} start: {type(e).__name__}: {e}")
            log.exception("connection startup failed: %s", fn.__module__)
    asyncio.create_task(heartbeat())
    threading.Thread(target=watchdog, daemon=True).start()

    log.info("Vastok is running (routes: %s; connections: %s)", config.ROUTES, ", ".join(tools.LOADED) or "none")
    with contextlib.suppress(Exception):
        await bot.send_message(config.OWNER_ID, "🟢 Vastok is back online after a problem. Everything's running again."
                               if crashed else "🟢 Vastok online, Boss.")
    try:
        await dp.start_polling(bot)
    finally:
        RUN_FLAG.unlink(missing_ok=True)  # clean shutdown: no "after a problem" next time
        SCHEDULER.shutdown(wait=False)


if __name__ == "__main__":
    asyncio.run(main())
