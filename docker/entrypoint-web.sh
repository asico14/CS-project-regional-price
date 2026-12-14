#!/bin/sh
# Start-up of the `web` service. Every step is safe to run on each start.
set -e

python manage.py migrate --noinput

# Superuser from .env (DJANGO_SUPERUSER_USERNAME / _PASSWORD / _EMAIL), only if missing.
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput 2>/dev/null || echo "Superuser already exists"
fi

if [ "${SEED_DEMO_ON_START:-0}" = "1" ]; then
    python manage.py seed_demo --if-empty
fi

# 2 workers are plenty for one operator; SQLite handles the rest.
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -
