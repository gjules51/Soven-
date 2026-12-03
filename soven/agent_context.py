
"""
SOVEN Shared Agent Context

Persistent task-scoped collaboration between specialized agents.
Uses SQLite for durable storage, participant access control,
and controlled task status transitions.
"""

import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4


class AgentContextManager:

    VALID_STATUSES = {
        "created",
        "in_progress",
        "completed",
        "failed",
    }

    TERMINAL_STATUSES = {"completed", "failed"}

    def __init__(self, db_path="data/agent_context.db"):
        self.db_path = Path(db_path)
        self._lock = RLock()

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._initialize_database()

    # --------------------------------------------------
    # DATABASE
    # --------------------------------------------------

    def _connect(self):
        connection = sqlite3.connect(
            str(self.db_path),
            timeout=30,
        )

        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")

        return connection

    def _initialize_database(self):
        with self._lock:
            with self._connect() as connection:

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS tasks (
                        task_id TEXT PRIMARY KEY,
                        owner_agent TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                """)

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS participants (
                        task_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,

                        PRIMARY KEY (task_id, agent_id),

                        FOREIGN KEY (task_id)
                            REFERENCES tasks(task_id)
                            ON DELETE CASCADE
                    )
                """)

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS task_context (
                        task_id TEXT NOT NULL,
                        context_key TEXT NOT NULL,
                        context_value TEXT NOT NULL,
                        updated_at TEXT NOT NULL,

                        PRIMARY KEY (task_id, context_key),

                        FOREIGN KEY (task_id)
                            REFERENCES tasks(task_id)
                            ON DELETE CASCADE
                    )
                """)

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS task_notes (
                        note_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        task_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL,

                        FOREIGN KEY (task_id)
                            REFERENCES tasks(task_id)
                            ON DELETE CASCADE
                    )
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_participants_agent
                    ON participants(agent_id)
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_task_notes_task
                    ON task_notes(task_id, note_id)
                """)

    # --------------------------------------------------
    # VALIDATION
    # --------------------------------------------------

    @staticmethod
    def _validate_string(value, field):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"{field} must be a non-empty string."
            )

        return value.strip()

    @staticmethod
    def _validate_data(value):
        try:
            serialized = json.dumps(
                value,
                allow_nan=False,
            )
            return json.loads(serialized)

        except (TypeError, ValueError) as error:
            raise ValueError(
                "Context data must be JSON-compatible."
            ) from error

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    def _get_task_row(self, connection, task_id):
        row = connection.execute(
            """
            SELECT *
            FROM tasks
            WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()

        if row is None:
            raise KeyError(
                f"Task not found: {task_id}"
            )

        return row

    def _require_participant(
        self,
        connection,
        task_id,
        agent_id,
    ):
        self._get_task_row(connection, task_id)

        row = connection.execute(
            """
            SELECT 1
            FROM participants
            WHERE task_id = ?
              AND agent_id = ?
            """,
            (task_id, agent_id),
        ).fetchone()

        if row is None:
            raise PermissionError(
                f"Agent '{agent_id}' is not a participant "
                f"in task '{task_id}'."
            )

    # --------------------------------------------------
    # TASK CREATION
    # --------------------------------------------------

    def create_task(
        self,
        owner_agent,
        participants=None,
        initial_context=None,
    ):
        owner_agent = self._validate_string(
            owner_agent,
            "owner_agent",
        )

        participants = participants or []

        if not isinstance(participants, (list, tuple, set)):
            raise ValueError(
                "participants must be a list, tuple, or set."
            )

        participant_ids = {
            self._validate_string(item, "participant")
            for item in participants
        }

        participant_ids.add(owner_agent)

        if initial_context is None:
            initial_context = {}

        if not isinstance(initial_context, dict):
            raise ValueError(
                "initial_context must be a dictionary."
            )

        initial_context = self._validate_data(
            initial_context
        )

        task_id = str(uuid4())
        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                connection.execute(
                    """
                    INSERT INTO tasks (
                        task_id,
                        owner_agent,
                        status,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        owner_agent,
                        "created",
                        timestamp,
                        timestamp,
                    ),
                )

                connection.executemany(
                    """
                    INSERT INTO participants (
                        task_id,
                        agent_id
                    )
                    VALUES (?, ?)
                    """,
                    [
                        (task_id, agent_id)
                        for agent_id in sorted(participant_ids)
                    ],
                )

                connection.executemany(
                    """
                    INSERT INTO task_context (
                        task_id,
                        context_key,
                        context_value,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        (
                            task_id,
                            key,
                            json.dumps(value, allow_nan=False),
                            timestamp,
                        )
                        for key, value in initial_context.items()
                    ],
                )

        return self.get_task(task_id, owner_agent)

    # --------------------------------------------------
    # PARTICIPANTS
    # --------------------------------------------------

    def add_participant(
        self,
        task_id,
        owner_agent,
        agent_id,
    ):
        owner_agent = self._validate_string(
            owner_agent,
            "owner_agent",
        )

        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        with self._lock:
            with self._connect() as connection:

                task = self._get_task_row(
                    connection,
                    task_id,
                )

                if task["owner_agent"] != owner_agent:
                    raise PermissionError(
                        "Only the task owner can add participants."
                    )

                if task["status"] in self.TERMINAL_STATUSES:
                    raise ValueError(
                        "Cannot add participants to a finished task."
                    )

                connection.execute(
                    """
                    INSERT OR IGNORE INTO participants (
                        task_id,
                        agent_id
                    )
                    VALUES (?, ?)
                    """,
                    (task_id, agent_id),
                )

                connection.execute(
                    """
                    UPDATE tasks
                    SET updated_at = ?
                    WHERE task_id = ?
                    """,
                    (self._timestamp(), task_id),
                )

                rows = connection.execute(
                    """
                    SELECT agent_id
                    FROM participants
                    WHERE task_id = ?
                    ORDER BY agent_id
                    """,
                    (task_id,),
                ).fetchall()

                return [row["agent_id"] for row in rows]

    # --------------------------------------------------
    # SHARED CONTEXT
    # --------------------------------------------------

    def write(
        self,
        task_id,
        agent_id,
        key,
        value,
    ):
        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        key = self._validate_string(
            key,
            "key",
        )

        value = self._validate_data(value)
        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                task = self._get_task_row(
                    connection,
                    task_id,
                )

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                if task["status"] in self.TERMINAL_STATUSES:
                    raise ValueError(
                        "Cannot modify context on a finished task."
                    )

                connection.execute(
                    """
                    INSERT INTO task_context (
                        task_id,
                        context_key,
                        context_value,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?)

                    ON CONFLICT(task_id, context_key)
                    DO UPDATE SET
                        context_value = excluded.context_value,
                        updated_at = excluded.updated_at
                    """,
                    (
                        task_id,
                        key,
                        json.dumps(value, allow_nan=False),
                        timestamp,
                    ),
                )

                connection.execute(
                    """
                    UPDATE tasks
                    SET updated_at = ?
                    WHERE task_id = ?
                    """,
                    (timestamp, task_id),
                )

        return True

    def read(
        self,
        task_id,
        agent_id,
        key=None,
    ):
        with self._lock:
            with self._connect() as connection:

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                if key is not None:
                    row = connection.execute(
                        """
                        SELECT context_value
                        FROM task_context
                        WHERE task_id = ?
                          AND context_key = ?
                        """,
                        (task_id, key),
                    ).fetchone()

                    if row is None:
                        return None

                    return json.loads(row["context_value"])

                rows = connection.execute(
                    """
                    SELECT context_key, context_value
                    FROM task_context
                    WHERE task_id = ?
                    ORDER BY context_key
                    """,
                    (task_id,),
                ).fetchall()

                return {
                    row["context_key"]: json.loads(
                        row["context_value"]
                    )
                    for row in rows
                }

    # --------------------------------------------------
    # TASK NOTES
    # --------------------------------------------------

    def add_note(
        self,
        task_id,
        agent_id,
        content,
    ):
        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        content = self._validate_string(
            content,
            "content",
        )

        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                task = self._get_task_row(
                    connection,
                    task_id,
                )

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                if task["status"] in self.TERMINAL_STATUSES:
                    raise ValueError(
                        "Cannot add notes to a finished task."
                    )

                connection.execute(
                    """
                    INSERT INTO task_notes (
                        task_id,
                        agent_id,
                        content,
                        created_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        agent_id,
                        content,
                        timestamp,
                    ),
                )

                connection.execute(
                    """
                    UPDATE tasks
                    SET updated_at = ?
                    WHERE task_id = ?
                    """,
                    (timestamp, task_id),
                )

        return True

    def get_notes(self, task_id, agent_id):
        with self._lock:
            with self._connect() as connection:

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                rows = connection.execute(
                    """
                    SELECT
                        note_id,
                        agent_id,
                        content,
                        created_at
                    FROM task_notes
                    WHERE task_id = ?
                    ORDER BY note_id
                    """,
                    (task_id,),
                ).fetchall()

                return [
                    dict(row)
                    for row in rows
                ]

    # --------------------------------------------------
    # TASK STATUS
    # --------------------------------------------------

    def update_status(
        self,
        task_id,
        agent_id,
        status,
    ):
        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        status = self._validate_string(
            status,
            "status",
        )

        if status not in self.VALID_STATUSES:
            raise ValueError(
                f"Invalid task status: {status}"
            )

        with self._lock:
            with self._connect() as connection:

                task = self._get_task_row(
                    connection,
                    task_id,
                )

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                current_status = task["status"]

                if current_status in self.TERMINAL_STATUSES:
                    raise ValueError(
                        "Finished tasks cannot change status."
                    )

                if status == "created":
                    raise ValueError(
                        "Tasks cannot be moved back to created."
                    )

                if status in self.TERMINAL_STATUSES:
                    if agent_id != task["owner_agent"]:
                        raise PermissionError(
                            "Only the task owner can complete "
                            "or fail a task."
                        )

                connection.execute(
                    """
                    UPDATE tasks
                    SET status = ?,
                        updated_at = ?
                    WHERE task_id = ?
                    """,
                    (
                        status,
                        self._timestamp(),
                        task_id,
                    ),
                )

        return self.get_task(task_id, agent_id)

    # --------------------------------------------------
    # TASK RETRIEVAL
    # --------------------------------------------------

    def get_task(self, task_id, agent_id):
        with self._lock:
            with self._connect() as connection:

                task = self._get_task_row(
                    connection,
                    task_id,
                )

                self._require_participant(
                    connection,
                    task_id,
                    agent_id,
                )

                participants = connection.execute(
                    """
                    SELECT agent_id
                    FROM participants
                    WHERE task_id = ?
                    ORDER BY agent_id
                    """,
                    (task_id,),
                ).fetchall()

                context_rows = connection.execute(
                    """
                    SELECT context_key, context_value
                    FROM task_context
                    WHERE task_id = ?
                    ORDER BY context_key
                    """,
                    (task_id,),
                ).fetchall()

                notes = connection.execute(
                    """
                    SELECT
                        note_id,
                        agent_id,
                        content,
                        created_at
                    FROM task_notes
                    WHERE task_id = ?
                    ORDER BY note_id
                    """,
                    (task_id,),
                ).fetchall()

                return {
                    "task_id": task["task_id"],
                    "owner_agent": task["owner_agent"],
                    "participants": [
                        row["agent_id"]
                        for row in participants
                    ],
                    "status": task["status"],
                    "context": {
                        row["context_key"]: json.loads(
                            row["context_value"]
                        )
                        for row in context_rows
                    },
                    "notes": [
                        dict(row)
                        for row in notes
                    ],
                    "created_at": task["created_at"],
                    "updated_at": task["updated_at"],
                }

    def list_tasks(self, agent_id):
        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        with self._lock:
            with self._connect() as connection:

                rows = connection.execute(
                    """
                    SELECT tasks.task_id
                    FROM tasks
                    INNER JOIN participants
                        ON tasks.task_id = participants.task_id
                    WHERE participants.agent_id = ?
                    ORDER BY tasks.created_at DESC
                    """,
                    (agent_id,),
                ).fetchall()

                task_ids = [
                    row["task_id"]
                    for row in rows
                ]

                return [
                    self.get_task(task_id, agent_id)
                    for task_id in task_ids
                ]
