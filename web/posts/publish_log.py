"""Show what GitHub Actions published, without waiting for the next save.

In laptop + GitHub mode the posts are published by GitHub Actions, which
records the outcome in ``ledger.json`` on the public ``publish-log`` branch
(post numbers, times and Telegram message ids, nothing private). The
dashboard and the post list read that file (at most once a minute) and
copy the outcomes into this database, with the same rules the laptop
applies when it syncs (worker/ledger.py):

* "published" always wins;
* any other outcome only while this database has not seen that attempt.

The log is ignored when it belongs to another database (``identity``).
Nothing here may break a page: network or format problems are ignored.
"""

import json
import logging
import os
import urllib.request
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.utils.dateparse import parse_datetime

from .models import Post

logger = logging.getLogger(__name__)

CACHE_KEY = "publish-log-checked"
CHECK_EVERY_SECONDS = 60
FIELDS = ("status", "attempts", "scheduled_at", "published_at",
          "telegram_message_id", "last_error")


def log_url():
    return os.environ.get("PUBLISH_LOG_URL", "").strip()


def database_identity():
    path = os.path.join(os.path.dirname(settings.DATABASES["default"]["NAME"]), "identity")
    try:
        with open(path, encoding="ascii") as file:
            return file.read().strip()
    except OSError:
        return ""


def _when(value):
    if not value:
        return None
    moment = parse_datetime(str(value).replace(" ", "T"))
    if moment is not None and moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt_timezone.utc)
    return moment


def apply(ledger, identity):
    """Copy the log into the posts. Returns how many posts changed."""
    if not identity or ledger.get("identity") != identity:
        return 0
    changed = 0
    for key, entry in ledger.get("posts", {}).items():
        post = Post.objects.filter(pk=int(key)).only("status", "attempts").first()
        if post is None:
            continue
        applies = (
            entry.get("status") == Post.Status.PUBLISHED
            or post.attempts < entry.get("attempts", 0)
            or (post.attempts == entry.get("attempts") and post.status == Post.Status.PUBLISHING)
        )
        if not applies or (post.status == entry.get("status")
                           and post.attempts == entry.get("attempts")):
            continue
        Post.objects.filter(pk=post.pk).update(
            status=entry["status"],
            attempts=entry.get("attempts", post.attempts),
            scheduled_at=_when(entry.get("scheduled_at")),
            published_at=_when(entry.get("published_at")),
            telegram_message_id=entry.get("telegram_message_id"),
            last_error=entry.get("last_error") or "",
        )
        changed += 1
    return changed


def refresh(fetch=None):
    """Read the publish log if it was not read in the last minute."""
    url = log_url()
    if not url or cache.get(CACHE_KEY):
        return 0
    cache.set(CACHE_KEY, True, CHECK_EVERY_SECONDS)
    try:
        if fetch is None:
            with urllib.request.urlopen(url, timeout=3) as response:
                ledger = json.loads(response.read().decode("utf-8"))
        else:
            ledger = fetch(url)
        return apply(ledger, database_identity())
    except Exception:  # noqa: BLE001 - never break the page for this
        logger.info("Publish log not read", exc_info=True)
        return 0
