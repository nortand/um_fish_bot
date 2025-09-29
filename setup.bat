@echo off
setlocal

REM Создаём виртуальное окружение, если его нет
if not exist .venv (
  py -3.11 -m venv .venv 2>nul || py -m venv .venv
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

echo.
echo Готово! Теперь скопируйте файл .env.example в .env и заполните значения.
echo После этого запустите run.bat
pause
