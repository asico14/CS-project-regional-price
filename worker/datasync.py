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


class SavedData:
    """The data saved from the laptop, as a database the run can use.

    ``head()`` says which save is on GitHub now; ``load()`` unpacks it. In a
    single pass the bundle the workflow fetched is used as it is; while
    watching, a newer save is fetched from the ``data`` branch so edits
    made on the laptop meanwhile are respected.
    """

    def __init__(self, workdir, key, bundle=None, follow_branch=False):
        self.workdir = os.path.abspath(workdir)
        self.key = key
        self.bundle = bundle
        self.follow_branch = follow_branch
        self.loads = 0

    def head(self):
        if not self.follow_branch:
            return "bundle"
        return git("ls-remote", "origin", "refs/heads/data").split()[0]

    def load(self):
        self.loads += 1
        work = os.path.join(self.workdir, f"v{self.loads}")
        bundle = self.bundle
        if self.follow_branch:
            git("fetch", "--quiet", "--no-tags", "--depth=1", "origin", "data")
            data = subprocess.run(["git", "show", "FETCH_HEAD:bundle.enc"],
                                  capture_output=True, check=True).stdout
            bundle = os.path.join(self.workdir, f"bundle-v{self.loads}.enc")
            os.makedirs(self.workdir, exist_ok=True)
            with open(bundle, "wb") as file:
                file.write(data)
        unpack(bundle, work, self.key)
        os.environ["DATABASE_PATH"] = os.path.join(work, DB_NAME)  # for /status
        os.environ["MEDIA_ROOT"] = os.path.join(work, MEDIA_NAME)
        return db.connect(os.path.join(work, DB_NAME)), os.path.join(work, MEDIA_NAME)


# --- the bot's price list (read by the Cloudflare Worker) ----------------------

SNAPSHOT_BRANCH = "bot-data"
# Channel posts whose comment setting the Worker needs to know.
SNAPSHOT_POSTS_DAYS = 3


# Pack photos that are in the public repository (the demo catalogue); the
# website and the bot link to them on GitHub. Photos uploaded in the back
# office stay private, so those products show a tile instead.
PHOTO_DIR = os.environ.get("SITE_PHOTO_DIR", os.path.join("web", "catalog", "demo_catalog", "photos"))


def build_snapshot(conn, now=None, photo_dir=None):
    """Everything the always-on bot and the website need: active products
    with their current price in every active store, the categories, and
    which recent channel posts have comments switched off. Prices are
    public information; nothing private goes in here.

    Format (v2): products are objects
    ``{"i": id, "n": name, "b": brand, "u": unit, "s": size,
    "c": category index, "o": offers, "ph": barcode of a public photo}``,
    offers ``[price, regular_price, promo_until, store index, observed_on]``
    sorted by price."""
    now = now or db.utcnow()
    photo_dir = PHOTO_DIR if photo_dir is None else photo_dir
    cities = [r["name"] for r in conn.execute("SELECT name FROM locations_city ORDER BY name")]
    city_index = {name: i for i, name in enumerate(cities)}
    stores, store_index = [], {}
    for row in conn.execute(
            "SELECT s.id, s.name, c.name AS city FROM locations_store s "
            "JOIN locations_city c ON c.id = s.city_id WHERE s.is_active = 1 ORDER BY s.id"):
        store_index[row["id"]] = len(stores)
        stores.append([row["name"], city_index[row["city"]]])
    categories, category_index = [], {}
    for row in conn.execute("SELECT id, name, icon FROM catalog_category ORDER BY name"):
        category_index[row["id"]] = len(categories)
        categories.append([row["name"], row["icon"] or "🛒"])
    rows = conn.execute(prices.CURRENT_PRICES.replace(
        "SELECT pr.product_id,", "SELECT pr.product_id, pr.store_id,")).fetchall()
    by_product = {}
    for row in rows:
        by_product.setdefault(row["product_id"], []).append([
            row["price"], row["regular_price"],
            str(row["promo_until"])[:10] if row["promo_until"] else None,
            store_index[row["store_id"]], str(row["observed_on"])[:10],
        ])
    products = []
    for row in conn.execute(
            "SELECT id, name, brand, unit, unit_size, category_id, barcode, image "
            "FROM catalog_product WHERE is_active = 1 ORDER BY name, brand"):
        product = {
            "i": row["id"], "n": row["name"], "b": row["brand"], "u": row["unit"],
            "s": float(row["unit_size"]), "c": category_index.get(row["category_id"], 0),
            "o": sorted(by_product.get(row["id"], []), key=lambda o: o[0]),
        }
        barcode = row["barcode"] or ""
        if barcode and row["image"] and photo_dir and \
                os.path.isfile(os.path.join(photo_dir, f"{barcode}.jpg")):
            product["ph"] = barcode
        products.append(product)
    since = db.to_db(now - timedelta(days=SNAPSHOT_POSTS_DAYS))
    comments = {
        str(r["telegram_message_id"]): int(bool(r["comments_enabled"]))
        for r in conn.execute(
            f"SELECT telegram_message_id, comments_enabled FROM {db.TABLE} "
            "WHERE status = ? AND telegram_message_id IS NOT NULL AND published_at >= ?",
            (db.PUBLISHED, since))
    }
    return {"v": 2, "cities": cities, "stores": stores, "categories": categories,
            "products": products, "comments": comments}


class SnapshotStore:
    """Pushes the price list to the ``bot-data`` branch when it changed
    (one commit, no history: only the latest list matters)."""

    def __init__(self, ledger, save_ledger, workdir, branch=SNAPSHOT_BRANCH):
        self.ledger = ledger
        self.save_ledger = save_ledger
        self.path = os.path.join(workdir, "snapshot.json")
        self.branch = branch

    def update(self, conn):
        import hashlib
        import json

        snapshot = build_snapshot(conn)
        body = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        if self.ledger.get("snapshot") == digest:
            return False
        snapshot["generated"] = db.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8", newline="\n") as file:
            json.dump(snapshot, file, ensure_ascii=False, separators=(",", ":"))
        blob = git("hash-object", "-w", "--no-filters", self.path)
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},snapshot.json", env=env)
            tree = git("write-tree", env=env)
        commit = git("commit-tree", tree, "-m", "Price list for the bot")
        git("push", "--force", "origin", f"{commit}:refs/heads/{self.branch}")
        self.ledger["snapshot"] = digest
        self.save_ledger()
        print("Bot price list updated.", flush=True)
        return True


async def watch(application, data, ledger, store, channel, group, until,
                clock=None, now=None, sleep=asyncio.sleep, poll_seconds=60,
                snapshot=None, answer=True):
    """Publish, answer the bot, and keep doing so every ``poll_seconds``
    while the next scheduled post is due before ``until`` (monotonic
    seconds). Returns when that post is due, if it is later (the caller
    starts a fresh run for it), or None when nothing is scheduled."""
    import publisher

    clock = clock or db.utcnow
    now = now or asyncio.get_running_loop().time
    head, conn = None, None
    try:
        while True:
            current = data.head()
            if current != head:
                if conn is not None:
                    conn.close()
                conn, media = data.load()
                head = current
                print(f"Using the data saved as {head[:12]}")
            summary = await publish_run(
                conn, ledger, store,
                publisher.make_publisher(application.bot, channel, media),
                now=clock(),
            )
            if any(summary.values()):
                print(f"Publishing: {summary}", flush=True)
            await _daily_and_menu(application, conn, ledger, store, channel)
            if snapshot is not None:
                try:
                    snapshot.update(conn)
                except Exception as error:  # noqa: BLE001 - publishing goes on
                    logger.warning("Bot price list not updated: %s", error)
            if answer:
                wait = COMMENTS_WAIT_SECONDS if group and summary["published"] else 0
                handled = await answer_updates(application, conn, wait)
                if handled:
                    print(f"Bot messages handled: {handled}", flush=True)
            due = db.next_scheduled_at(conn)
            if due is None:
                return None
            seconds = (due - clock()).total_seconds()
            if now() + max(seconds, 0) > until:
                return due
            await sleep(min(poll_seconds, max(1, seconds)))
    finally:
        if conn is not None:
            conn.close()


async def _daily_and_menu(application, conn, ledger, store, channel):
    if ledger.get("commands_version") != COMMANDS_VERSION:
        await application.bot.set_my_commands(COMMANDS)
        ledger["commands_version"] = COMMANDS_VERSION
        store()
        print("Bot command menu updated.")
    if os.environ.get("DAILY_POST", "").strip() == "1":
        try:
            outcome = await post_daily_digest(application.bot, conn, ledger, store, channel)
        except Exception as error:  # noqa: BLE001 - commands still get answers
            outcome = f"failed: {error}"
            logger.warning("Daily post failed: %s", error)
        if outcome == "posted":
            print("Daily post: posted")


def start_next_run():
    """Ask GitHub to run this workflow again (allowed for GITHUB_TOKEN)."""
    import json
    import urllib.request

    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        print("::warning::Cannot start the next run: no GITHUB_TOKEN.")
        return False
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/publish.yml/dispatches",
        data=json.dumps({"ref": os.environ.get("GITHUB_REF_NAME", "main")}).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status == 204


def cmd_publish(args):
    key = os.environ.get("DATA_KEY", "")
    work = os.path.abspath(args.workdir)
    data = SavedData(work, key, bundle=args.bundle, follow_branch=args.watch_minutes > 0)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
    group = os.environ.get("TELEGRAM_DISCUSSION_GROUP_ID", "").strip()
    if not token or not channel:
        unpack(args.bundle, work, key)
        with closing(db.connect(os.path.join(work, DB_NAME))) as conn:
            due = len(db.due_post_ids(conn, db.utcnow(), 1000))
        print(f"::notice::TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID is not set, "
              f"so nothing was published ({due} post(s) are due).")
        return
    if not args.watch_minutes:
        data.bundle = args.bundle
    identity_work = os.path.join(work, "identity-check")
    unpack(args.bundle, identity_work, key)
    ledger = ledger_mod.load(args.ledger, read_identity(identity_work))
    shutil.rmtree(identity_work, ignore_errors=True)
    store = GitLogStore(ledger, args.ledger, args.branch, args.parent)
    next_due = asyncio.run(_run(data, ledger, store, token, channel, group,
                                args.watch_minutes))
    if next_due is not None and args.watch_minutes:
        print(f"Next post is due at {next_due:%Y-%m-%d %H:%M} UTC: starting a new run.")
        start_next_run()


async def _run(data, ledger, store, token, channel, group, watch_minutes):
    from telegram.ext import Application

    import bot

    application = Application.builder().token(token).build()
    bot.add_handlers(application, int(group) if group else None)
    async with application:
        # With the always-on bot (Cloudflare Worker) Telegram sends messages
        # to the Worker's webhook: this run must not read them as well.
        webhook = (await application.bot.get_webhook_info()).url
        if webhook:
            print("The always-on bot answers messages; this run only publishes.")
        until = asyncio.get_running_loop().time() + watch_minutes * 60
        snapshot = SnapshotStore(ledger, store, os.path.join(data.workdir, "bot-data"))
        return await watch(application, data, ledger, store, channel, group, until,
                           snapshot=snapshot, answer=not webhook)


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
    command.add_argument("--watch-minutes", type=int, default=0,
                         help="keep publishing on time and answering the bot "
                              "this long while posts are scheduled")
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
