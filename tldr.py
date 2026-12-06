"""TL;DR: turn long text, web links and PDFs into short summaries.

The pure helpers (find_url, wants_tldr, html_to_text) need no internet and are tested.
"""
import asyncio
import io
import re
from html.parser import HTMLParser

URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
TLDR_WORDS = re.compile(
    r"\b(tl;?dr|summar\w*|sum up|gist|кратко|резюм\w*|суть|перескажи|qisqa\w*|xulosa\w*|mazmun\w*)",
    re.I,
)
# a long message that STARTS like an instruction is a request, not something to summarize
INSTRUCTION = re.compile(r"^\W*(remind|add|save|remember|напомни|добавь|запиши|запомни|eslat|qo['ʻ`’]?sh|yoz|esla)", re.I)
LONG_TEXT = 700        # a pasted message longer than this gets summarized automatically
LONG_FORWARD = 300     # a forwarded message longer than this gets summarized automatically


def find_url(text):
    m = URL.search(text or "")
    return m.group(0).rstrip(".,;!?") if m else None


def wants_tldr(text, forwarded=False):
    """Decide if a message should be summarized. Returns ("url", url), ("text", text) or None."""
    t = (text or "").strip()
    url = find_url(t)
    if url:
        rest = t.replace(url, "").strip()
        # a bare link, or a link with "tldr"/"summarize"/"кратко"/"qisqacha"
        if not rest or TLDR_WORDS.search(rest):
            return ("url", url)
        return None
    if forwarded and len(t) >= LONG_FORWARD:
        return ("text", t)
    if len(t) >= LONG_TEXT and not INSTRUCTION.match(t):
        return ("text", t)
    return None


class _TextOnly(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "button"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip, self.title, self._in_title = [], 0, "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(html):
    """Readable text and title from a web page (drops menus, scripts, footers)."""
    p = _TextOnly()
    p.feed(html)
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.parts))
    lines = [ln.strip() for ln in text.split("\n")]
    text = "\n".join(ln for ln in lines if len(ln) > 1)
    return p.title.strip(), re.sub(r"\n{3,}", "\n\n", text)


async def fetch_page(url):
    """Download a web page. Returns (title, text). Raises on failure."""
    import aiohttp  # imported here so the tests above don't need it

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JARVIS-bot"}
    timeout = aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as s:
        async with s.get(url, allow_redirects=True) as r:
            if r.status != 200:
                raise RuntimeError(f"the site answered {r.status}")
            ctype = r.headers.get("Content-Type", "")
            raw = await r.content.read(3_000_000)  # max 3 MB
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return "", await pdf_text(raw)
    title, text = html_to_text(raw.decode("utf-8", errors="ignore"))
    return title, text


def _pdf_text_sync(data, max_pages=40):
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = reader.pages[:max_pages]
    return "\n\n".join((pg.extract_text() or "") for pg in pages).strip()


async def pdf_text(data):
    return await asyncio.to_thread(_pdf_text_sync, data)
