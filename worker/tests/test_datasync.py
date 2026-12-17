import asyncio
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from tests.helpers import NOW, add_post, get, make_db

import bot
import datasync
import db
import ledger as ledger_mod
from scheduler import PublishFailed

KEY = "sJ2sk0bSu1OrcV4b0kW9yTjDd0rCH6eqLx3j0zq1Y8M="


def temp_dir(test):
    path = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, path, ignore_errors=True)
    return path


class FakeStore:
    """Stands in for GitLogStore: keeps a copy of the log at each save."""

    def __init__(self, ledger, fail=False):
        self.ledger = ledger
        self.fail = fail
        self.saves = []

    def __call__(self):
        if self.fail:
            raise datasync.SyncError("push rejected")
        self.saves.append(json.loads(json.dumps(self.ledger)))


class FakePublisher:
    def __init__(self, error=None):
        self.sent = []
        self.error = error

    async def __call__(self, post):
        if self.error:
            raise self.error
        self.sent.append(post["id"])
        return 500 + post["id"]


def run(conn, ledger, store, publish):
    return asyncio.run(datasync.publish_run(conn, ledger, store, publish, now=NOW))


class LedgerApplyTests(unittest.TestCase):
    def entry(self, conn, post_id, **changes):
        post = get(conn, post_id)
        post.update(changes)
        return ledger_mod.entry_from_post(post)

    def test_published_always_wins(self):
        laptop = make_db()
        post_id = add_post(laptop, attempts=3)  # still "scheduled" on the laptop
        ledger = {"identity": "x", "posts": {str(post_id): self.entry(
            laptop, post_id, status="published", attempts=1,
            telegram_message_id=77)}}
        self.assertEqual(ledger_mod.apply(laptop, ledger), [post_id])
        post = get(laptop, post_id)
        self.assertEqual((post["status"], post["telegram_message_id"]), ("published", 77))
        self.assertEqual(ledger_mod.apply(laptop, ledger), [])  # nothing new

    def test_failure_applies_until_the_laptop_has_seen_it(self):
        laptop = make_db()
        post_id = add_post(laptop)
        failed = self.entry(laptop, post_id, status="failed", attempts=1,
                            last_error="Too long")
        ledger = {"identity": "x", "posts": {str(post_id): failed}}
        ledger_mod.apply(laptop, ledger)
        self.assertEqual(get(laptop, post_id)["status"], "failed")
        # The editor reschedules the failed post: their choice wins now.
        laptop.execute("UPDATE posts_post SET status='scheduled', last_error='' "
                       "WHERE id=?", (post_id,))
        self.assertEqual(ledger_mod.apply(laptop, ledger), [])
        self.assertEqual(get(laptop, post_id)["status"], "scheduled")

    def test_in_flight_then_failed(self):
        laptop = make_db()
        post_id = add_post(laptop)
        entry = self.entry(laptop, post_id, status="publishing", attempts=1)
        ledger_mod.apply(laptop, {"identity": "x", "posts": {str(post_id): entry}})
        post = get(laptop, post_id)
        self.assertEqual(post["status"], "publishing")
        self.assertIsNotNone(post["locked_at"])
        entry.update(status="failed", last_error="Bad request")
        ledger_mod.apply(laptop, {"identity": "x", "posts": {str(post_id): entry}})
        self.assertEqual(get(laptop, post_id)["status"], "failed")

    def test_deleted_post_is_skipped(self):
        laptop = make_db()
        post_id = add_post(laptop)
        entry = self.entry(laptop, post_id, status="published", attempts=1)
        laptop.execute("DELETE FROM posts_post")
        self.assertEqual(
            ledger_mod.apply(laptop, {"identity": "x", "posts": {"1": entry}}), [])

    def test_log_of_another_database_is_ignored(self):
        path = os.path.join(temp_dir(self), "ledger.json")
        ledger_mod.save({"identity": "old", "posts": {"1": {}}}, path)
        self.assertEqual(ledger_mod.load(path, "new"), ledger_mod.new("new"))
        self.assertEqual(ledger_mod.load(path, "old")["posts"], {"1": {}})
        self.assertEqual(ledger_mod.load(path + ".missing", "new"),
                         ledger_mod.new("new"))


class PublishRunTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_db()
        self.ledger = ledger_mod.new("x")
        self.store = FakeStore(self.ledger)

    def test_due_post_is_logged_before_and_after_sending(self):
        post_id = add_post(self.conn)
        add_post(self.conn, minutes=30)  # not due yet
        publish = FakePublisher()
        summary = run(self.conn, self.ledger, self.store, publish)
        self.assertEqual(summary["published"], 1)
        self.assertEqual(publish.sent, [post_id])
        before, after = self.store.saves
        self.assertEqual(before["posts"][str(post_id)]["status"], "publishing")
        entry = after["posts"][str(post_id)]
        self.assertEqual((entry["status"], entry["telegram_message_id"]),
                         ("published", 500 + post_id))

    def test_nothing_is_sent_when_the_log_cannot_be_saved(self):
        post_id = add_post(self.conn)
        publish = FakePublisher()
        with self.assertRaises(datasync.SyncError):
            run(self.conn, self.ledger, FakeStore(self.ledger, fail=True), publish)
        self.assertEqual(publish.sent, [])
        self.assertEqual(get(self.conn, post_id)["status"], "scheduled")

    def test_stale_laptop_copy_is_not_published_twice(self):
        post_id = add_post(self.conn)
        run(self.conn, self.ledger, self.store, FakePublisher())
        # Next run: the laptop saved its data without having seen the result.
        laptop = make_db()
        add_post(laptop)
        publish = FakePublisher()
        summary = run(laptop, self.ledger, FakeStore(self.ledger), publish)
        self.assertEqual(publish.sent, [])
        self.assertEqual(summary["published"], 0)
        self.assertEqual(get(laptop, post_id)["status"], "published")

    def test_interrupted_run_becomes_failed_not_retried(self):
        post_id = add_post(self.conn)
        post = get(self.conn, post_id)
        post.update(status="publishing", attempts=1)
        ledger_mod.record(self.ledger, post)
        publish = FakePublisher()
        run(self.conn, self.ledger, self.store, publish)
        self.assertEqual(publish.sent, [])
        self.assertEqual(get(self.conn, post_id)["status"], "failed")
        self.assertEqual(self.ledger["posts"][str(post_id)]["last_error"],
                         ledger_mod.IN_FLIGHT_ERROR)

    def test_failure_is_logged_and_a_reschedule_publishes_again(self):
        post_id = add_post(self.conn)
        run(self.conn, self.ledger, self.store, FakePublisher(PublishFailed("No")))
        self.assertEqual(self.ledger["posts"][str(post_id)]["status"], "failed")
        # The laptop sees the failure, the editor reschedules.
        ledger_mod.apply(self.conn, self.ledger)
        self.conn.execute("UPDATE posts_post SET status='scheduled' WHERE id=?",
                          (post_id,))
        publish = FakePublisher()
        run(self.conn, self.ledger, self.store, publish)
        self.assertEqual(publish.sent, [post_id])
        self.assertEqual(self.ledger["posts"][str(post_id)]["attempts"], 2)

    def test_worker_leftover_in_publishing_is_failed_and_logged(self):
        post_id = add_post(self.conn, status="publishing",
                           locked_at=db.to_db(NOW - timedelta(minutes=1)),
                           attempts=1)
        run(self.conn, self.ledger, self.store, FakePublisher())
        self.assertEqual(self.ledger["posts"][str(post_id)]["status"], "failed")

    def test_no_saves_when_nothing_is_due(self):
        add_post(self.conn, minutes=30)
        run(self.conn, self.ledger, self.store, FakePublisher())
        self.assertEqual(self.store.saves, [])


class PackTests(unittest.TestCase):
    def make_data(self):
        data = temp_dir(self)
        with closing(make_db(os.path.join(data, "db.sqlite3"))) as conn:
            add_post(conn)
        os.makedirs(os.path.join(data, "media", "posts"))
        with open(os.path.join(data, "media", "posts", "a.jpg"), "wb") as file:
            file.write(b"photo")
        return data

    def test_round_trip_keeps_the_previous_data(self):
        source = self.make_data()
        bundle = os.path.join(temp_dir(self), "bundle.enc")
        datasync.pack(source, bundle, KEY)
        with open(bundle, "rb") as file:
            self.assertNotIn(b"Arzon sut", file.read())  # encrypted
        target = temp_dir(self)
        with open(os.path.join(target, "db.sqlite3"), "w") as file:
            file.write("old")
        datasync.unpack(bundle, target, KEY)
        with closing(db.connect(os.path.join(target, "db.sqlite3"))) as conn:
            self.assertEqual(get(conn, 1)["body"], "Arzon sut")
        with open(os.path.join(target, "media", "posts", "a.jpg"), "rb") as file:
            self.assertEqual(file.read(), b"photo")
        self.assertEqual(datasync.read_identity(target),
                         datasync.read_identity(source))
        with open(os.path.join(target, "previous", "db.sqlite3")) as file:
            self.assertEqual(file.read(), "old")

    def test_wrong_or_missing_key(self):
        bundle = os.path.join(temp_dir(self), "bundle.enc")
        datasync.pack(self.make_data(), bundle, KEY)
        other = "x" * 43 + "="
        for key in ("", "not a key", other):
            with self.subTest(key=key), self.assertRaises(datasync.SyncError):
                datasync.unpack(bundle, temp_dir(self), key)

    def test_nothing_to_pack(self):
        with self.assertRaises(datasync.SyncError):
            datasync.pack(temp_dir(self), os.path.join(temp_dir(self), "b"), KEY)


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class GitLogStoreTests(unittest.TestCase):
    def test_each_save_is_a_pushed_commit(self):
        root = temp_dir(self)
        remote, clone = os.path.join(root, "remote.git"), os.path.join(root, "clone")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
        subprocess.run(["git", "init", "-q", clone], check=True)
        subprocess.run(["git", "-C", clone, "remote", "add", "origin", remote],
                       check=True)
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        ledger = ledger_mod.new("x")
        path = os.path.join(clone, "ledger.json")
        with mock.patch.dict(os.environ, env), contextlib.chdir(clone):
            store = datasync.GitLogStore(ledger, path, "publish-log")
            store()
            first = store.parent
            ledger["posts"]["1"] = {"status": "published"}
            store()
        log = subprocess.run(
            ["git", "-C", remote, "log", "--format=%H", "publish-log"],
            capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(log, [store.parent, first])
        shown = subprocess.run(
            ["git", "-C", remote, "show", "publish-log:ledger.json"],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(shown)["posts"], {"1": {"status": "published"}})


class FakeBot:
    def __init__(self, batches, conflict=False):
        self.batches = list(batches)
        self.conflict = conflict
        self.calls = []

    async def get_updates(self, offset=None, timeout=0, **kwargs):
        self.calls.append(offset)
        if self.conflict:
            from telegram.error import Conflict
            raise Conflict("terminated by other getUpdates request")
        return self.batches.pop(0) if self.batches else []


class FakeApp:
    def __init__(self, bot_):
        self.bot = bot_
        self.bot_data = {}
        self.processed = []

    async def process_update(self, update):
        self.processed.append(update.update_id)


class AnswerUpdatesTests(unittest.TestCase):
    def test_updates_are_handled_and_confirmed(self):
        updates = [SimpleNamespace(update_id=7), SimpleNamespace(update_id=8)]
        app = FakeApp(FakeBot([updates]))
        handled = asyncio.run(datasync.answer_updates(app, "conn", 0))
        self.assertEqual((handled, app.processed), (2, [7, 8]))
        self.assertEqual(app.bot.calls, [None, 9, 9])  # last call confirms
        self.assertEqual(app.bot_data["db"], "conn")

    def test_conflict_with_a_running_worker(self):
        app = FakeApp(FakeBot([], conflict=True))
        with self.assertLogs("worker.datasync", "WARNING"):
            self.assertEqual(asyncio.run(datasync.answer_updates(app, "c", 0)), 0)


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.data = temp_dir(self)
        self.database = os.path.join(self.data, "db.sqlite3")
        with closing(make_db(self.database)) as conn:
            add_post(conn)
        env = {"DATABASE_PATH": self.database, "DATA_KEY": KEY,
               "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHANNEL_ID": ""}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = datasync.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def test_new_key(self):
        code, output = self.main("new-key")
        self.assertEqual(code, 0)
        datasync.fernet(output.strip())  # a valid key

    def test_pack_unpack_apply_and_publish_without_token(self):
        bundle = os.path.join(temp_dir(self), "bundle.enc")
        self.assertEqual(self.main("pack", bundle)[0], 0)
        self.assertEqual(self.main("unpack", bundle)[0], 0)
        ledger_path = os.path.join(temp_dir(self), "ledger.json")
        ledger_mod.save({"identity": datasync.read_identity(self.data), "posts": {
            "1": {"status": "published", "attempts": 1, "scheduled_at": None,
                  "published_at": None, "telegram_message_id": 9,
                  "last_error": "", "updated_at": ""}}}, ledger_path)
        code, output = self.main("apply-ledger", ledger_path)
        self.assertIn("1 post(s) updated", output)
        code, output = self.main("publish", "--bundle", bundle, "--ledger",
                                 ledger_path, "--workdir", temp_dir(self))
        self.assertEqual(code, 0)
        self.assertIn("nothing was published (1 post(s) are due)", output)

    def test_errors_are_short(self):
        code, output = self.main("unpack", os.path.join(self.data, "db.sqlite3"))
        self.assertEqual(code, 1)
        self.assertIn("Error: DATA_KEY does not match", output)


class WorkerGuardTests(unittest.TestCase):
    def test_worker_does_not_run_when_github_publishes(self):
        with mock.patch.dict(os.environ, {"PUBLISH_WITH_GITHUB": "1",
                                          "TELEGRAM_BOT_TOKEN": "123:abc"}), \
                self.assertRaises(SystemExit) as stop, \
                self.assertLogs("worker", "INFO"):
            bot.main()
        self.assertEqual(stop.exception.code, 0)


if __name__ == "__main__":
    unittest.main()


class FakeSavedData:
    """Stands in for SavedData: a list of databases, one per save."""

    def __init__(self, conns, heads):
        self.conns = list(conns)
        self.heads = list(heads)
        self.loads = 0

    def head(self):
        return self.heads.pop(0) if len(self.heads) > 1 else self.heads[0]

    def load(self):
        self.loads += 1
        return self.conns.pop(0), "/tmp/media"


class WatchTests(unittest.TestCase):
    def run_watch(self, data, until, clock_times):
        app = FakeApp(FakeBot([]))
        app.bot.set_my_commands = mock.AsyncMock()
        ledger = ledger_mod.new("x")
        ticks = {"t": 0.0}
        clocks = iter(clock_times)
        current = {"now": NOW}

        def clock():
            current["now"] = next(clocks, current["now"])
            return current["now"]

        async def fake_sleep(seconds):
            ticks["t"] += seconds

        sent = []

        async def fake_send(bot_, chat_id, post, media_root):
            sent.append(post["id"])
            return 900 + post["id"]

        with mock.patch("publisher.send", fake_send):
            due = asyncio.run(datasync.watch(
                app, data, ledger, FakeStore(ledger), "@c", "", until,
                clock=clock, now=lambda: ticks["t"], sleep=fake_sleep))
        return due, sent, ledger

    def test_waits_for_a_post_and_publishes_it_on_time(self):
        conn = make_db()
        post_id = add_post(conn, minutes=3)  # due in 3 minutes
        # the clock moves 1 minute per pass
        times = [NOW, NOW + timedelta(minutes=1), NOW + timedelta(minutes=2),
                 NOW + timedelta(minutes=3), NOW + timedelta(minutes=4)]
        with mock.patch.object(db, "utcnow", side_effect=lambda: times[min(len(times) - 1, 3)]):
            due, sent, ledger = self.run_watch(FakeSavedData([conn], ["a"]), until=3600,
                                               clock_times=times)
        self.assertIsNone(due)  # nothing left to wait for
        self.assertEqual(sent, [post_id])
        self.assertEqual(ledger["posts"][str(post_id)]["status"], "published")

    def test_far_post_hands_over_to_a_new_run(self):
        conn = make_db()
        add_post(conn, minutes=60 * 24)  # tomorrow
        with mock.patch.object(db, "utcnow", return_value=NOW):
            due, sent, _ = self.run_watch(FakeSavedData([conn], ["a"]), until=600,
                                          clock_times=[NOW])
        self.assertEqual(due, NOW + timedelta(days=1))
        self.assertEqual(sent, [])

    def test_a_new_save_on_github_is_loaded(self):
        first, second = make_db(), make_db()
        add_post(first, minutes=5)
        add_post(second, minutes=5, body="edited on the laptop")
        data = FakeSavedData([first, second], ["a", "b", "b"])
        with mock.patch.object(db, "utcnow", return_value=NOW):
            due, sent, _ = self.run_watch(data, until=3600, clock_times=[NOW])
        self.assertEqual(data.loads, 2)
        self.assertEqual(sent, [])  # not due yet when the hour ran out
        self.assertEqual(due, NOW + timedelta(minutes=5))

    def test_next_scheduled_at(self):
        conn = make_db()
        self.assertIsNone(db.next_scheduled_at(conn))
        add_post(conn, minutes=30)
        add_post(conn, minutes=10)
        add_post(conn, status="draft", minutes=1)
        self.assertEqual(db.next_scheduled_at(conn), NOW + timedelta(minutes=10))
