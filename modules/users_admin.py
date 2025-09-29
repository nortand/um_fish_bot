from __future__ import annotations

from dataclasses import dataclass
from typing import List

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    CommandHandler,
    filters,
)

from .auth import is_allowed, list_pending, set_role, set_status
from .menus import show_main_menu

# Состояния
SELECT_ACTION, SELECT_USER_ID, SELECT_ROLE = range(3)

ACTIONS = [
    "Заявки",
    "Изменить роль",
    "Активировать",
    "Деактивировать",
    "Список",
]

ROLES = ["Рыбовод", "Продавец", "Администратор"]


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


async def start_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id, "Администратор"):
        await update.message.reply_text("Только для администраторов.")
        return ConversationHandler.END
    await update.message.reply_text("Выберите действие:", reply_markup=_kb(ACTIONS))
    return SELECT_ACTION


async def select_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    act = (update.message.text or "").strip()
    if act in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if act not in ACTIONS:
        await update.message.reply_text("Выберите действие из списка:", reply_markup=_kb(ACTIONS))
        return SELECT_ACTION
    context.user_data["ua_action"] = act
    if act == "Заявки":
        pend = list_pending(limit=10)
        if not pend:
            await update.message.reply_text("Заявок нет.")
            return await cancel(update, context)
        lines = ["Ожидающие заявки (ID — Username — Имя):"]
        for d in pend:
            lines.append(f"- {d.get('ID','')} — {d.get('Username','')} — {d.get('Имя','')}")
        await update.message.reply_text("\n".join(lines))
        await update.message.reply_text("Введите ID пользователя для одобрения (назначим роль после выбора):",
                                      reply_markup=_kb([]))
        return SELECT_USER_ID
    if act in ("Изменить роль", "Активировать", "Деактивировать"):
        await update.message.reply_text("Введите ID пользователя:", reply_markup=_kb([]))
        return SELECT_USER_ID
    if act == "Список":
        # На этом этапе сделаем простую заглушку; позже можно добавить пагинацию
        pend = list_pending(limit=100)
        await update.message.reply_text(f"Всего заявок: {len(pend)}")
        return await cancel(update, context)
    return SELECT_ACTION


async def select_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (update.message.text or "").strip()
    if txt in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    try:
        uid = int(txt)
    except Exception:
        await update.message.reply_text("Введите числовой ID пользователя")
        return SELECT_USER_ID
    context.user_data["ua_user_id"] = uid
    act = context.user_data.get("ua_action")
    if act in ("Заявки", "Изменить роль"):
        await update.message.reply_text("Выберите роль:", reply_markup=_kb(ROLES))
        return SELECT_ROLE
    if act == "Активировать":
        if set_status(uid, "Активен"):
            await update.message.reply_text("Пользователь активирован.")
        else:
            await update.message.reply_text("Пользователь не найден.")
        return await cancel(update, context)
    if act == "Деактивировать":
        if set_status(uid, "Деактивирован"):
            await update.message.reply_text("Пользователь деактивирован.")
        else:
            await update.message.reply_text("Пользователь не найден.")
        return await cancel(update, context)
    return SELECT_ACTION


async def select_role(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = (update.message.text or "").strip()
    if role in ("Отмена", "🏠 Главное меню"):
        return await cancel(update, context)
    if role not in ROLES:
        await update.message.reply_text("Выберите роль из списка:", reply_markup=_kb(ROLES))
        return SELECT_ROLE
    uid = context.user_data.get("ua_user_id")
    if not uid:
        await update.message.reply_text("Сначала введите ID пользователя.")
        return SELECT_USER_ID
    ok = set_role(uid, role)
    if ok:
        await update.message.reply_text(f"Роль назначена: {role}")
        # Если это была заявка — активируем
        act = context.user_data.get("ua_action")
        if act == "Заявки":
            set_status(uid, "Активен")
            await update.message.reply_text("Заявка одобрена и пользователь активирован.")
    else:
        await update.message.reply_text("Пользователь не найден.")
    return await cancel(update, context)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("ua_action", None)
    context.user_data.pop("ua_user_id", None)
    await show_main_menu(update, context)
    return ConversationHandler.END


def get_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^👥 Управление пользователями$"), start_flow)],
        states={
            SELECT_ACTION: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_action),
            ],
            SELECT_USER_ID: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_user_id),
            ],
            SELECT_ROLE: [
                MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
                MessageHandler(filters.TEXT & ~filters.COMMAND, select_role),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex(r"^(Отмена|отмена)$"), cancel),
            MessageHandler(filters.Regex(r"^🏠 Главное меню$"), cancel),
        ],
        name="users_admin",
        persistent=False,
    )
