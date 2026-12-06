"""All settings come from .env. Only the first three are required."""
import os
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")


def _req(name):
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing {name} in .env")
    return value


def _time(name, default):
    h, m = os.getenv(name, default).split(":")
    return time(int(h), int(m))


def _float(name, default):
    return float(os.getenv(name, default))


BOT_TOKEN = _req("BOT_TOKEN")
OWNER_ID = int(_req("OWNER_ID"))
DATABASE_URL = _req("DATABASE_URL")
TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Tashkent"))
REMIND_HOUR = int(os.getenv("REMIND_HOUR", "9"))

# ---- daily rhythm ----
MORNING_TIME = _time("MORNING_TIME", "07:00")
EVENING_TIME = _time("EVENING_TIME", "22:00")
LEAVE_TIME = _time("LEAVE_TIME", "08:15")
LEAVE_DAYS = os.getenv("LEAVE_DAYS", "mon,wed,thu")            # uni days
LEAVE_CHECKLIST = os.getenv("LEAVE_CHECKLIST", "💳 debit card, 🔑 keys, 🔌 charger, 🪪 student ID")

# ---- prayers (calculated offline, Muslim World League method) ----
PRAYERS = [p.strip() for p in os.getenv("PRAYERS", "maghrib,isha").split(",") if p.strip()]
LATITUDE = _float("LATITUDE", "41.2995")      # Tashkent
LONGITUDE = _float("LONGITUDE", "69.2401")
ISHA_ANGLE = _float("ISHA_ANGLE", "17")
MAGHRIB_OFFSET = int(os.getenv("MAGHRIB_OFFSET", "0"))  # minutes, to match your prayer app
ISHA_OFFSET = int(os.getenv("ISHA_OFFSET", "0"))

# ---- health coach ----
HEIGHT_CM = _float("HEIGHT_CM", "174.5")
START_WEIGHT_KG = _float("START_WEIGHT_KG", "73")
GOAL_WEIGHT_KG = _float("GOAL_WEIGHT_KG", "80")
KCAL_TARGET = int(os.getenv("KCAL_TARGET", "2750"))       # starting estimate for a slow lean bulk
PROTEIN_TARGET = int(os.getenv("PROTEIN_TARGET", "140"))  # grams per day
GYM_DAYS = os.getenv("GYM_DAYS", "sat")

# ---- AI brain ----
# Each kind of work goes to "cloud" (Groq: fast, data goes to Groq) or "local" (Ollama: stays on this Mac).
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
ROUTES = {
    "chat": os.getenv("ROUTE_CHAT", "cloud"),        # your messages, planning, coaching, marketing
    "docs": os.getenv("ROUTE_DOCS", "cloud"),        # reading/writing your documents
    "private": os.getenv("ROUTE_PRIVATE", "local"),  # emails and anything you start with 🔒
}
for _k, _v in ROUTES.items():
    if _v not in ("cloud", "local"):
        raise SystemExit(f"ROUTE_{_k.upper()} must be cloud or local, not {_v!r}")
if "cloud" in ROUTES.values() and not LLM_API_KEY:
    if not OLLAMA_MODEL:
        raise SystemExit("Set LLM_API_KEY (Groq) or OLLAMA_MODEL in .env")
    ROUTES = {k: "local" for k in ROUTES}  # no cloud key: everything runs locally
if "local" in ROUTES.values() and not OLLAMA_MODEL:
    raise SystemExit("A route is set to local, so OLLAMA_MODEL is needed in .env")

# ---- files ----
FILES_DIR = Path(os.getenv("FILES_DIR", str(HERE / "files")))
LOG_DIR = HERE / "logs"

# ---- optional tools ----
MIRO_TOKEN = os.getenv("MIRO_TOKEN", "")
MIRO_BOARD_ID = os.getenv("MIRO_BOARD_ID", "")
