"""Deterministic date/time understanding for English, Russian and Uzbek.

The AI model is good at language but bad at calendar maths, so the model only
tells us *which words* describe the date ("next Thursday", "4 декабря",
"ertaga soat 11da") and this module turns them into exact dates.
Everything here is pure Python (no database, no AI) so it is easy to test.
"""
import calendar
import re
from datetime import date, time, timedelta

# ---- vocabulary ----------------------------------------------------------
# weekday index: Monday=0 ... Sunday=6. Patterns are matched as word *starts*,
# so Russian/Uzbek endings ("пятницу", "jumada", "dushanbaga") still match.
WEEKDAYS = [
    (0, r"mon(day)?|понедельн\w*|dushanba\w*"),
    (1, r"tue(s|sday)?|вторник\w*|seshanba\w*"),
    (2, r"wed(nesday)?|сред[аыуе]|chorshanba\w*"),
    (3, r"thu(r|rs|rsday)?|четверг\w*|payshanba\w*"),
    (4, r"fri(day)?|пятниц\w*|juma\w*"),
    (5, r"sat(urday)?|суббот\w*|shanba\w*"),
    (6, r"sun(day)?|воскресень\w*|yakshanba\w*"),
]
WEEKDAY_RE = [(i, re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I)) for i, p in WEEKDAYS]

MONTHS = [
    (1, r"jan(uary)?|январ\w*|yanvar\w*"),
    (2, r"feb(ruary)?|феврал\w*|fevral\w*"),
    (3, r"mar(ch)?|март\w*|mart\w*"),
    (4, r"apr(il)?|апрел\w*|aprel\w*"),
    (5, r"may\w*|ма[йяе]\w*"),
    (6, r"june?|июн\w*|iyun\w*"),
    (7, r"july?|июл\w*|iyul\w*"),
    (8, r"aug(ust)?|август\w*|avgust\w*"),
    (9, r"sep(t|tember)?|сентябр\w*|sent?y?abr\w*"),
    (10, r"oct(ober)?|октябр\w*|okty?abr\w*"),
    (11, r"nov(ember)?|ноябр\w*|noyabr\w*"),
    (12, r"dec(ember)?|декабр\w*|dekabr\w*"),
]
MONTH_ALT = "|".join(f"(?P<m{n}>{p})" for n, p in MONTHS)

# "4 December", "4-dekabr", "4th of Dec", "4 декабря"
DAY_MONTH = re.compile(rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:\s*-\s*|\s+)(?:of\s+)?(?:{MONTH_ALT})(?!\w)(?:\s+(?P<year>\d{{4}}))?", re.I)
# "Dec 4", "December 4th", "dekabr 4"
MONTH_DAY = re.compile(rf"\b(?:{MONTH_ALT})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>\d{{4}}))?", re.I)
ISO = re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})\b")
# day-first numeric dates, as used in Uzbekistan: 04.12, 4/12/2026
NUMERIC = re.compile(r"\b(?P<day>\d{1,2})[./](?P<month>\d{1,2})(?:[./](?P<year>\d{2,4}))?\b")

IN_DAYS = re.compile(r"\b(?:in|через)\s+(?P<n>\d+)\s*(?P<unit>days?|дн\w*|день|weeks?|недел\w*)|\b(?P<n2>\d+)\s*(?P<unit2>kun|hafta)\w*\s+(?:dan|keyin|dan keyin)", re.I)

TODAY = re.compile(r"\b(today|tonight|this (morning|evening|afternoon)|сегодня|bugun\w*)\b", re.I)
TOMORROW = re.compile(r"\b(tomorrow|tmrw|tmr|завтра|ertaga\w*)\b", re.I)
AFTER_TOMORROW = re.compile(r"\b(day after tomorrow|послезавтра|indin\w*|ertadan keyin)\b", re.I)
NEXT_WEEK = re.compile(r"\b(next week|in a week|на следующей неделе|через неделю|keyingi hafta\w*|bir haftadan keyin)(?!\w)", re.I)

# times
HHMM = re.compile(r"\b(?P<h>[01]?\d|2[0-3])[:](?P<m>[0-5]\d)\b")
AMPM = re.compile(r"\b(?P<h>1[0-2]|0?[1-9])(?::(?P<m>[0-5]\d))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)(?!\w)", re.I)
AT_HOUR = re.compile(r"\b(?:at|в|во|soat)\s+(?P<h>[01]?\d|2[0-3])(?![\d:.])", re.I)
EVENING = re.compile(r"\b(evening|tonight|night|вечер\w*|kechqurun|kechasi)\b", re.I)


def _safe_date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _month_from(match):
    for n, _ in MONTHS:
        if match.group(f"m{n}"):
            return n
    return None


def _with_year(month, day, year, today):
    """A date without a year means the next time that month/day comes round."""
    if year:
        y = int(year)
        if y < 100:
            y += 2000
        return _safe_date(y, month, day)
    d = _safe_date(today.year, month, day)
    if d and d < today:
        d = _safe_date(today.year + 1, month, day)
    return d


def resolve_date(text, today, allow_today=False):
    """Turn date words into a date, or None if there are no date words.

    allow_today: for a bare weekday ("Thursday"), may it mean today?
    False suits deadlines ("due Thursday" said on a Thursday = next week);
    True suits repeats ("every Thursday" said on a Thursday starts today).
    """
    if not text:
        return None
    t = text.strip()

    m = ISO.search(t)
    if m:
        return _safe_date(int(m["year"]), int(m["month"]), int(m["day"]))

    for pattern in (DAY_MONTH, MONTH_DAY):
        m = pattern.search(t)
        if m:
            month = _month_from(m)
            if month:
                return _with_year(month, int(m["day"]), m["year"], today)

    m = NUMERIC.search(t)
    if m and not HHMM.search(m.group(0)):
        d = _with_year(int(m["month"]), int(m["day"]), m["year"], today) if 1 <= int(m["month"]) <= 12 else None
        if d:
            return d

    if AFTER_TOMORROW.search(t):  # check before "tomorrow" because it contains it
        return today + timedelta(days=2)
    if TOMORROW.search(t):
        return today + timedelta(days=1)
    if TODAY.search(t):
        return today

    m = IN_DAYS.search(t)
    if m:
        n = int(m["n"] or m["n2"])
        unit = (m["unit"] or m["unit2"]).lower()
        weeks = unit.startswith(("week", "недел", "hafta"))
        return today + timedelta(days=n * 7 if weeks else n)

    for idx, pattern in WEEKDAY_RE:
        if pattern.search(t):
            ahead = (idx - today.weekday()) % 7
            if ahead == 0 and not allow_today:
                ahead = 7
            return today + timedelta(days=ahead)

    if NEXT_WEEK.search(t):
        return today + timedelta(days=7)
    return None


def resolve_time(text):
    """Turn time words into a time, or None. '15:30', '3pm', 'at 11', 'в 9', 'soat 7'."""
    if not text:
        return None
    m = AMPM.search(text)
    if m:
        h = int(m["h"]) % 12
        if m["ap"].lower().startswith("p"):
            h += 12
        return time(h, int(m["m"] or 0))
    m = HHMM.search(text)
    if m:
        return time(int(m["h"]), int(m["m"]))
    m = AT_HOUR.search(text)
    if m:
        h = int(m["h"])
        if h < 12 and EVENING.search(text):  # "at 7 in the evening"
            h += 12
        return time(h, 0)
    return None


# ---- repeats ---------------------------------------------------------------
REPEATS = ("daily", "weekly", "monthly", "yearly")


def step(d, repeat):
    """One repeat period after d."""
    if repeat == "daily":
        return d + timedelta(days=1)
    if repeat == "weekly":
        return d + timedelta(days=7)
    if repeat == "monthly":
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))
    if repeat == "yearly":
        try:
            return d.replace(year=d.year + 1)
        except ValueError:  # Feb 29
            return date(d.year + 1, 2, 28)
    raise ValueError(f"unknown repeat {repeat!r}")


def roll_forward(d, repeat, today):
    """Move a repeating date forward until it is today or later."""
    while d < today:
        d = step(d, repeat)
    return d


def after_done(d, repeat, today):
    """Next due date once this occurrence is finished (early or late)."""
    return roll_forward(step(d, repeat), repeat, today)
