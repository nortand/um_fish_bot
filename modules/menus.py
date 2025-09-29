from __future__ import annotations

import logging
from typing import Dict, List
from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from config import SPREADSHEET_ID
from .auth import get_user_role

log = logging.getLogger("um_fish_bot.menus")

MAIN_MENUS: Dict[str, List[List[str]]] = {
    "Администратор": [["🐟 Зарыбление", "🌊 Контроль воды"],
                      ["🥄 Кормление", "📈 Прирост веса"],
                      ["💀 Падеж рыбы", "💰 Продажи"],
                      ["📀 Отчеты", "👥 Управление пользователями"],
                      ["ℹ️ Помощь"]],
    "Рыбовод": [["🐟 Зарыбление", "🌊 Контроль воды"],
                ["🥄 Кормление", "📈 Прирост веса"],
                ["💀 Падеж рыбы", "💰 Продажи"],
                ["ℹ️ Помощь"]],
    "Продавец": [["💰 Продажи"], ["ℹ️ Помощь"]],
}

DEFAULT_ROLE = "Рыбовод"


def build_menu(role: str) -> ReplyKeyboardMarkup:
    kb = MAIN_MENUS.get(role, [["ℹ️ Помощь"]])
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, greeting: bool = False):
    user = update.effective_user
    role = None
    try:
        role = get_user_role(user.id)
    except Exception as e:
        log.warning("Не удалось получить роль из Sheets: %s", e)
    if not role:
        role = DEFAULT_ROLE
    extra = ""
    if SPREADSHEET_ID and role == DEFAULT_ROLE:
        extra = ("\n\nВы пока не зарегистрированы в листе \"Пользователи\". "
                 "Отправьте команду /whoami и занесите ваш ID и роль в таблицу.")
    text = (f"Привет, {user.first_name}!\nТвоя роль: {role}{extra}" if greeting else "🏠 Главное меню")
    await update.message.reply_text(text, reply_markup=build_menu(role))
