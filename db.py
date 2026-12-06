import json
from pathlib import Path

import asyncpg

_pool = None


async def init(dsn):
    global _pool
    # statement_cache_size=0 keeps it compatible with Supabase's pooler
    _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=4, statement_cache_size=0, command_timeout=30)
    await _pool.execute(Path(__file__).with_name("schema.sql").read_text())


# generic helpers, so feature modules can keep their own SQL next to their code
async def fetch(sql, *args):
    return await _pool.fetch(sql, *args)


async def fetchrow(sql, *args):
    return await _pool.fetchrow(sql, *args)


async def fetchval(sql, *args):
    return await _pool.fetchval(sql, *args)


async def execute(sql, *args):
    return await _pool.execute(sql, *args)


# ---- items -------------------------------------------------------------
async def add_item(kind, title, due_date, due_time, repeat, offsets):
    return await _pool.fetchval(
        "insert into items (kind, title, due_date, due_time, yearly, repeat, offsets) "
        "values ($1, $2, $3, $4, $5, $6, $7) returning id",
        kind, title, due_date, due_time, repeat == "yearly", repeat, offsets,
    )


async def open_items():
    return await _pool.fetch(
        "select * from items where not done order by due_date nulls last, due_time nulls last, id"
    )


async def get_item(item_id):
    return await _pool.fetchrow("select * from items where id = $1", item_id)


async def mark_done(item_id):
    await _pool.execute("update items set done = true, done_at = now() where id = $1", item_id)
    await clear_reminders(item_id)


async def delete_item(item_id):
    await _pool.execute("delete from items where id = $1", item_id)


async def past_repeating(today):
    return await _pool.fetch(
        "select * from items where repeat is not null and not done and due_date < $1", today
    )


async def update_due(item_id, new_date):
    await _pool.execute("update items set due_date = $2 where id = $1", item_id, new_date)


async def done_between(start, end):
    """Items finished in a time window (for the evening report). Repeating items count via done_at too."""
    return await _pool.fetch(
        "select * from items where done_at >= $1 and done_at < $2 order by done_at", start, end
    )


async def touch_done(item_id):
    """Record that a repeating item was done now, without closing it."""
    await _pool.execute("update items set done_at = now() where id = $1", item_id)


# ---- reminders ---------------------------------------------------------
async def add_reminders(item_id, rows):
    if rows:
        await _pool.executemany(
            "insert into reminders (item_id, remind_at, days_before) values ($1, $2, $3)",
            [(item_id, at, d) for at, d in rows],
        )


async def get_reminder(reminder_id):
    return await _pool.fetchrow("select * from reminders where id = $1", reminder_id)


async def clear_reminders(item_id):
    await _pool.execute("delete from reminders where item_id = $1 and not sent", item_id)


async def due_reminders(now):
    # ignores anything more than 2 days late so a long outage doesn't spam you
    return await _pool.fetch(
        "select r.id, r.item_id, r.days_before, i.kind, i.repeat, i.title, i.due_date, i.due_time "
        "from reminders r join items i on i.id = r.item_id "
        "where not r.sent and not i.done and r.remind_at <= $1 "
        "and r.remind_at > $1 - interval '2 days' order by r.remind_at",
        now,
    )


async def mark_sent(reminder_id):
    await _pool.execute("update reminders set sent = true where id = $1", reminder_id)


# ---- messages ----------------------------------------------------------
async def add_message(role, content):
    await _pool.execute("insert into messages (role, content) values ($1, $2)", role, content)


async def recent_messages(n=8):
    rows = await _pool.fetch("select role, content from messages order by id desc limit $1", n)
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


# ---- approvals ---------------------------------------------------------
async def add_pending(kind, payload):
    return await _pool.fetchval(
        "insert into pending (kind, payload) values ($1, $2::jsonb) returning id", kind, json.dumps(payload)
    )


async def take_pending(pending_id, status):
    """Close a waiting approval and return (kind, payload), or None if it was already handled."""
    row = await _pool.fetchrow(
        "update pending set status = $2 where id = $1 and status = 'waiting' "
        "and created_at > now() - interval '7 days' returning kind, payload",
        pending_id, status,
    )
    if not row:
        return None
    payload = row["payload"]
    return row["kind"], json.loads(payload) if isinstance(payload, str) else payload
