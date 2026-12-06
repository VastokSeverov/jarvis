import base64

from tools import gmail
import tldr


def test_find_url():
    assert tldr.find_url("look at https://example.com/a?b=1, nice") == "https://example.com/a?b=1"
    assert tldr.find_url("no link here") is None


def test_wants_tldr():
    assert tldr.wants_tldr("https://example.com/post") == ("url", "https://example.com/post")
    assert tldr.wants_tldr("tldr https://example.com/post") == ("url", "https://example.com/post")
    assert tldr.wants_tldr("кратко https://x.uz/a") == ("url", "https://x.uz/a")
    assert tldr.wants_tldr("qisqacha https://x.uz/a") == ("url", "https://x.uz/a")
    # a link inside a normal request is NOT a summary request
    assert tldr.wants_tldr("remind me to read https://example.com tomorrow") is None
    long = "word " * 200
    assert tldr.wants_tldr(long) == ("text", long.strip())
    assert tldr.wants_tldr("short message") is None
    assert tldr.wants_tldr("x" * 400, forwarded=True)[0] == "text"
    # a long message that starts with an instruction goes to the normal brain
    assert tldr.wants_tldr("remind me about all of these: " + "task " * 200) is None


def test_html_to_text_drops_junk():
    html = """<html><head><title>My Post</title><style>.a{}</style></head>
    <body><nav>Home | About</nav><h1>Big news</h1><p>First &amp; important paragraph.</p>
    <script>alert(1)</script><footer>(c) 2026</footer></body></html>"""
    title, text = tldr.html_to_text(html)
    assert title == "My Post"
    assert "Big news" in text and "First & important paragraph." in text
    for junk in ("Home | About", "alert", "(c) 2026", ".a{}"):
        assert junk not in text


def _b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def test_email_body_prefers_plain_text():
    payload = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": _b64("Hello, the exam is on Friday.")}},
        {"mimeType": "text/html", "body": {"data": _b64("<p>Hello HTML</p>")}},
    ]}
    assert gmail.body_text(payload) == "Hello, the exam is on Friday."


def test_email_body_html_fallback_and_nested():
    payload = {"mimeType": "multipart/mixed", "parts": [
        {"mimeType": "multipart/alternative", "parts": [
            {"mimeType": "text/html", "body": {"data": _b64("<div>Привет, <b>дедлайн</b> завтра</div>")}},
        ]},
    ]}
    assert "дедлайн" in gmail.body_text(payload)


def test_inbox_text():
    assert gmail.inbox_text([]) == "📭 No matching emails."
    out = gmail.inbox_text([{"from": "Uni", "subject": "Exam"}])
    assert "1. Uni: Exam" in out
