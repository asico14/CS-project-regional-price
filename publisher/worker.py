"""
The worker process: one asyncio event loop running two things side by side

1. scheduler_loop — every WORKER_POLL_INTERVAL seconds:
     * publish posts that are due (see services.py for the no-duplicates design)
     * apply "comments OFF" to already published posts
2. aiogram polling — receives messages from the linked discussion group:
     * links each channel post to its copy in the group (comment thread root)
     * deletes that copy when the post has comments OFF  -> no comment button
     * saves comments of posts with comments ON into the database (bonus)

Why our own loop instead of Celery? We need exactly one periodic job and a single
SQLite database; Celery would add a broker (Redis/RabbitMQ) and two more services
for no benefit. A loop that polls the database every 15 s is simple, survives
restarts (all state is in the database) and is precise enough for a news channel.
"""
import asyncio
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import Chat, Message, MessageOriginChannel
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import close_old_connections

from posts.models import Post

from . import services, telegram

logger = logging.getLogger("publisher")

# How long the comment handler waits for the publisher to store the channel message id
# (the group copy can arrive a moment before mark_published() has finished).
LINK_RETRIES = 5
LINK_RETRY_DELAY = 1.0


# ---------------------------------------------------------------- publishing


async def publish_post(bot: Bot, post_id: int) -> None:
    """Claim, send and record ONE post. Every outcome leaves the post in a final state."""
    if not await sync_to_async(services.claim)(post_id):
        return  # not scheduled any more (edited, unscheduled, or taken by someone else)

    post = await sync_to_async(Post.objects.select_related("rubric").get)(pk=post_id)
    try:
        message = await sync_to_async(telegram.outgoing_from_post)(post)
        message_id = await telegram.send(bot, settings.TELEGRAM_CHANNEL_ID, message)
    except TelegramRetryAfter as exc:
        # Flood limit: Telegram rejected the request, so it was certainly not sent.
        logger.warning("Rate limited, post %s goes back to the queue for %ss", post_id, exc.retry_after)
        await sync_to_async(services.release)(post_id)
        await asyncio.sleep(exc.retry_after)
    except (TelegramNetworkError, TelegramServerError) as exc:
        # Timeout / 5xx: the message MAY have been delivered. Never retry automatically.
        logger.error("Uncertain result for post %s: %s", post_id, exc)
        await sync_to_async(services.mark_failed)(post_id, services.UNCERTAIN_PREFIX + str(exc))
    except TelegramAPIError as exc:
        # Telegram answered with an error (bad HTML, no rights, chat not found...): not sent.
        logger.error("Telegram rejected post %s: %s", post_id, exc)
        await sync_to_async(services.mark_failed)(post_id, f"Telegram: {exc}")
    except Exception as exc:  # e.g. photo file missing on disk
        logger.exception("Could not publish post %s", post_id)
        await sync_to_async(services.mark_failed)(post_id, f"{type(exc).__name__}: {exc}")
    else:
        await sync_to_async(services.mark_published)(post_id, message_id)
        logger.info("Published post %s as channel message %s", post_id, message_id)


async def publish_due_posts(bot: Bot) -> None:
    for post_id in await sync_to_async(services.due_post_ids)():
        await publish_post(bot, post_id)


async def apply_comment_settings(bot: Bot) -> None:
    """Comments switched OFF after publishing: delete the thread root in the discussion group."""
    if not settings.TELEGRAM_DISCUSSION_CHAT_ID:
        return
    for post_id, discussion_message_id in await sync_to_async(services.posts_needing_comment_removal)():
        try:
            await bot.delete_message(settings.TELEGRAM_DISCUSSION_CHAT_ID, discussion_message_id)
        except TelegramBadRequest as exc:
            logger.info("Thread root of post %s already gone: %s", post_id, exc)
        except TelegramAPIError as exc:
            logger.warning("Could not disable comments of post %s (will retry): %s", post_id, exc)
            continue
        await sync_to_async(services.clear_discussion_message)(post_id)
        logger.info("Comments disabled for published post %s", post_id)


async def scheduler_loop(bot: Bot) -> None:
    while True:
        try:
            await sync_to_async(close_old_connections)()
            await publish_due_posts(bot)
            await apply_comment_settings(bot)
        except Exception:  # never let one bad iteration stop the scheduler
            logger.exception("Scheduler iteration failed")
        await asyncio.sleep(settings.WORKER_POLL_INTERVAL)


# ---------------------------------------------------------------- discussion group


def is_our_channel(chat: Chat) -> bool:
    channel = str(settings.TELEGRAM_CHANNEL_ID)
    if channel.startswith("@"):
        return (chat.username or "").lower() == channel[1:].lower()
    return str(chat.id) == channel


def build_discussion_router(discussion_chat_id: int) -> Router:
    router = Router(name="discussion")
    in_group = F.chat.id == discussion_chat_id

    @router.message(in_group, F.is_automatic_forward)
    async def on_channel_post_copy(message: Message, bot: Bot) -> None:
        origin = message.forward_origin
        if not isinstance(origin, MessageOriginChannel) or not is_our_channel(origin.chat):
            return
        post = None
        for _attempt in range(LINK_RETRIES):
            post = await sync_to_async(services.link_discussion_message)(origin.message_id, message.message_id)
            if post is not None:
                break
            await asyncio.sleep(LINK_RETRY_DELAY)
        if post is None:
            logger.info("Group copy of unknown channel message %s (posted manually?)", origin.message_id)
            return
        if not post.comments_enabled:
            # Deleting the copy removes the comment thread -> the channel post has no comment button.
            await bot.delete_message(discussion_chat_id, message.message_id)
            await sync_to_async(services.clear_discussion_message)(post.pk)
            logger.info("Comments OFF: removed thread of post %s", post.pk)

    @router.message(in_group, F.reply_to_message)
    async def on_comment(message: Message, bot: Bot) -> None:
        thread_root_id = message.message_thread_id or message.reply_to_message.message_id
        post = await sync_to_async(services.post_for_thread)(thread_root_id)
        if post is None:
            return
        if not post.comments_enabled:
            # Fallback (e.g. a comment sent in the second before the thread was removed).
            await bot.delete_message(discussion_chat_id, message.message_id)
            return
        author = message.from_user.full_name if message.from_user else (message.sender_chat.title if message.sender_chat else "")
        await sync_to_async(services.save_comment)(
            post, message.message_id, author, message.text or message.caption or "", message.date
        )

    return router


# ---------------------------------------------------------------- entry point


async def run() -> None:
    await sync_to_async(services.recover_interrupted)()
    bot = telegram.make_bot()
    me = await bot.get_me()
    logger.info("Worker started as @%s, channel=%s, poll interval=%ss",
                me.username, settings.TELEGRAM_CHANNEL_ID, settings.WORKER_POLL_INTERVAL)

    dispatcher = Dispatcher()
    if settings.TELEGRAM_DISCUSSION_CHAT_ID:
        dispatcher.include_router(build_discussion_router(int(settings.TELEGRAM_DISCUSSION_CHAT_ID)))
    else:
        logger.warning("TELEGRAM_DISCUSSION_CHAT_ID not set: comments on/off and comment collection are disabled")

    scheduler = asyncio.create_task(scheduler_loop(bot))
    try:
        # Polling returns on SIGTERM/SIGINT (docker compose stop) and closes the bot session.
        await dispatcher.start_polling(bot, allowed_updates=["message"])
    finally:
        scheduler.cancel()
