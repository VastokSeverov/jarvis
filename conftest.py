import os

# dummy settings so modules import without a real .env (tests never touch the network)
for k, v in {"BOT_TOKEN": "1:x", "OWNER_ID": "1", "DATABASE_URL": "postgresql://x", "OLLAMA_MODEL": "test",
             "LLM_API_KEY": "", "TZ_NAME": "Asia/Tashkent"}.items():
    os.environ.setdefault(k, v)
