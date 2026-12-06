"""Vastok's long-term memory, all stored in your Supabase database.

- instructions: standing rules you gave ("always answer short"). Every reply follows them.
- facts: things about you and your life ("my exam room is 204").
- recall: word search across every message, note and document, in any language.
"""
import re

import db

WORD = re.compile(r"\w{3,}", re.U)
STOP = {
    "the", "and", "for", "you", "what", "that", "this", "with", "have", "about", "from", "when", "where",
    "что", "как", "это", "для", "где", "когда", "мне", "меня", "nima", "qachon", "uchun", "bilan", "menga",
    "remember", "recall", "find", "show", "tell", "boss", "vastok", "please",
}


def search_terms(text, limit=6):
    """Words to search for. Long words are cut to a prefix, so 'deadlines' also finds 'deadline'
    and 'дедлайна' finds 'дедлайн' (a cheap stemmer that works for all three languages)."""
    seen, out = set(), []
    for w in WORD.findall((text or "").lower()):
        if w in STOP or w.isdigit():
            continue
        stem = w[:6] if len(w) > 6 else w
        if stem not in seen:
            seen.add(stem)
            out.append(stem)
    return out[:limit]


def tsquery(text):
    """Postgres full-text query: any of the words, each as a prefix ('dead:* | exam:*')."""
    terms = [re.sub(r"[^\w]", "", t) for t in search_terms(text)]
    return " | ".join(f"{t}:*" for t in terms if t)


# ---- notes ---------------------------------------------------------------
async def add(content, kind="fact"):
    kind = kind if kind in ("fact", "instruction") else "fact"
    await db.execute("insert into notes (content, kind) values ($1, $2)", content.strip(), kind)


async def instructions():
    rows = await db.fetch("select content from notes where kind = 'instruction' order by id limit 40")
    return [r["content"] for r in rows]


async def facts(n=25):
    rows = await db.fetch("select content from notes where kind = 'fact' order by id desc limit $1", n)
    return [r["content"] for r in reversed(rows)]


async def all_notes():
    return await db.fetch("select id, kind, content from notes order by kind, id")


async def forget(note_id):
    return await db.fetchval("delete from notes where id = $1 returning content", note_id)


# ---- search --------------------------------------------------------------
async def related(text, limit=5):
    """Notes and documents that share words with the message: extra context for the AI."""
    q = tsquery(text)
    if not q:
        return []
    rows = await db.fetch(
        "select 'note' as src, content as body, created_at from notes "
        "where to_tsvector('simple', content) @@ to_tsquery('simple', $1) "
        "union all "
        "select 'doc', name || ': ' || left(summary, 400), created_at from documents "
        "where to_tsvector('simple', name || ' ' || summary || ' ' || content) @@ to_tsquery('simple', $1) "
        "order by created_at desc limit $2",
        q, limit,
    )
    return [f"({r['src']}) {r['body']}" for r in rows]


async def recall(text, limit=8):
    """Everything matching the words, newest first: messages, notes and documents."""
    q = tsquery(text)
    if not q:
        return []
    return await db.fetch(
        "select * from ("
        " select 'msg' as src, role, content as body, created_at from messages"
        "  where to_tsvector('simple', content) @@ to_tsquery('simple', $1)"
        " union all select 'note', kind, content, created_at from notes"
        "  where to_tsvector('simple', content) @@ to_tsquery('simple', $1)"
        " union all select 'doc', name, left(summary, 500), created_at from documents"
        "  where to_tsvector('simple', name || ' ' || summary || ' ' || content) @@ to_tsquery('simple', $1)"
        ") found order by created_at desc limit $2",
        q, limit,
    )


def recall_text(rows, tz):
    if not rows:
        return "🔎 I found nothing with those words. Try other words, or another language."
    icons = {"msg": "💬", "note": "🧠", "doc": "📄"}
    out = []
    for r in rows:
        who = "you" if r["role"] == "user" else ("me" if r["role"] == "assistant" else r["role"])
        body = r["body"].replace("\n", " ")
        out.append(f"{icons[r['src']]} {r['created_at'].astimezone(tz):%d %b} · {who}: {body[:220]}")
    return "🔎 Found:\n\n" + "\n\n".join(out)
