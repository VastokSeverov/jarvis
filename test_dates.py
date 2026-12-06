from datetime import date, time

import pytest

import dates
import fastpath

TODAY = date(2026, 11, 25)  # a Wednesday


@pytest.mark.parametrize("text, expected", [
    # relative words, three languages
    ("today", TODAY), ("сегодня", TODAY), ("bugun", TODAY),
    ("tomorrow at 11", date(2026, 11, 26)), ("завтра", date(2026, 11, 26)), ("ertaga soat 9da", date(2026, 11, 26)),
    ("day after tomorrow", date(2026, 11, 27)), ("послезавтра", date(2026, 11, 27)), ("indinga", date(2026, 11, 27)),
    ("in 3 days", date(2026, 11, 28)), ("через 2 дня", date(2026, 11, 27)), ("3 kundan keyin", date(2026, 11, 28)),
    ("in 2 weeks", date(2026, 12, 9)), ("через неделю", date(2026, 12, 2)), ("next week", date(2026, 12, 2)),
    # weekdays (today is Wednesday)
    ("next Thursday", date(2026, 11, 26)), ("friday", date(2026, 11, 27)), ("в пятницу", date(2026, 11, 27)),
    ("jumada", date(2026, 11, 27)), ("dushanbaga", date(2026, 11, 30)), ("shanba", date(2026, 11, 28)),
    ("wednesday", date(2026, 12, 2)),  # same weekday -> next week for deadlines
    # month names
    ("Dec 4", date(2026, 12, 4)), ("4 December", date(2026, 12, 4)), ("December 4th", date(2026, 12, 4)),
    ("4 декабря", date(2026, 12, 4)), ("4-dekabr", date(2026, 12, 4)), ("15 sentyabr", date(2027, 9, 15)),
    ("March 3", date(2027, 3, 3)),  # already passed this year -> next year
    ("4 May 2027", date(2027, 5, 4)),
    # numeric, day first
    ("04.12", date(2026, 12, 4)), ("4/12/2026", date(2026, 12, 4)), ("2026-12-31", date(2026, 12, 31)),
    # nothing
    ("", None), ("asap", None), ("at 14:35", None), ("11.30", None),
])
def test_resolve_date(text, expected):
    assert dates.resolve_date(text, TODAY) == expected


def test_same_weekday_allowed_for_repeats():
    assert dates.resolve_date("every wednesday", TODAY, allow_today=True) == TODAY


@pytest.mark.parametrize("text, expected", [
    ("tomorrow at 11", time(11, 0)), ("14:35", time(14, 35)), ("3pm", time(15, 0)), ("7:30 am", time(7, 30)),
    ("12am", time(0, 0)), ("12pm", time(12, 0)), ("в 9", time(9, 0)), ("ertaga soat 9da", time(9, 0)),
    ("at 7 in the evening", time(19, 0)), ("в 7 вечера", time(19, 0)),
    ("tomorrow", None), ("in 3 days", None), ("4 декабря", None),
])
def test_resolve_time(text, expected):
    assert dates.resolve_time(text) == expected


@pytest.mark.parametrize("start, repeat, expected", [
    (date(2026, 11, 25), "daily", date(2026, 11, 26)),
    (date(2026, 11, 25), "weekly", date(2026, 12, 2)),
    (date(2026, 1, 31), "monthly", date(2026, 2, 28)),
    (date(2026, 12, 15), "monthly", date(2027, 1, 15)),
    (date(2028, 2, 29), "yearly", date(2029, 2, 28)),
])
def test_step(start, repeat, expected):
    assert dates.step(start, repeat) == expected


def test_roll_forward_and_after_done():
    # a weekly item from three weeks ago rolls to the next upcoming one
    assert dates.roll_forward(date(2026, 11, 4), "weekly", TODAY) == TODAY
    # finishing early: next occurrence is one period after its due date
    assert dates.after_done(date(2026, 11, 27), "weekly", TODAY) == date(2026, 12, 4)
    # finishing late: skip past missed ones
    assert dates.after_done(date(2026, 11, 1), "weekly", TODAY) == date(2026, 11, 29)


@pytest.mark.parametrize("text, expected", [
    ("done 3", {"intent": "done_ids", "ids": [3]}),
    ("Done #3 5, 7", {"intent": "done_ids", "ids": [3, 5, 7]}),
    ("delete 4", {"intent": "delete_ids", "ids": [4]}),
    ("удали 2", {"intent": "delete_ids", "ids": [2]}),
    ("готово 2", {"intent": "done_ids", "ids": [2]}),
    ("bajarildi 6", {"intent": "done_ids", "ids": [6]}),
    ("o'chir 6", {"intent": "delete_ids", "ids": [6]}),
    ("what do I have this week?", {"intent": "list", "scope": "week"}),
    ("what do I have today", {"intent": "list", "scope": "today"}),
    ("что у меня сегодня?", {"intent": "list", "scope": "today"}),
    ("bugun nima ishlarim bor", {"intent": "list", "scope": "today"}),
    ("show me all my tasks", {"intent": "list", "scope": "all"}),
    # these must go to the AI
    ("remind me what do I have to buy", None),
    ("add to my schedule: dentist friday", None),
    ("done with the java assignment", None),
    ("wassup", None),
    ("what's on my calendar today?", None),
    ("what do I have in my inbox", None),
    ("что у меня в календаре?", None),
])
def test_fastpath(text, expected):
    assert fastpath.match(text) == expected
