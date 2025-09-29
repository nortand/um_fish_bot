from __future__ import annotations

from typing import Optional
from datetime import datetime

from .sheets_manager import get_spreadsheet
from config import tz


def _to_float(x) -> float:
    try:
        return float(str(x).replace(",", "."))
    except Exception:
        return 0.0


def get_avg_cost_per_kg(species: str) -> float:
    """Возвращает последнюю известную себестоимость за кг для вида рыбы из листа "Склад икры"."""
    sh = get_spreadsheet()
    ws = sh.worksheet("Склад икры")
    rows = ws.get_all_values()
    if not rows:
        return 0.0
    headers = rows[0]
    col_species = headers.index("Вид рыбы") if "Вид рыбы" in headers else -1
    col_cpk = headers.index("Себестоимость за кг") if "Себестоимость за кг" in headers else -1
    if col_species == -1 or col_cpk == -1:
        return 0.0
    last = None
    for row in rows[1:]:
        if len(row) <= max(col_species, col_cpk):
            continue
        if str(row[col_species]).strip().lower() == species.strip().lower():
            cpk = _to_float(row[col_cpk])
            if cpk > 0:
                last = cpk
    return last or 0.0


def append_caviar_movement(species: str, action: str, qty_kg: float, cost_per_kg: float | None = None, note: str | None = None) -> None:
    sh = get_spreadsheet()
    ws = sh.worksheet("Склад икры")
    now = datetime.now(tz())
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        species,
        action,
        qty_kg,
        (cost_per_kg or ""),
        "",  # Остаток на складе (можно не заполнять — посчитают формулами в таблице)
        (note or ""),
    ]
    ws.append_row(row, value_input_option="USER_ENTERED")
