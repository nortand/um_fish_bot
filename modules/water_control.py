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
SELECT_POND, INPUT_TEMP, INPUT_O2 = range(3)

@dataclass
class WaterData:
    pond: str | None = None
    temp: float | None = None
    o2: float | None = None


def _kb_ponds() -> ReplyKeyboardMarkup:
    # Клавиатура по 2 водоёма в строке
    rows: List[List[str]] = []
    row: List[str] = []
    for i, name in enumerate(PONDS, start=1):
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
        await update.message.reply_text("У вас нет доступа к разделу 'Контроль воды'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["water_data"] = WaterData()
    await update.message.reply_text("Выберите водоём:", reply_markup=_kb_ponds())
    return SELECT_POND


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name == "Отмена":
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb_ponds())
        return SELECT_POND
    wd: WaterData = context.user_data.get("water_data")  # type: ignore
    wd.pond = name
    await update.message.reply_text("Введите температуру воды (например, 18.5):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_TEMP


async def input_temp(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        value = _parse_float(text)
    except Exception:
        await update.message.reply_text("Не получилось распознать число. Пример: 18.5")
        return INPUT_TEMP
    wd: WaterData = context.user_data.get("water_data")  # type: ignore
    wd.temp = value
    await update.message.reply_text("Введите уровень кислорода (мг/л), например 7.2:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_O2


async def input_o2(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    if text.strip().lower() == "отмена":
        return await cancel(update, context)
    try:
        value = _parse_float(text)
    except Exception:
        await update.message.reply_text("Не получилось распознать число. Пример: 7.2")
        return INPUT_O2
    wd: WaterData = context.user_data.get("water_data")  # type: ignore
    wd.o2 = value

    # Сохраняем в Google Sheets → лист "Водоемы"
    sh = get_spreadsheet()
    ws = sh.worksheet("Водоемы")
    now = datetime.now(tz())
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        wd.pond or "",             # Водоем
        "",                        # Вид рыбы
        "Контроль воды",           # Действие
        "",                        # Количество (шт)
        "",                        # Вес (кг)
        wd.temp,                    # Температура воды
        wd.o2,                      # Кислород
        "",                        # Корм (кг)
        "",                        # Стоимость зарыбления
        "",                        # Стоимость корма
        "",                        # Доп. расходы
        "",                        # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        await update.message.reply_text(
            f"Сохранено:\nВодоём: {wd.pond}\nТемпература: {wd.temp} °C\nКислород: {wd.o2} мг/л",
            reply_markup=ReplyKeyboardMarkup([["🐟 Зарыбление", "🌊 Контроль воды"], ["ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("water_data", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("water_data", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^🌊 Контроль воды$"), start_flow)],
        states={
            SELECT_POND: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_pond),
            ],
            INPUT_TEMP: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_temp),
            ],
            INPUT_O2: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_o2),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex(r"^(Отмена|отмена)$"), cancel),
            MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
        ],
        name="water_control",
        persistent=False,
    )
