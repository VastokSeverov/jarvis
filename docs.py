"""Documents: read (PDF, Word, Excel, CSV, text), answer questions, create and edit files.

Originals are kept on the Mac in files/. Their text and summary go to the database,
so Vastok remembers them and /recall can find them.
"""
import asyncio
import csv
import io
import json
import logging
import re
from datetime import datetime
from pathlib import Path

import config
import db
import llm

log = logging.getLogger("vastok.docs")
MAX_TEXT = 300_000
READABLE = (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md")


# ---- reading ---------------------------------------------------------------
def _pdf(data):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return "\n\n".join((p.extract_text() or "") for p in reader.pages[:150])


def _docx(data):
    from docx import Document
    d = Document(io.BytesIO(data))
    parts = []
    for p in d.paragraphs:
        if p.text.strip():
            style = (p.style.name or "").lower() if p.style is not None else ""
            parts.append(("# " if style.startswith("heading") or style == "title" else "") + p.text)
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _xlsx(data):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"## Sheet: {ws.title}")
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= 2000:
                out.append("(more rows not shown)")
                break
            if any(v is not None for v in row):
                out.append("\t".join("" if v is None else str(v) for v in row))
    return "\n".join(out)


def extract_sync(name, data):
    n = name.lower()
    if n.endswith(".pdf"):
        text = _pdf(data)
    elif n.endswith(".docx"):
        text = _docx(data)
    elif n.endswith((".xlsx", ".xlsm")):
        text = _xlsx(data)
    else:
        text = data.decode("utf-8-sig", errors="ignore")
    return text.strip()[:MAX_TEXT]


async def extract(name, data):
    return await asyncio.to_thread(extract_sync, name, data)


def table_rows(name, data):
    """Rows (list of dicts) from a CSV or the first Excel sheet: for ads reports."""
    if name.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="ignore")
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t") if text else csv.excel
        return list(csv.DictReader(io.StringIO(text), dialect=dialect))
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    head = [str(h or "").strip() for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if any(v is not None for v in r)]


# ---- storing -----------------------------------------------------------------
def save_file(name, data):
    config.FILES_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.\- ]", "_", name).strip() or "file"
    path = config.FILES_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{safe}"
    path.write_bytes(data)
    return str(path)


async def store(name, mime, path, content, summary, origin="received"):
    return await db.fetchval(
        "insert into documents (name, mime, path, content, summary, origin) values ($1,$2,$3,$4,$5,$6) returning id",
        name, mime, path, content, summary, origin,
    )


async def recent(n=10):
    return await db.fetch("select id, name, origin, created_at, length(content) as size from documents order by id desc limit $1", n)


async def find(name_hint=""):
    """The document Boss means: by name words if given, else the most recent one."""
    hint = (name_hint or "").strip()
    if hint:
        words = [w for w in re.findall(r"\w{3,}", hint.lower())][:4]
        for w in words or [hint]:
            row = await db.fetchrow("select * from documents where name ilike $1 order by id desc limit 1", f"%{w}%")
            if row:
                return row
    return await db.fetchrow("select * from documents order by id desc limit 1")


# ---- understanding -----------------------------------------------------------
def pick_chunks(text, question, size=1500, keep=8, whole=14000):
    """Short documents go whole; long ones send only the parts that share words with the question."""
    if len(text) <= whole:
        return text
    chunks = [text[i:i + size] for i in range(0, len(text), size)]
    words = {w[:6] for w in re.findall(r"\w{3,}", question.lower())}
    scored = sorted(
        range(len(chunks)),
        key=lambda i: (-sum(1 for w in re.findall(r"\w{3,}", chunks[i].lower()) if w[:6] in words), i),
    )
    best = sorted(scored[:keep]) if words else list(range(keep))
    return "\n...\n".join(chunks[i] for i in best)


DIGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "deadlines": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "when": {"type": "string"}, "due_date": {"type": "string"}},
            "required": ["title", "when"]}},
    },
    "required": ["summary", "deadlines"],
}

DIGEST_PROMPT = """You read documents for Boss, a Business Information Systems student at Westminster (Tashkent).
Today is {today}. Answer as a JSON object with:
"summary": plain text (no ** or #), in the document's language:
  TL;DR: one sentence.
  • 3-6 bullets with the key facts (requirements, word limits, weighting, format, rules)
  "To do:" lines with actions for Boss, if any.
"deadlines": every deadline/due date/exam/submission in the document, each with
  title (short, e.g. "BIS coursework 1 submission"), when (the exact date words from the document),
  due_date (YYYY-MM-DD if you can tell, else ""). [] if none. Never invent dates."""


async def digest(name, text):
    out = await llm.complete(
        [{"role": "system", "content": DIGEST_PROMPT.format(today=datetime.now(config.TZ).date())},
         {"role": "user", "content": f"Document: {name}\n\n{pick_chunks(text, 'deadline due date submission exam', whole=16000)}"}],
        route="docs", schema=DIGEST_SCHEMA, temperature=0.1, max_tokens=900, timeout=300,
    )
    try:
        data = llm.loads(out)
        return (data.get("summary") or "").strip(), [d for d in data.get("deadlines", []) if d.get("title")][:10]
    except Exception:
        return out.strip(), []


async def answer(doc, question):
    return (await llm.complete(
        [{"role": "system", "content":
          "Answer Boss's question using ONLY this document. Quote exact numbers, dates and rules. "
          "If the answer isn't in it, say so. Same language as the question. Short, plain text."},
         {"role": "user", "content": f"Document: {doc['name']}\n\n{pick_chunks(doc['content'], question)}\n\nQuestion: {question}"}],
        route="docs", temperature=0.2, max_tokens=700, timeout=240,
    )).strip()


# ---- creating ----------------------------------------------------------------
INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")


def _runs(paragraph, text):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            paragraph.add_run(part[1:-1]).italic = True
        else:
            paragraph.add_run(part)


def markdown_to_docx(title, md):
    """Simple markdown (headings, bullets, numbers, bold, tables) -> .docx bytes."""
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    lines = md.replace("\r", "").split("\n")
    if title and not (lines and lines[0].lstrip().startswith("# ")):
        d.add_heading(title, level=0)
    table_buf = []

    def flush_table():
        rows = [r for r in table_buf if not re.fullmatch(r"\|?[\s:\-|]+\|?", r)]
        if rows:
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            width = max(len(r) for r in cells)
            t = d.add_table(rows=len(cells), cols=width)
            t.style = "Table Grid"
            for i, r in enumerate(cells):
                for j, c in enumerate(r):
                    t.cell(i, j).text = c.replace("**", "")
                    if i == 0:
                        for run in t.cell(i, j).paragraphs[0].runs:
                            run.bold = True
        table_buf.clear()

    for raw in lines:
        line = raw.rstrip()
        if line.lstrip().startswith("|"):
            table_buf.append(line)
            continue
        if table_buf:
            flush_table()
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            level = len(m.group(1))
            d.add_heading(m.group(2).replace("**", ""), level=0 if (level == 1 and not d.paragraphs) else min(level, 3))
        elif re.match(r"^[-*•]\s+", s):
            _runs(d.add_paragraph(style="List Bullet"), re.sub(r"^[-*•]\s+", "", s))
        elif re.match(r"^\d+[.)]\s+", s):
            _runs(d.add_paragraph(style="List Number"), re.sub(r"^\d+[.)]\s+", "", s))
        else:
            _runs(d.add_paragraph(), s)
    if table_buf:
        flush_table()
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _num(v):
    if isinstance(v, str):
        s = v.strip().replace(" ", "")
        if re.fullmatch(r"-?\d+(\.\d+)?", s):
            return float(s) if "." in s else int(s)
    return v


def sheets_to_xlsx(sheets):
    """[{"name": str, "rows": [[...], ...]}] -> .xlsx bytes. First row is a bold header."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for sh in sheets or [{"name": "Sheet1", "rows": []}]:
        ws = wb.create_sheet(str(sh.get("name") or "Sheet")[:31])
        for r in sh.get("rows", []):
            ws.append([_num(v) for v in r])
        for c in ws[1] if ws.max_row else []:
            c.font = Font(bold=True)
        for col in ws.columns:
            width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 8), 60)
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


WRITE_DOC = """You write documents for Boss (Business Information Systems student, also a video editor and Meta ads specialist).
Write the full document he asked for in Markdown: # title, ## headings, paragraphs, - bullets, | tables | when useful.
Use the language he wrote in unless he asks for another. No chit-chat before or after, only the document.{extra}"""

WRITE_SHEET = """You build spreadsheets for Boss. Answer as a JSON object:
{{"sheets": [{{"name": "Sheet name", "rows": [["Header1", "Header2"], ["value", 123]]}}]}}
Use real numbers (not text) for numbers. Make it complete and useful for what he asked.{extra}"""


async def create(fmt, title, instructions, source=""):
    """Returns (filename, bytes, text_for_memory)."""
    extra = f"\n\nUse this material:\n{source[:12000]}" if source else ""
    base = re.sub(r"[^\w\- ]", "", title or "document").strip()[:60] or "document"
    if fmt == "xlsx":
        out = await llm.complete(
            [{"role": "system", "content": WRITE_SHEET.format(extra=extra)},
             {"role": "user", "content": f"{title}\n{instructions}"}],
            route="docs", schema={"type": "object", "properties": {"sheets": {"type": "array"}}, "required": ["sheets"]},
            temperature=0.3, max_tokens=3000, timeout=300,
        )
        sheets = llm.loads(out).get("sheets", [])
        text = "\n".join("\t".join(str(v) for v in r) for s in sheets for r in s.get("rows", []))
        return f"{base}.xlsx", await asyncio.to_thread(sheets_to_xlsx, sheets), text
    md = await llm.complete(
        [{"role": "system", "content": WRITE_DOC.format(extra=extra)},
         {"role": "user", "content": f"{title}\n{instructions}"}],
        route="docs", temperature=0.5, max_tokens=4000, timeout=300,
    )
    md = re.sub(r"^```\w*\n|\n```$", "", md.strip())
    return f"{base}.docx", await asyncio.to_thread(markdown_to_docx, title, md), md


# ---- editing -----------------------------------------------------------------
def docx_paragraphs(d):
    """Every non-empty paragraph, in the body and inside tables."""
    paras = [p for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                paras.extend(p for p in cell.paragraphs if p.text.strip())
    return paras


def set_text(paragraph, text):
    """Replace a paragraph's text but keep its style (and the first run's font)."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r.text = ""


EDIT_PROMPT = """You edit Boss's document. Instruction: {instruction}
You get numbered paragraphs as JSON. Return a JSON object {{"edits": [{{"i": number, "text": "new paragraph text"}}]}}
with ONLY the paragraphs you changed. Keep the language and meaning unless the instruction says otherwise.
To delete a paragraph, return its text as "". Return {{"edits": []}} if nothing in this part needs changing."""


async def edit_docx(data, instruction, batch=60):
    from docx import Document
    d = await asyncio.to_thread(lambda: Document(io.BytesIO(data)))
    paras = docx_paragraphs(d)
    changed = 0
    for start in range(0, len(paras), batch):
        part = {str(i): paras[i].text for i in range(start, min(start + batch, len(paras)))}
        out = await llm.complete(
            [{"role": "system", "content": EDIT_PROMPT.format(instruction=instruction)},
             {"role": "user", "content": json.dumps(part, ensure_ascii=False)}],
            route="docs", schema={"type": "object", "properties": {"edits": {"type": "array"}}, "required": ["edits"]},
            temperature=0.2, max_tokens=4000, timeout=300,
        )
        for e in llm.loads(out).get("edits", []):
            i = e.get("i")
            i = int(i) if isinstance(i, (int, float)) or (isinstance(i, str) and i.isdigit()) else -1
            if start <= i < start + batch and i < len(paras) and isinstance(e.get("text"), str):
                if e["text"] != paras[i].text:
                    set_text(paras[i], e["text"])
                    changed += 1
    buf = io.BytesIO()
    await asyncio.to_thread(d.save, buf)
    return buf.getvalue(), changed


async def edit_text(text, instruction):
    return (await llm.complete(
        [{"role": "system", "content": f"Edit this text. Instruction: {instruction}\nReturn only the full edited text."},
         {"role": "user", "content": text[:40000]}],
        route="docs", temperature=0.2, max_tokens=8000, timeout=300,
    )).strip()


def edited_name(name):
    p = Path(name)
    return f"{p.stem} (edited){p.suffix}"
