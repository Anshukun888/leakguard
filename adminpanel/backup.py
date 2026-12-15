"""A copy of the database that is safe to make while the site is running."""

import sqlite3
import tempfile
import time
from pathlib import Path

from django.db import connection


GIVE_UP_AFTER = 20  # seconds


def database_copy():
    """The copy as bytes. SQLite's own backup is used, because a file that is copied in the
    middle of a write can be broken."""
    connection.ensure_connection()
    started = time.monotonic()

    def check_time(status, remaining, total):
        # SQLite waits for as long as someone else is writing. A web page must not.
        if time.monotonic() - started > GIVE_UP_AFTER:
            raise TimeoutError("The database was busy for too long.")

    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "copy.sqlite3"
        copy = sqlite3.connect(file)
        try:
            connection.connection.backup(copy, progress=check_time)
            copy.execute("PRAGMA journal_mode=DELETE")  # one file, without a -wal file next to it
        finally:
            copy.close()
        return file.read_bytes()
