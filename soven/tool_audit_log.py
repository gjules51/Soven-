
"""
SOVEN Tool Audit Log

Persistent JSONL audit trail for tool authorization
and execution events.

Sensitive tool arguments and error messages are not stored.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock


class ToolAuditLog:

    def __init__(self, log_path=None):
        if log_path is None:
            project_root = Path(__file__).resolve().parent.parent
            log_path = project_root / "logs" / "tool_execution.jsonl"

        self.log_path = Path(log_path)
        self._lock = Lock()

        self.log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

    # --------------------------------------------------
    # RECORDING
    # --------------------------------------------------

    def record(
        self,
        agent_id,
        tool_name,
        required_action,
        authorization,
        status,
        duration_seconds=None,
        error_type=None,
    ):
        """Append one sanitized audit event."""

        if status not in {
            "authorized",
            "denied",
            "succeeded",
            "failed",
        }:
            raise ValueError(f"Invalid audit status: {status}")

        if not isinstance(authorization, bool):
            raise TypeError("Authorization must be a boolean.")

        if duration_seconds is not None:
            if (
                isinstance(duration_seconds, bool)
                or not isinstance(duration_seconds, (int, float))
                or duration_seconds < 0
            ):
                raise ValueError(
                    "Duration must be a non-negative number."
                )

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent_id": str(agent_id),
            "tool_name": str(tool_name),
            "required_action": str(required_action),
            "authorization": authorization,
            "status": status,
            "duration_seconds": duration_seconds,
            "error_type": (
                str(error_type)
                if error_type is not None
                else None
            ),
        }

        serialized = json.dumps(
            record,
            ensure_ascii=False,
            allow_nan=False,
        )

        with self._lock:
            with self.log_path.open("a", encoding="utf-8") as file:
                file.write(serialized + "\n")
                file.flush()

        return record

    # --------------------------------------------------
    # READING
    # --------------------------------------------------

    def get_history(self, limit=None):
        """Read audit records, newest first."""

        if limit is not None:
            if (
                isinstance(limit, bool)
                or not isinstance(limit, int)
                or limit < 1
            ):
                raise ValueError(
                    "Limit must be a positive integer."
                )

        if not self.log_path.exists():
            return []

        with self._lock:
            with self.log_path.open("r", encoding="utf-8") as file:
                lines = file.readlines()

        records = []

        for line in lines:
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                # Preserve operation if a previous record is malformed.
                continue

        records.reverse()

        if limit is not None:
            records = records[:limit]

        return records

    def get_summary(self):
        """Return counts grouped by execution status."""

        history = self.get_history()

        summary = {
            "total_events": len(history),
            "authorized": 0,
            "denied": 0,
            "succeeded": 0,
            "failed": 0,
        }

        for record in history:
            status = record.get("status")

            if status in summary:
                summary[status] += 1

        return summary
