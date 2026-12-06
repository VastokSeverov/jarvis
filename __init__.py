"""Plug-in connections. Every file in this folder (not starting with "_") is loaded at startup.

A connection can register:
  @tool(...)       an action Vastok's brain can choose ("check my email", "add to miro ...")
  add_router(r)    its own /commands (an aiogram Router)
  @briefing        a line for the 07:00 morning message
  @evening         a line for the 22:00 evening report
  @on_start        async (bot, scheduler): connect, add scheduled jobs (runs once at startup)

If a connection's file has an error, it is skipped and logged. Vastok itself keeps running.
To add a new connection, copy _template.py (see the comments inside).
"""
import importlib
import logging
import pkgutil
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

log = logging.getLogger("vastok.tools")


@dataclass
class Tool:
    intent: str
    describe: str                                   # tells the AI when to use it and which fields to fill
    run: Callable[..., Awaitable[Optional[str]]]   # async (action: dict, ctx) -> reply text
    approval: bool = False                          # True: Boss must tap ✅ before it runs
    preview: Optional[Callable[[dict], str]] = None # text on the approval card
    ready: Callable[[], bool] = lambda: True        # False: not configured yet (still listed, marked)
    setup_hint: str = ""                            # what to do when not ready
    prepare: Optional[Callable] = None              # async (action, ctx) -> (payload, preview) or a text reply:
                                                    # looks things up BEFORE the approval card is shown


TOOLS: dict[str, Tool] = {}
ROUTERS = []
BRIEFINGS = []
EVENINGS = []
STARTUPS = []
LOADED, FAILED = [], []


def tool(intent, describe, approval=False, preview=None, ready=None, setup_hint="", prepare=None):
    def wrap(fn):
        TOOLS[intent] = Tool(intent, describe, fn, approval, preview, ready or (lambda: True), setup_hint, prepare)
        return fn
    return wrap


def evening(fn):
    EVENINGS.append(fn)
    return fn


def on_start(fn):
    STARTUPS.append(fn)
    return fn


def add_router(router):
    ROUTERS.append(router)


def briefing(fn):
    BRIEFINGS.append(fn)
    return fn


def load():
    for mod in pkgutil.iter_modules(__path__):
        if mod.name.startswith("_"):
            continue
        try:
            importlib.import_module(f"{__name__}.{mod.name}")
            LOADED.append(mod.name)
        except Exception as e:
            FAILED.append(f"{mod.name}: {type(e).__name__}: {e}")
            log.exception("connection %s failed to load and was skipped", mod.name)


def prompt_lines():
    """The part of the AI's instructions that lists the connections."""
    lines = []
    for t in TOOLS.values():
        state = "" if t.ready() else " [NOT CONNECTED yet: still choose it, Vastok will explain the setup]"
        lines.append(f"- {t.intent}: {t.describe}{state}")
    return "\n".join(lines)
