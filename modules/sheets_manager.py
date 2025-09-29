import gspread
from google.oauth2.service_account import Credentials
from typing import Optional
from config import GOOGLE_SHEETS_CREDENTIALS_DICT, SPREADSHEET_ID

_scopes = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

_gc: Optional[gspread.Client] = None
_sh: Optional[gspread.Spreadsheet] = None

def get_client() -> gspread.Client:
    global _gc
    if _gc is None:
        if not GOOGLE_SHEETS_CREDENTIALS_DICT:
            raise RuntimeError(
                "Не заданы Google креденшлы. Заполните GOOGLE_SHEETS_CREDENTIALS или GOOGLE_SHEETS_CREDENTIALS_FILE в .env"
            )
        creds = Credentials.from_service_account_info(
            GOOGLE_SHEETS_CREDENTIALS_DICT, scopes=_scopes
        )
        _gc = gspread.authorize(creds)
    return _gc

def get_spreadsheet() -> gspread.Spreadsheet:
    global _sh
    if _sh is None:
        if not SPREADSHEET_ID:
            raise RuntimeError("GOOGLE_SPREADSHEET_ID не задан в .env")
        _sh = get_client().open_by_key(SPREADSHEET_ID)
    return _sh

def ensure_sheets():
    sh = get_spreadsheet()
    need = [
        "Водоемы",
        "Продажи",
        "Склад икры",
        "Товары и услуги",
        "Пользователи",
    ]
    have = {ws.title for ws in sh.worksheets()}
    for title in need:
        if title not in have:
            sh.add_worksheet(title=title, rows=1000, cols=20)
