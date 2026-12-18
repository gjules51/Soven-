"""
The learning review's own log: every run, finished or not.

    stats/learning/runs.jsonl   "started" and "finished" events: start and
                                end times, per-channel collection results,
                                errors, missing data, recovery, API calls and
                                Claude tokens
    stats/learning/ALERT.md     present only when something needs you: the
                                workflow turns it into a GitHub issue (which
                                GitHub emails to you)

A night with no finished run is a missed night; a run that started but
never finished is reported as crashed, and the next run says it recovered.
"""

import uuid
from datetime import timedelta
from pathlib import Path

from soven.learning import store

STALE_HOURS = 3


def _path(root=None) -> Path:
    return Path(root or store.ROOT) / "runs.jsonl"


def start(trigger: str, now, root=None) -> dict:
    run = {"event": "started", "run_id": uuid.uuid4().hex[:10], "trigger": trigger,
           "started": store.iso(now)}
    store.append_jsonl(_path(root), run)
    return run


def finish(run: dict, now, status: str, channels: dict, alerts: list, recovery: list,
           api_calls: dict, claude: list, root=None) -> dict:
    record = {"event": "finished", "run_id": run["run_id"], "started": run["started"],
              "finished": store.iso(now), "status": status, "channels": channels,
              "alerts": alerts, "recovery": recovery, "api_calls": api_calls,
              "claude": {"calls": len(claude),
                         "input_tokens": sum(c.get("input_tokens", 0) for c in claude),
                         "output_tokens": sum(c.get("output_tokens", 0) for c in claude),
                         "cost_usd": round(sum(c.get("cost_usd") or 0 for c in claude), 4)}}
    store.append_jsonl(_path(root), record)
    return record


def recent(limit: int = 10, root=None) -> list[dict]:
    runs = {}
    for event in store.read_jsonl(_path(root)):
        runs.setdefault(event["run_id"], {}).update(event)
    ordered = sorted(runs.values(), key=lambda r: r.get("started", ""), reverse=True)
    return ordered[:limit]


def health(now, run_id: str = "", root=None, days: int = 14) -> tuple[list, list]:
    """(missed nights, recovery notes) before this run."""

    runs = [r for r in recent(1000, root) if r.get("run_id") != run_id]
    recovery, missed = [], []
    for r in runs:
        started = store.parse_time(r.get("started"))
        if r.get("event") == "started" and started and \
                now - started > timedelta(hours=STALE_HOURS):
            recovery.append(f"the run started {r['started']} never finished (crashed or "
                            "cancelled); this run collected everything since")
    finished_days = {r["finished"][:10] for r in runs
                     if r.get("event") == "finished" and r.get("status") in ("ok", "partial")}
    if runs:
        first = min(r.get("started", "")[:10] for r in runs)
        for back in range(1, days + 1):
            day = (now - timedelta(days=back)).date().isoformat()
            if day < first:
                break
            if day not in finished_days:
                missed.append(day)
    return sorted(missed), recovery


def write_alert(alerts: list, now, root=None) -> Path | None:
    path = Path(root or store.ROOT) / "ALERT.md"
    if not alerts:
        if path.exists():
            path.unlink()
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"SOVEN learning review, {store.iso(now)}\n\n"
                    + "\n".join(f"- {a}" for a in alerts) + "\n", encoding="utf-8")
    return path
