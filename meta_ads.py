"""Meta Ads (Facebook/Instagram) via the Marketing API.

Reading (stats, campaigns): runs straight away.
Anything that changes delivery or spends money (pause, resume, budget): approval card first,
showing exactly what changes. Budget safety: max 2x per change, and only for currencies whose
minor units are known for sure (otherwise Vastok tells you to change it in Ads Manager).

Setup (SETUP-v6.md, Part C): META_TOKEN (system user token with ads_read + ads_management)
and META_AD_ACCOUNT (act_123...) in .env.
"""
import difflib
import logging
import os

import aiohttp
from aiogram import F, Router
from aiogram.filters import Command

import config
import marketing
from tools import add_router, briefing, tool

log = logging.getLogger("vastok.meta")
TOKEN = os.getenv("META_TOKEN", "")
ACCOUNT = os.getenv("META_AD_ACCOUNT", "").strip()
if ACCOUNT and not ACCOUNT.startswith("act_"):
    ACCOUNT = "act_" + ACCOUNT
VERSION = os.getenv("META_API_VERSION", "v26.0")
API = f"https://graph.facebook.com/{VERSION}"
RESULT_TYPES = [t.strip() for t in os.getenv("META_RESULT_TYPES", "").split(",") if t.strip()] or [
    "offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase", "lead", "onsite_conversion.lead_grouped",
    "offsite_conversion.fb_pixel_lead", "onsite_conversion.messaging_conversation_started_7d", "link_click",
]
VALUE_TYPES = ["offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase"]
# currencies where Meta's budget unit is 1/100 of the currency (cents). Others: change budgets in Ads Manager.
CENTS_CURRENCIES = {"USD", "EUR", "GBP", "RUB", "KZT", "TRY", "AED", "CAD", "AUD", "CHF", "PLN", "UAH", "INR"}
PERIODS = {"today", "yesterday", "last_7d", "last_14d", "last_30d", "this_month", "last_month"}


class MetaError(Exception):
    pass


def ready():
    return bool(TOKEN and ACCOUNT)


async def _call(method, path, **params):
    params["access_token"] = TOKEN
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as s:
        req = s.get(API + path, params=params) if method == "GET" else s.post(API + path, data=params)
        async with req as r:
            data = await r.json(content_type=None)
    if isinstance(data, dict) and data.get("error"):
        e = data["error"]
        raise MetaError(f"Meta said: {e.get('message', 'error')[:250]} (code {e.get('code')})")
    return data


# ---- pure helpers (tested) ----------------------------------------------------------------
def _action(actions, types):
    by = {a.get("action_type"): float(a.get("value", 0) or 0) for a in actions or []}
    for t in types:
        if by.get(t):
            return by[t], t
    return 0.0, None


def insights_to_rows(data):
    """Marketing API insights -> rows the ads-report maths in marketing.py understands."""
    rows, result_type = [], None
    for r in data:
        results, rtype = _action(r.get("actions"), RESULT_TYPES)
        value, _ = _action(r.get("action_values"), VALUE_TYPES)
        result_type = result_type or rtype
        rows.append({
            "Campaign name": r.get("campaign_name") or r.get("adset_name") or r.get("ad_name") or "?",
            "Amount spent": r.get("spend", 0), "Impressions": r.get("impressions", 0), "Reach": r.get("reach", 0),
            "Link clicks": r.get("inline_link_clicks", 0), "Results": results, "Purchases conversion value": value,
        })
    return rows, result_type


def to_minor(amount, currency):
    if currency not in CENTS_CURRENCIES:
        return None
    return int(round(float(amount) * 100))


def from_minor(value, currency):
    return float(value) / 100 if currency in CENTS_CURRENCIES else None


def find_campaign(campaigns, name):
    q = (name or "").lower().strip()
    if not q:
        return None
    best, score = None, 0.0
    for c in campaigns:
        n = c["name"].lower()
        s = 0.95 if q in n else difflib.SequenceMatcher(None, q, n).ratio()
        if s > score:
            best, score = c, s
    return best if score >= 0.5 else None


def budget_check(old, new):
    """None if the change is allowed, else the reason it isn't."""
    if new <= 0:
        return "The new budget must be above zero."
    if old and new > old * 2:
        return "For safety I only raise a budget up to 2x in one step. Raise it in steps, or do it in Ads Manager."
    return None


# ---- API calls ------------------------------------------------------------------------------
async def account():
    return await _call("GET", f"/{ACCOUNT}", fields="name,currency,account_status")


async def campaigns():
    data = await _call("GET", f"/{ACCOUNT}/campaigns", fields="id,name,status,effective_status,daily_budget,lifetime_budget,objective", limit="100")
    return data.get("data", [])


async def insights(period="last_7d", level="campaign"):
    period = period if period in PERIODS else "last_7d"
    data = await _call("GET", f"/{ACCOUNT}/insights", level=level, date_preset=period, limit="200",
                       fields="campaign_name,adset_name,ad_name,spend,impressions,reach,inline_link_clicks,actions,action_values")
    return data.get("data", [])


# ---- Vastok actions --------------------------------------------------------------------------
SETUP = "Add META_TOKEN and META_AD_ACCOUNT to .env (SETUP-v6.md, Part C)."


@tool("ads_report", "live Meta Ads results. scope = period: today|yesterday|last_7d|last_30d|this_month (default last_7d). "
      "For 'how are my ads doing?', 'ads stats', 'which campaign is best?'", ready=ready, setup_hint=SETUP)
async def ads_report(action, ctx):
    period = action.get("scope") if action.get("scope") in PERIODS else "last_7d"
    data = await insights(period)
    if not data:
        return f"📈 No ad delivery in {period.replace('_', ' ')}."
    rows, rtype = insights_to_rows(data)
    m_rows, total, _ = marketing.metrics(rows)
    acc = await account()
    head = f"📈 {acc.get('name', 'Ads')} · {period.replace('_', ' ')} · {acc.get('currency', '')}" + (f" · results = {rtype}" if rtype else "")
    advice = await marketing.analyze(m_rows, total, action.get("query") or "")
    return head + "\n" + marketing.short_report(m_rows, total) + "\n\n" + advice


async def _prepare_status(action, ctx, new_status):
    camps = await campaigns()
    c = find_campaign(camps, action.get("title") or action.get("name") or action.get("text"))
    if not c:
        names = ", ".join(x["name"] for x in camps[:8]) or "none"
        return f"I couldn't find that campaign. Your campaigns: {names}"
    if c["status"] == new_status:
        return f"'{c['name']}' is already {new_status.lower()}."
    verb = "⏸ Pause" if new_status == "PAUSED" else "▶️ Turn ON (it will start spending)"
    return ({"id": c["id"], "name": c["name"], "status": new_status},
            f"{verb} the campaign “{c['name']}”?\nNow: {c.get('effective_status', c['status'])}")


async def _set_status(payload, ctx):
    await _call("POST", f"/{payload['id']}", status=payload["status"])
    return f"{'⏸ Paused' if payload['status'] == 'PAUSED' else '▶️ Turned on'}: {payload['name']}"


@tool("ads_pause", "pause a Meta campaign. title = campaign name", approval=True, ready=ready, setup_hint=SETUP,
      prepare=lambda a, c: _prepare_status(a, c, "PAUSED"))
async def ads_pause(payload, ctx):
    return await _set_status(payload, ctx)


@tool("ads_resume", "turn a paused Meta campaign back on. title = campaign name", approval=True, ready=ready, setup_hint=SETUP,
      prepare=lambda a, c: _prepare_status(a, c, "ACTIVE"))
async def ads_resume(payload, ctx):
    return await _set_status(payload, ctx)


async def _prepare_budget(action, ctx):
    camps = await campaigns()
    c = find_campaign(camps, action.get("title") or action.get("name"))
    if not c:
        return "I couldn't find that campaign. Say its name as in Ads Manager."
    if not c.get("daily_budget"):
        return f"'{c['name']}' has no campaign daily budget (it uses ad set or lifetime budgets). Change it in Ads Manager."
    currency = (await account()).get("currency", "")
    old = from_minor(c["daily_budget"], currency)
    try:
        new = float(str(action.get("text") or action.get("query") or "").replace(",", ".").split()[0])
    except (ValueError, IndexError):
        return "Tell me the new daily budget as a number, e.g. 'set Clinic leads budget to 15'."
    if old is None or to_minor(new, currency) is None:
        return f"Your account currency is {currency}; to be safe I only change budgets in cent-based currencies. Use Ads Manager."
    problem = budget_check(old, new)
    if problem:
        return problem
    return ({"id": c["id"], "name": c["name"], "daily_budget": to_minor(new, currency), "old": old, "new": new, "currency": currency},
            f"💰 Change the daily budget of “{c['name']}”\nfrom {old:,.2f} to {new:,.2f} {currency} per day?")


@tool("ads_budget", "change a Meta campaign's DAILY budget. title = campaign name, text = new daily amount (number only)",
      approval=True, ready=ready, setup_hint=SETUP, prepare=_prepare_budget)
async def ads_budget(payload, ctx):
    await _call("POST", f"/{payload['id']}", daily_budget=str(payload["daily_budget"]))
    return f"💰 Daily budget of {payload['name']}: {payload['old']:,.2f} → {payload['new']:,.2f} {payload['currency']}"


@briefing
async def ads_line(now):
    if not ready():
        return None
    data = await insights("yesterday")
    if not data:
        return None
    rows, _ = insights_to_rows(data)
    _, t, _ = marketing.metrics(rows)
    if not t["spend"]:
        return None
    cpr = f" · {t['cpr']:,.2f} per result" if t["cpr"] else ""
    return f"📈 Ads yesterday: spent {t['spend']:,.2f}, {t['results']:.0f} results{cpr}"


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("ads"))
async def cmd_ads(m):
    if not ready():
        return await m.answer("📈 " + SETUP)
    camps = await campaigns()
    acc = await account()
    icon = {"ACTIVE": "🟢", "PAUSED": "⏸"}
    lines = []
    for c in camps[:25]:
        budget = from_minor(c["daily_budget"], acc.get("currency", "")) if c.get("daily_budget") else None
        lines.append(f"{icon.get(c['status'], '⚪️')} {c['name']}" + (f" · {budget:,.2f}/day" if budget else ""))
    await m.answer(f"📈 {acc.get('name')} ({acc.get('currency')})\n" + ("\n".join(lines) or "No campaigns.")
                   + "\n\nAsk: 'how are my ads doing this week?' · 'pause <name>' · 'set <name> budget to 20'")


add_router(router)
