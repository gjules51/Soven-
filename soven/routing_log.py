
from datetime import datetime


class RoutingLog:
    def __init__(self):
        self.entries = []

    def record(self, task: str, provider: str, reason: str):
        entry = {
            "timestamp": datetime.now().isoformat(),
            "task": task,
            "provider": provider,
            "reason": reason,
        }

        self.entries.append(entry)
        return entry

    def get_entries(self):
        return self.entries
