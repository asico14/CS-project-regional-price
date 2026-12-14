"""
Thin layer over aiogram: the ONLY place that talks to the Telegram Bot API.

Why aiogram 3 (and not python-telegram-bot)? The worker must do two things at the
same time in one process: poll for updates from the discussion group (comments)
and run the publishing scheduler. aiogram is asyncio-native, so both run as tasks
in one event loop with very little code (Dispatcher.start_polling + one extra task).
"""
import asyncio
from dataclasses import dataclass

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import FSInputFile, LinkPreviewOptions
from django.conf import settings


class TelegramNotConfigured(RuntimeError):
    pass


@dataclass(frozen=True)
class OutgoingMessage:
    """Everything needed to send a post, prepared from the database BEFORE going async."""

    text_html: str
    photo_path: str | None = None


def make_bot() -> Bot:
    if not settings.TELEGRAM_BOT_TOKEN:
        raise TelegramNotConfigured("TELEGRAM_BOT_TOKEN is not set (see .env.example)")
    return Bot(
        token=settings.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def outgoing_from_post(post) -> OutgoingMessage:
    return OutgoingMessage(text_html=post.message_html(), photo_path=post.photo.path if post.photo else None)


async def send(bot: Bot, chat_id, message: OutgoingMessage) -> int:
    """Send a photo with caption, or a text message. Returns Telegram's message_id."""
    if message.photo_path:
        sent = await bot.send_photo(chat_id=chat_id, photo=FSInputFile(message.photo_path), caption=message.text_html)
    else:
        sent = await bot.send_message(
            chat_id=chat_id,
            text=message.text_html,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    return sent.message_id


def send_test_message(message: OutgoingMessage) -> int:
    """Synchronous helper for the web app's "Send test" button (operator's private chat)."""
    if not settings.TELEGRAM_TEST_CHAT_ID:
        raise TelegramNotConfigured("TELEGRAM_TEST_CHAT_ID is not set (see .env.example)")

    async def _run():
        async with make_bot() as bot:  # closes the HTTP session afterwards
            return await send(bot, settings.TELEGRAM_TEST_CHAT_ID, message)

    return asyncio.run(_run())
