
"""
SOVEN Handoff History

Maintains a persistent record of agent-to-agent delegations.
Uses the shared agent context SQLite database.
"""

import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4


class HandoffHistory:

    VALID_STATUSES = {
        "in_progress",
        "completed",
        "failed",
    }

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
                    CREATE TABLE IF NOT EXISTS handoff_history (
                        handoff_id TEXT PRIMARY KEY,
                        task_id TEXT NOT NULL,
                        from_agent TEXT NOT NULL,
                        to_agent TEXT NOT NULL,
                        task_type TEXT NOT NULL,
                        prompt TEXT NOT NULL,
                        status TEXT NOT NULL,
                        response TEXT,
                        error_type TEXT,
                        created_at TEXT NOT NULL,
                        completed_at TEXT
                    )
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_handoff_task
                    ON handoff_history(task_id, created_at)
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_handoff_agents
                    ON handoff_history(from_agent, to_agent)
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_handoff_status
                    ON handoff_history(status)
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
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _serialize_response(response):
        try:
            return json.dumps(
                response,
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                "Handoff response must be JSON-compatible."
            ) from error

    @staticmethod
    def _deserialize_record(row):
        record = dict(row)

        if record["response"] is not None:
            record["response"] = json.loads(
                record["response"]
            )

        return record

    # --------------------------------------------------
    # CREATE HANDOFF RECORD
    # --------------------------------------------------

    def start_handoff(
        self,
        task_id,
        from_agent,
        to_agent,
        task_type,
        prompt,
    ):
        task_id = self._validate_string(task_id, "task_id")
        from_agent = self._validate_string(
            from_agent,
            "from_agent",
        )
        to_agent = self._validate_string(
            to_agent,
            "to_agent",
        )
        task_type = self._validate_string(
            task_type,
            "task_type",
        )
        prompt = self._validate_string(prompt, "prompt")

        if from_agent == to_agent:
            raise ValueError(
                "An agent cannot hand off work to itself."
            )

        handoff_id = str(uuid4())
        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                connection.execute(
                    """
                    INSERT INTO handoff_history (
                        handoff_id,
                        task_id,
                        from_agent,
                        to_agent,
                        task_type,
                        prompt,
                        status,
                        response,
                        error_type,
                        created_at,
                        completed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        handoff_id,
                        task_id,
                        from_agent,
                        to_agent,
                        task_type,
                        prompt,
                        "in_progress",
                        None,
                        None,
                        timestamp,
                        None,
                    ),
                )

        return self.get_handoff(handoff_id)

    # --------------------------------------------------
    # COMPLETE HANDOFF
    # --------------------------------------------------

    def complete_handoff(self, handoff_id, response):
        handoff_id = self._validate_string(
            handoff_id,
            "handoff_id",
        )

        serialized_response = self._serialize_response(
            response
        )

        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                cursor = connection.execute(
                    """
                    UPDATE handoff_history
                    SET status = ?,
                        response = ?,
                        error_type = NULL,
                        completed_at = ?
                    WHERE handoff_id = ?
                      AND status = ?
                    """,
                    (
                        "completed",
                        serialized_response,
                        timestamp,
                        handoff_id,
                        "in_progress",
                    ),
                )

                if cursor.rowcount == 0:
                    raise ValueError(
                        "Handoff does not exist or is no longer active."
                    )

        return self.get_handoff(handoff_id)

    # --------------------------------------------------
    # FAIL HANDOFF
    # --------------------------------------------------

    def fail_handoff(self, handoff_id, error_type):
        handoff_id = self._validate_string(
            handoff_id,
            "handoff_id",
        )
        error_type = self._validate_string(
            error_type,
            "error_type",
        )

        timestamp = self._timestamp()

        with self._lock:
            with self._connect() as connection:

                cursor = connection.execute(
                    """
                    UPDATE handoff_history
                    SET status = ?,
                        error_type = ?,
                        completed_at = ?
                    WHERE handoff_id = ?
                      AND status = ?
                    """,
                    (
                        "failed",
                        error_type,
                        timestamp,
                        handoff_id,
                        "in_progress",
                    ),
                )

                if cursor.rowcount == 0:
                    raise ValueError(
                        "Handoff does not exist or is no longer active."
                    )

        return self.get_handoff(handoff_id)

    # --------------------------------------------------
    # RETRIEVE HANDOFFS
    # --------------------------------------------------

    def get_handoff(self, handoff_id):
        handoff_id = self._validate_string(
            handoff_id,
            "handoff_id",
        )

        with self._lock:
            with self._connect() as connection:

                row = connection.execute(
                    """
                    SELECT *
                    FROM handoff_history
                    WHERE handoff_id = ?
                    """,
                    (handoff_id,),
                ).fetchone()

                if row is None:
                    raise KeyError(
                        f"Handoff not found: {handoff_id}"
                    )

                return self._deserialize_record(row)

    def get_task_history(self, task_id):
        task_id = self._validate_string(
            task_id,
            "task_id",
        )

        with self._lock:
            with self._connect() as connection:

                rows = connection.execute(
                    """
                    SELECT *
                    FROM handoff_history
                    WHERE task_id = ?
                    ORDER BY created_at ASC
                    """,
                    (task_id,),
                ).fetchall()

                return [
                    self._deserialize_record(row)
                    for row in rows
                ]

    def get_agent_history(self, agent_id):
        agent_id = self._validate_string(
            agent_id,
            "agent_id",
        )

        with self._lock:
            with self._connect() as connection:

                rows = connection.execute(
                    """
                    SELECT *
                    FROM handoff_history
                    WHERE from_agent = ?
                       OR to_agent = ?
                    ORDER BY created_at DESC
                    """,
                    (agent_id, agent_id),
                ).fetchall()

                return [
                    self._deserialize_record(row)
                    for row in rows
                ]

    def get_all_history(self, limit=100):
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
        ):
            raise ValueError(
                "limit must be a positive integer."
            )

        with self._lock:
            with self._connect() as connection:

                rows = connection.execute(
                    """
                    SELECT *
                    FROM handoff_history
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

                return [
                    self._deserialize_record(row)
                    for row in rows
                ]

    # --------------------------------------------------
    # HISTORY SUMMARY
    # --------------------------------------------------

    def get_summary(self):
        with self._lock:
            with self._connect() as connection:

                rows = connection.execute(
                    """
                    SELECT status, COUNT(*) AS total
                    FROM handoff_history
                    GROUP BY status
                    """
                ).fetchall()

                counts = {
                    status: 0
                    for status in self.VALID_STATUSES
                }

                for row in rows:
                    counts[row["status"]] = row["total"]

                return {
                    "total_handoffs": sum(counts.values()),
                    "in_progress": counts["in_progress"],
                    "completed": counts["completed"],
                    "failed": counts["failed"],
                }
