"""The publish log used when GitHub Actions publishes the posts.

In "laptop + GitHub" mode there are two copies of the database: the one on
the editor's laptop, and a copy GitHub Actions unpacks for every run. Only
the laptop writes the database that is saved to GitHub; only GitHub
Actions writes this log (``ledger.json`` on the ``publish-log`` branch).
The log records what happened to each post the publisher touched:

    {"identity": "<id of the database>",
     "posts": {"12": {"status": "published", "attempts": 1,
                      "scheduled_at": "...", "published_at": "...",
                      "telegram_message_id": 345, "last_error": "",
                      "updated_at": "..."}}}

``apply`` copies the log into a database. Which side wins:

* ``published`` always wins: a published post is never published again,
  even if the laptop still shows it as scheduled.
* Any other outcome wins while the database has not seen that attempt yet
  (``attempts`` is lower), or still shows the post as ``publishing``. Once
  the laptop has seen a failure, the editor's choice wins: rescheduling a
  failed post makes it due again.

``identity`` ties the log to one database. A fresh database gets a new
identity, so the log of an old one is never applied to new posts that
happen to reuse the same ids.
"""

import json
import os

import db

FIELDS = ("status", "attempts", "scheduled_at", "published_at",
          "telegram_message_id", "last_error", "updated_at")

IN_FLIGHT_ERROR = (
    "Publishing stopped while this post was being sent. Check the channel "
    "before rescheduling it, it may already be there."
)


def new(identity):
    return {"identity": identity, "posts": {}}


def load(path, identity):
    """The log at ``path`` if it belongs to ``identity``, else a new one."""
    if path and os.path.isfile(path) and os.path.getsize(path):
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        if data.get("identity") == identity:
            data.setdefault("posts", {})
            return data
    return new(identity)


def save(ledger, path):
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        json.dump(ledger, file, indent=1, sort_keys=True)
        file.write("\n")


def entry_from_post(post):
    return {field: post[field] for field in FIELDS}


def record(ledger, post):
    ledger["posts"][str(post["id"])] = entry_from_post(post)


def fail_in_flight(ledger):
    """At the start of a publish run: an attempt still marked
    ``publishing`` belongs to a run that stopped. Telegram may or may not
    have the post, so it becomes failed (never retried automatically)."""
    changed = []
    for key, entry in ledger["posts"].items():
        if entry["status"] == db.PUBLISHING:
            entry["status"] = db.FAILED
            entry["last_error"] = IN_FLIGHT_ERROR
            changed.append(int(key))
    return changed


def applies(entry, row):
    if entry["status"] == db.PUBLISHED:
        return True
    if row["attempts"] < entry["attempts"]:
        return True
    return row["attempts"] == entry["attempts"] and row["status"] == db.PUBLISHING


def apply(conn, ledger):
    """Copy the log into the database. Returns the ids that changed."""
    changed = []
    for key, entry in ledger["posts"].items():
        row = conn.execute(
            f"SELECT {', '.join(FIELDS)} FROM {db.TABLE} WHERE id = ?", (int(key),)
        ).fetchone()
        if row is None or not applies(entry, row):
            continue  # deleted post, or the editor has decided since
        if all(row[field] == entry[field] for field in FIELDS):
            continue
        locked_at = entry["updated_at"] if entry["status"] == db.PUBLISHING else None
        conn.execute(
            f"UPDATE {db.TABLE} SET {', '.join(f'{f} = ?' for f in FIELDS)}, "
            "locked_at = ? WHERE id = ?",
            [entry[field] for field in FIELDS] + [locked_at, int(key)],
        )
        changed.append(int(key))
    return changed
