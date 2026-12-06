"""The only place that talks to an AI model.

Every call names a route: "chat", "docs" or "private". config.ROUTES says whether each
route uses the cloud (Groq) or the local Ollama model on this Mac. A cloud call that fails
falls back to the local model if one is set. "private" calls never touch the cloud.
"""
import asyncio
import json
import logging
import time

import aiohttp
from ollama import AsyncClient

import config

log = logging.getLogger("vastok.llm")
_ollama = AsyncClient(host=config.OLLAMA_HOST)
STATS = {"last_ok": None, "last_error": None}


class LLMError(Exception):
    pass


async def _cloud(messages, json_mode, temperature, max_tokens, timeout):
    body = {"model": config.LLM_MODEL, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"}
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.post(url, json=body, headers=headers) as r:
            if r.status != 200:
                raise LLMError(f"cloud API {r.status}: {(await r.text())[:200]}")
            data = await r.json()
    choice = data["choices"][0]
    usage = data.get("usage", {})
    return choice["message"]["content"] or "", usage.get("prompt_tokens"), usage.get("completion_tokens"), choice.get("finish_reason")


async def _local(messages, schema, temperature, max_tokens, timeout):
    if not config.OLLAMA_MODEL:
        raise LLMError("no OLLAMA_MODEL set in .env")
    kwargs = {"format": schema} if schema else {}
    resp = await asyncio.wait_for(
        _ollama.chat(
            model=config.OLLAMA_MODEL, messages=messages, keep_alive="30m",
            options={"temperature": temperature, "num_predict": max_tokens, "num_ctx": 16384}, **kwargs,
        ),
        timeout=timeout,
    )
    return resp["message"]["content"] or "", resp.get("prompt_eval_count"), resp.get("eval_count"), resp.get("done_reason")


async def complete(messages, route="chat", schema=None, temperature=0.4, max_tokens=600, timeout=180):
    """Send messages, get the model's text back. schema -> the answer is JSON."""
    start = time.monotonic()
    where = config.ROUTES.get(route, "local") if route != "private" else "local"
    try:
        if where == "cloud":
            try:
                out = await _cloud(messages, schema is not None, temperature, max_tokens, min(timeout, 90))
            except Exception as e:
                if not config.OLLAMA_MODEL:
                    raise
                log.warning("cloud failed (%s), using the local model", e)
                where = "local (fallback)"
                out = await _local(messages, schema, temperature, max_tokens, timeout)
        else:
            out = await _local(messages, schema, temperature, max_tokens, timeout)
    except Exception as e:
        STATS["last_error"] = f"{time.strftime('%H:%M')} {type(e).__name__}: {str(e)[:120]}"
        raise
    text, p_tok, c_tok, stop = out
    STATS["last_ok"] = f"{time.strftime('%H:%M')} {where}, {time.monotonic() - start:.1f}s"
    log.info("[%s] %s model answered in %.1fs (prompt %s, wrote %s, stop: %s)",
             route, where, time.monotonic() - start, p_tok, c_tok, stop)
    return text


def loads(text):
    """Parse JSON from a model, tolerating ```json fences and text around it."""
    t = text.strip()
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in model output")
    return json.loads(t[start:end + 1])
