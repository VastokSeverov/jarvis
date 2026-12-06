from datetime import datetime, timedelta, timezone

import pytest

import scout
from tools import meta_ads as meta
from tools import telegram_user as tu


@pytest.mark.parametrize("text, expected", [
    ("Coursework 1 deadline is 4 December at 23:59", True),
    ("Reminder: BIS exam next Monday in room 204", True),
    ("Курсовую сдать до 10.12", True),
    ("Ertaga imtihon bor, soat 9da", True),
    ("Submission via Turnitin closes tonight", True),
    ("hello guys how are you", False),
    ("who has the lecture slides?", False),
    ("deadline", False),                    # too short
    ("the exam was really hard lol", False),  # no date words
])
def test_scout_prefilter(text, expected):
    assert scout.worth_checking(text) is expected


def test_scout_duplicate_titles():
    from datetime import date
    items = [{"title": "BIS: Coursework 1 submission", "due_date": date(2026, 12, 4)}]
    assert scout._already_listed("Coursework 1 submission", date(2026, 12, 4), items)
    assert not scout._already_listed("Coursework 1 submission", date(2026, 12, 11), items)
    assert not scout._already_listed("Marketing exam", date(2026, 12, 4), items)


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def _d(name, hours, **kw):
    base = {"name": name, "is_user": True, "is_bot": False, "is_self": False, "muted": False,
            "last_out": False, "last_date": NOW - timedelta(hours=hours)}
    base.update(kw)
    return base


def test_waiting_for_reply():
    dialogs = [
        _d("Aziz", 5), _d("Mom", 0.5), _d("Old chat", 100),
        _d("I replied", 2, last_out=True), _d("A bot", 1, is_bot=True), _d("Muted guy", 1, muted=True),
        _d("Saved Messages", 1, is_self=True), _d("Uni group", 1, is_user=False),
    ]
    assert tu.waiting_for_reply(dialogs, NOW) == [("Mom", 0.5), ("Aziz", 5.0)]
    assert tu.ago(0.5) == "30 min" and tu.ago(5) == "5 h" and tu.ago(50) == "2 d"


def test_meta_insights_to_rows_and_metrics():
    import marketing
    data = [
        {"campaign_name": "Clinic leads", "spend": "120.50", "impressions": "40000", "reach": "20000", "inline_link_clicks": "800",
         "actions": [{"action_type": "link_click", "value": "800"}, {"action_type": "lead", "value": "40"}]},
        {"campaign_name": "Shop sales", "spend": "50", "impressions": "10000", "reach": "8000", "inline_link_clicks": "300",
         "actions": [{"action_type": "purchase", "value": "5"}], "action_values": [{"action_type": "purchase", "value": "250"}]},
    ]
    rows, rtype = meta.insights_to_rows(data)
    assert rtype == "lead"                       # results = leads, not clicks
    assert rows[0]["Results"] == 40 and rows[1]["Results"] == 5
    m, total, _ = marketing.metrics(rows)
    shop = next(r for r in m if r["name"] == "Shop sales")
    assert shop["roas"] == pytest.approx(5.0) and shop["cpr"] == pytest.approx(10.0)
    assert total["spend"] == pytest.approx(170.5)


def test_budget_safety():
    assert meta.to_minor(15.5, "USD") == 1550
    assert meta.to_minor(150000, "UZS") is None          # unknown minor units: refuse
    assert meta.from_minor("2000", "USD") == 20.0
    assert meta.budget_check(20, 40) is None
    assert "2x" in meta.budget_check(20, 41)
    assert meta.budget_check(20, 0)


def test_find_campaign():
    camps = [{"name": "Clinic leads Nov"}, {"name": "Promo video test"}]
    assert meta.find_campaign(camps, "clinic")["name"] == "Clinic leads Nov"
    assert meta.find_campaign(camps, "promo vidoe")["name"] == "Promo video test"
    assert meta.find_campaign(camps, "something else entirely") is None
