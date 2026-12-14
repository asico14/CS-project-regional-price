@echo off
REM ============================================================
REM  One-click start on Windows (double-click this file).
REM  Uses Docker Desktop if it is running, otherwise Python 3.11+.
REM  Opens http://localhost:8000  (login from .env: admin / admin12345)
REM ============================================================
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul

where docker >nul 2>nul || goto python
docker info >nul 2>nul || goto python
echo Docker bilan ishga tushirilmoqda (web + worker)...
docker compose up --build -d || goto python
start "" http://localhost:8000
echo Tayyor. To'xtatish: docker compose down
pause
goto :eof

:python
echo Docker topilmadi - Python bilan ishga tushirilmoqda...
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv 2>nul || python -m venv .venv || (echo Python 3.11+ o'rnating: https://www.python.org/downloads/ & pause & goto :eof)
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || (pause & goto :eof)
.venv\Scripts\python manage.py migrate --noinput || (pause & goto :eof)
.venv\Scripts\python manage.py seed_demo --if-empty
.venv\Scripts\python manage.py createsuperuser --noinput >nul 2>nul
REM The worker (Telegram publisher) runs in its own window; keep both windows open.
start "Narxlar worker" cmd /k ".venv\Scripts\python manage.py run_worker"
start "" http://127.0.0.1:8000
.venv\Scripts\python manage.py runserver 127.0.0.1:8000
