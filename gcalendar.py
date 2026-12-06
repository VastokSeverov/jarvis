"""Google Calendar: your events in the briefings, a ping with the join link before online
meetings (Zoom / Google Meet / Teams), and adding events, only after you tap ✅."""
import asyncio
import logging
import os
import re
from datetime import date, datetime, time, timedelta

from aiogram import F, Router
from aiogram.filters import Command

import config
import dates
import db
from tools import _google, add_router, briefing, evening, on_start, tool

log = logging.getLogger("vastok.calendar")
CAL_ID = os.getenv("CALENDAR_ID", "primary")
ALERT_MINUTES = int(os.getenv("MEETING_ALERT_MINUTES", "10"))
LINK = re.compile(r"https?://[^\s<>\"']*(zoom\.us/[jw]/|meet\.google\.com/|teams\.microsoft\.com/l/meetup|teams\.live\.com/meet)[^\s<>\"']*", re.I)


def ready():
    return _google.has(_google.CALENDAR)


# ---- pure helpers (tested) -----------------------------------------------------------------
def join_link(ev):
    """The video-call link of an event, from Meet data, location or description."""
    if ev.get("hangoutLink"):
        return ev["hangoutLink"]
    for ep in (ev.get("conferenceData") or {}).get("entryPoints", []):
        if ep.get("entryPointType") == "video" and ep.get("uri"):
            return ep["uri"]
    for field in ("location", "description"):
        m = LINK.search(ev.get(field) or "")
        if m:
            return m.group(0).rstrip(".,)")
    return None


def start_of(ev, tz):
    s = ev.get("start", {})
    if "dateTime" in s:
        return datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")).astimezone(tz), False
    return datetime.combine(date.fromisoformat(s["date"]), time(0), tzinfo=tz), True


def event_line(ev, tz):
    start, all_day = start_of(ev, tz)
    link = join_link(ev)
    icon = "🎥" if link else "📅"
    when = "all day" if all_day else f"{start:%H:%M}"
    return f"{icon} {when} {ev.get('summary') or '(no title)'}" + (f"\n   {link}" if link else "")


def event_body(title, day, at=None, minutes=60, tz_name="Asia/Tashkent"):
    if at is None:
        return {"summary": title, "start": {"date": day.isoformat()}, "end": {"date": (day + timedelta(days=1)).isoformat()}}
    start = datetime.combine(day, at)
    end = start + timedelta(minutes=minutes)
    return {"summary": title, "start": {"dateTime": start.isoformat(), "timeZone": tz_name},
            "end": {"dateTime": end.isoformat(), "timeZone": tz_name}}


# ---- API -----------------------------------------------------------------------------------------
def _list_sync(start, end):
    svc = _google.service("calendar", "v3", _google.CALENDAR)
    res = svc.events().list(calendarId=CAL_ID, timeMin=start.isoformat(), timeMax=end.isoformat(),
                            singleEvents=True, orderBy="startTime", maxResults=50).execute()
    return [e for e in res.get("items", []) if e.get("status") != "cancelled"]


async def events(start, end):
    return await asyncio.to_thread(_list_sync, start, end)


async def day_events(day):
    start = datetime.combine(day, time(0), tzinfo=config.TZ)
    return await events(start, start + timedelta(days=1))


def _insert_sync(body):
    svc = _google.service("calendar", "v3", _google.CALENDAR)
    return svc.events().insert(calendarId=CAL_ID, body=body).execute()


# ---- Vastok actions ----------------------------------------------------------------------------
SETUP = "Run google_login.py to add Calendar (SETUP-v7.md, Part A)."


@tool("calendar", "show Google Calendar events. scope = today|week. For 'what's on my calendar?', 'any meetings tomorrow?', 'my zoom calls'",
      ready=ready, setup_hint=SETUP)
async def calendar_tool(action, ctx):
    today = ctx.now.date()
    days = 7 if action.get("scope") in ("week", "all") else (2 if "tomorrow" in (ctx.text or "").lower() else 1)
    start = datetime.combine(today, time(0), tzinfo=config.TZ)
    evs = await events(start, start + timedelta(days=days))
    if not evs:
        return "📅 Nothing on your calendar " + ("this week." if days == 7 else "today.")
    out, current = [], None
    for ev in evs:
        d = start_of(ev, config.TZ)[0].date()
        if d != current:
            current = d
            out.append(f"\n{'Today' if d == today else 'Tomorrow' if d == today + timedelta(days=1) else f'{d:%a %d %b}'}")
        out.append(event_line(ev, config.TZ))
    return "📅 Calendar" + "\n".join(out)


async def _prepare_add(action, ctx):
    title = (action.get("title") or "").strip()
    if not title:
        return "What should the event be called?"
    when = action.get("when") or ""
    day = dates.resolve_date(when, ctx.now.date(), allow_today=True) or dates.resolve_date(ctx.text, ctx.now.date(), allow_today=True)
    if not day:
        return "Which day should I put it on, Boss?"
    at = dates.resolve_time(when) or dates.resolve_time(ctx.text)
    try:
        minutes = int(float(action.get("minutes") or 60))
    except (TypeError, ValueError):
        minutes = 60
    body = event_body(title, day, at, max(5, min(minutes, 24 * 60)), str(config.TZ))
    span = f"{at:%H:%M}–{(datetime.combine(day, at) + timedelta(minutes=minutes)):%H:%M}" if at else "all day"
    return body, f"📅 Add to your Google Calendar:\n{title}\n{day:%a %d %b %Y} · {span}"


@tool("calendar_add", "add an event to Google Calendar. title, when (Boss's date/time words), minutes (duration, default 60). "
      "For 'put it in my calendar', 'add a meeting with X on Friday at 3'", approval=True, ready=ready, setup_hint=SETUP,
      prepare=_prepare_add)
async def calendar_add(body, ctx):
    ev = await asyncio.to_thread(_insert_sync, body)
    return f"📅 Added to your calendar: {body['summary']}\n{ev.get('htmlLink', '')}"


@briefing
async def today_line(now):
    if not ready():
        return None
    evs = await day_events(now.date())
    return ("📅 Calendar today\n" + "\n".join(event_line(e, config.TZ) for e in evs)) if evs else None


@evening
async def tomorrow_line(now):
    if not ready():
        return None
    evs = await day_events(now.date() + timedelta(days=1))
    return ("📅 Calendar tomorrow\n" + "\n".join(event_line(e, config.TZ) for e in evs)) if evs else None


async def meeting_alerts(bot):
    """Every 5 minutes: online meetings starting soon -> one ping with the join link."""
    now = datetime.now(config.TZ)
    for ev in await events(now, now + timedelta(minutes=ALERT_MINUTES + 5)):
        link = join_link(ev)
        start, all_day = start_of(ev, config.TZ)
        if all_day or not link or start < now:
            continue
        key = f"{ev.get('id')}:{start.isoformat()}"
        fresh = await db.fetchval("insert into scouted (source, ref) values ('meeting', $1) on conflict do nothing returning 1", key)
        if fresh:
            mins = max(1, int((start - now).total_seconds() // 60))
            await bot.send_message(config.OWNER_ID, f"🎥 {ev.get('summary') or 'Meeting'} in {mins} min ({start:%H:%M})\n{link}")


@on_start
async def start(bot, scheduler):
    if ready():
        scheduler.add_job(meeting_alerts, "interval", minutes=5, args=[bot], id="meeting-alerts",
                          max_instances=1, coalesce=True, replace_existing=True)


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("calendar"))
async def cmd_calendar(m):
    from actions import Ctx
    try:
        await m.answer(await calendar_tool({"scope": "week"}, Ctx(bot=m.bot, now=datetime.now(config.TZ))))
    except _google.NotConnected as e:
        await m.answer(f"📅 {e}")


add_router(router)
