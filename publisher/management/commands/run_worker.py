import asyncio
import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from publisher import worker

logger = logging.getLogger("publisher")


class Command(BaseCommand):
    help = "Run the Telegram publisher worker (scheduled posts + discussion group)."

    def handle(self, *args, **options):
        missing = [name for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL_ID") if not getattr(settings, name)]
        if missing:
            # Keep the container alive (no restart loop) and explain what is missing.
            while True:
                logger.warning("Worker idle: set %s in .env and restart the worker", ", ".join(missing))
                time.sleep(300)
        asyncio.run(worker.run())
