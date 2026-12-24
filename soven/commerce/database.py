"""
The commerce database: one SQLite file per mode, so mock data can never mix
with real records.

Every change happens inside `with db.transaction() as c:`. Transactions nest
(an inner one joins the outer), so a change and its audit record are saved
together or not at all.
"""

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from soven.commerce.errors import CommerceError, ConfigError
from soven.commerce.schema import MIGRATIONS


class CommerceDatabase:

    def __init__(self, path, mode: str):
        self.path = Path(path)
        self.mode = mode
        self._local = threading.local()
        # Business records: readable by this user only.
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600))
        os.chmod(self.path, 0o600)
        self._migrate()

    def _open(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def transaction(self):
        current = getattr(self._local, "connection", None)
        if current is not None:
            yield current
            return
        connection = self._open()
        try:
            # IMMEDIATE takes the write lock now, so what we read stays true
            # until we commit, even with another process working.
            connection.execute("BEGIN IMMEDIATE")
            self._local.connection = connection
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            connection.commit()
        finally:
            self._local.connection = None
            connection.close()

    @property
    def in_transaction(self) -> bool:
        return getattr(self._local, "connection", None) is not None

    def query(self, sql: str, args=()) -> list[dict]:
        current = getattr(self._local, "connection", None)
        if current is not None:
            return [dict(row) for row in current.execute(sql, args)]
        connection = self._open()
        try:
            return [dict(row) for row in connection.execute(sql, args)]
        finally:
            connection.close()

    def one(self, sql: str, args=()) -> dict | None:
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def meta(self, key: str) -> str:
        row = self.one("SELECT value FROM commerce_meta WHERE key = ?", (key,))
        return row["value"] if row else ""

    def set_meta(self, key: str, value: str) -> None:
        with self.transaction() as c:
            c.execute("INSERT INTO commerce_meta VALUES (?, ?) "
                      "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))

    @property
    def version(self) -> int:
        return self.one("PRAGMA user_version")["user_version"]

    def _migrate(self) -> None:
        with self.transaction() as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise CommerceError(
                    f"{self.path} was made by a newer SOVEN (schema {version}); "
                    "update the code before using it.")
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in _statements(script):
                    c.execute(statement)
                c.execute(f"PRAGMA user_version = {number}")
            c.execute("INSERT OR IGNORE INTO commerce_meta VALUES ('mode', ?)", (self.mode,))
            stored = c.execute("SELECT value FROM commerce_meta WHERE key = 'mode'").fetchone()[0]
            if stored != self.mode:
                raise ConfigError(f"{self.path} holds {stored} data and can't be used "
                                  f"in {self.mode} mode.")


def _statements(script: str):
    """Split a migration into statements (executescript would commit early)."""

    buffer = ""
    for line in script.splitlines():
        buffer += line + "\n"
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""
    if buffer.strip():
        raise CommerceError("A migration ends with an unfinished statement.")
