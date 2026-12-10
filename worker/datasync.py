"""Laptop + GitHub mode: the data travels through GitHub, GitHub Actions publishes.

The back office runs on an editor's laptop only while it is used. The
data (database + photos) is saved to GitHub as one encrypted file, and a
GitHub Actions job publishes the due posts every few minutes. ``office.ps1``
in the project folder drives the laptop side; ``.github/workflows/
publish.yml`` the GitHub side. This module is the part both share:

* ``pack`` / ``unpack``: the data folder <-> one encrypted file
  (``bundle.enc`` on the ``data`` branch). The repository is public, so the
  file is encrypted with ``DATA_KEY`` (Fernet: AES with an authentication
  check); without the key it cannot be read.
* ``apply-ledger``: copy GitHub's publish log into the laptop database
  (see ledger.py).
* ``publish``: one GitHub Actions run (``publish_run``): publish the due
  posts with the same scheduler and publisher as the always-on worker,
  then answer the bot commands and comment forwards that arrived since the
  last run.

How a double publish is still prevented: before a post is sent, the run
writes "publishing" for it into the publish log and pushes the log to
GitHub. Only if that push succeeds is the post sent. A run that stops
half-way leaves "publishing" behind, and the next run turns it into
"failed" with a note to check the channel, exactly like the worker's
stale-post rule. Two runs never overlap (the workflow's concurrency group).
"""

import argparse
import asyncio
import io
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken

import db
import ledger as ledger_mod
import prices
import scheduler

logger = logging.getLogger("worker.datasync")

DB_NAME = "db.sqlite3"
MEDIA_NAME = "media"
IDENTITY_NAME = "identity"
# How long a run listens for the channel post's copy in the discussion
# group, so comments can be switched off at once. Later copies are handled
# by the next run.
COMMENTS_WAIT_SECONDS = 15
# The bot's own daily promotions post goes out at the first run after
# this hour (Tashkent time). Only with DAILY_POST=1 (a repository variable).
DIGEST_HOUR = 9
# The bot's command menu in Telegram ("/" button). Bump the version after
# a change, so the next run sends the new menu once.
COMMANDS = [
    ("narx", "Mahsulot qayerda arzon: /narx sut"),
    ("aksiya", "Hozirgi aksiyalar"),
    ("start", "Bot haqida"),
]
COMMANDS_VERSION = 1


class SyncError(Exception):
    """A problem the person running the sync must fix; shown without a traceback."""


# --- the encrypted data file -------------------------------------------------

def read_identity(data_dir, create=False):
    path = os.path.join(data_dir, IDENTITY_NAME)
    if os.path.isfile(path):
        with open(path, encoding="ascii") as file:
            return file.read().strip()
    if not create:
        return ""
    identity = uuid.uuid4().hex
    with open(path, "w", encoding="ascii") as file:
        file.write(identity + "\n")
    return identity


def fernet(key):
    if not key:
        raise SyncError("DATA_KEY is not set.")
    try:
        return Fernet(key.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise SyncError("DATA_KEY is not a valid key.") from error


def pack(data_dir, out_path, key):
    """Encrypt the database (a consistent snapshot, even while the web app
    runs), the photos and the identity into ``out_path``."""
    database = os.path.join(data_dir, DB_NAME)
    if not os.path.isfile(database):
        raise SyncError(f"There is no database at {database} to save.")
    read_identity(data_dir, create=True)
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = os.path.join(tmp, DB_NAME)
        with closing(sqlite3.connect(database, timeout=30)) as source, \
                closing(sqlite3.connect(snapshot)) as target:
            source.backup(target)
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            tar.add(snapshot, DB_NAME)
            tar.add(os.path.join(data_dir, IDENTITY_NAME), IDENTITY_NAME)
            media = os.path.join(data_dir, MEDIA_NAME)
            if os.path.isdir(media):
                tar.add(media, MEDIA_NAME)
    token = fernet(key).encrypt(buffer.getvalue())
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as file:
        file.write(token)
    return len(token)


def unpack(in_path, data_dir, key):
    """Replace the data folder's database, photos and identity with the
    ones in ``in_path``. The replaced ones are kept in ``previous/``."""
    with open(in_path, "rb") as file:
        token = file.read()
    try:
        raw = fernet(key).decrypt(token)
    except InvalidToken as error:
        raise SyncError(
            "DATA_KEY does not match the key the data was saved with."
        ) from error
    os.makedirs(data_dir, exist_ok=True)
    incoming = os.path.join(data_dir, ".incoming")
    previous = os.path.join(data_dir, "previous")
    for folder in (incoming, previous):
        shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(incoming)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        tar.extractall(incoming, filter="data")
    names = (DB_NAME, f"{DB_NAME}-journal", f"{DB_NAME}-wal", f"{DB_NAME}-shm",
             MEDIA_NAME, IDENTITY_NAME)
    os.makedirs(previous)
    for name in names:
        current = os.path.join(data_dir, name)
        if os.path.exists(current):
            shutil.move(current, os.path.join(previous, name))
    for name in os.listdir(incoming):
        shutil.move(os.path.join(incoming, name), os.path.join(data_dir, name))
    os.rmdir(incoming)


# --- the publish log on GitHub ------------------------------------------------

def git(*args, env=None):
    result = subprocess.run(
        ["git", *args], capture_output=True, text=True, env=env, check=False
    )
    if result.returncode != 0:
        raise SyncError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


class GitLogStore:
    """Saves the publish log as ``ledger.json``, one commit per save, on
    ``branch`` of the ``origin`` remote. Calling the store saves and pushes."""

    def __init__(self, ledger, path, branch, parent=""):
        self.ledger = ledger
        self.path = path
        self.branch = branch
        self.parent = parent

    def __call__(self):
        ledger_mod.save(self.ledger, self.path)
        blob = git("hash-object", "-w", "--no-filters", self.path)
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},ledger.json",
                env=env)
            tree = git("write-tree", env=env)
        parents = ["-p", self.parent] if self.parent else []
        commit = git("commit-tree", tree, *parents, "-m", "Update the publish log")
        git("push", "origin", f"{commit}:refs/heads/{self.branch}")
        self.parent = commit


async def publish_run(conn, ledger, save_ledger, publish, now=None):
    """One publishing pass of GitHub Actions on its copy of the database."""
    if ledger_mod.fail_in_flight(ledger):
        save_ledger()
    ledger_mod.apply(conn, ledger)
    # Posts left in "publishing" by an always-on worker that ran before.
    touched = {row["id"] for row in conn.execute(
        f"SELECT id FROM {db.TABLE} WHERE status = ?", (db.PUBLISHING,))}

    async def publish_logged(post):
        key = str(post["id"])
        previous = ledger["posts"].get(key)
        touched.add(post["id"])
        ledger_mod.record(ledger, post)  # status "publishing"
        try:
            save_ledger()
        except Exception as error:
            if previous is None:
                ledger["posts"].pop(key)
            else:
                ledger["posts"][key] = previous
            raise scheduler.RetryLater(
                0, f"Could not save the publish log, so nothing was sent: {error}"
            ) from error
        return await publish(post)

    # The copy is private to this run, so anything still "publishing" in it
    # is stale at once.
    summary = await scheduler.run_once(conn, publish_logged, now=now,
                                       stale_after=timedelta(0))
    for post_id in sorted(touched):
        post = db.load_post(conn, post_id)
        if post:
            ledger_mod.record(ledger, post)
    if touched:
        save_ledger()
    return summary


async def post_daily_digest(bot, conn, ledger, save_ledger, channel, now=None):
    """Once a day, post the running promotions to the channel by the bot
    itself, without an editor. Skipped when they have not changed since
    the last such post. Returns what happened, for the log."""
    now = now or datetime.now(prices.TASHKENT)
    if now.hour < DIGEST_HOUR:
        return "not yet time"
    state = ledger.setdefault("digest", {})
    day = now.date().isoformat()
    if state.get("date") == day:
        return "already done today"
    result = prices.daily_digest(conn, now.date())
    # The day is saved before sending, so a run that stops half-way never
    # leads to a second post that day.
    state["date"] = day
    save_ledger()
    if result is None:
        return "no promotions"
    text, fingerprint = result
    if fingerprint == state.get("fingerprint"):
        return "promotions unchanged"
    await bot.send_message(chat_id=channel, text=text)
    state["fingerprint"] = fingerprint
    save_ledger()
    return "posted"


async def answer_updates(application, conn, wait_seconds):
    """Handle what reached the bot since the last run: /start, /ping,
    /status and the channel-post copies in the discussion group."""
    from telegram import Update
    from telegram.error import Conflict

    application.bot_data["db"] = conn
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    offset = None
    handled = 0
    while True:
        timeout = max(0, min(int(deadline - loop.time()), 10))
        try:
            updates = await application.bot.get_updates(
                offset=offset, timeout=timeout, read_timeout=timeout + 10,
                allowed_updates=Update.ALL_TYPES,
            )
        except Conflict:
            logger.warning("Another copy of the bot is reading its messages "
                           "(a worker on a laptop?). Commands were not answered.")
            return handled
        for update in updates:
            await application.process_update(update)
            offset = update.update_id + 1
            handled += 1
        if not updates and loop.time() >= deadline:
            break
    if offset is not None:
        # Tell Telegram the updates are done, so the next run skips them.
        await application.bot.get_updates(offset=offset, timeout=0)
    return handled


# --- command line ---------------------------------------------------------------

def data_dir_from_env():
    return os.path.dirname(os.environ.get("DATABASE_PATH", f"/data/{DB_NAME}"))


def cmd_new_key(args):
    print(Fernet.generate_key().decode("ascii"))


def cmd_pack(args):
    size = pack(data_dir_from_env(), args.file, os.environ.get("DATA_KEY", ""))
    print(f"Packed the data: {size // 1024} KB")


def cmd_unpack(args):
    unpack(args.file, data_dir_from_env(), os.environ.get("DATA_KEY", ""))
    print("Unpacked the data from GitHub.")


def cmd_apply_ledger(args):
    data_dir = data_dir_from_env()
    ledger = ledger_mod.load(args.file, read_identity(data_dir))
    with closing(db.connect(os.path.join(data_dir, DB_NAME))) as conn:
        changed = ledger_mod.apply(conn, ledger)
    print(f"Publish log applied: {len(changed)} post(s) updated.")


def cmd_publish(args):
    work = os.path.abspath(args.workdir)
    unpack(args.bundle, work, os.environ.get("DATA_KEY", ""))
    ledger = ledger_mod.load(args.ledger, read_identity(work))
    store = GitLogStore(ledger, args.ledger, args.branch, args.parent)
    database = os.path.join(work, DB_NAME)
    media = os.path.join(work, MEDIA_NAME)
    os.environ["DATABASE_PATH"] = database  # for the bot's /status answer
    os.environ["MEDIA_ROOT"] = media

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
    group = os.environ.get("TELEGRAM_DISCUSSION_GROUP_ID", "").strip()
    with closing(db.connect(database)) as conn:
        if not token or not channel:
            due = len(db.due_post_ids(conn, db.utcnow(), 1000))
            print(f"::notice::TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID is not set, "
                  f"so nothing was published ({due} post(s) are due).")
            return
        asyncio.run(_publish_and_answer(conn, ledger, store, token, channel,
                                        group, media))


async def _publish_and_answer(conn, ledger, store, token, channel, group, media):
    from telegram.ext import Application

    import bot
    import publisher

    application = Application.builder().token(token).build()
    bot.add_handlers(application, int(group) if group else None)
    async with application:
        summary = await publish_run(
            conn, ledger, store,
            publisher.make_publisher(application.bot, channel, media),
        )
        print(f"Publishing: {summary}")
        if ledger.get("commands_version") != COMMANDS_VERSION:
            await application.bot.set_my_commands(COMMANDS)
            ledger["commands_version"] = COMMANDS_VERSION
            store()
            print("Bot command menu updated.")
        if os.environ.get("DAILY_POST", "").strip() == "1":
            try:
                outcome = await post_daily_digest(
                    application.bot, conn, ledger, store, channel)
            except Exception as error:  # noqa: BLE001 - commands still get answers
                outcome = f"failed: {error}"
                logger.warning("Daily post failed: %s", error)
            print(f"Daily post: {outcome}")
        wait = COMMENTS_WAIT_SECONDS if group and summary["published"] else 0
        handled = await answer_updates(application, conn, wait)
        print(f"Bot messages handled: {handled}")


def main(argv=None):
    logging.basicConfig(format="%(levelname)s %(name)s: %(message)s",
                        level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # URLs hold the token
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new-key").set_defaults(run=cmd_new_key)
    for name, run in (("pack", cmd_pack), ("unpack", cmd_unpack),
                      ("apply-ledger", cmd_apply_ledger)):
        command = commands.add_parser(name)
        command.add_argument("file")
        command.set_defaults(run=run)
    command = commands.add_parser("publish")
    command.add_argument("--bundle", required=True)
    command.add_argument("--ledger", required=True)
    command.add_argument("--workdir", required=True)
    command.add_argument("--branch", default="publish-log")
    command.add_argument("--parent", default="")
    command.set_defaults(run=cmd_publish)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except SyncError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
