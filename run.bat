@echo off
setlocal

if not exist .venv (
  echo Не найдено виртуальное окружение. Сначала запустите setup.bat
  pause
  exit /b 1
)

call .venv\Scripts\activate.bat
python main.py
pause
