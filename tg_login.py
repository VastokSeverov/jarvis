"""Connect your own Telegram account to Vastok (read-only). Run once:  .venv/bin/python tg_login.py

You'll be asked for your phone number (+998...), then the login code Telegram sends you in the app,
then your 2-step password if you have one. Nothing is sent from your account.
"""
import asyncio
import sys

sys.argv = sys.argv[:1]
from tools import telegram_user as tu  # noqa: E402

if not (tu.API_ID and tu.API_HASH):
    raise SystemExit("Put TG_API_ID and TG_API_HASH (from my.telegram.org) in .env first.")


async def main():
    client = tu.make_client()
    await client.start()  # asks for phone, code and password in this window
    me = await client.get_me()
    print(f"\n✅ Connected as {me.first_name} (@{me.username or '-'}). Session saved to {tu.SESSION}.session")
    print("Keep that file private: it is a key to your Telegram account. Now run ./restart-mac.sh")
    await client.disconnect()

asyncio.run(main())
