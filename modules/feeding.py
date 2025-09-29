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

from config import tz, PONDS
from .sheets_manager import get_spreadsheet
from .auth import is_allowed
from .menus import show_main_menu

# Состояния диалога
SELECT_POND, INPUT_FEED_KG, INPUT_FEED_COST, INPUT_EXTRA, INPUT_NOTE = range(5)

@dataclass
class FeedingData:
    pond: str | None = None
    feed_kg: float | None = None
    feed_cost: float | None = None
    extra_cost: float | None = None
    note: str | None = None


def _kb_ponds() -> ReplyKeyboardMarkup:
    rows: List[List[str]] = []
    row: List[str] = []
    for name in PONDS:
        row.append(name)
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append(["🏠 Главное меню", "Отмена"]) 
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _parse_float(text: str) -> float:
    t = (text or "").strip().replace(",", ".")
    return float(t)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Рыбовод", "Администратор"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Кормление'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["feeding"] = FeedingData()
    await update.message.reply_text("Выберите водоём:", reply_markup=_kb_ponds())
    return SELECT_POND


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name == "Отмена":
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb_ponds())
        return SELECT_POND
    fd: FeedingData = context.user_data.get("feeding")  # type: ignore
    fd.pond = name
    await update.message.reply_text("Введите расход корма (кг), например 12.5:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_FEED_KG


async def input_feed_kg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        kg = _parse_float(text)
        if kg < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 12 или 12.5")
        return INPUT_FEED_KG
    fd: FeedingData = context.user_data.get("feeding")  # type: ignore
    fd.feed_kg = kg
    await update.message.reply_text("Введите стоимость корма (в вашей валюте), например 1500:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_FEED_COST


async def input_feed_cost(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        cost = _parse_float(text)
        if cost < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 1500")
        return INPUT_FEED_COST
    fd: FeedingData = context.user_data.get("feeding")  # type: ignore
    fd.feed_cost = cost
    await update.message.reply_text("Дополнительные расходы (если нет — напишите 0 или -):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_EXTRA


async def input_extra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text.lower() == "отмена":
        return await cancel(update, context)
    if text in ("-", ""):  # пусто
        extra = 0.0
    else:
        try:
            extra = _parse_float(text)
            if extra < 0:
                raise ValueError()
        except Exception:
            await update.message.reply_text("Введите число, например 0 или 200")
            return INPUT_EXTRA
    fd: FeedingData = context.user_data.get("feeding")  # type: ignore
    fd.extra_cost = extra
    await update.message.reply_text("Примечание (или напишите - для пусто):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NOTE


async def input_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fd: FeedingData = context.user_data.get("feeding")  # type: ignore
    note = (update.message.text or "").strip()
    if note.lower() == "отмена":
        return await cancel(update, context)
    if note == "-":
        note = ""
    fd.note = note

    # Записываем в Google Sheets (лист "Водоемы")
    sh = get_spreadsheet()
    ws = sh.worksheet("Водоемы")
    now = datetime.now(tz())
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        fd.pond or "",              # Водоем
        "",                         # Вид рыбы
        "Кормление",                # Действие
        "",                         # Количество (шт)
        "",                         # Вес (кг)
        "",                         # Температура воды
        "",                         # Кислород
        fd.feed_kg if fd.feed_kg is not None else "",   # Корм (кг)
        "",                         # Стоимость зарыбления
        fd.feed_cost if fd.feed_cost is not None else "",  # Стоимость корма
        fd.extra_cost if fd.extra_cost is not None else "", # Доп. расходы
        fd.note or "",               # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        await update.message.reply_text(
            "Кормление сохранено.",
            reply_markup=ReplyKeyboardMarkup([["🐟 Зарыбление", "🌊 Контроль воды"], ["🥄 Кормление", "ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("feeding", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("feeding", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^🥄 Кормление$"), start_flow)],
        states={
            SELECT_POND: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_pond),
            ],
            INPUT_FEED_KG: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_feed_kg),
            ],
            INPUT_FEED_COST: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_feed_cost),
            ],
            INPUT_EXTRA: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_extra),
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
        name="feeding",
        persistent=False,
    )
