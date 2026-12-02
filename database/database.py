"""SQLite connection helpers (standard library sqlite3, parameterized queries only).

The connection is configured for the four ACID guarantees:

* **Atomicity**  — writes go through :func:`transaction`, which commits once at
  the end and rolls back the whole block on any exception.
* **Consistency** — foreign keys are enforced and the schema's CHECK/UNIQUE
  constraints run inside SQLite, not just in Python.
* **Isolation**  — every request gets its own connection, writers serialise on
  SQLite's write lock, and ``BEGIN IMMEDIATE`` takes that lock up front instead
  of failing halfway through a multi-row write.
* **Durability** — ``synchronous=FULL`` (with the WAL) makes ``commit()``
  survive a crash or power loss before the request returns.
"""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

# How long a writer waits for another writer before raising "database is locked".
BUSY_TIMEOUT_MS = 5000


def get_db():
    """Return a per-request connection with the durability/isolation PRAGMAs."""
    if "db" not in g:
        path = current_app.config["DATABASE_PATH"]
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        # WAL lets readers continue while a ballot is being written, and
        # synchronous=FULL keeps a committed vote on disk before we reply.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
        g.db = conn
    return g.db


@contextmanager
def transaction(db, immediate=True):
    """Run a block as one atomic SQLite transaction.

    Commits when the block finishes normally and rolls back on any exception.
    If the connection already has a transaction open (for example a model
    function called from a larger batch), the block joins it instead of trying
    to start a nested transaction, which SQLite does not support.

    ``immediate=True`` takes the write lock at the start. Use it for
    read-then-write sequences such as casting a ballot, so two requests cannot
    both pass the "has this voter voted?" check before either writes.
    """
    owns_transaction = not db.in_transaction
    if owns_transaction:
        db.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    try:
        yield db
    except BaseException:
        if owns_transaction:
            db.rollback()
        raise
    else:
        if owns_transaction:
            db.commit()


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app):
    app.teardown_appcontext(close_db)
