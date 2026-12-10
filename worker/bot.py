"""Telegram bot worker for the Regional Price & Deals platform.

Runs as its own Docker Compose service and shares the SQLite database
with the Django web service through the "data" volume. Besides answering
a few commands it runs the scheduler (scheduler.py), which publishes the
posts that editors scheduled in the web app to the channel.
"""

import logging
import os
from contextlib import closing
import sqlite3
import sys

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import comments
import db
import prices
import publisher
import scheduler

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
# httpx logs every request URL, and the URL contains the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("worker")

DATABASE_PATH = os.environ.get("DATABASE_PATH", "/data/db.sqlite3")
CHANNEL_ID = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", "/data/media")
POLL_INTERVAL = int(os.environ.get("SCHEDULER_INTERVAL_SECONDS", "30"))
# Discussion group linked to the channel (numeric id, -100...); optional.
DISCUSSION_GROUP_ID = os.environ.get("TELEGRAM_DISCUSSION_GROUP_ID", "").strip()

CITIES = ["Qo'qon", "Farg'ona", "Andijon", "Namangan", "Marg'ilon"]


def database_status() -> str:
    """Describe whether the database shared with the web service is reachable."""
    if not os.path.exists(DATABASE_PATH):
        return "database file not found (has the web service run migrations?)"
    try:
        # Open read-only: the worker must not create or change the schema.
        # closing(): "with connect()" alone ends a transaction but leaves the
        # file open.
        with closing(sqlite3.connect(f"file:{DATABASE_PATH}?mode=ro", uri=True)) as conn:
            (tables,) = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
            ).fetchone()
    except sqlite3.Error as error:
        return f"database error: {error}"
    return f"database ok ({tables} tables)"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Assalomu alaykum! Bu Farg'ona vodiysi (" + ", ".join(CITIES) + ") "
        "narxlari boti.\n\n"
        "/narx sut — mahsulot qayerda arzon\n"
        "/narx kartoshka Andijon — bitta shaharda\n"
        "/aksiya — hozirgi aksiyalar\n"
        "Yoki shunchaki mahsulot nomini yozing.\n\n"
        "/ping, /status — bot ishlayaptimi"
    )


async def _reply_from_db(update, context, answer):
    conn = context.application.bot_data.get("db")
    if conn is None:
        await update.message.reply_text("Ma'lumotlar bazasi hozir mavjud emas.")
        return
    try:
        text = answer(conn)
    except sqlite3.Error:
        logger.exception("Price lookup failed")
        text = "Narxlarni o'qib bo'lmadi, birozdan keyin urinib ko'ring."
    await update.message.reply_text(text)


async def narx(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/narx sut [shahar]: where a product is cheapest."""
    words = list(context.args or [])
    await _reply_from_db(update, context, lambda conn: prices.price_answer(conn, words))


async def narx_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """A plain message to the bot in a private chat is a price question."""
    words = (update.message.text or "").split()[:6]
    await _reply_from_db(update, context, lambda conn: prices.price_answer(conn, words))


async def aksiya(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _reply_from_db(update, context, prices.promotions_answer)


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("pong")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lines = [f"Worker is running, {database_status()}."]
    try:
        counts = db.count_by_status(context.application.bot_data["db"])
        lines.append(
            "Posts: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
            if counts else "Posts: none yet."
        )
    except (KeyError, sqlite3.Error):
        pass
    await update.message.reply_text("\n".join(lines))


async def start_scheduler(application: Application) -> None:
    conn = db.connect(DATABASE_PATH)
    application.bot_data["db"] = conn
    if not CHANNEL_ID:
        logger.warning("TELEGRAM_CHANNEL_ID is not set: posts will not be published.")
        return
    application.create_task(
        scheduler.run_forever(
            conn,
            publisher.make_publisher(application.bot, CHANNEL_ID, MEDIA_ROOT),
            POLL_INTERVAL,
        ),
        name="scheduler",
    )


def add_handlers(application: Application, discussion_group_id=None) -> None:
    """The bot's handlers; also used by the GitHub Actions publisher."""
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("ping", ping))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("narx", narx))
    application.add_handler(CommandHandler("aksiya", aksiya))
    application.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, narx_text))
    if discussion_group_id:
        application.add_handler(comments.make_handler(discussion_group_id))


def main() -> None:
    if os.environ.get("PUBLISH_WITH_GITHUB", "").strip() == "1":
        # Laptop + GitHub mode: GitHub Actions publishes (datasync.py). A
        # worker here would publish the same posts from another copy.
        logger.info("PUBLISH_WITH_GITHUB=1: GitHub Actions publishes the posts, "
                    "so the worker does not run here.")
        sys.exit(0)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        logger.error(
            "TELEGRAM_BOT_TOKEN is not set. Get a token from @BotFather, "
            "put it in the .env file and run: docker compose up -d worker"
        )
        # Exit code 0: Docker restarts the worker only after a real crash.
        sys.exit(0)

    logger.info("Starting worker, %s", database_status())

    application = Application.builder().token(token).post_init(start_scheduler).build()
    add_handlers(application, int(DISCUSSION_GROUP_ID) if DISCUSSION_GROUP_ID else None)
    if not DISCUSSION_GROUP_ID:
        logger.info("TELEGRAM_DISCUSSION_GROUP_ID is not set: comments cannot be "
                    "switched off per post.")
    # bootstrap_retries=-1: if Telegram cannot be reached at start (no
    # internet yet), keep trying instead of exiting.
    application.run_polling(allowed_updates=Update.ALL_TYPES, bootstrap_retries=-1)


if __name__ == "__main__":
    main()
