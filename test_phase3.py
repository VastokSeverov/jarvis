from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from tools import gcalendar as cal
from tools import github as gh
from tools import gsheets as sh
from tools import notion as nt
from tools import outlook as ol

TZ = ZoneInfo("Asia/Tashkent")


def test_join_link_sources():
    assert cal.join_link({"hangoutLink": "https://meet.google.com/abc-defg-hij"}) == "https://meet.google.com/abc-defg-hij"
    assert cal.join_link({"location": "Join: https://us02web.zoom.us/j/123456789?pwd=xyz."}) == "https://us02web.zoom.us/j/123456789?pwd=xyz"
    assert cal.join_link({"description": "Teams https://teams.microsoft.com/l/meetup-join/19%3a"}).startswith("https://teams.microsoft.com/l/meetup")
    assert cal.join_link({"location": "Room 204"}) is None


def test_event_line_and_body():
    ev = {"summary": "BIS seminar", "start": {"dateTime": "2026-11-30T04:00:00Z"}, "hangoutLink": "https://meet.google.com/x"}
    assert cal.event_line(ev, TZ) == "🎥 09:00 BIS seminar\n   https://meet.google.com/x"
    assert cal.event_line({"summary": "Holiday", "start": {"date": "2026-12-08"}}, TZ) == "📅 all day Holiday"
    b = cal.event_body("Gym", date(2026, 11, 28), time(10, 0), 90)
    assert b["start"]["dateTime"] == "2026-11-28T10:00:00" and b["end"]["dateTime"] == "2026-11-28T11:30:00"
    assert cal.event_body("Exam", date(2026, 12, 4))["end"] == {"date": "2026-12-05"}


def test_sheet_ids_and_rows():
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd/edit#gid=0"
    assert sh.sheet_id(url) == "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd"
    names = sh.named_sheets(f"budget={url}, gym=https://docs.google.com/spreadsheets/d/2ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ/edit")
    assert set(names) == {"budget", "gym"}
    assert sh.parse_row("28.11 | Gym | 300000") == ["28.11", "Gym", "300000"]
    assert sh.parse_row("a; b ;c") == ["a", "b", "c"]


def test_notion_helpers():
    assert nt.page_id("https://www.notion.so/My-Notes-0123456789abcdef0123456789abcdef") == "0123456789abcdef0123456789abcdef"
    assert nt.page_id("01234567-89ab-cdef-0123-456789abcdef") == "0123456789abcdef0123456789abcdef"
    assert nt.page_id("no id here") is None
    page = {"object": "page", "properties": {"Name": {"type": "title", "title": [{"plain_text": "Lecture 5"}]}}}
    assert nt.title_of(page) == "Lecture 5"
    assert nt.title_of({"object": "data_source", "title": [{"plain_text": "Tasks DB"}]}) == "Tasks DB"
    blocks = nt.markdown_to_blocks("# Title\nSome text **bold**\n- item\n1. first\n- [x] done task\n- [ ] open task")
    assert [b["type"] for b in blocks] == ["heading_1", "paragraph", "bulleted_list_item", "numbered_list_item", "to_do", "to_do"]
    assert blocks[4]["to_do"]["checked"] is True and blocks[5]["to_do"]["checked"] is False
    assert nt.blocks_to_text(blocks).splitlines()[0] == "# Title"
    long = nt._rich("x" * 4500)
    assert [len(r["text"]["content"]) for r in long] == [2000, 2000, 500]


def test_github_repo_names():
    repos = [{"name": "vastok", "full_name": "me/vastok"}, {"name": "portfolio-site", "full_name": "me/portfolio-site"}]
    assert gh.repo_full_name("explain my vastok repo", "me", repos) == "me/vastok"
    assert gh.repo_full_name("https://github.com/someone/cool.git", "me", repos) == "someone/cool"
    assert gh.repo_full_name("other/thing", "me", repos) == "other/thing"
    assert gh.repo_full_name("portfolio", "me", repos) == "me/portfolio-site"
    tree = gh.tree_summary(["src/a.py", "node_modules/x/y.js", ".venv/lib/z.py", "README.md"])
    assert tree == "src/a.py\nREADME.md"


def test_apple_mail_parsing():
    out = ("1234\x1eCW1 deadline moved\x1e\"Dr. Smith\" <smith@wiut.uz>\x1e2026-11-28\x1efalse\x1eThe deadline is now 11 December.\x1d"
           "1235\x1eNewsletter\x1enews@wiut.uz\x1e2026-11-27\x1etrue\x1eHello\x1d")
    mails = ol.parse_apple(out)
    assert len(mails) == 2
    assert mails[0]["from"] == "Dr. Smith" and mails[0]["unread"] and "11 December" in mails[0]["body"]
    assert mails[1]["from"] == "news@wiut.uz" and not mails[1]["unread"]
    assert ol._matches(mails[0], "deadline smith") and not ol._matches(mails[0], "exam")
