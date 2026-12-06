"""Connect Google (Gmail read-only, Calendar, Sheets). Run once:  .venv/bin/python google_login.py

A browser opens: pick your Google account, tick ALL the boxes, Continue.
"Google hasn't verified this app" is normal for your own app: click Continue.
Run it again whenever Vastok says your Google login expired.
"""
from google_auth_oauthlib.flow import InstalledAppFlow

from tools._google import CREDENTIALS, SCOPES, TOKEN

if not CREDENTIALS.exists():
    raise SystemExit(f"credentials.json not found. Put it here: {CREDENTIALS}")

flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
creds = flow.run_local_server(port=0, prompt="consent")
TOKEN.write_text(creds.to_json())
got = set(creds.scopes or [])
names = {"gmail.readonly": "Gmail (read)", "calendar.events": "Calendar", "spreadsheets": "Sheets"}
print("Connected: " + ", ".join(n for k, n in names.items() if any(s.endswith(k) for s in got)))
missing = [n for k, n in names.items() if not any(s.endswith(k) for s in got)]
if missing:
    print("⚠️ Not allowed: " + ", ".join(missing) + ". Run again and tick every box if you want them.")
print("Now run ./restart-mac.sh")
