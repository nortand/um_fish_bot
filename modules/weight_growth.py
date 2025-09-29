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
SELECT_POND, SELECT_FISH, INPUT_WEIGHT, INPUT_NOTE = range(4)

@dataclass
class GrowthData:
    pond: str | None = None
    fish: str | None = None
    weight: float | None = None
    note: str | None = None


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
    rows.append(["🏠 Главное меню", "Отмена"])  # кнопки
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _parse_float(text: str) -> float:
    t = (text or "").strip().replace(",", ".")
    return float(t)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Рыбовод", "Администратор"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Прирост веса'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["growth"] = GrowthData()
    await update.message.reply_text("Выберите водоём:", reply_markup=_kb(PONDS))
    return SELECT_POND


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb(PONDS))
        return SELECT_POND
    gd: GrowthData = context.user_data.get("growth")  # type: ignore
    gd.pond = name
    await update.message.reply_text("Выберите вид рыбы:", reply_markup=_kb(FISH_SPECIES))
    return SELECT_FISH


async def select_fish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fish = (update.message.text or "").strip()
    if fish in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if fish not in FISH_SPECIES:
        await update.message.reply_text("Пожалуйста, выберите вид рыбы с клавиатуры ниже.", reply_markup=_kb(FISH_SPECIES))
        return SELECT_FISH
    gd: GrowthData = context.user_data.get("growth")  # type: ignore
    gd.fish = fish
    await update.message.reply_text("Введите текущий вес (кг) по результатам взвешивания:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_WEIGHT


async def input_weight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        w = _parse_float(text)
        if w < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 123.4")
        return INPUT_WEIGHT
    gd: GrowthData = context.user_data.get("growth")  # type: ignore
    gd.weight = w
    await update.message.reply_text("Примечание (или напишите - для пусто):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NOTE


async def input_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    gd: GrowthData = context.user_data.get("growth")  # type: ignore
    note = (update.message.text or "").strip()
    if note in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if note == "-":
        note = ""
    gd.note = note

    # Записываем в Google Sheets (лист "Водоемы")
    sh = get_spreadsheet()
    ws = sh.worksheet("Водоемы")
    now = datetime.now(tz())
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        gd.pond or "",              # Водоем
        gd.fish or "",              # Вид рыбы
        "Прирост веса",             # Действие
        "",                         # Количество (шт)
        gd.weight if gd.weight is not None else "",  # Вес (кг)
        "",                         # Температура воды
        "",                         # Кислород
        "",                         # Корм (кг)
        "",                         # Стоимость зарыбления
        "",                         # Стоимость корма
        "",                         # Доп. расходы
        gd.note or "",              # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        await update.message.reply_text(
            "Прирост веса сохранён.",
            reply_markup=ReplyKeyboardMarkup([["🐟 Зарыбление", "🌊 Контроль воды"], ["🥄 Кормление", "📈 Прирост веса"], ["🏠 Главное меню", "ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("growth", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("growth", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^📈 Прирост веса$"), start_flow)],
        states={
            SELECT_POND: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_pond),
            ],
            SELECT_FISH: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_fish),
            ],
            INPUT_WEIGHT: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_weight),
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
        name="weight_growth",
        persistent=False,
    )
