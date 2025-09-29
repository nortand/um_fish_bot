from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    CommandHandler,
    filters,
)

from config import tz, PONDS, FISH_SPECIES
from .sheets_manager import get_spreadsheet
from .auth import is_allowed
from .menus import show_main_menu

# Состояния диалога
SELECT_POND, SELECT_FISH, INPUT_QTY, INPUT_WEIGHT, INPUT_COST, INPUT_NOTE = range(6)

@dataclass
class StockData:
    pond: str | None = None
    fish: str | None = None
    qty: int | None = None
    weight: float | None = None
    cost: float | None = None
    note: str | None = None


def _kb(items: List[str], with_cancel: bool = True) -> ReplyKeyboardMarkup:
    rows: List[List[str]] = []
    row: List[str] = []
    for name in items:
        row.append(name)
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if with_cancel:
        rows.append(["🏠 Главное меню", "Отмена"])  # кнопки
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _parse_int(text: str) -> int:
    t = (text or "").strip().replace(" ", "")
    return int(t)


def _parse_float(text: str) -> float:
    t = (text or "").strip().replace(",", ".")
    return float(t)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Рыбовод", "Администратор"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Зарыбление'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["stock_data"] = StockData()
    await update.message.reply_text("Выберите водоём:", reply_markup=_kb(PONDS))
    return SELECT_POND


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name == "Отмена":
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb(PONDS))
        return SELECT_POND
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    sd.pond = name
    await update.message.reply_text("Выберите вид рыбы:", reply_markup=_kb(FISH_SPECIES))
    return SELECT_FISH


async def select_fish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fish = (update.message.text or "").strip()
    if fish == "Отмена":
        return await cancel(update, context)
    if fish not in FISH_SPECIES:
        await update.message.reply_text("Пожалуйста, выберите вид рыбы с клавиатуры ниже.", reply_markup=_kb(FISH_SPECIES))
        return SELECT_FISH
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    sd.fish = fish
    await update.message.reply_text("Введите количество (шт):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_QTY


async def input_qty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        qty = _parse_int(text)
        if qty < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите целое число, например 1200")
        return INPUT_QTY
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    sd.qty = qty
    await update.message.reply_text("Введите общий вес (кг), например 350.0:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_WEIGHT


async def input_weight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        w = _parse_float(text)
        if w < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 350 или 350.0")
        return INPUT_WEIGHT
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    sd.weight = w
    await update.message.reply_text("Введите стоимость зарыбления (в вашей валюте), например 25000:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_COST


async def input_cost(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        c = _parse_float(text)
        if c < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 25000")
        return INPUT_COST
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    sd.cost = c
    await update.message.reply_text("Примечание (или напишите - для пусто):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NOTE


async def input_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sd: StockData = context.user_data.get("stock_data")  # type: ignore
    note = (update.message.text or "").strip()
    if note.strip().lower() == "отмена":
        return await cancel(update, context)
    if note == "-":
        note = ""
    sd.note = note

    # Сохраняем в Google Sheets → лист "Водоемы"
    sh = get_spreadsheet()
    ws = sh.worksheet("Водоемы")
    now = datetime.now(tz())
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        sd.pond or "",              # Водоем
        sd.fish or "",              # Вид рыбы
        "Зарыбление",               # Действие
        sd.qty if sd.qty is not None else "",   # Количество (шт)
        sd.weight if sd.weight is not None else "", # Вес (кг)
        "",                         # Температура воды
        "",                         # Кислород
        "",                         # Корм (кг)
        sd.cost if sd.cost is not None else "",  # Стоимость зарыбления
        "",                         # Стоимость корма
        "",                         # Доп. расходы
        sd.note or "",              # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        await update.message.reply_text(
            "Зарыбление сохранено.",
            reply_markup=ReplyKeyboardMarkup([["🐟 Зарыбление", "🌊 Контроль воды"], ["ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("stock_data", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("stock_data", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^🐟 Зарыбление$"), start_flow)],
        states={
            SELECT_POND: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_pond),
            ],
            SELECT_FISH: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_fish),
            ],
            INPUT_QTY: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_qty),
            ],
            INPUT_WEIGHT: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_weight),
            ],
            INPUT_COST: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_cost),
            ],
            INPUT_NOTE: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_note),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex(r"^(Отмена|отмена)$"), cancel),
            MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
        ],
        name="stocking",
        persistent=False,
    )
