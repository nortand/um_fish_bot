from __future__ import annotations

from typing import List, Dict, Any, Optional

from .sheets_manager import get_spreadsheet

_TRUE_SET = {"1", "true", "yes", "да", "y", "active", "активен"}


def _to_float(x) -> float:
    try:
        return float(str(x).replace(",", "."))
    except Exception:
        return 0.0


def get_active_goods() -> List[Dict[str, Any]]:
    """Читает лист "Товары и услуги" и возвращает активные позиции как список словарей."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Товары и услуги")
    rows = ws.get_all_values()
    if not rows:
        return []
    headers = rows[0]
    out: List[Dict[str, Any]] = []
    for row in rows[1:]:
        if not row:
            continue
        d = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        active = str(d.get("Активен", "")).strip().lower() in _TRUE_SET
        if active:
            out.append(d)
    return out


def find_good_by_name(name: str) -> Optional[Dict[str, Any]]:
    name = (name or "").strip().lower()
    if not name:
        return None
    goods = get_active_goods()
    for g in goods:
        if str(g.get("Наименование", "")).strip().lower() == name:
            return g
    return None


def update_good_stock(name: str, delta: float) -> bool:
    """Изменяет колонку "Остаток" у товара на delta (может быть отрицательным)."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Товары и услуги")
    rows = ws.get_all_values()
    if not rows:
        return False
    headers = rows[0]
    name_col = None
    stock_col = None
    for i, h in enumerate(headers, start=1):
        if h.strip() == "Наименование":
            name_col = i
        if h.strip() == "Остаток":
            stock_col = i
    if not name_col or not stock_col:
        return False
    for idx, row in enumerate(rows[1:], start=2):
        val = row[name_col-1] if len(row) >= name_col else ""
        if str(val).strip().lower() == (name or "").strip().lower():
            current = _to_float(row[stock_col-1] if len(row) >= stock_col else 0)
            new_val = current + delta
            ws.update_cell(idx, stock_col, new_val)
            return True
    return False
