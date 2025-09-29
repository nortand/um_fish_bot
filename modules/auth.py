from typing import Optional, Literal, List, Dict, Any
import gspread
from datetime import datetime
from .sheets_manager import get_spreadsheet
from config import tz

Role = Literal["Рыбовод", "Продавец", "Администратор"]

# ===== Helpers to work with Sheets headers robustly =====

def _norm(s: str) -> str:
    return (s or "").strip().lower()

_HEADER_ALIASES: Dict[str, List[str]] = {
    "id": ["id", "user id", "userid", "ид", "телеграм id"],
    "username": ["username", "user name", "юзернейм", "ник", "никнейм"],
    "name": ["имя", "name", "fio", "фио"],
    "roles": ["роли", "роль", "roles", "role"],
    "reg_date": ["дата регистрации", "регистрация", "registration date"],
    "status": ["статус", "status"],
    "last_activity": ["последняя активность", "last activity", "activity"],
}

def _header_index(headers: List[str], key: str) -> Optional[int]:
    targets = _HEADER_ALIASES.get(key, [])
    idx = None
    for i, h in enumerate(headers):
        hn = _norm(h)
        if hn in targets:
            idx = i
            break
    return idx

def _normalize_id(val) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip().strip("'").replace(" ", "")
    if not s:
        return None
    # Попытка интерпретации как число (учитываем экспоненциальную форму и .0)
    try:
        # Если формат вроде 1.234E+09 или 1234567890.0
        if any(ch in s.lower() for ch in ("e", ".")):
            n = int(float(s))
            return str(n)
    except Exception:
        pass
    # Если только цифры (или начинается с минуса)
    digits = ''.join(ch for ch in s if ch.isdigit() or ch == '-')
    if digits:
        return digits
    return s

def get_user_role(user_id: int) -> Optional[Role]:
    sh = get_spreadsheet()
    try:
        ws = sh.worksheet("Пользователи")
    except gspread.exceptions.WorksheetNotFound:
        return None
    rows = ws.get_all_values()
    target = str(user_id)
    for row in rows[1:]:  # пропускаем заголовок
        if not row or not any(cell.strip() for cell in row):
            continue
        uid_cell = row[0] if len(row) > 0 else ""
        uid_norm = _normalize_id(uid_cell)
        if uid_norm == target:
            role = (row[3] if len(row) > 3 else "").strip()
            return role or None
    return None

def is_allowed(user_id: int, required: Role | List[Role]) -> bool:
    role = get_user_role(user_id)
    if role is None:
        return False
    if isinstance(required, list):
        return role in required
    return role == required


def get_user_ids_by_roles(roles: List[Role]) -> List[int]:
    """Возвращает список Telegram ID пользователей, у которых роль входит в roles и статус не "Деактивирован"."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    rows = ws.get_all_values()
    ids: List[int] = []
    for row in rows[1:]:
        if not row:
            continue
        uid = _normalize_id(row[0] if len(row) > 0 else "")
        role = (row[3] if len(row) > 3 else "").strip()
        status = (row[5] if len(row) > 5 else "").strip().lower()
        if uid and role in roles and status != "деактивирован":
            try:
                ids.append(int(uid))
            except Exception:
                continue
    return ids


def find_user_row(user_id: int):
    """
    Возвращает подробную информацию о найденной строке пользователя в листе "Пользователи".
    Результат: dict с ключами
      - headers: список заголовков
      - row: список ячеек найденной строки (или None)
      - row_index: индекс строки (1-based, как в Sheets) или None
      - uid_cell: исходное значение ячейки ID
      - uid_norm: нормализованный ID (как сравнивает бот)
      - role: значение из колонки "Роли" (если есть)
    """
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    rows = ws.get_all_values()
    headers = rows[0] if rows else []
    target = str(user_id)
    for i, row in enumerate(rows[1:], start=2):  # c 2-й строки (после заголовка)
        if not row or not any((cell or "").strip() for cell in row):
            continue
        uid_cell = row[0] if len(row) > 0 else ""
        uid_norm = _normalize_id(uid_cell)
        if uid_norm == target:
            role = (row[3] if len(row) > 3 else "").strip()
            return {
                "headers": headers,
                "row": row,
                "row_index": i,
                "uid_cell": uid_cell,
                "uid_norm": uid_norm,
                "role": role or None,
            }
    return {
        "headers": headers,
        "row": None,
        "row_index": None,
        "uid_cell": None,
        "uid_norm": None,
        "role": None,
    }


def _header_map(headers: List[str]) -> Dict[str, int]:
    m: Dict[str, int] = {}
    for idx, h in enumerate(headers):
        key = (h or "").strip()
        if key:
            m[key] = idx
    return m


def _row_to_dict(headers: List[str], row: List[str]) -> Dict[str, Any]:
    d: Dict[str, Any] = {}
    for i, h in enumerate(headers):
        d[h] = row[i] if i < len(row) else ""
    return d


def upsert_user(user_id: int, username: str | None, name: str | None, role: str | None = None, status: str | None = None) -> int:
    """Создаёт/обновляет пользователя в листе "Пользователи". Возвращает индекс строки (1-based).
    Работает устойчиво к разным подписи заголовков (ID/Имя/Статус и т.п.)."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    rows = ws.get_all_values()
    if not rows:
        raise RuntimeError("Лист 'Пользователи' пуст или отсутствует шапка")
    headers = rows[0]
    # Найдём индексы нужных колонок
    idx_id = _header_index(headers, "id")
    idx_username = _header_index(headers, "username")
    idx_name = _header_index(headers, "name")
    idx_roles = _header_index(headers, "roles")
    idx_status = _header_index(headers, "status")
    idx_reg = _header_index(headers, "reg_date")
    idx_last = _header_index(headers, "last_activity")
    # Ищем существующую строку по ID (если колонка ID есть)
    row_idx = None
    target = str(user_id)
    if idx_id is not None:
        for i, row in enumerate(rows[1:], start=2):
            cell = row[idx_id] if len(row) > idx_id else ""
            if _normalize_id(cell) == target:
                row_idx = i
                break
    now = datetime.now(tz()).strftime("%Y-%m-%d %H:%M")
    # Текущая строка или новая заготовка
    base = rows[row_idx-1] if row_idx else [""] * len(headers)
    line = list(base) + [""] * max(0, len(headers) - len(base))

    def set_cell(idx: Optional[int], val: str):
        if idx is not None:
            if idx >= len(line):
                line.extend([""] * (idx - len(line) + 1))
            line[idx] = val

    set_cell(idx_id, target)
    set_cell(idx_username, (username or ""))
    set_cell(idx_name, (name or ""))
    if role is not None:
        set_cell(idx_roles, role)
    if status is not None:
        set_cell(idx_status, status)
    # Если нет даты регистрации — проставим
    if idx_reg is not None:
        cur = base[idx_reg] if idx_reg < len(base) else ""
        if not cur:
            set_cell(idx_reg, now)
    set_cell(idx_last, now)

    if row_idx:
        ws.update(f"A{row_idx}:{chr(64+len(headers))}{row_idx}", [line])
        return row_idx
    else:
        ws.append_row(line, value_input_option="USER_ENTERED")
        return len(rows) + 1


def set_role(user_id: int, role: Role) -> bool:
    info = find_user_row(user_id)
    idx = info.get("row_index")
    if not idx:
        return False
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    # Колонка "Роли" — 4-я по ТЗ
    ws.update_cell(idx, 4, role)
    return True


def set_status(user_id: int, status: str) -> bool:
    info = find_user_row(user_id)
    idx = info.get("row_index")
    if not idx:
        return False
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    # Колонка "Статус" — 6-я по ТЗ
    ws.update_cell(idx, 6, status)
    return True


def update_last_activity(user_id: int) -> None:
    info = find_user_row(user_id)
    idx = info.get("row_index")
    if not idx:
        return
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    now = datetime.now(tz()).strftime("%Y-%m-%d %H:%M")
    # Колонка "Последняя активность" — 7-я по ТЗ
    ws.update_cell(idx, 7, now)


def list_pending(limit: int = 10) -> List[Dict[str, Any]]:
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    rows = ws.get_all_values()
    if not rows:
        return []
    headers = rows[0]
    idx_status = _header_index(headers, "status")
    idx_id = _header_index(headers, "id")
    idx_username = _header_index(headers, "username")
    idx_name = _header_index(headers, "name")
    out: List[Dict[str, Any]] = []
    for i, row in enumerate(rows[1:], start=2):
        st = (row[idx_status] if (idx_status is not None and len(row) > idx_status) else "")
        if _norm(st) in ("заявка", "pending"):
            d: Dict[str, Any] = {
                "row_index": i,
                "ID": row[idx_id] if (idx_id is not None and len(row) > idx_id) else "",
                "Username": row[idx_username] if (idx_username is not None and len(row) > idx_username) else "",
                "Имя": row[idx_name] if (idx_name is not None and len(row) > idx_name) else "",
                "Статус": st,
            }
            out.append(d)
            if len(out) >= limit:
                break
    return out


def request_access(user_id: int, username: str | None, name: str | None) -> int:
    return upsert_user(user_id, username, name, role=None, status="Заявка")
