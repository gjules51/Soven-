"""
SOVEN Routing Metrics

Persistent provider performance tracking.

Supports:
- Production measurements
- Synthetic measurements
- Evaluation measurements
- Provider comparisons
- Task-specific performance
- Dashboard summaries
"""

import json
import threading
from datetime import datetime
from pathlib import Path


class RoutingMetrics:

    VALID_SOURCES = {
        "synthetic",
        "production",
        "evaluation",
    }

    SIMULATED_PROVIDERS = {
        "mock",
        "backup",
    }

    def __init__(self, metrics_path=None):
        project_root = Path(__file__).resolve().parent.parent

        self.metrics_path = Path(
            metrics_path
            or project_root / "logs" / "provider_metrics.jsonl"
        )

        self.metrics_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.lock = threading.Lock()
        self.records = []

        self._load_records()

    def _load_records(self):
        if not self.metrics_path.exists():
            return

        with self.metrics_path.open(
            "r",
            encoding="utf-8",
        ) as file:
            for line in file:
                try:
                    record = json.loads(line)

                    if not isinstance(record, dict):
                        continue

                    source = record.get("source")

                    if source not in self.VALID_SOURCES:
                        continue

                    # Reclassify historical simulator measurements.
                    if (
                        record.get("provider")
                        in self.SIMULATED_PROVIDERS
                        and source == "production"
                    ):
                        record["source"] = "synthetic"

                    self.records.append(record)

                except json.JSONDecodeError:
                    continue

    def record_attempt(
        self,
        task,
        provider,
        success,
        latency_seconds,
        error=None,
        source="production",
    ):
        if source not in self.VALID_SOURCES:
            raise ValueError(
                f"Invalid measurement source: {source}"
            )

        if not isinstance(task, str) or not task.strip():
            raise ValueError("Task cannot be empty.")

        if not isinstance(provider, str) or not provider.strip():
            raise ValueError("Provider cannot be empty.")

        if isinstance(latency_seconds, bool):
            raise ValueError("Latency must be a non-negative number.")

        try:
            latency_seconds = float(latency_seconds)
        except (TypeError, ValueError):
            raise ValueError("Latency must be a valid number.")

        if latency_seconds < 0:
            raise ValueError("Latency cannot be negative.")

        record = {
            "timestamp": datetime.now().astimezone().isoformat(),
            "task": task,
            "provider": provider,
            "success": bool(success),
            "latency_seconds": round(latency_seconds, 4),
            "error": str(error) if error else None,
            "source": source,
        }

        with self.lock:
            with self.metrics_path.open(
                "a",
                encoding="utf-8",
            ) as file:
                file.write(json.dumps(record) + "\n")

            self.records.append(record)

        return record

    def _filter_records(
        self,
        provider=None,
        task=None,
        source=None,
    ):
        if source is not None and source not in self.VALID_SOURCES:
            raise ValueError("Invalid measurement source.")

        return [
            record
            for record in self.records
            if (provider is None or record["provider"] == provider)
            and (task is None or record["task"] == task)
            and (source is None or record["source"] == source)
        ]

    def get_provider_stats(
        self,
        provider,
        task=None,
        source="production",
    ):
        matching = self._filter_records(
            provider=provider,
            task=task,
            source=source,
        )

        total = len(matching)

        successes = sum(
            1 for record in matching if record["success"]
        )

        failures = total - successes

        average_latency = (
            sum(
                record["latency_seconds"]
                for record in matching
            ) / total
            if total else 0.0
        )

        return {
            "provider": provider,
            "task": task,
            "source": source or "all",
            "total_attempts": total,
            "successes": successes,
            "failures": failures,
            "success_rate": (
                round(successes / total, 4)
                if total else None
            ),
            "average_latency_seconds": round(
                average_latency,
                4,
            ),
        }

    def get_all_provider_stats(
        self,
        task=None,
        source="production",
    ):
        matching = self._filter_records(
            task=task,
            source=source,
        )

        providers = sorted({
            record["provider"]
            for record in matching
        })

        return {
            provider: self.get_provider_stats(
                provider,
                task=task,
                source=source,
            )
            for provider in providers
        }

    def get_task_stats(self, source="production"):
        matching = self._filter_records(source=source)

        tasks = sorted({
            record["task"]
            for record in matching
        })

        return {
            task: self.get_all_provider_stats(
                task=task,
                source=source,
            )
            for task in tasks
        }

    def get_history(self, source=None):
        return [
            record.copy()
            for record in self._filter_records(source=source)
        ]

    def get_source_summary(self):
        """Count measurements by source."""

        summary = {}

        for source in sorted(self.VALID_SOURCES):
            matching = self._filter_records(source=source)

            summary[source] = {
                "total_attempts": len(matching),
                "successful_attempts": sum(
                    1 for record in matching if record["success"]
                ),
                "failed_attempts": sum(
                    1 for record in matching if not record["success"]
                ),
            }

        return summary

    def get_dashboard_data(self):
        """Return a complete performance dashboard snapshot."""

        return {
            "generated_at": datetime.now().astimezone().isoformat(),
            "total_measurements": len(self.records),
            "source_summary": self.get_source_summary(),
            "production_providers": self.get_all_provider_stats(
                source="production"
            ),
            "production_tasks": self.get_task_stats(
                source="production"
            ),
            "synthetic_providers": self.get_all_provider_stats(
                source="synthetic"
            ),
            "evaluation_providers": self.get_all_provider_stats(
                source="evaluation"
            ),
        }