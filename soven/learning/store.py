"""
Where the learning system keeps its memory, and the data-quality states.

Each channel has its own folder, stats/learning/<channel>/; nothing is ever
read across channels. Append-only .jsonl files are the permanent record;
.json files are the current view, rebuilt from them.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ROOT = PROJECT_ROOT / "stats" / "learning"

# ---------- data-quality states ----------

READY = "ready"                  # valid data is here
PENDING = "pending"              # not arrived yet (too young, platform delay)
UNAVAILABLE = "unavailable"      # the platform doesn't expose it
INSUFFICIENT = "insufficient_data"  # not enough evidence to say anything
STATES = (READY, PENDING, UNAVAILABLE, INSUFFICIENT)


def value(state: str, number=None, reason: str = "") -> dict:
    """One metric: {"state", "value"?, "reason"?}. Only READY carries a value."""

    if state not in STATES:
        raise ValueError(f"unknown state {state}")
    out = {"state": state}
    if state == READY:
        if number is None:
            raise ValueError("a ready metric needs a value")
        out["value"] = number
    if reason:
        out["reason"] = reason
    return out


def ready(metric) -> bool:
    return isinstance(metric, dict) and metric.get("state") == READY


def number(metric):
    """The value of a READY metric, else None (never 0 for missing)."""

    return metric.get("value") if ready(metric) else None


# ---------- channels ----------

CHANNELS = {
    "lost-sheep": {
        "name": "Lost Sheep Vision",
        "histories": [("stats/videos.jsonl", "short"),
                      ("stats/lost-sheep/long-videos.jsonl", "long")],
        "buffer_env": "BUFFER_API_KEY",
        "youtube_prefix": "",
    },
    "averageklips": {
        "name": "YourDailyMindEater",
        "histories": [("stats/averageklips/videos.jsonl", "short"),
                      ("stats/averageklips/long-videos.jsonl", "long")],
        "buffer_env": "BUFFER_CLIPS_API_KEY",
        "youtube_prefix": "CLIPS_",
    },
}
PLATFORMS = ("youtube", "tiktok", "instagram")


def folder(channel: str, root=None) -> Path:
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel {channel}")
    path = Path(root or ROOT) / channel
    path.mkdir(parents=True, exist_ok=True)
    return path


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_time(text: str):
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------- files ----------

def read_jsonl(path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def append_jsonl(path, rows) -> None:
    rows = [rows] if isinstance(rows, dict) else list(rows)
    if not rows:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
                    encoding="utf-8")


# ---------- the channel's videos ----------

def videos(channel: str, project_root=None) -> list[dict]:
    """Every published video of the channel, from its own history files,
    with "format" set (short / long)."""

    from soven.content.performance import with_repairs

    base = Path(project_root or PROJECT_ROOT)
    found, seen = [], set()
    for relative, fmt in CHANNELS[channel]["histories"]:
        for row in with_repairs(read_jsonl(base / relative), base / relative):
            if not row.get("id") or row["id"] in seen:
                continue
            if not (row.get("youtube_id") or row.get("posts")
                    or row.get("tiktok_publish_id")):
                continue  # built but never published
            seen.add(row["id"])
            found.append({**row, "format": row.get("format") or fmt, "channel": channel})
    return found
