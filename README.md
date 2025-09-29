# UM_Fish — Telegram бот (MVP)

Очень простой запуск на Windows.

## Шаги
1) Установите Python 3.11 (галочка "Add Python to PATH").
2) Откройте папку `C:\Users\User\UM_Fish` в Проводнике.
3) Дважды кликните `setup.bat` — он создаст окружение и установит зависимости.
4) Скопируйте `.env.example` в `.env` и заполните:
   - TELEGRAM_BOT_TOKEN= (токен от @BotFather)
   - GOOGLE_SPREADSHEET_ID= (ID вашей Google Таблицы)
   - GOOGLE_SHEETS_CREDENTIALS= (либо весь JSON ключ в одну строку) ИЛИ
   - GOOGLE_SHEETS_CREDENTIALS_FILE= (полный путь к .json ключу)
5) Дважды кликните `run.bat` — бот запустится. В Telegram отправьте /start.

Если нужно — откройте PowerShell/Command Prompt в этой папке и используйте те же шаги вручную.
