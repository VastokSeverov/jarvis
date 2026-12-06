"""Shared Google login for Gmail, Calendar and Sheets (one token.json, one login).

Scopes:
  gmail.readonly   read your email (never send/delete)
  calendar.events  read your events; create events ONLY after you tap ✅
  spreadsheets     read sheets; add rows ONLY after you tap ✅
Logins made before v7 only had Gmail: run google_login.py once to add Calendar and Sheets.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # the vastok folder
TOKEN = HERE / "token.json"
CREDENTIALS = HERE / "credentials.json"
GMAIL = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR = "https://www.googleapis.com/auth/calendar.events"
SHEETS = "https://www.googleapis.com/auth/spreadsheets"
SCOPES = [GMAIL, CALENDAR, SHEETS]


class NotConnected(Exception):
    pass


def granted():
    """The scopes your current login actually allows."""
    if not TOKEN.exists():
        return set()
    try:
        data = json.loads(TOKEN.read_text())
    except (OSError, ValueError):
        return set()
    scopes = data.get("scopes") or []
    return set(scopes.split() if isinstance(scopes, str) else scopes)


def has(scope):
    return scope in granted()


def service(api, version, scope):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    if not TOKEN.exists():
        raise NotConnected("Google isn't connected yet. Run google_login.py once (SETUP-v7.md, Part A).")
    if not has(scope):
        raise NotConnected("Your Google login doesn't include this yet. Run google_login.py again (SETUP-v7.md, Part A).")
    creds = Credentials.from_authorized_user_file(str(TOKEN), sorted(granted()))
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                raise NotConnected("Your Google login expired. Run google_login.py again (30 seconds).")
            TOKEN.write_text(creds.to_json())
        else:
            raise NotConnected("Your Google login is broken. Run google_login.py again.")
    return build(api, version, credentials=creds, cache_discovery=False)
