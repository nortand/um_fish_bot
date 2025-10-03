import logging
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters, ConversationHandler
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from config import TELEGRAM_BOT_TOKEN, tz, SPREADSHEET_ID, REMINDER_HOURS, REMINDERS_ENABLED, PORT
from modules.auth import get_user_role, find_user_row, request_access

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("um_fish_bot")


from modules.menus import show_main_menu

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    log.info("/start from user_id=%s username=@%s", user.id, user.username)
    # Если пользователь не зарегистрирован в листе — автоматически создадим заявку
    role = None
    try:
        role = get_user_role(user.id)
    except Exception:
        role = None
    if not role:
        try:
            request_access(user.id, user.username, (user.first_name or "") + (" " + user.last_name if user.last_name else ""))
            log.info("Auto-request created for user_id=%s", user.id)
        except Exception as e:
            log.warning("Failed to auto-create request for user_id=%s: %s", user.id, e)
    await show_main_menu(update, context, greeting=True)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введите /start, чтобы увидеть меню. Дальнейшие функции будут добавляться.\nКоманды: /start, /help, /whoami, /check_user, /request_access, /remind_water")

async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"Ваш Telegram ID: {user.id}\nUsername: @{user.username if user.username else '—'}\nИмя: {user.first_name} {user.last_name or ''}".strip()
    )

async def check_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    try:
        info = find_user_row(user.id)
        headers = info.get("headers") or []
        row = info.get("row")
        row_index = info.get("row_index")
        uid_cell = info.get("uid_cell")
        uid_norm = info.get("uid_norm")
        role = info.get("role")
        lines = [
            "Диагностика пользователя:",
            f"- Ваш ID: {user.id}",
            f"- Значение в ячейке ID: {uid_cell}",
            f"- Нормализованный ID: {uid_norm}",
            f"- Найденная строка: {row_index if row_index else 'не найдена'}",
            f"- Роль в строке: {role if role else '—'}",
        ]
        if headers:
            lines.append("- Заголовки: " + " | ".join(headers))
        if row:
            lines.append("- Строка:   " + " | ".join(row))
        await update.message.reply_text("\n".join(lines))
    except Exception as e:
        await update.message.reply_text(f"Ошибка проверки: {e}\nУбедитесь, что указан GOOGLE_SPREADSHEET_ID и есть доступ к таблице.")

async def fallback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Команда не распознана. Введите /start")

async def on_startup(app: Application):
    log.info("Bot starting at %s", datetime.now(tz()))
    # Принудительно отключаем старый webhook (если был), чтобы получать обновления через long polling
    try:
        await app.bot.delete_webhook(drop_pending_updates=True)
        me = await app.bot.get_me()
        log.info("Webhook removed. Bot: @%s (%s)", me.username, me.first_name)
    except Exception as e:
        log.warning("Не удалось удалить webhook: %s", e)
    # Запуск keep-alive веб-сервера
    try:
        from modules.keep_alive import start_server, start_self_ping
        await start_server(app, host="0.0.0.0", port=PORT)
        await start_self_ping(app)
        log.info("Keep-alive server started on port %s", PORT)
    except Exception as e:
        log.warning("Не удалось запустить keep-alive сервер: %s", e)
    if SPREADSHEET_ID:
        try:
            from modules.sheets_manager import ensure_sheets
            ensure_sheets()
            log.info("Sheets checked/initialized")
        except Exception as e:
            log.warning("Не удалось проверить/создать листы: %s", e)
        # Планируем напоминания, если включены
        try:
            if REMINDERS_ENABLED and REMINDER_HOURS:
                from modules.reminders import setup_reminders
                setup_reminders(app)
                log.info("Reminders scheduled at hours: %s", REMINDER_HOURS)
            else:
                log.info("Reminders disabled (REMINDERS_ENABLED=%s or REMINDER_HOURS empty)", REMINDERS_ENABLED)
        except Exception as e:
            log.warning("Не удалось запустить напоминания: %s", e)
    else:
        log.warning("GOOGLE_SPREADSHEET_ID не задан. Интеграция с таблицами будет подключена позже.")


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN не задан. Укажите его в .env или переменных окружения.")

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Трекер для статистики (считает обновления), не блокирует другие хендлеры
    try:
        from modules.keep_alive import track_update
        app.add_handler(MessageHandler(filters.ALL, track_update, block=False), group=-1)
    except Exception:
        pass

    # Базовые команды
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("whoami", whoami))

    # Заявка на доступ от пользователя
    async def request_access_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            from modules.auth import request_access
            u = update.effective_user
            request_access(u.id, u.username, (u.first_name or "") + (" " + u.last_name if u.last_name else ""))
            await update.message.reply_text("Заявка отправлена администратору. После одобрения вам назначат роль.")
        except Exception as e:
            await update.message.reply_text(f"Не удалось отправить заявку: {e}")

    app.add_handler(CommandHandler("request_access", request_access_cmd))
    app.add_handler(CommandHandler("check_user", check_user))

    # Кнопка "Главное меню" — не блокирует, обрабатывается после диалогов
    from telegram.ext import MessageHandler as _MH, filters as _filters
    app.add_handler(_MH(_filters.Regex(r"^🏠 Главное меню$"), lambda u, c: show_main_menu(u, c), block=False), group=1)

    # Ручной триггер напоминания (только для администраторов)
    async def remind_water(update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            from modules.auth import is_allowed
            from modules.reminders import send_water_reminder_now
            if not is_allowed(update.effective_user.id, "Администратор"):
                await update.message.reply_text("Команда доступна только администраторам")
                return
            await send_water_reminder_now(context.application)
            await update.message.reply_text("Напоминание отправлено")
        except Exception as e:
            await update.message.reply_text(f"Не удалось отправить напоминание: {e}")

    app.add_handler(CommandHandler("remind_water", remind_water))

    # Диалог "Контроль воды"
    try:
        from modules.water_control import get_handler as water_handler
        app.add_handler(water_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Контроль воды: %s", e)

    # Диалог "Кормление"
    try:
        from modules.feeding import get_handler as feeding_handler
        app.add_handler(feeding_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Кормление: %s", e)

    # Диалог "Зарыбление"
    try:
        from modules.stocking import get_handler as stocking_handler
        app.add_handler(stocking_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Зарыбление: %s", e)

    # Диалог "Падеж рыбы"
    try:
        from modules.mortality import get_handler as mortality_handler
        app.add_handler(mortality_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Падеж рыбы: %s", e)

    # Диалог "Прирост веса"
    try:
        from modules.weight_growth import get_handler as growth_handler
        app.add_handler(growth_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Прирост веса: %s", e)

    # Диалог "Отчеты"
    try:
        from modules.reports import get_handler as reports_handler
        app.add_handler(reports_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Отчеты: %s", e)

    # Диалог "Продажи"
    try:
        from modules.sales import get_handler as sales_handler
        app.add_handler(sales_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Продажи: %s", e)

    # Диалог "Управление пользователями" (только кнопка для админов)
    try:
        from modules.users_admin import get_handler as users_admin_handler
        app.add_handler(users_admin_handler())
    except Exception as e:
        log.warning("Не удалось подключить диалог Управление пользователями: %s", e)

    # Остальные команды
    app.add_handler(MessageHandler(filters.COMMAND, fallback))

    app.post_init = on_startup
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()
