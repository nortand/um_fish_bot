from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import pandas as pd
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    CommandHandler,
    filters,
)

from config import tz
from .sheets_manager import get_spreadsheet
from .auth import is_allowed
from .menus import show_main_menu

# Тип и период отчёта
SELECT_TYPE, SELECT_PERIOD, INPUT_FROM, INPUT_TO = range(4)

REPORT_TYPES = [
    "Отчет по продажам",
    "Финансовая сводка",
    "Сводка по водоемам",
    "Складские остатки",
]

PERIOD_PRESETS = [
    "Сегодня",
    "Неделя",
    "Месяц",
    "Произвольный",
]


@dataclass
class ReportState:
    rtype: Optional[str] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None


def _kb(items: List[str]) -> ReplyKeyboardMarkup:
    rows: List[List[str]] = []
    row: List[str] = []
    for name in items:
        row.append(name)
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append(["🏠 Главное меню", "Отмена"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _parse_date(text: str) -> datetime:
    # Ожидаем YYYY-MM-DD
    return datetime.strptime(text.strip(), "%Y-%m-%d").replace(tzinfo=tz())


def _period_from_preset(preset: str) -> Tuple[datetime, datetime]:
    now = datetime.now(tz())
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if preset == "Сегодня":
        return today, today + timedelta(days=1) - timedelta(seconds=1)
    if preset == "Неделя":
        start = today - timedelta(days=6)
        return start, today + timedelta(days=1) - timedelta(seconds=1)
    if preset == "Месяц":
        start = (today.replace(day=1))
        return start, today + timedelta(days=1) - timedelta(seconds=1)
    # По умолчанию — сегодня
    return today, today + timedelta(days=1) - timedelta(seconds=1)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Администратор", "Рыбовод", "Продавец"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Отчеты'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["report"] = ReportState()
    await update.message.reply_text("Выберите вид отчета:", reply_markup=_kb(REPORT_TYPES))
    return SELECT_TYPE


async def select_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    if txt in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if txt not in REPORT_TYPES:
        await update.message.reply_text("Выберите вариант из списка:", reply_markup=_kb(REPORT_TYPES))
        return SELECT_TYPE
    rs: ReportState = context.user_data.get("report")  # type: ignore
    rs.rtype = txt
    await update.message.reply_text("Выберите период:", reply_markup=_kb(PERIOD_PRESETS))
    return SELECT_PERIOD


async def select_period(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    if txt in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    rs: ReportState = context.user_data.get("report")  # type: ignore
    if txt == "Произвольный":
        await update.message.reply_text("Введите дату начала в формате YYYY-MM-DD:", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
        return INPUT_FROM
    if txt not in PERIOD_PRESETS:
        await update.message.reply_text("Выберите период из списка:", reply_markup=_kb(PERIOD_PRESETS))
        return SELECT_PERIOD
    d1, d2 = _period_from_preset(txt)
    rs.date_from, rs.date_to = d1, d2
    return await _run_report(update, context)


async def input_from(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    if txt in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        d1 = _parse_date(txt)
    except Exception:
        await update.message.reply_text("Неверный формат. Пример: 2025-09-28")
        return INPUT_FROM
    rs: ReportState = context.user_data.get("report")  # type: ignore
    rs.date_from = d1
    await update.message.reply_text("Введите дату окончания в формате YYYY-MM-DD:", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_TO


async def input_to(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    if txt in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        d2 = _parse_date(txt).replace(hour=23, minute=59, second=59)
    except Exception:
        await update.message.reply_text("Неверный формат. Пример: 2025-09-30")
        return INPUT_TO
    rs: ReportState = context.user_data.get("report")  # type: ignore
    rs.date_to = d2
    return await _run_report(update, context)


def _to_datetime(series: pd.Series) -> pd.Series:
    # Ожидается формат YYYY-MM-DD в колонке "Дата"
    return pd.to_datetime(series, errors="coerce")


def _to_float(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.replace(",", ".", regex=False), errors="coerce")


async def _run_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rs: ReportState = context.user_data.get("report")  # type: ignore
    if not rs or not rs.rtype or not rs.date_from or not rs.date_to:
        await update.message.reply_text("Недостаточно данных для отчета.")
        return ConversationHandler.END

    sh = get_spreadsheet()
    rtype = rs.rtype
    d1 = rs.date_from
    d2 = rs.date_to

    try:
        if rtype in ("Отчет по продажам", "Финансовая сводка"):
            ws = sh.worksheet("Продажи")
            records = ws.get_all_records()
            if not records:
                await update.message.reply_text("В выбранный период продаж нет.")
                return ConversationHandler.END
            df = pd.DataFrame(records)
            if "Дата" not in df.columns:
                await update.message.reply_text("В листе 'Продажи' отсутствует колонка 'Дата'.")
                return ConversationHandler.END
            df["Дата_dt"] = _to_datetime(df["Дата"]).dt.tz_localize(tz()) if df["Дата"].dtype == "datetime64[ns]" else _to_datetime(df["Дата"]).dt.tz_localize(tz(), nonexistent="shift_forward", ambiguous="NaT")
            mask = (df["Дата_dt"] >= d1) & (df["Дата_dt"] <= d2)
            dff = df.loc[mask].copy()
            if dff.empty:
                await update.message.reply_text("В выбранный период продаж нет.")
                return ConversationHandler.END
            # Числовые поля
            for col in ["Сумма", "Себестоимость", "Прибыль", "Вес (кг)", "Количество"]:
                if col in dff.columns:
                    dff[col] = _to_float(dff[col])
            total_amount = dff.get("Сумма", pd.Series(dtype=float)).sum(skipna=True)
            total_cost = dff.get("Себестоимость", pd.Series(dtype=float)).sum(skipna=True)
            total_profit = dff.get("Прибыль", pd.Series(dtype=float)).sum(skipna=True)
            total_rows = len(dff)
            by_kind = dff.groupby(dff.get("Тип продукции", pd.Series(["—"]*len(dff)))).size().sort_values(ascending=False)
            lines = [
                f"Отчет: {rtype}",
                f"Период: {d1.date()} — {d2.date()}",
                f"Записей: {total_rows}",
                f"Выручка: {total_amount:.2f}",
                f"Себестоимость: {total_cost:.2f}",
                f"Прибыль: {total_profit:.2f}",
            ]
            if not by_kind.empty:
                top = by_kind.head(5)
                lines.append("ТОП по типам (по числу продаж):")
                for k, v in top.items():
                    lines.append(f"- {k}: {v}")
            await update.message.reply_text("\n".join(lines))
            return ConversationHandler.END

        if rtype == "Сводка по водоемам":
            ws = sh.worksheet("Водоемы")
            records = ws.get_all_records()
            if not records:
                await update.message.reply_text("В выбранный период записей нет.")
                return ConversationHandler.END
            df = pd.DataFrame(records)
            if "Дата" not in df.columns:
                await update.message.reply_text("В листе 'Водоемы' отсутствует колонка 'Дата'.")
                return ConversationHandler.END
            df["Дата_dt"] = _to_datetime(df["Дата"]).dt.tz_localize(tz(), nonexistent="shift_forward", ambiguous="NaT")
            mask = (df["Дата_dt"] >= d1) & (df["Дата_dt"] <= d2)
            dff = df.loc[mask].copy()
            if dff.empty:
                await update.message.reply_text("В выбранный период записей нет.")
                return ConversationHandler.END
            # Группировка по водоёмам и действиям
            by_pond = dff.groupby("Водоем")["Действие"].value_counts().unstack(fill_value=0)
            # Последние показатели воды
            water_cols = ["Температура воды", "Кислород"]
            last_water = dff.dropna(subset=water_cols)
            summary_lines = [f"Сводка по водоемам: {d1.date()} — {d2.date()}"]
            for pond, row in by_pond.sort_index().iterrows():
                actions = ", ".join([f"{act}: {int(cnt)}" for act, cnt in row.sort_values(ascending=False).items() if cnt > 0])
                lw = last_water[last_water["Водоем"] == pond].tail(1)
                if not lw.empty:
                    t = lw["Температура воды"].iloc[0]
                    o2 = lw["Кислород"].iloc[0]
                    summary_lines.append(f"- {pond}: {actions} | Последняя вода: t={t}, O2={o2}")
                else:
                    summary_lines.append(f"- {pond}: {actions}")
            text = "\n".join(summary_lines)
            if len(text) > 3500:
                text = text[:3490] + "..."
            await update.message.reply_text(text)
            return ConversationHandler.END

        if rtype == "Складские остатки":
            # Пробуем собрать остатки из листа "Склад икры"
            try:
                ws = sh.worksheet("Склад икры")
            except Exception:
                await update.message.reply_text("Лист 'Склад икры' не найден.")
                return ConversationHandler.END
            records = ws.get_all_records()
            if not records:
                await update.message.reply_text("Данных по складу нет.")
                return ConversationHandler.END
            df = pd.DataFrame(records)
            # Если есть явная колонка Остаток на складе — суммируем по виду
            if "Остаток на складе" in df.columns:
                df["Остаток на складе"] = _to_float(df["Остаток на складе"]).fillna(0)
                by_fish = df.groupby("Вид рыбы")["Остаток на складе"].last()
                lines = ["Складские остатки по икре:"]
                for fish, rest in by_fish.items():
                    lines.append(f"- {fish}: {rest:.2f} кг")
                await update.message.reply_text("\n".join(lines))
                return ConversationHandler.END
            else:
                # Иначе агрегируем Количество (кг) по действиям (приход/расход) если есть колонка Действие
                qty_col = "Количество (кг)" if "Количество (кг)" in df.columns else None
                if not qty_col:
                    await update.message.reply_text("Не удалось определить структуру листа 'Склад икры'.")
                    return ConversationHandler.END
                df[qty_col] = _to_float(df[qty_col]).fillna(0)
                # Простое суммирование по виду
                by_fish = df.groupby("Вид рыбы")[qty_col].sum()
                lines = ["Остатки (сумма движений), кг:"]
                for fish, rest in by_fish.items():
                    lines.append(f"- {fish}: {rest:.2f} кг")
                await update.message.reply_text("\n".join(lines))
                return ConversationHandler.END

        await update.message.reply_text("Этот тип отчёта пока не реализован.")
        return ConversationHandler.END
    except Exception as e:
        await update.message.reply_text(f"Ошибка формирования отчета: {e}")
        return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("report", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^📀 Отчеты$"), start_flow)],
        states={
            SELECT_TYPE: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_type),
            ],
            SELECT_PERIOD: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_period),
            ],
            INPUT_FROM: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_from),
            ],
            INPUT_TO: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_to),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex(r"^(Отмена|отмена)$"), cancel),
            MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
        ],
        name="reports",
        persistent=False,
    )
