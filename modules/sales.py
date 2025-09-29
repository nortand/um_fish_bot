from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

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
from .goods import find_good_by_name, update_good_stock
from .caviar_stock import get_avg_cost_per_kg, append_caviar_movement

# Типы продукции
SALE_TYPES = ["Рыба", "Икра", "Копчености", "Аренда", "Прочее"]

# Состояния диалога
SELECT_TYPE, SELECT_POND, INPUT_NAME, INPUT_QTY, INPUT_UNIT, INPUT_WEIGHT, INPUT_AMOUNT, INPUT_COST, INPUT_NOTE = range(9)

@dataclass
class SaleData:
    kind: Optional[str] = None
    pond: Optional[str] = None
    name: Optional[str] = None
    qty: Optional[float] = None
    unit: Optional[str] = None
    weight: Optional[float] = None
    amount: Optional[float] = None
    cost: Optional[float] = None
    note: Optional[str] = None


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


def _parse_qty(text: str) -> float:
    # разрешаем дробные количества для некоторых товаров
    return _parse_float(text)


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, ["Продавец", "Администратор", "Рыбовод"]):
        await update.message.reply_text("У вас нет доступа к разделу 'Продажи'. Обратитесь к администратору.")
        return ConversationHandler.END
    context.user_data["sale"] = SaleData()
    await update.message.reply_text("Выберите тип продукции:", reply_markup=_kb(SALE_TYPES))
    return SELECT_TYPE


async def select_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kind = (update.message.text or "").strip()
    if kind in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if kind not in SALE_TYPES:
        await update.message.reply_text("Пожалуйста, выберите тип продукции с клавиатуры ниже.", reply_markup=_kb(SALE_TYPES))
        return SELECT_TYPE
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.kind = kind
    if kind == "Рыба":
        await update.message.reply_text("Выберите водоём:", reply_markup=_kb(PONDS))
        return SELECT_POND
    else:
        await update.message.reply_text("Введите наименование товара/услуги:",
                                      reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
        return INPUT_NAME


async def select_pond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if name in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if name not in PONDS:
        await update.message.reply_text("Пожалуйста, выберите водоём с клавиатуры ниже.", reply_markup=_kb(PONDS))
        return SELECT_POND
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.pond = name
    await update.message.reply_text("Введите наименование рыбы (например, Форель живая):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NAME


async def input_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.name = text
    # Попробуем найти товар в справочнике
    good = find_good_by_name(text)
    if good:
        context.user_data["sale_good"] = good
    else:
        context.user_data.pop("sale_good", None)
    if sd.kind in ("Рыба", "Икра"):
        await update.message.reply_text("Введите вес (кг), например 2.75:",
                                      reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
        return INPUT_WEIGHT
    else:
        await update.message.reply_text("Введите количество, например 3 (можно 1.5):",
                                      reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
        return INPUT_QTY


async def input_qty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        qty = _parse_qty(text)
        if qty < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 3 или 1.5")
        return INPUT_QTY
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.qty = qty
    good = context.user_data.get("sale_good")
    if good and sd.kind not in ("Рыба", "Икра"):
        default_unit = str(good.get("Единица измерения", "")).strip()
        default_price = _parse_float(good.get("Цена продажи", ""))
        default_cost = _parse_float(good.get("Себестоимость", ""))
        context.user_data["sale_defaults"] = {
            "unit": default_unit,
            "amount": qty * default_price,
            "cost": qty * default_cost,
        }
        await update.message.reply_text(
            f"Единица измерения (по умолчанию: {default_unit}). Напишите текст или '-' для значения по умолчанию:",
            reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True),
        )
        return INPUT_UNIT
    await update.message.reply_text("Единица измерения (например, шт, услуга, упаковка). Напишите текст:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_UNIT


async def input_unit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    defaults = context.user_data.get("sale_defaults") or {}
    if text in ("-", "") and defaults.get("unit"):
        sd.unit = defaults["unit"]
    else:
        sd.unit = text
    if defaults:
        amt = defaults.get("amount")
        await update.message.reply_text(
            f"Сумма продажи (по умолчанию: {amt:.2f}). Введите число или '-' для значения по умолчанию:",
            reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True),
        )
    else:
        await update.message.reply_text("Сумма продажи (в вашей валюте), например 650:",
                                      reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_AMOUNT


async def input_weight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        w = _parse_float(text)
        if w < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Введите число, например 2.75")
        return INPUT_WEIGHT
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.weight = w
    await update.message.reply_text("Сумма продажи (в вашей валюте), например 650:",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_AMOUNT


async def input_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    defaults = context.user_data.get("sale_defaults") or {}
    if text in ("-", "") and defaults.get("amount") is not None:
        amount = float(defaults["amount"])
    else:
        try:
            amount = _parse_float(text)
            if amount < 0:
                raise ValueError()
        except Exception:
            await update.message.reply_text("Введите число, например 650")
            return INPUT_AMOUNT
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.amount = amount
    if sd.kind == "Икра":
        # Предложим себестоимость по складу икры (средняя), можно ввести своё
        species_guess = None
        from config import FISH_SPECIES
        for sp in FISH_SPECIES:
            if sd.name and sp.lower() in sd.name.lower():
                species_guess = sp
                break
        default_cost = 0.0
        if species_guess and sd.weight:
            cpk = get_avg_cost_per_kg(species_guess)
            default_cost = cpk * sd.weight
        context.user_data["sale_defaults_cost"] = default_cost
        await update.message.reply_text(
            f"Себестоимость (по умолчанию: {default_cost:.2f}). Введите число, 0 или '-' для значения по умолчанию:",
            reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True),
        )
    else:
        if defaults.get("cost") is not None:
            await update.message.reply_text(
                f"Себестоимость (по умолчанию: {defaults['cost']:.2f}). Введите число или '-' для значения по умолчанию:",
                reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True),
            )
        else:
            await update.message.reply_text("Себестоимость (в вашей валюте), например 400. Если неизвестно — 0 или -:",
                                          reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_COST


async def input_cost(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    defaults = context.user_data.get("sale_defaults") or {}
    default_cost_ikra = context.user_data.get("sale_defaults_cost")
    if text in ("-", ""):
        if default_cost_ikra is not None:
            cost = float(default_cost_ikra)
        elif defaults.get("cost") is not None:
            cost = float(defaults["cost"])
        else:
            cost = 0.0
    else:
        try:
            cost = _parse_float(text)
            if cost < 0:
                raise ValueError()
        except Exception:
            await update.message.reply_text("Введите число, например 0 или 400")
            return INPUT_COST
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    sd.cost = cost
    await update.message.reply_text("Примечание (или напишите - для пусто):",
                                  reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню", "Отмена"]], resize_keyboard=True))
    return INPUT_NOTE


async def input_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    sd: SaleData = context.user_data.get("sale")  # type: ignore
    note = (update.message.text or "").strip()
    if note in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if note == "-":
        note = ""
    sd.note = note

    # Итоги
    profit = None
    if sd.amount is not None and sd.cost is not None:
        profit = sd.amount - sd.cost

    # Запись в лист "Продажи"
    sh = get_spreadsheet()
    ws = sh.worksheet("Продажи")
    now = datetime.now(tz())
    seller = (f"@{user.username}" if user.username else f"{user.first_name} {user.last_name or ''}").strip()
    row = [
        now.strftime("%Y-%m-%d"),  # Дата
        now.strftime("%H:%M"),     # Время
        sd.kind or "",             # Тип продукции
        sd.name or "",             # Наименование
        sd.qty if sd.qty is not None else "",         # Количество
        sd.unit or ("кг" if sd.kind in ("Рыба", "Икра") else ""),  # Ед. изм.
        sd.weight if sd.weight is not None else (sd.qty if sd.kind in ("Рыба", "Икра") else ""),  # Вес (кг)
        sd.amount if sd.amount is not None else "",    # Сумма
        sd.cost if sd.cost is not None else "",        # Себестоимость
        profit if profit is not None else "",          # Прибыль
        sd.pond if sd.kind == "Рыба" else "",          # Водоем (для рыбы)
        seller,                                        # Продавец
        sd.note or "",                                 # Примечания
    ]
    try:
        ws.append_row(row, value_input_option="USER_ENTERED")
        # Обновим остатки: товары и икра
        try:
            if sd.kind in ("Копчености", "Аренда", "Прочее") and sd.qty and sd.name:
                update_good_stock(sd.name, -sd.qty)
        except Exception:
            pass
        try:
            if sd.kind == "Икра" and sd.weight and sd.name:
                # Определим вид рыбы по имени (по вхождению)
                from config import FISH_SPECIES
                species_guess = None
                for sp in FISH_SPECIES:
                    if sp.lower() in sd.name.lower():
                        species_guess = sp
                        break
                if species_guess:
                    cpk = 0.0
                    if sd.cost and sd.weight and sd.weight > 0:
                        cpk = sd.cost / sd.weight
                    append_caviar_movement(species_guess, "Расход", -abs(sd.weight), cpk if cpk > 0 else None, sd.note)
        except Exception:
            pass
        await update.message.reply_text(
            "Продажа сохранена.",
            reply_markup=ReplyKeyboardMarkup([["💰 Продажи", "🏠 Главное меню"], ["ℹ️ Помощь"]], resize_keyboard=True),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось записать данные в Google Sheets: {e}")
    finally:
        context.user_data.pop("sale", None)
        context.user_data.pop("sale_good", None)
        context.user_data.pop("sale_defaults", None)
        context.user_data.pop("sale_defaults_cost", None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("sale", None)
    await update.message.reply_text("Отменено.")
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^💰 Продажи$"), start_flow)],
        states={
            SELECT_TYPE: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_type),
            ],
            SELECT_POND: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_pond),
            ],
            INPUT_NAME: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_name),
            ],
            INPUT_QTY: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_qty),
            ],
            INPUT_UNIT: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_unit),
            ],
            INPUT_WEIGHT: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_weight),
            ],
            INPUT_AMOUNT: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, input_amount),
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
        name="sales",
        persistent=False,
    )
