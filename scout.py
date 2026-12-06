"""Deadline scout: looks at incoming uni messages/emails and proposes deadlines on an approval card.

1. A cheap keyword check (no AI) skips ordinary chat.
2. Messages that pass go to the LOCAL model only (your chats and emails never leave the Mac).
3. Found deadlines are checked against your list (no duplicates) and shown on an ✅ Add / ❌ Skip card.
Each message is checked once (the 'scouted' table remembers it).
"""
import logging
import re
import time
from datetime import date

import approvals
import config
import dates
import db
import llm

log = logging.getLogger("vastok.scout")

KEYWORDS = re.compile(
    r"deadline|due\b|submi(t|ssion)|exam|test\b|quiz|coursework|\bcw\s?\d|assignment|assessment|presentation|"
    r"portfolio|report\b|essay|moodle|turnitin|resit|"
    r"срок|дедлайн|сда(ть|ча|ём|ем)|экзамен|зач[её]т|контрольн|презентац|курсов|задани|эссе|отч[её]т|"
    r"muddat|topshir|imtihon|nazorat|vazifa|taqdimot|insho|hisobot|oxirgi kun",
    re.I,
)
MAX_AI_CHECKS_PER_HOUR = 40
_recent = []


def worth_checking(text):
    """Cheap filter: only messages that mention deadline-ish words AND some date/time words."""
    t = text or ""
    if len(t) < 12 or not KEYWORDS.search(t):
        return False
    today = date.today()
    return bool(dates.resolve_date(t, today) or dates.resolve_time(t)
                or re.search(r"\b\d{1,2}[./-]\d{1,2}\b|\b\d{1,2}(st|nd|rd|th)\b", t, re.I)
                or re.search(r"tonight|this week|next week|end of|до конца|на этой неделе|shu hafta|bugun|ertaga|сегодня|завтра", t, re.I))


def _rate_ok():
    now = time.monotonic()
    while _recent and now - _recent[0] > 3600:
        _recent.pop(0)
    if len(_recent) >= MAX_AI_CHECKS_PER_HOUR:
        return False
    _recent.append(now)
    return True


SCHEMA = {
    "type": "object",
    "properties": {"deadlines": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "when": {"type": "string"}, "due_date": {"type": "string"}},
        "required": ["title", "when"]}}},
    "required": ["deadlines"],
}

PROMPT = """You find deadlines for Boss, a Business Information Systems student at Westminster (Tashkent).
The message below was posted on {posted} (a {weekday}) in: {source}.
List every REAL upcoming deadline, exam, test, submission or presentation it announces for students.
For each: title (short and clear, e.g. "BIS: Coursework 1 submission"), when (the exact date words from the message),
due_date (YYYY-MM-DD, counting relative words like "tomorrow" from the posting date; "" if unclear).
Ignore chit-chat, questions, jokes, past events and other people's personal plans.
Answer as JSON: {{"deadlines": [...]}}. If there are none, {{"deadlines": []}}."""


async def _seen(source, ref):
    added = await db.fetchval(
        "insert into scouted (source, ref) values ($1, $2) on conflict do nothing returning 1", source, ref
    )
    return added is None


def _already_listed(title, due, items):
    t = re.sub(r"\W+", " ", title.lower()).strip()
    for it in items:
        same_day = due is None or it["due_date"] == due
        it_t = re.sub(r"\W+", " ", it["title"].lower()).strip()
        if same_day and (t in it_t or it_t in t):
            return True
    return False


async def check(bot, text, source, ref, posted=None, link=""):
    """Look at one message/email. Sends an approval card if it announces new deadlines."""
    if not worth_checking(text) or await _seen(source, ref):
        return 0
    if not _rate_ok():
        log.warning("scout: hourly AI limit reached, skipping %s", ref)
        return 0
    posted = posted or date.today()
    out = await llm.complete(
        [{"role": "system", "content": PROMPT.format(posted=posted, weekday=f"{posted:%A}", source=source)},
         {"role": "user", "content": text[:4000]}],
        route="private", schema=SCHEMA, temperature=0.1, max_tokens=500, timeout=240,
    )
    try:
        found = [d for d in llm.loads(out).get("deadlines", []) if (d.get("title") or "").strip()]
    except Exception:
        log.warning("scout: unreadable model output for %s", ref)
        return 0
    items = await db.open_items()
    fresh, lines = [], []
    for d in found[:6]:
        due = dates.resolve_date(d.get("when", ""), posted)
        if due is None:
            try:
                due = date.fromisoformat(d.get("due_date") or "")
            except ValueError:
                due = None
        if due and due < date.today():
            continue  # already past
        if _already_listed(d["title"], due, items):
            continue
        d["due_date"] = due.isoformat() if due else ""
        fresh.append(d)
        lines.append(f"📌 {d['title']} — {due:%a %d %b %Y}" if due else f"📌 {d['title']} — {d.get('when') or 'date unclear'}")
    if not fresh:
        return 0
    snippet = re.sub(r"\s+", " ", text).strip()[:280]
    await approvals.ask(
        bot, "add_deadlines", {"items": fresh},
        f"📚 New from {source}:\n“{snippet}{'…' if len(text) > 280 else ''}”\n"
        + (f"{link}\n" if link else "") + "\n" + "\n".join(lines) + "\n\nAdd to your deadlines with reminders?",
        yes="✅ Add", no="❌ Skip",
    )
    return len(fresh)
