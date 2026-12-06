import logging
from datetime import date, datetime, time, timedelta

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config
import dates
import db

log = logging.getLogger("vastok.reminders")
STATS = {"last_tick": None}
ICONS = {"birthday": "🎂", "deadline": "⏰", "event": "📅", "task": "✅"}


def next_occurrence(d, today):
    """Next date >= today with the same month/day (for birthdays, anniversaries)."""
    year = today.year
    while True:
        try:
            candidate = d.replace(year=year)
        except ValueError:  # Feb 29
            candidate = date(year, 2, 28)
        if candidate >= today:
            return candidate
        year += 1


def build(due_date, due_time, offsets, now):
    """Return [(datetime, days_before)] for reminders that are still in the future."""
    rows = []
    for d in sorted(set(offsets), reverse=True):
        t = due_time if (d == 0 and due_time) else time(config.REMIND_HOUR, 0)
        at = datetime.combine(due_date - timedelta(days=d), t, tzinfo=config.TZ)
        if at > now:
            rows.append((at, d))
    return rows


def when_text(due_date, due_time, today):
    if due_date is None:
        return "no date"
    delta = (due_date - today).days
    if delta == 0:
        base = "today"
    elif delta == 1:
        base = "tomorrow"
    elif delta < 0:
        base = f"overdue ({due_date:%d %b})"
    else:
        base = f"{due_date:%a %d %b}"
    return base + (f", {due_time:%H:%M}" if due_time else "")


REPEAT_TEXT = {"daily": "every day", "weekly": "every week", "monthly": "every month", "yearly": "every year"}


def line(item, today):
    icon = ICONS.get(item["kind"], "•")
    out = f"#{item['id']} {icon} {item['title']} — {when_text(item['due_date'], item['due_time'], today)}"
    if item.get("repeat") in REPEAT_TEXT and item["kind"] != "birthday":
        out += " 🔁"
    return out


def agenda(items, today, scope="week"):
    order = ["⚠️ Overdue", "📍 Today", "➡️ Tomorrow", "🗓 This week", "🔭 Later", "📝 No date"]
    groups = {k: [] for k in order}
    for it in items:
        d = it["due_date"]
        if d is None:
            key = "📝 No date"
        elif d < today:
            key = "⚠️ Overdue"
        elif d == today:
            key = "📍 Today"
        elif d == today + timedelta(days=1):
            key = "➡️ Tomorrow"
        elif d <= today + timedelta(days=7):
            key = "🗓 This week"
        else:
            key = "🔭 Later"
        groups[key].append(it)
    keep = {
        "today": {"⚠️ Overdue", "📍 Today"},
        "week": {"⚠️ Overdue", "📍 Today", "➡️ Tomorrow", "🗓 This week", "📝 No date"},
        "all": set(order),
    }[scope]
    blocks = []
    for key in order:
        if key in keep and groups[key]:
            blocks.append(key + "\n" + "\n".join(line(i, today) for i in groups[key]))
    return "\n\n".join(blocks)


def reminder_text(r, today):
    # worked out from the real due date, so a snoozed reminder still says the right day
    d = (r["due_date"] - today).days
    when = "today" if d == 0 else "tomorrow" if d == 1 else f"in {d} days" if d > 1 else "overdue"
    icon = ICONS.get(r["kind"], "🔔")
    at = f" at {r['due_time']:%H:%M}" if r["due_time"] else ""
    if r["kind"] == "birthday":
        return f"{icon} {r['title']} — {when}{at}"
    return f"{icon} Reminder: {r['title']} — due {when}{at}"


async def reschedule(item, new_date, now):
    """Move an item to a new date and rebuild its reminders. Returns the new reminder rows."""
    await db.update_due(item["id"], new_date)
    await db.clear_reminders(item["id"])
    rows = build(new_date, item["due_time"], list(item["offsets"]), now)
    await db.add_reminders(item["id"], rows)
    return rows


async def roll_repeating(now):
    """Repeating items whose date has passed move to their next occurrence."""
    for it in await db.past_repeating(now.date()):
        if it["repeat"] in dates.REPEATS:
            await reschedule(it, dates.roll_forward(it["due_date"], it["repeat"], now.date()), now)


def buttons(r):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⏰ +1h", callback_data=f"snz:{r['id']}:60"),
        InlineKeyboardButton(text="⏰ Tomorrow", callback_data=f"snz:{r['id']}:tom"),
        InlineKeyboardButton(text="✅ Done", callback_data=f"done:{r['item_id']}"),
    ]])


async def tick(bot):
    """Runs every minute: sends due reminders. Also keeps the free database awake."""
    try:
        now = datetime.now(config.TZ)
        STATS["last_tick"] = now
        await roll_repeating(now)
        for r in await db.due_reminders(now):
            await bot.send_message(config.OWNER_ID, reminder_text(r, now.date()), reply_markup=buttons(r))
            await db.mark_sent(r["id"])
    except Exception:
        log.exception("reminder tick failed")
