from typing import Optional, Literal, List, Dict, Any
import gspread
from datetime import datetime
from .sheets_manager import get_spreadsheet
from config import tz

Role = Literal["Рыбовод", "Продавец", "Администратор"]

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
    """Создаёт/обновляет пользователя в листе "Пользователи". Возвращает индекс строки (1-based)."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Пользователи")
    rows = ws.get_all_values()
    if not rows:
        raise RuntimeError("Лист 'Пользователи' пуст или отсутствует шапка")
    headers = rows[0]
    hm = _header_map(headers)
    row_idx = None
    target = str(user_id)
    for i, row in enumerate(rows[1:], start=2):
        if _normalize_id(row[0] if row else None) == target:
            row_idx = i
            break
    now = datetime.now(tz()).strftime("%Y-%m-%d %H:%M")
    # Подготовим значения
    current = _row_to_dict(headers, rows[row_idx-1]) if row_idx else {h: "" for h in headers}
    current["ID"] = target
    current["Username"] = (username or "")
    current["Имя"] = (name or "")
    if role is not None:
        current["Роли"] = role
    if status is not None:
        current["Статус"] = status
    if not current.get("Дата регистрации"):
        current["Дата регистрации"] = now
    current["Последняя активность"] = now
    # Сформируем линию по порядку заголовков
    line = [current.get(h, "") for h in headers]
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
    out: List[Dict[str, Any]] = []
    for i, row in enumerate(rows[1:], start=2):
        d = _row_to_dict(headers, row)
        if (d.get("Статус", "").strip().lower() in ("заявка", "pending")):
            d["row_index"] = i
            out.append(d)
        if len(out) >= limit:
            break
    return out


def request_access(user_id: int, username: str | None, name: str | None) -> int:
    return upsert_user(user_id, username, name, role=None, status="Заявка")
