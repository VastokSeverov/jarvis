"""TEMPLATE for a new connection. Copy this file to tools/<name>.py and fill it in.

Files starting with "_" are not loaded, so this template does nothing until copied.
Checklist for a new connection:
  1. Put its secrets in .env and read them with os.getenv (never hard-code keys).
  2. Read-only actions: approval=False.  Anything that sends, posts, spends, deletes
     or changes something outside Vastok: approval=True (Boss taps ✅ first).
  3. Use asyncio.to_thread(...) around slow libraries that aren't async.
  4. Return a short text reply. Raise an exception with a clear message on failure.
Future MCP connections (e.g. Netlify) will plug in the same way: a file here that
forwards the action to the MCP server.
"""
import os

from tools import add_router, briefing, tool  # noqa: F401

EXAMPLE_TOKEN = os.getenv("EXAMPLE_TOKEN", "")


@tool(
    "example_action",
    "what it does and which fields to fill, e.g. text (what to post)",
    approval=True,
    preview=lambda a: f"Post this to Example: {a.get('text', '')[:200]}",
    ready=lambda: bool(EXAMPLE_TOKEN),
    setup_hint="Add EXAMPLE_TOKEN to .env",
)
async def example_action(action, ctx):
    return f"Done: {action.get('text', '')}"


# @briefing
# async def example_line(now):
#     return "🧪 Example: 3 new things"
