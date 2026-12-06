import io
from datetime import date
from zoneinfo import ZoneInfo

import pytest

import docs
import marketing
import memory
import prayer

TZ = ZoneInfo("Asia/Tashkent")


# ---- prayer times vs published Muslim World League times for Tashkent ----
@pytest.mark.parametrize("day, maghrib, isha", [
    (date(2026, 11, 9), "17:09", "18:39"),
    (date(2026, 7, 14), "19:56", "21:49"),
])
def test_prayer_times_close_to_published(day, maghrib, isha):
    t = prayer.times_for(day, 41.2995, 69.2401, TZ)
    for name, expected in (("maghrib", maghrib), ("isha", isha)):
        h, m = map(int, expected.split(":"))
        got = t[name].hour * 60 + t[name].minute
        assert abs(got - (h * 60 + m)) <= 3, (name, t[name], expected)


# ---- memory search terms ----
def test_search_terms_stem_and_skip_stopwords():
    assert memory.search_terms("what did I say about the deadlines for coursework") == ["did", "say", "deadli", "course"]
    assert memory.tsquery("дедлайна курсовой") == "дедлай:* | курсов:*"
    assert memory.tsquery("?? !!") == ""


# ---- documents ----
def test_docx_create_then_read_back():
    md = "# Coursework plan\n\nIntro with **bold** words.\n\n## Steps\n- Research\n- Write\n1. Submit\n\n| Task | Date |\n|---|---|\n| Draft | 4 Dec |"
    data = docs.markdown_to_docx("Coursework plan", md)
    text = docs.extract_sync("plan.docx", data)
    assert "# Coursework plan" in text and "# Steps" in text
    assert "Intro with bold words." in text and "Research" in text and "Submit" in text
    assert "Draft | 4 Dec" in text


def test_xlsx_create_then_read_back():
    data = docs.sheets_to_xlsx([{"name": "Budget", "rows": [["Item", "Cost"], ["Gym", "300000"], ["Food", 1200000]]}])
    text = docs.extract_sync("b.xlsx", data)
    assert "## Sheet: Budget" in text and "Gym\t300000" in text and "Food\t1200000" in text
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert ws["B2"].value == 300000 and ws["A1"].font.bold


def test_set_text_keeps_paragraph_style():
    from docx import Document
    d = Document()
    p = d.add_paragraph(style="List Bullet")
    p.add_run("old ").bold = True
    p.add_run("text")
    docs.set_text(p, "new text")
    assert p.text == "new text" and p.style.name == "List Bullet" and p.runs[0].bold


def test_pick_chunks_finds_the_relevant_part():
    text = ("filler " * 300 + "\n") * 20 + "The word limit is 3000 words. " + ("more filler " * 300)
    picked = docs.pick_chunks(text, "what is the word limit?", whole=5000)
    assert "word limit is 3000" in picked and len(picked) < len(text)


def test_edited_name():
    assert docs.edited_name("Essay.docx") == "Essay (edited).docx"


# ---- marketing ----
CSV = """Campaign name,Amount spent (USD),Impressions,Reach,Link clicks,Results,Purchases conversion value
Clinic leads,120.50,40000,20000,800,40,0
Promo video,80,30000,25000,150,0,0
Total,200.50,70000,45000,950,40,0
"""


def test_ads_report_metrics():
    rows = docs.table_rows("report.csv", CSV.encode())
    assert marketing.is_ads_report(rows)
    m, total, cols = marketing.metrics(rows)
    assert [r["name"] for r in m] == ["Clinic leads", "Promo video"]  # "Total" row skipped
    clinic = m[0]
    assert clinic["ctr"] == pytest.approx(2.0)
    assert clinic["cpc"] == pytest.approx(120.5 / 800)
    assert clinic["cpm"] == pytest.approx(120.5 / 40000 * 1000)
    assert clinic["cpr"] == pytest.approx(120.5 / 40)
    assert total["spend"] == pytest.approx(200.5) and total["results"] == 40
    short = marketing.short_report(m, total)
    assert "Clinic leads" in short and "Spent with 0 results: Promo video" in short


def test_number_parsing():
    assert marketing._f("1,234.50") == 1234.5
    assert marketing._f("12,5") == 12.5
    assert marketing._f("UZS 1 200 000") == 1200000
    assert marketing._f(None) == 0
