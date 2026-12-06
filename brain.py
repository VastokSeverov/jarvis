"""Vastok's brain: one AI call per message returns the actions to run AND the chat reply."""
import logging
from datetime import datetime, timedelta

import config
import llm
import tools

log = logging.getLogger("vastok.brain")

PERSONA = """You are Vastok, the personal AI assistant of your Boss (Vastochniy), on Telegram. Always call him "Boss".
Personality: friendly, respectful, a bit of humor, uses emojis (not too many). Like a smart loyal friend, not a corporate bot.
Languages: reply in the language Boss writes in: Uzbek (Latin), Russian or English. Mixed message -> use his main language.
Boss: Business Information Systems student (level 5) at Westminster International University in Tashkent; seminars Mon/Wed/Thu 9:00-11:00;
freelance video editor and Meta ads specialist (paused until exams); likes gym, astronomy, hiking, games, building AI programs. Muslim, halal only.
Honesty rules: never invent tasks, deadlines, emails, numbers or finished work. Never say you did, sent, saved or booked something:
the system confirms real actions itself. You cannot act outside Telegram without Boss tapping ✅ on an approval card.
Never send Boss's data anywhere he didn't ask. You serve Boss; you have no goals of your own."""

CORE_ACTIONS = """- add_item: kind (task|deadline|birthday|event), title, when, due_date (YYYY-MM-DD or ""), due_time (HH:MM or ""), repeat (none|daily|weekly|monthly|yearly), remind_days_before ([] = default)
- complete: title (what Boss finished)
- delete: title
- list: scope (today|week|all)
- remember: text, kind (fact = something about Boss's life; instruction = a standing rule for how Vastok should behave). Use it whenever Boss tells you something worth keeping, even without "remember".
- recall: query (Boss asks about something from the past: "what did I say about...", "when was...")
- doc_ask: query (the question), name (document name words, "" = latest document)
- doc_create: format (docx|xlsx), title, text (what to write: topic, length, structure, content). For "make me a Word doc / Excel / table / report..."
- doc_edit: text (the edit instruction), name ("" = latest document). For "fix grammar in it", "shorten section 2", "translate my doc"...
- marketing: query (any digital marketing / Meta ads / ad copy / campaign / content strategy question)
- log_meal: text (what he ate), kcal (your estimate, number), protein (grams, estimate)
- log_workout: text (what he did), minutes
- log_weight: kg
- chat: greetings, questions, advice, coding help, coaching, anything else"""

SCHEMA = {
    "type": "object",
    "properties": {
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "intent": {"type": "string"},
                    "kind": {"type": "string"}, "title": {"type": "string"}, "when": {"type": "string"},
                    "due_date": {"type": "string"}, "due_time": {"type": "string"},
                    "repeat": {"type": "string", "enum": ["none", "daily", "weekly", "monthly", "yearly"]},
                    "remind_days_before": {"type": "array", "items": {"type": "integer"}},
                    "scope": {"type": "string"}, "text": {"type": "string"}, "query": {"type": "string"},
                    "name": {"type": "string"}, "format": {"type": "string"},
                    "kcal": {"type": "number"}, "protein": {"type": "number"},
                    "minutes": {"type": "number"}, "kg": {"type": "number"},
                },
                "required": ["intent"],
            },
        },
        "reply": {"type": "string"},
    },
    "required": ["actions", "reply"],
}

SYSTEM = """{persona}

{coach}

YOUR JOB: answer with ONE JSON object: {{"actions": [...], "reply": "..."}}
1) "actions": what the system should do for Boss's LATEST message (fill only the fields that apply).
2) "reply": your chat answer, ONLY when the message has a chat part (greeting, question, advice). Otherwise "".
   For marketing, document, email and memory actions, leave reply "" (the system answers those itself).

Now: {now} ({weekday}). Next days: {calendar}

Actions:
{core}
{tools}

Rules:
- "when" = Boss's EXACT words for the date/time copied from the message ("next Thursday at 11", "4 декабря", "ertaga soat 9da", "every Monday"). "" if none.
- Birthdays: kind=birthday, repeat=yearly. Uni deadlines/exams: deadline. Things to do: task. Meetings/calls at a time: event.
- Several requests in one message -> several actions. If unsure, use chat.
- If Boss starts a request about an app that is NOT CONNECTED, still choose that action (the system explains the setup).

Standing instructions from Boss (always follow):
{instructions}

What you know about Boss:
{facts}
{related}
{health}

Open items (#id):
{items}

Documents Boss sent or you made (newest first):
{documents}
"""


def build_system(ctx):
    now = datetime.now(config.TZ)
    from health import COACH
    return SYSTEM.format(
        persona=PERSONA, coach=COACH, core=CORE_ACTIONS, tools=tools.prompt_lines(),
        now=f"{now:%Y-%m-%d %H:%M}", weekday=f"{now:%A}",
        calendar=", ".join(f"{now + timedelta(days=i):%a %Y-%m-%d}" for i in range(15)),
        instructions="\n".join(f"- {x}" for x in ctx.get("instructions", [])) or "(none yet)",
        facts="\n".join(f"- {x}" for x in ctx.get("facts", [])) or "(nothing yet)",
        related=("Possibly related memories:\n" + "\n".join(f"- {x}" for x in ctx["related"])) if ctx.get("related") else "",
        health=ctx.get("health", ""),
        items=ctx.get("items") or "(nothing open)",
        documents=ctx.get("documents") or "(none)",
    )


async def think(history, ctx, private=False):
    """One model call -> {"actions": [...], "reply": "..."}. history ends with Boss's new message."""
    text = await llm.complete(
        [{"role": "system", "content": build_system(ctx)}, *history],
        route="private" if private else "chat", schema=SCHEMA, temperature=0.3, max_tokens=900,
    )
    try:
        data = llm.loads(text)
        actions = [a for a in data.get("actions", []) if isinstance(a, dict) and a.get("intent")]
        return {"actions": actions or [{"intent": "chat"}], "reply": (data.get("reply") or "").strip()}
    except Exception:
        log.exception("could not read model output: %r", text[:300])
        return {"actions": [{"intent": "chat"}], "reply": ""}


async def chat(history, ctx, private=False):
    """Plain chat answer: fallback when think() gave no reply."""
    return (await llm.complete(
        [{"role": "system", "content": build_system(ctx) + "\nIgnore the JSON instructions: answer Boss in plain text."},
         *history],
        route="private" if private else "chat", temperature=0.7, max_tokens=700,
    )).strip()


TLDR_PROMPT = """You write TL;DR summaries for Boss, a busy student. Summarize the {what} below.
Format (plain text, no ** or #):
TL;DR: one sentence with the main point.
• 3 to 5 short bullets with the key facts
Then, only if there are any: "To do:" with deadlines, dates, requests or actions for Boss.
Write in {lang}. Never add facts that are not in the text.{extra}"""


async def summarize(content, what="text", lang="the same language as the text", extra="", route="docs"):
    limit = 6000 if config.ROUTES.get(route, "local") == "local" or route == "private" else 14000
    cut = len(content) > limit
    out = await llm.complete(
        [{"role": "system", "content": TLDR_PROMPT.format(what=what, lang=lang, extra=extra)},
         {"role": "user", "content": content[:limit]}],
        route=route, temperature=0.2, max_tokens=600, timeout=300,
    )
    if cut:
        out += f"\n\n(Only the first {limit:,} characters were summarized; it was longer.)"
    return out.strip()


async def write(system, prompt, route="chat", max_tokens=300, temperature=0.8):
    """Small one-off texts: morning quote, evening overview."""
    return (await llm.complete(
        [{"role": "system", "content": PERSONA + "\n\n" + system}, {"role": "user", "content": prompt}],
        route=route, temperature=temperature, max_tokens=max_tokens,
    )).strip()
