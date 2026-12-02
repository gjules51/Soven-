
"""
SOVEN Persistent Memory
Stores and retrieves information using SQLite.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATA_DIR / "soven_memory.db"


class SovenMemory:
    """Persistent storage for SOVEN's long-term memory."""

    def __init__(self, database_path=DATABASE_PATH):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )
        self.initialize_database()

    def _connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize_database(self):
        """Create the memory table if it does not exist."""

        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_memories_category
                ON memories(category)
            """)

    def save(self, category, content, metadata=None):
        """Save a new memory and return its database ID."""

        if not category or not category.strip():
            raise ValueError("Memory category cannot be empty.")

        if not content or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        now = datetime.now(timezone.utc).isoformat()
        metadata_json = json.dumps(metadata or {})

        with self._connect() as connection:
            cursor = connection.execute("""
                INSERT INTO memories (
                    category,
                    content,
                    metadata,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                category.strip(),
                content.strip(),
                metadata_json,
                now,
                now
            ))

            return cursor.lastrowid

    def get(self, memory_id):
        """Retrieve one memory by its ID."""

        with self._connect() as connection:
            row = connection.execute("""
                SELECT * FROM memories WHERE id = ?
            """, (memory_id,)).fetchone()

        return self._format_memory(row)

    def search(self, query, limit=20):
        """Search memory content and categories."""

        if not query or not query.strip():
            return []

        search_term = f"%{query.strip()}%"

        with self._connect() as connection:
            rows = connection.execute("""
                SELECT * FROM memories
                WHERE content LIKE ?
                   OR category LIKE ?
                ORDER BY updated_at DESC
                LIMIT ?
            """, (search_term, search_term, limit)).fetchall()

        return [self._format_memory(row) for row in rows]

    def list_all(self, limit=100):
        """Return the most recently updated memories."""

        with self._connect() as connection:
            rows = connection.execute("""
                SELECT * FROM memories
                ORDER BY updated_at DESC
                LIMIT ?
            """, (limit,)).fetchall()

        return [self._format_memory(row) for row in rows]

    def delete(self, memory_id):
        """Delete a memory by ID."""

        with self._connect() as connection:
            cursor = connection.execute("""
                DELETE FROM memories WHERE id = ?
            """, (memory_id,))

            return cursor.rowcount > 0

    @staticmethod
    def _format_memory(row):
        if row is None:
            return None

        memory = dict(row)
        memory["metadata"] = json.loads(memory["metadata"])
        return memory
