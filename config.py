import os
import json
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

# Загружаем .env (если есть)
load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
SPREADSHEET_ID = os.getenv("GOOGLE_SPREADSHEET_ID")
TIMEZONE = os.getenv("TIMEZONE", "Europe/Kyiv")
PORT = int(os.getenv("PORT", "8080"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "")
KEEPALIVE_INTERVAL_MIN = int(os.getenv("KEEPALIVE_INTERVAL_MIN", "10"))

# Настройка водоемов (можно задать через переменную окружения PONDS="Ставок 1,Ставок 2,...")
_PONDS_STR = os.getenv("PONDS", "Ставок 1,Ставок 2,Ставок 3,Ставок 4,Бассейн 1,Бассейн 2,Бассейн 3,Бассейн 4")
PONDS = [p.strip() for p in _PONDS_STR.split(",") if p.strip()]

# Справочник видов рыбы (можно задать через переменную окружения FISH_SPECIES="Осетр,Форель,Карп,...")
_FISH_STR = os.getenv("FISH_SPECIES", "Осетр,Форель,Карп,Амур,Толстолоб,Раки,Креветка")
FISH_SPECIES = [f.strip() for f in _FISH_STR.split(",") if f.strip()]

# Времена напоминаний (часы через запятую, локальная TZ)
_REM_TIMES = os.getenv("REMINDER_HOURS", "9,17")
try:
    REMINDER_HOURS = [int(h.strip()) for h in _REM_TIMES.split(",") if h.strip()]
except Exception:
    REMINDER_HOURS = [9, 17]

# Включение/выключение напоминаний (0/1, false/true)
def _env_bool(name: str, default: str = "0") -> bool:
    v = os.getenv(name, default)
    if v is None:
        return False
    s = str(v).strip().lower()
    return s in ("1", "true", "yes", "y", "on")

REMINDERS_ENABLED = _env_bool("REMINDERS_ENABLED", "0")

# Креденшлы к Google Sheets: либо из переменной со строкой JSON,
# либо из файла, путь к которому указан в GOOGLE_SHEETS_CREDENTIALS_FILE
_creds_json = os.getenv("GOOGLE_SHEETS_CREDENTIALS")
_creds_file = os.getenv("GOOGLE_SHEETS_CREDENTIALS_FILE")

GOOGLE_SHEETS_CREDENTIALS_DICT = None
if _creds_json and _creds_json.strip():
    try:
        GOOGLE_SHEETS_CREDENTIALS_DICT = json.loads(_creds_json)
    except json.JSONDecodeError:
        raise RuntimeError("GOOGLE_SHEETS_CREDENTIALS задана, но не похоже на JSON")
elif _creds_file and os.path.isfile(_creds_file):
    with open(_creds_file, "r", encoding="utf-8") as f:
        GOOGLE_SHEETS_CREDENTIALS_DICT = json.load(f)


def tz():
    try:
        return ZoneInfo(TIMEZONE)
    except Exception:
        return ZoneInfo("UTC")
