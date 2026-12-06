"""Gym and diet coach: logs meals, workouts and weight; daily and weekly progress."""
from datetime import datetime, timedelta

import config
import db

COACH = f"""You are also Boss's gym and nutrition coach (halal food only).
Boss: {config.HEIGHT_CM} cm, started at {config.START_WEIGHT_KG} kg, goal {config.GOAL_WEIGHT_KG} kg of mostly lean muscle (a slow, clean bulk).
Trains at the gym on {config.GYM_DAYS} and at home on other days. Daily targets (starting estimate, adjust from his weekly weight trend):
about {config.KCAL_TARGET} kcal and {config.PROTEIN_TARGET} g protein. A good pace is about 0.25-0.5 kg gain per month.
Height is fixed at his age: never promise height gain; posture work can help him stand taller.
Give practical Uzbek-friendly halal food ideas (eggs, chicken, beef, fish, cottage cheese/tvorog, yogurt, rice, plov in sensible portions, bread, beans, nuts, fruit).
Home training: push-ups, pull-ups if he has a bar, squats, lunges, dips, planks, progressive overload by reps and tempo.
Be encouraging but honest. If something sounds like pain or injury, tell him to rest and see a doctor."""


async def log(kind, content="", kcal=None, protein=None, minutes=None, kg=None):
    await db.execute(
        "insert into health_log (kind, content, kcal, protein, minutes, kg) values ($1,$2,$3,$4,$5,$6)",
        kind, content, kcal, protein, minutes, kg,
    )


def _int(v, lo=0, hi=10000):
    try:
        v = int(round(float(v)))
        return v if lo <= v <= hi else None
    except (TypeError, ValueError):
        return None


def _kg(v):
    try:
        v = float(str(v).replace(",", "."))
        return round(v, 1) if 30 <= v <= 250 else None
    except (TypeError, ValueError):
        return None


async def day_totals(day):
    start = datetime.combine(day, datetime.min.time(), tzinfo=config.TZ)
    row = await db.fetchrow(
        "select coalesce(sum(kcal), 0) kcal, coalesce(sum(protein), 0) protein, "
        "count(*) filter (where kind = 'meal') meals, count(*) filter (where kind = 'workout') workouts, "
        "coalesce(sum(minutes) filter (where kind = 'workout'), 0) minutes "
        "from health_log where at >= $1 and at < $2",
        start, start + timedelta(days=1),
    )
    return dict(row)


async def latest_weight(before=None):
    if before:
        return await db.fetchrow("select kg, at from health_log where kind = 'weight' and at < $1 order by at desc limit 1", before)
    return await db.fetchrow("select kg, at from health_log where kind = 'weight' order by at desc limit 1")


async def context_line(now):
    t = await day_totals(now.date())
    w = await latest_weight()
    weight = f"{float(w['kg'])} kg ({w['at'].astimezone(config.TZ):%d %b})" if w else f"{config.START_WEIGHT_KG} kg (start)"
    return (f"Health today: {t['kcal']}/{config.KCAL_TARGET} kcal, {t['protein']}/{config.PROTEIN_TARGET} g protein, "
            f"{t['workouts']} workout(s). Latest weight {weight}, goal {config.GOAL_WEIGHT_KG} kg.")


async def handle(intent, a, now):
    if intent == "log_meal":
        kcal, protein = _int(a.get("kcal"), 0, 5000), _int(a.get("protein"), 0, 400)
        what = (a.get("text") or a.get("title") or "meal").strip()
        await log("meal", what, kcal=kcal, protein=protein)
        t = await day_totals(now.date())
        est = f" (~{kcal} kcal, ~{protein} g protein)" if kcal else ""
        return (f"🍽 Logged: {what}{est}\nToday: {t['kcal']}/{config.KCAL_TARGET} kcal · "
                f"{t['protein']}/{config.PROTEIN_TARGET} g protein")
    if intent == "log_workout":
        what = (a.get("text") or a.get("title") or "workout").strip()
        minutes = _int(a.get("minutes"), 1, 600)
        await log("workout", what, minutes=minutes)
        return f"💪 Workout logged: {what}" + (f" ({minutes} min)" if minutes else "") + ". Nice work, Boss!"
    if intent == "log_weight":
        kg = _kg(a.get("kg") or a.get("text"))
        if kg is None:
            return "⚖️ I didn't catch the number. Send it like 'weight 73.4'."
        prev = await latest_weight()
        await log("weight", "", kg=kg)
        change = f" ({kg - float(prev['kg']):+.1f} kg since {prev['at'].astimezone(config.TZ):%d %b})" if prev else ""
        left = config.GOAL_WEIGHT_KG - kg
        goal = f"{left:.1f} kg to go to your goal 🎯" if left > 0 else "You've reached your goal weight! 🎉"
        return f"⚖️ {kg} kg logged{change}. {goal}"
    return None


async def day_text(day):
    t = await day_totals(day)
    if not (t["meals"] or t["workouts"]):
        return "🏋️ Health: nothing logged today."
    minutes = f", {t['minutes']} min" if t["minutes"] else ""
    return (f"🏋️ Health: {t['kcal']}/{config.KCAL_TARGET} kcal · {t['protein']}/{config.PROTEIN_TARGET} g protein · "
            f"{t['workouts']} workout(s){minutes}")


async def week_text(now):
    end = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=config.TZ)
    start = end - timedelta(days=7)
    tz = str(config.TZ)
    workouts = await db.fetchval(
        "select count(*) from health_log where kind = 'workout' and at >= $1 and at < $2", start, end
    )
    days = await db.fetch(
        "select (at at time zone $3)::date d, sum(kcal) k, sum(protein) p from health_log "
        "where kind = 'meal' and at >= $1 and at < $2 group by 1", start, end, tz,
    )
    avg_k = sum(d["k"] or 0 for d in days) / len(days) if days else 0
    avg_p = sum(d["p"] or 0 for d in days) / len(days) if days else 0
    now_w, then_w = await latest_weight(), await latest_weight(before=start)
    trend = ""
    if now_w and then_w:
        a, b = float(then_w["kg"]), float(now_w["kg"])
        trend = f"\n⚖️ Weight: {a} → {b} kg ({b - a:+.1f})"
    elif now_w:
        trend = f"\n⚖️ Weight: {float(now_w['kg'])} kg"
    return (f"📅 Week in health\n💪 Workouts: {workouts}\n🍽 Food logged on {len(days)} day(s), "
            f"avg {avg_k:.0f} kcal / {avg_p:.0f} g protein per logged day{trend}")
