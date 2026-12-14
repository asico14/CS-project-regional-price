FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

# gettext: lets `compilemessages` build translation files (Russian) inside the image.
RUN apt-get update && apt-get install -y --no-install-recommends gettext \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN chmod +x docker/*.sh \
    && python manage.py collectstatic --noinput \
    && python manage.py compilemessages --ignore "/usr/*" \
    && useradd --create-home app \
    && mkdir -p /data && chown -R app:app /data

USER app
EXPOSE 8000
