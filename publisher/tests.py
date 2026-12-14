from datetime import timedelta
from unittest import mock

from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage
from asgiref.sync import async_to_sync
from django.test import TestCase, override_settings
from django.utils import timezone

from core.testing import make_post
from posts.models import Post

from . import services, worker

NOW = timezone.now()
METHOD = SendMessage(chat_id=1, text="x")


class DuePostSelectionTests(TestCase):
    def test_only_scheduled_posts_whose_time_has_come(self):
        due = make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW - timedelta(minutes=1))
        make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW + timedelta(minutes=5))  # future
        make_post(status=Post.Status.DRAFT, scheduled_at=NOW - timedelta(minutes=1))  # draft
        make_post(status=Post.Status.PUBLISHED, scheduled_at=NOW - timedelta(hours=1))  # done
        make_post(status=Post.Status.FAILED, scheduled_at=NOW - timedelta(hours=1))  # waits for operator
        self.assertEqual(services.due_post_ids(NOW), [due.pk])

    def test_oldest_due_post_first(self):
        later = make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW - timedelta(minutes=1))
        earlier = make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW - timedelta(minutes=10))
        self.assertEqual(services.due_post_ids(NOW), [earlier.pk, later.pk])


class ClaimTests(TestCase):
    def test_a_post_can_be_claimed_only_once(self):
        post = make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW)
        self.assertTrue(services.claim(post.pk))
        self.assertFalse(services.claim(post.pk))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.PUBLISHING)

    def test_recover_interrupted_marks_publishing_posts_failed(self):
        post = make_post(status=Post.Status.PUBLISHING)
        self.assertEqual(services.recover_interrupted(), 1)
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.FAILED)
        self.assertIn("Check the channel", post.error_message)
        self.assertEqual(services.due_post_ids(NOW + timedelta(days=1)), [])  # never retried automatically


@override_settings(TELEGRAM_CHANNEL_ID="@test_channel")
class PublishPostTests(TestCase):
    def setUp(self):
        self.post = make_post(status=Post.Status.SCHEDULED, scheduled_at=NOW - timedelta(seconds=5), text="<b>Salom</b>")

    def publish(self, send_mock):
        with mock.patch.object(worker.telegram, "send", send_mock), mock.patch.object(worker.asyncio, "sleep", mock.AsyncMock()):
            async_to_sync(worker.publish_due_posts)(bot=None)
        self.post.refresh_from_db()

    def test_success_stores_message_id(self):
        send = mock.AsyncMock(return_value=777)
        self.publish(send)
        self.assertEqual(self.post.status, Post.Status.PUBLISHED)
        self.assertEqual(self.post.telegram_message_id, 777)
        self.assertIsNotNone(self.post.published_at)
        message = send.await_args.args[2]
        self.assertEqual(message.text_html, "<b>Salom</b>\n\n#yangilik")
        self.assertIsNone(message.photo_path)

    def test_running_twice_sends_only_once(self):
        send = mock.AsyncMock(return_value=1)
        self.publish(send)
        self.publish(send)
        self.assertEqual(send.await_count, 1)

    def test_telegram_rejection_marks_failed_with_error(self):
        self.publish(mock.AsyncMock(side_effect=TelegramBadRequest(METHOD, "can't parse entities")))
        self.assertEqual(self.post.status, Post.Status.FAILED)
        self.assertIn("can't parse entities", self.post.error_message)

    def test_network_error_is_failed_not_retried(self):
        send = mock.AsyncMock(side_effect=TelegramNetworkError(METHOD, "timeout"))
        self.publish(send)
        self.assertEqual(self.post.status, Post.Status.FAILED)
        self.assertTrue(self.post.error_message.startswith("Unknown result"))
        self.publish(send)
        self.assertEqual(send.await_count, 1)

    def test_rate_limit_returns_post_to_queue(self):
        self.publish(mock.AsyncMock(side_effect=TelegramRetryAfter(METHOD, "flood", retry_after=3)))
        self.assertEqual(self.post.status, Post.Status.SCHEDULED)


class CommentSettingTests(TestCase):
    def test_disabled_comments_after_publishing_are_queued_for_removal(self):
        post = make_post(status=Post.Status.PUBLISHED, telegram_message_id=10, discussion_message_id=55,
                         comments_enabled=False)
        make_post(status=Post.Status.PUBLISHED, telegram_message_id=11, discussion_message_id=56)  # comments on
        self.assertEqual(services.posts_needing_comment_removal(), [(post.pk, 55)])
        services.clear_discussion_message(post.pk)
        self.assertEqual(services.posts_needing_comment_removal(), [])

    def test_link_discussion_message_and_save_comment(self):
        post = make_post(status=Post.Status.PUBLISHED, telegram_message_id=10)
        self.assertEqual(services.link_discussion_message(10, 99), post)
        self.assertEqual(services.post_for_thread(99), post)
        services.save_comment(post, 100, "Ali", "Arzon ekan!", NOW)
        services.save_comment(post, 100, "Ali", "Arzon ekan!", NOW)  # same update twice -> stored once
        self.assertEqual(post.comments.count(), 1)
        self.assertIsNone(services.link_discussion_message(12345, 1))
