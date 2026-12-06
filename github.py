"""GitHub: your repos, issues and activity, "explain my repo", and creating issues (only after you tap ✅).

Setup: a fine-grained personal access token in GITHUB_TOKEN (read access to your repos;
'Issues: read and write' if you want Vastok to create issues).
"""
import base64
import logging
import os
import re
from datetime import datetime, timedelta

import aiohttp
from aiogram import F, Router
from aiogram.filters import Command

import config
import llm
from tools import add_router, evening, tool

log = logging.getLogger("vastok.github")
TOKEN = os.getenv("GITHUB_TOKEN", "")
API = "https://api.github.com"
_me = {}


def ready():
    return bool(TOKEN)


class GitHubError(Exception):
    pass


async def _call(method, path, body=None, raw=False):
    headers = {"Authorization": f"Bearer {TOKEN}", "X-GitHub-Api-Version": "2022-11-28",
               "Accept": "application/vnd.github+json", "User-Agent": "vastok"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.request(method, API + path, json=body, headers=headers) as r:
            data = await r.json(content_type=None) if r.status != 204 else {}
            if r.status >= 300:
                msg = data.get("message", "") if isinstance(data, dict) else ""
                raise GitHubError(f"GitHub said {r.status}: {msg[:200]}")
            return data


async def login():
    if "login" not in _me:
        _me.update(await _call("GET", "/user"))
    return _me["login"]


# ---- pure helpers (tested) -----------------------------------------------------------------
def repo_full_name(text, me, repos=()):
    """'vastok', 'me/vastok', 'https://github.com/me/vastok' or a fuzzy name -> 'owner/name'."""
    t = (text or "").strip()
    m = re.search(r"github\.com/([\w.-]+)/([\w.-]+)", t)
    if m:
        return f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
    m = re.fullmatch(r"([\w.-]+)/([\w.-]+)", t)
    if m:
        return t
    words = re.findall(r"[\w.-]+", t.lower())
    for r in repos:
        if r["name"].lower() in words or any(w == r["name"].lower() for w in words):
            return r["full_name"]
    for r in repos:
        if any(len(w) > 2 and w in r["name"].lower() for w in words):
            return r["full_name"]
    return f"{me}/{words[0]}" if len(words) == 1 else None


def tree_summary(paths, limit=150):
    """Folder/file list, skipping noise, so the AI sees the structure."""
    skip = re.compile(r"(^|/)(node_modules|\.git|dist|build|__pycache__|\.venv|venv|\.next|vendor)(/|$)")
    keep = [p for p in paths if not skip.search(p)]
    return "\n".join(keep[:limit]) + (f"\n… and {len(keep) - limit} more" if len(keep) > limit else "")


# ---- Vastok actions ----------------------------------------------------------------------------
SETUP = "Add GITHUB_TOKEN to .env (SETUP-v7.md, Part D)."


async def my_repos(n=30):
    return await _call("GET", f"/user/repos?sort=updated&per_page={n}&affiliation=owner,collaborator")


@tool("github", "Boss's GitHub. query = what he wants; name = repo name if he mentions one. With a repo: explains the code "
      "structure, README and recent commits (coding help). Without: lists his recent repos. For 'explain my vastok repo', "
      "'what did I change in X?', 'my github repos'", ready=ready, setup_hint=SETUP)
async def github_tool(action, ctx):
    me = await login()
    repos = await my_repos()
    name = repo_full_name(action.get("name") or "", me, repos) if action.get("name") else None
    if not name:
        return "🐙 Your repos (recently updated):\n" + "\n".join(
            f"• {r['full_name']}{' 🔒' if r['private'] else ''} · {r.get('language') or '-'} · {r['updated_at'][:10]}" for r in repos[:12])
    repo = await _call("GET", f"/repos/{name}")
    branch = repo.get("default_branch", "main")
    tree = await _call("GET", f"/repos/{name}/git/trees/{branch}?recursive=1")
    readme = ""
    try:
        r = await _call("GET", f"/repos/{name}/readme")
        readme = base64.b64decode(r.get("content", "")).decode("utf-8", errors="ignore")[:6000]
    except GitHubError:
        pass
    commits = await _call("GET", f"/repos/{name}/commits?per_page=8")
    log_text = "\n".join(f"{c['commit']['author']['date'][:10]} {c['commit']['message'].splitlines()[0][:100]}" for c in commits)
    answer = await llm.complete(
        [{"role": "system", "content": "You are a senior developer helping Boss with his own GitHub repo. Use only what's given. "
          "Be concrete: structure, how it works, what changed recently, and what to improve next if asked. Plain text, short sections."},
         {"role": "user", "content": f"Repo: {name} ({repo.get('language')}, {repo.get('open_issues_count')} open issues)\n"
          f"Description: {repo.get('description') or '-'}\n\nFiles:\n{tree_summary([t['path'] for t in tree.get('tree', [])])}\n\n"
          f"README:\n{readme or '(none)'}\n\nRecent commits:\n{log_text}\n\nBoss asks: {action.get('query') or ctx.text}"}],
        route="chat", temperature=0.3, max_tokens=900)
    return f"🐙 {name}\n{repo.get('html_url', '')}\n\n{answer.strip()}"


@tool("github_issues", "list open issues and pull requests of a repo. name = repo", ready=ready, setup_hint=SETUP)
async def github_issues(action, ctx):
    me = await login()
    name = repo_full_name(action.get("name") or ctx.text, me, await my_repos())
    if not name:
        return "🐙 Which repo?"
    items = await _call("GET", f"/repos/{name}/issues?state=open&per_page=20")
    if not items:
        return f"🐙 {name}: no open issues or PRs. Clean! ✨"
    return f"🐙 {name}: open\n" + "\n".join(
        f"{'🔀' if 'pull_request' in i else '🐛'} #{i['number']} {i['title'][:80]}" for i in items)


async def _prepare_issue(action, ctx):
    me = await login()
    name = repo_full_name(action.get("name") or "", me, await my_repos())
    title = (action.get("title") or "").strip()
    if not name or not title:
        return "🐙 Tell me the repo and the issue title, e.g. 'create an issue in vastok: add voice notes'."
    body = action.get("text") or ""
    return ({"repo": name, "title": title, "body": body},
            f"🐙 Create an issue in {name}:\n“{title}”" + (f"\n\n{body[:500]}" if body else ""))


@tool("github_issue_create", "create a GitHub issue. name = repo, title, text = details", approval=True, ready=ready,
      setup_hint=SETUP, prepare=_prepare_issue)
async def github_issue_create(p, ctx):
    issue = await _call("POST", f"/repos/{p['repo']}/issues", {"title": p["title"], "body": p["body"]})
    return f"🐙 Issue #{issue['number']} created: {p['title']}\n{issue.get('html_url', '')}"


@evening
async def commits_today(now):
    if not ready():
        return None
    me = await login()
    from datetime import timezone
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since = midnight.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total, repos = 0, []
    for r in (await my_repos(15))[:15]:
        if (r.get("pushed_at") or "") < since:
            continue
        try:
            commits = await _call("GET", f"/repos/{r['full_name']}/commits?author={me}&since={since}&per_page=50")
        except GitHubError:
            continue
        if commits:
            total += len(commits)
            repos.append(f"{r['name']} ({len(commits)})")
    return f"💻 Code today: {total} commit{'s' if total != 1 else ''} · " + ", ".join(repos) if total else None


router = Router()
router.message.filter(F.from_user.id == config.OWNER_ID)


@router.message(Command("github"))
async def cmd_github(m):
    if not ready():
        return await m.answer("🐙 " + SETUP)
    from actions import Ctx
    await m.answer(await github_tool({}, Ctx(bot=m.bot, now=datetime.now(config.TZ))))


add_router(router)
