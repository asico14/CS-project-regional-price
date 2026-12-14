#!/bin/sh
# One-command start on macOS/Linux: ./start.sh
# Uses Docker if it is running, otherwise Python 3.11+. Opens http://localhost:8000
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    docker compose up --build -d
    echo "Ready: http://localhost:8000   (stop: docker compose down)"
    exit 0
fi

echo "Docker not running - starting with Python..."
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py seed_demo --if-empty
.venv/bin/python manage.py createsuperuser --noinput >/dev/null 2>&1 || true
.venv/bin/python manage.py run_worker &
WORKER=$!
trap 'kill $WORKER 2>/dev/null' EXIT INT TERM
echo "Ready: http://127.0.0.1:8000   (Ctrl+C stops web and worker)"
.venv/bin/python manage.py runserver 127.0.0.1:8000
