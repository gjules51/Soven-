"""
SOVEN Routing Log

Persistent record of provider routing decisions.
"""

import json
from datetime import datetime
from pathlib import Path


class RoutingLog:

    def __init__(self, log_path=None):
        project_root = Path(__file__).resolve().parent.parent

        self.log_path = Path(
            log_path or project_root / "logs" / "routing_history.jsonl"
        )

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.entries = []
        self._load_entries()

    def _load_entries(self):
        if not self.log_path.exists():
            return

        with self.log_path.open("r", encoding="utf-8") as file:
            for line in file:
                try:
                    self.entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    def record(self, task, provider, reason):
        entry = {
            "timestamp": datetime.now().astimezone().isoformat(),
            "task": task,
            "provider": provider,
            "reason": reason,
        }

        with self.log_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

        self.entries.append(entry)
        return entry

    def get_entries(self):
        return self.entries.copy()