"""
Database side of publishing (synchronous, no Telegram here -> easy to test).

HOW A POST IS NEVER PUBLISHED TWICE
-----------------------------------
1. Claim: before sending, the worker runs ONE atomic SQL statement
       UPDATE post SET status='publishing' WHERE id=? AND status='scheduled'
   Only the caller that changes exactly 1 row owns the post. A second worker, a
   second loop iteration, or an operator edit in the same moment cannot also own it.
2. Send to Telegram.
3. Save the result: status='published' + telegram_message_id.

If the worker dies between 1 and 3 we do NOT know whether Telegram received the
message. Such posts stay in 'publishing'; at the next start `recover_interrupted`
moves them to 'failed' with an explanation, and the operator checks the channel and
reschedules if needed. We deliberately choose "at most once": a missing post can be
fixed by one click, a duplicate post in a channel with many subscribers cannot.
"""
import logging

from django.db import transaction
from django.utils import timezone

from posts.models import Post, PostComment

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = (
    "Worker was stopped while sending this post, so it is unknown whether Telegram received it. "
    "Check the channel; if the post is not there, reschedule it."
)
UNCERTAIN_PREFIX = "Unknown result (network/server error) — check the channel before rescheduling: "


def due_post_ids(now=None) -> list[int]:
    return list(Post.objects.due(now).values_list("id", flat=True))


def claim(post_id: int) -> bool:
    """Atomically move scheduled -> publishing. True only for the single winner."""
    return Post.objects.filter(pk=post_id, status=Post.Status.SCHEDULED).update(
        status=Post.Status.PUBLISHING, updated_at=timezone.now()
    ) == 1


def mark_published(post_id: int, message_id: int) -> None:
    Post.objects.filter(pk=post_id, status=Post.Status.PUBLISHING).update(
        status=Post.Status.PUBLISHED,
        telegram_message_id=message_id,
        published_at=timezone.now(),
        error_message="",
        updated_at=timezone.now(),
    )


def mark_failed(post_id: int, error: str) -> None:
    Post.objects.filter(pk=post_id, status=Post.Status.PUBLISHING).update(
        status=Post.Status.FAILED, error_message=error[:2000], updated_at=timezone.now()
    )


def release(post_id: int) -> None:
    """Give the post back to the queue. Only used when Telegram surely did NOT send it (rate limit)."""
    Post.objects.filter(pk=post_id, status=Post.Status.PUBLISHING).update(
        status=Post.Status.SCHEDULED, updated_at=timezone.now()
    )


def recover_interrupted() -> int:
    """Called once at worker start: posts left in 'publishing' by a crash become 'failed'."""
    count = Post.objects.filter(status=Post.Status.PUBLISHING).update(
        status=Post.Status.FAILED, error_message=INTERRUPTED_MESSAGE, updated_at=timezone.now()
    )
    if count:
        logger.warning("Marked %s interrupted post(s) as failed", count)
    return count


# ---------------------------------------------------------------- comments


def link_discussion_message(channel_message_id: int, discussion_message_id: int) -> Post | None:
    """
    Telegram copies every channel post into the linked discussion group; that copy is the
    root of the post's comment thread. Remember its id on the post.
    """
    with transaction.atomic():
        post = Post.objects.filter(telegram_message_id=channel_message_id).first()
        if post is None:
            return None
        post.discussion_message_id = discussion_message_id
        post.save(update_fields=["discussion_message_id", "updated_at"])
        return post


def post_for_thread(discussion_message_id: int) -> Post | None:
    return Post.objects.filter(discussion_message_id=discussion_message_id).first()


def posts_needing_comment_removal() -> list[tuple[int, int]]:
    """Published posts whose comments were switched OFF but whose thread still exists."""
    return list(
        Post.objects.filter(
            status=Post.Status.PUBLISHED, comments_enabled=False, discussion_message_id__isnull=False
        ).values_list("id", "discussion_message_id")
    )


def clear_discussion_message(post_id: int) -> None:
    Post.objects.filter(pk=post_id).update(discussion_message_id=None, updated_at=timezone.now())


def save_comment(post: Post, message_id: int, author_name: str, text: str, created_at) -> None:
    PostComment.objects.get_or_create(
        post=post,
        telegram_message_id=message_id,
        defaults={"author_name": author_name[:255], "text": text, "created_at": created_at},
    )
