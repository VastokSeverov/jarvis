"""Digital marketing mode: a Meta ads specialist's playbook, plus exact maths on Ads Manager exports.

The numbers (CTR, CPC, CPM, cost per result, ROAS) are computed by code, never by the AI,
so they're always right. The AI only reads the computed table and gives advice.
"""
import re

import llm

PLAYBOOK = """You are also a senior Meta (Facebook/Instagram) ads specialist and digital marketer.
Working method:
- Start from the business goal, then pick the campaign objective that matches it (Sales, Leads, Engagement/Messages, Traffic, Awareness). Messages/Leads objectives often suit Uzbek small businesses that sell through Telegram/Instagram DMs.
- Structure: few campaigns, few ad sets, enough budget per ad set to exit the learning phase (Meta needs roughly 50 optimization events per ad set per week). Prefer broad targeting or Advantage+ audiences when the pixel/conversions API has data; use interests and lookalikes when starting cold.
- Creative is the main lever: test 3-5 different concepts (hook, angle, format), not tiny variations. Short vertical video with a strong first 3 seconds, captions on, clear offer and call to action. Boss is a video editor, so use that.
- Diagnose by funnel: high CPM -> audience too narrow, poor creative quality signals or competitive season; low CTR -> weak hook/offer; good CTR but few results -> landing page, DM handling, price or tracking problem; rising frequency with falling CTR -> creative fatigue, refresh.
- Scale winners gradually (raise budget about 20% every few days) or duplicate; cut ads that spent about 2-3x the target cost per result with no results.
- Always say which numbers you're basing advice on, and what to test next. Never promise results.
- For Uzbekistan: prices and budgets in UZS or USD as Boss uses them; Telegram and Instagram matter a lot; payment via Click/Payme is common; write ad copy in Uzbek (Latin), Russian or English as asked.
- Budget changes, launches and anything that spends money: only suggest them. Boss decides."""


# ---- Ads Manager exports ---------------------------------------------------------
COLUMNS = {
    "name": ("campaign name", "ad set name", "ad name", "campaign", "ad set", "ad"),
    "spend": ("amount spent", "spend", "cost"),
    "impressions": ("impressions",),
    "reach": ("reach",),
    "clicks": ("link clicks", "clicks (all)", "clicks"),
    "results": ("results", "purchases", "leads", "messaging conversations started"),
    "value": ("purchases conversion value", "conversion value", "purchase conversion value", "revenue"),
}


def _match(headers, wanted):
    low = {h: re.sub(r"\s*\(.*?\)\s*$", "", str(h or "")).strip().lower() for h in headers}
    for w in wanted:
        for h, lh in low.items():
            if lh == w or str(h).lower() == w:
                return h
    for w in wanted:
        for h, lh in low.items():
            if lh.startswith(w):
                return h
    return None


def _f(v):
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.,\-]", "", str(v))
    if s.count(",") and s.count("."):
        s = s.replace(",", "")
    elif s.count(",") == 1 and len(s.split(",")[1]) <= 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def is_ads_report(rows):
    if not rows:
        return False
    h = list(rows[0].keys())
    return bool(_match(h, COLUMNS["spend"]) and _match(h, COLUMNS["impressions"]))


def metrics(rows):
    """Per-row and total metrics from an Ads Manager export."""
    h = list(rows[0].keys())
    col = {k: _match(h, v) for k, v in COLUMNS.items()}
    out = []
    for r in rows:
        name = str(r.get(col["name"]) or "").strip() if col["name"] else ""
        if not name or name.lower().startswith(("total", "results from")):
            continue
        row = {k: _f(r.get(col[k])) if col[k] else 0.0 for k in ("spend", "impressions", "reach", "clicks", "results", "value")}
        row["name"] = name
        out.append(row)
    total = {k: sum(r[k] for r in out) for k in ("spend", "impressions", "reach", "clicks", "results", "value")}
    total["name"] = "TOTAL"
    for r in out + [total]:
        r["ctr"] = r["clicks"] / r["impressions"] * 100 if r["impressions"] else None
        r["cpc"] = r["spend"] / r["clicks"] if r["clicks"] else None
        r["cpm"] = r["spend"] / r["impressions"] * 1000 if r["impressions"] else None
        r["cpr"] = r["spend"] / r["results"] if r["results"] else None
        r["roas"] = r["value"] / r["spend"] if r["spend"] and r["value"] else None
        r["freq"] = r["impressions"] / r["reach"] if r["reach"] else None
    out.sort(key=lambda r: -r["spend"])
    return out, total, {k: v for k, v in col.items() if v}


def _fmt(v, digits=2, pct=False):
    if v is None:
        return "-"
    return f"{v:.{digits}f}%" if pct else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.{digits}f}")


def table_text(rows, total, limit=25):
    head = "name | spend | impr | clicks | CTR | CPC | CPM | results | cost/result | ROAS | freq"
    lines = [head]
    for r in rows[:limit] + [total]:
        lines.append(" | ".join([
            r["name"][:40], _fmt(r["spend"]), _fmt(r["impressions"], 0), _fmt(r["clicks"], 0),
            _fmt(r["ctr"], 2, True), _fmt(r["cpc"]), _fmt(r["cpm"]), _fmt(r["results"], 0),
            _fmt(r["cpr"]), _fmt(r["roas"]), _fmt(r["freq"]),
        ]))
    return "\n".join(lines)


def short_report(rows, total):
    t = total
    out = [f"📊 Ads report: {len(rows)} rows",
           f"Spend {_fmt(t['spend'])} · Results {_fmt(t['results'], 0)} · Cost/result {_fmt(t['cpr'])}",
           f"CTR {_fmt(t['ctr'], 2, True)} · CPC {_fmt(t['cpc'])} · CPM {_fmt(t['cpm'])}"
           + (f" · ROAS {_fmt(t['roas'])}" if t["roas"] else "")]
    with_res = [r for r in rows if r["cpr"]]
    if with_res:
        best = min(with_res, key=lambda r: r["cpr"])
        out.append(f"🏆 Cheapest results: {best['name'][:40]} ({_fmt(best['cpr'])} each)")
    burners = [r for r in rows if r["spend"] > 0 and not r["results"]]
    if burners:
        out.append(f"🔥 Spent with 0 results: " + ", ".join(f"{r['name'][:30]} ({_fmt(r['spend'])})" for r in burners[:3]))
    return "\n".join(out)


async def analyze(rows, total, question=""):
    return (await llm.complete(
        [{"role": "system", "content": PLAYBOOK + "\n\nYou get a table of computed metrics from Boss's Ads Manager export. "
          "Give: 1) what's working, 2) what's wasting money, 3) 3-5 concrete next actions in order of impact. "
          "Use the real numbers. Plain text, short bullets, emojis ok. Same language Boss uses (default English)."},
         {"role": "user", "content": table_text(rows, total) + (f"\n\nBoss asks: {question}" if question else "")}],
        route="chat", temperature=0.3, max_tokens=900,
    )).strip()


async def advise(question, history):
    import brain
    return (await llm.complete(
        [{"role": "system", "content": brain.PERSONA + "\n\n" + PLAYBOOK
          + "\n\nAnswer Boss's marketing question like a specialist would: concrete, numbers when useful, short."},
         *history[-6:]],
        route="chat", temperature=0.5, max_tokens=900,
    )).strip()
