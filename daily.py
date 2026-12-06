"""Messages Vastok sends on its own: 07:00 morning, leave-home check, prayers, 22:00 evening."""
import logging
from datetime import datetime, timedelta

import brain
import config
import db
import health
import prayer
import reminders as rem
import tools

log = logging.getLogger("vastok.daily")
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _days(spec):
    return {DAY_NAMES.index(d.strip()[:3].lower()) for d in spec.split(",") if d.strip()[:3].lower() in DAY_NAMES}


async def _send(bot, text):
    await bot.send_message(config.OWNER_ID, text[:4000])


# ---- 07:00 -----------------------------------------------------------------
QUOTE_SYSTEM = """Write ONE short motivational quote for Boss's morning (max 25 words), in English.
Fresh: different from every quote in the list below. Themes rotate: discipline, learning, faith and patience,
health, building things, consistency, courage. If you are not 100% sure who said a real quote,
write your own line and sign it "— Vastok". Output only the quote line with its author."""


async def quote():
    used = await db.fetch("select content from quotes order by id desc limit 80")
    text = await brain.write(QUOTE_SYSTEM, "Already used (do not repeat):\n" + "\n".join(f"- {r['content']}" for r in used),
                             max_tokens=80, temperature=0.9)
    text = text.strip().split("\n")[0].replace('"', "").replace("“", "").replace("”", "").strip()[:300]
    if text:
        await db.execute("insert into quotes (content) values ($1)", text)
    return text


async def morning(bot):
    now = datetime.now(config.TZ)
    parts = [f"☀️ Good morning, Boss! It's {now:%A, %d %B}."]
    try:
        q = await quote()
        if q:
            parts.append(f"💭 {q}")
    except Exception:
        log.warning("quote failed", exc_info=True)
    agenda = rem.agenda(await db.open_items(), now.date(), "today")
    parts.append("📋 Today\n" + (agenda or "Nothing scheduled. A clean day to get ahead! 🚀"))
    extras = []
    if now.weekday() in _days(config.GYM_DAYS):
        extras.append("🏋️ Gym day today. Let's go!")
    if config.PRAYERS:
        extras.append(prayer.today_text(now.date(), config))
    for fn in tools.BRIEFINGS:
        try:
            line = await fn(now)
            if line:
                extras.append(line)
        except Exception:
            log.warning("briefing line from %s failed", fn.__module__, exc_info=True)
    if extras:
        parts.append("\n".join(extras))
    await _send(bot, "\n\n".join(parts))


# ---- leave-home check (uni days) -----------------------------------------------
async def leave_home(bot):
    if datetime.now(config.TZ).weekday() in _days(config.LEAVE_DAYS):
        await _send(bot, f"🎒 Leaving for uni soon, Boss? Quick check:\n{config.LEAVE_CHECKLIST}")


# ---- prayers ---------------------------------------------------------------
async def prayer_alert(bot, name):
    await _send(bot, f"{prayer.NAMES.get(name, name)} time, Boss 🤲")


def schedule_prayers(scheduler, bot, day=None):
    """Add today's prayer reminders. Called at startup and every night just after midnight."""
    day = day or datetime.now(config.TZ).date()
    times = prayer.times_for(day, config.LATITUDE, config.LONGITUDE, config.TZ,
                             config.ISHA_ANGLE, config.MAGHRIB_OFFSET, config.ISHA_OFFSET)
    now = datetime.now(config.TZ)
    for name in config.PRAYERS:
        at = times.get(name)
        if at and at > now:
            scheduler.add_job(prayer_alert, "date", run_date=at, args=[bot, name],
                              id=f"prayer-{name}-{day}", replace_existing=True, misfire_grace_time=600)


# ---- 22:00 -----------------------------------------------------------------
OVERVIEW_SYSTEM = """From Boss's messages today, write "what you did today": 2-4 short bullets (•) of real things he did,
worked on or decided. Only facts from the messages, nothing invented. If there's almost nothing, write one friendly line.
Plain text, his main language from the messages, a fitting emoji or two."""


async def evening(bot):
    now = datetime.now(config.TZ)
    start = datetime.combine(now.date(), datetime.min.time(), tzinfo=config.TZ)
    done = await db.done_between(start, start + timedelta(days=1))
    items = await db.open_items()
    parts = [f"🌙 Evening report, Boss · {now:%A %d %B}"]
    parts.append(("✅ Done today (" + str(len(done)) + ")\n" + "\n".join(f"• {d['title']}" for d in done))
                 if done else "✅ Nothing ticked off today.")
    left = [i for i in items if i["due_date"] and i["due_date"] <= now.date()]
    if left:
        parts.append("⏳ Still open from today\n" + "\n".join(rem.line(i, now.date()) for i in left[:10]))
    try:
        msgs = await db.fetch("select content from messages where role = 'user' and created_at >= $1 order by id", start)
        if msgs:
            text = "\n".join(f"- {m['content'][:300]}" for m in msgs)[-6000:]
            parts.append("📝 Your day\n" + await brain.write(OVERVIEW_SYSTEM, text, max_tokens=250, temperature=0.4))
    except Exception:
        log.warning("evening overview failed", exc_info=True)
    try:
        parts.append(await health.day_text(now.date()))
        if now.weekday() == 6:  # Sunday: the week in health
            parts.append(await health.week_text(now))
    except Exception:
        log.warning("health summary failed", exc_info=True)
    for fn in tools.EVENINGS:
        try:
            line = await fn(now)
            if line:
                parts.append(line)
        except Exception:
            log.warning("evening line from %s failed", fn.__module__, exc_info=True)
    tomorrow = now.date() + timedelta(days=1)
    plan = [i for i in items if i["due_date"] == tomorrow]
    parts.append("➡️ Tomorrow\n" + ("\n".join(rem.line(i, now.date()) for i in plan) if plan else "Nothing scheduled yet. Want to plan something?"))
    if tomorrow.weekday() in _days(config.LEAVE_DAYS):
        parts.append("🎓 Uni tomorrow at 9:00. Sleep well, Boss 😴")
    await _send(bot, "\n\n".join(parts))


def setup(scheduler, bot):
    mt, et, lt = config.MORNING_TIME, config.EVENING_TIME, config.LEAVE_TIME
    common = {"misfire_grace_time": 1800, "coalesce": True, "replace_existing": True}
    scheduler.add_job(morning, "cron", hour=mt.hour, minute=mt.minute, args=[bot], id="morning", **common)
    scheduler.add_job(evening, "cron", hour=et.hour, minute=et.minute, args=[bot], id="evening", **common)
    scheduler.add_job(leave_home, "cron", hour=lt.hour, minute=lt.minute, args=[bot], id="leave", **common)
    if config.PRAYERS:
        scheduler.add_job(lambda: schedule_prayers(scheduler, bot), "cron", hour=0, minute=5, id="prayers", **common)
        schedule_prayers(scheduler, bot)
