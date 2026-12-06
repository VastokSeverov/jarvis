"""Connect your Outlook student email (read-only). Run once:  .venv/bin/python outlook_login.py

It shows a short code. Open https://microsoft.com/devicelogin on any device, type the code,
and sign in with your Westminster student account.
"""
import json

from tools import outlook as ol

if not ol.CLIENT_ID:
    raise SystemExit("Put MS_CLIENT_ID in .env first (SETUP-v6.md, Part B).")

app, cache = ol._app()
flow = app.initiate_device_flow(scopes=ol.SCOPES)
if "user_code" not in flow:
    raise SystemExit("Microsoft refused to start the login:\n" + json.dumps(flow, indent=2))
print("\n" + flow["message"] + "\n")
result = app.acquire_token_by_device_flow(flow)
if "access_token" not in result:
    err = result.get("error_description", str(result))
    if "AADSTS65001" in err or "admin" in err.lower():
        raise SystemExit("❌ Westminster requires admin approval for outside apps, so Outlook can't connect directly.\n"
                         "Use the forwarding fallback in SETUP-v6.md, Part B4.\n\nDetails: " + err[:400])
    raise SystemExit("❌ Login failed: " + err[:600])
ol.CACHE.write_text(cache.serialize())
print("✅ Outlook connected (read-only). Now run ./restart-mac.sh")
