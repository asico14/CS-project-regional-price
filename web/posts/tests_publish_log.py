from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from . import publish_log
from .models import Post


def entry(status, attempts=1, **extra):
    data = {"status": status, "attempts": attempts, "scheduled_at": "2026-12-17 13:58:36.000000",
            "published_at": "2026-12-17 13:58:38.000000" if status == "published" else None,
            "telegram_message_id": 7 if status == "published" else None, "last_error": ""}
    data.update(extra)
    return data


class PublishLogTests(TestCase):
    def setUp(self):
        cache.clear()
        self.post = Post.objects.create(body="Test", rubric=Post.Rubric.PRICE, scheduled_at=timezone.now(),
                                        status=Post.Status.SCHEDULED)

    def test_published_post_shows_as_published(self):
        ledger = {"identity": "abc", "posts": {str(self.post.pk): entry("published")}}
        self.assertEqual(publish_log.apply(ledger, "abc"), 1)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.PUBLISHED)
        self.assertEqual(self.post.telegram_message_id, 7)
        self.assertEqual(self.post.published_at.minute, 58)
        self.assertEqual(publish_log.apply(ledger, "abc"), 0)  # nothing new

    def test_other_database_or_seen_failure_is_ignored(self):
        ledger = {"identity": "other", "posts": {str(self.post.pk): entry("published")}}
        self.assertEqual(publish_log.apply(ledger, "abc"), 0)
        Post.objects.filter(pk=self.post.pk).update(attempts=1)  # editor saw it and rescheduled
        ledger = {"identity": "abc", "posts": {str(self.post.pk): entry("failed", last_error="x")}}
        self.assertEqual(publish_log.apply(ledger, "abc"), 0)
        self.assertEqual(Post.objects.get(pk=self.post.pk).status, Post.Status.SCHEDULED)

    def test_refresh_reads_once_a_minute_and_never_breaks(self):
        ledger = {"identity": "abc", "posts": {str(self.post.pk): entry("published")}}
        calls = []

        def fetch(url):
            calls.append(url)
            return ledger

        with mock.patch.dict("os.environ", {"PUBLISH_LOG_URL": "https://example.invalid/l.json"}), \
                mock.patch.object(publish_log, "database_identity", return_value="abc"):
            self.assertEqual(publish_log.refresh(fetch), 1)
            self.assertEqual(publish_log.refresh(fetch), 0)  # cached for a minute
            cache.clear()

            def broken(url):
                raise OSError("offline")

            self.assertEqual(publish_log.refresh(broken), 0)
        self.assertEqual(len(calls), 1)

    def test_without_url_nothing_happens(self):
        with mock.patch.dict("os.environ", {"PUBLISH_LOG_URL": ""}):
            self.assertEqual(publish_log.refresh(lambda url: 1 / 0), 0)
