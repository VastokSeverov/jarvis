"""Messages simple enough to handle instantly, with no AI call.

match(text) returns an action dict, or None to let the AI handle it.
It is deliberately conservative: if in doubt, return None.
"""
import re

# "done 3", "done 3 5 7", "delete #4", "готово 2", "удали 2", "bajarildi 2", "o'chir 2"
IDS = re.compile(
    r"^(?P<verb>done|delete|del|remove|готово|сделал[аио]?|удали(ть)?|bajarildi|bajardim|o['ʻ`’]?chir)"
    r"\s+(?P<ids>#?\d+(?:[\s,]+#?\d+)*)\s*[.!]?$",
    re.I,
)
DONE_VERBS = ("done", "готово", "сделал", "bajar")

# questions that just want the list
LIST_PHRASES = re.compile(
    r"what do i have|what'?s on|what is on|my (tasks|agenda|schedule|plans|deadlines)|"
    r"show (me )?(my )?(tasks|list|agenda|schedule|deadlines)|^(agenda|tasks|list|plans)\??$|"
    r"что у меня|какие (у меня )?(планы|дела|задачи)|мои (задачи|дела|планы)|покажи (задачи|дела|список)|"
    r"nima (ishlarim|rejalarim|bor)|rejalarim|vazifalarim|ishlarim",
    re.I,
)
# if any of these appear, the user is adding something, not asking for the list
ADD_WORDS = re.compile(
    r"remind|add|save|due|birthday|напомни|добав|запиши|день рождения|eslat|qo['ʻ`’]?sh|yoz|tug['ʻ`’]?ilgan",
    re.I,
)
# mentions of a connected app: let the AI route it ("what's on my calendar?" is not the task list)
APP_WORDS = re.compile(
    r"calendar|meeting|zoom|\bmeet\b|email|mail|inbox|notion|github|repo|sheet|budget|ads?\b|campaign|miro|telegram|"
    r"календар|встреч|почт|письм|реклам|taqvim|uchrashuv|pochta|xat|reklama",
    re.I,
)
SCOPE_TODAY = re.compile(r"today|tonight|сегодня|bugun", re.I)
SCOPE_ALL = re.compile(r"\ball\b|everything|всё|все\b|barcha|hammasi", re.I)


def match(text):
    t = (text or "").strip()
    if not t:
        return None

    m = IDS.match(t)
    if m:
        ids = [int(x) for x in re.findall(r"\d+", m["ids"])]
        verb = m["verb"].lower()
        return {"intent": "done_ids" if verb.startswith(DONE_VERBS) else "delete_ids", "ids": ids}

    if len(t) <= 80 and LIST_PHRASES.search(t) and not ADD_WORDS.search(t) and not APP_WORDS.search(t):
        if SCOPE_TODAY.search(t):
            scope = "today"
        elif SCOPE_ALL.search(t):
            scope = "all"
        else:
            scope = "week"
        return {"intent": "list", "scope": scope}
    return None
