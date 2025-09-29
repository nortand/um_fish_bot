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
SELECT_POND, SELECT_FISH, INPUT_QTY, INPUT_WEIGHT, INPUT_REASON, INPUT_NOTE = range(6)

@dataclass
class MortalityData:
    pond: str | None = None
    fish: str | None = None
    qty: int | None = None
    weight: float | None = None
    reason: str | None = None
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


def _parse_int(text: str) -> int:
    t = (text or "").strip().replace(" ", "")
    return int(t)


def _parse_float(text: str) -> float:
    t = (text or "").strip().replace(",", ".")
    return float(t)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Рыбовод", "Администратор"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Падеж рыбы'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["mortality"] = MortalityData()
    await update.message.reply_text("Выберите водоём:", reply_markup=_kb(PONDS))
    return SELECT_POND


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name == "Отмена" or name == "🏠 Главное меню":
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb(PONDS))
        return SELECT_POND
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    md.pond = name
    await update.message.reply_text("Выберите вид рыбы:", reply_markup=_kb(FISH_SPECIES))
    return SELECT_FISH


async def select_fish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    fish = (update.message.text or "").strip()
    if fish == "Отмена" or fish == "🏠 Главное меню":
        return await cancel(update, context)
    if fish not in FISH_SPECIES:
        await update.message.reply_text("Пожалуйста, выберите вид рыбы с клавиатуры ниже.", reply_markup=_kb(FISH_SPECIES))
        return SELECT_FISH
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    md.fish = fish
    await update.message.reply_text("Введите количество погибшей рыбы (шт):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_QTY


async def input_qty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        qty = _parse_int(text)
        if qty < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите целое число, например 5")
        return INPUT_QTY
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    md.qty = qty
    await update.message.reply_text("Введите общий вес погибшей рыбы (кг). Если неизвестно — введите 0 или -:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_WEIGHT


async def input_weight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if text in ("-", ""):
        w = 0.0
    else:
        try:
            w = _parse_float(text)
            if w < 0:
                raise ValueError()
        except Exception:
            await update.message.reply_text("Введите число, например 0 или 3.2")
            return INPUT_WEIGHT
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    md.weight = w
    await update.message.reply_text("Укажите причину падежа (коротко):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_REASON


async def input_reason(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    md.reason = text
    await update.message.reply_text("Примечание (или напишите - для пусто):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NOTE


async def input_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    md: MortalityData = context.user_data.get("mortality")  # type: ignore
    note = (update.message.text or "").strip()
    if note in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if note == "-":
        note = ""
    md.note = note

    # Сохраняем в Google Sheets → лист "Водоемы"
    sh = get_spreadsheet()
    ws = sh.worksheet("Водоемы")
    now = datetime.now(tz())
    full_note = f"Причина: {md.reason or ''}. {md.note or ''}".strip()
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        md.pond or "",              # Водоем
        md.fish or "",              # Вид рыбы
        "Падеж рыбы",               # Действие
        md.qty if md.qty is not None else "",   # Количество (шт)
        md.weight if md.weight is not None else "", # Вес (кг)
        "",                         # Температура воды
        "",                         # Кислород
        "",                         # Корм (кг)
        "",                         # Стоимость зарыбления
        "",                         # Стоимость корма
        "",                         # Доп. расходы
        full_note,                  # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        await update.message.reply_text(
            "Падеж зафиксирован.",
            reply_markup=ReplyKeyboardMarkup([["🐟 Зарыбление", "🌊 Контроль воды"], ["🥄 Кормление", "💀 Падеж рыбы"], ["🏠 Главное меню", "ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("mortality", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("mortality", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^💀 Падеж рыбы$"), start_flow)],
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
            INPUT_REASON: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_reason),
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
        name="mortality",
        persistent=False,
    )
