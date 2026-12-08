"""
SOVEN Studio: the end-of-day review.

Once a day, after the posting window closes, each channel looks back at
how its posts did and decides the next day's volume:

    - views per post, per platform (TikTok, Instagram, YouTube via Buffer)
    - the best and worst posts of the last few days
    - tomorrow's target: up one when the reviewed day's posts got more
      views per post than the days before it, down one when fewer, the
      same otherwise, always within the channel's daily min..max

The reviewed day is the day BEFORE the one that just ended, so every post
being compared has had a full day to collect views (a post from an hour
ago would always look worse). The day that just ended is shown too.

Written to stats/ops/<channel>-review.md (newest first); the decision is
saved to stats/ops/<channel>-volume.json, which the next runs read.

    python -m soven.studio.review                 # both channels
    python -m soven.studio.review averageklips
"""

import json
import os
import sys
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.studio.core import OPS_DIR, env_int

REVIEWS_KEPT = 30
STEP = 1          # posts a day the target moves per review
BETTER = 1.10     # reviewed day's views per post vs the days before it
WORSE = 0.90
COMPARE_DAYS = 3

CHANNELS = {
    # channel: (history file, min env, max env, defaults, Buffer key env)
    "averageklips": ("clips.jsonl", "CLIPS_DAILY_MIN", "CLIPS_DAILY_MAX", (15, 20),
                     "BUFFER_CLIPS_API_KEY"),
    "lost-sheep": ("videos.jsonl", "LOST_SHEEP_DAILY_MIN", "LOST_SHEEP_DAILY_MAX", (5, 5),
                   "BUFFER_API_KEY"),
}


def volume_file(channel: str, folder=OPS_DIR) -> Path:
    return Path(folder) / f"{channel}-volume.json"


def bounds(channel: str) -> tuple[int, int]:
    _, low_env, high_env, (low, high), _ = CHANNELS[channel]
    low = env_int(low_env, low)
    return low, max(low, env_int(high_env, high))


def target_for(channel: str, day: date_type, low: int, high: int,
               folder=OPS_DIR) -> tuple[int, str]:
    """Today's target from the last end-of-day review (kept within low..high);
    low until the first review has run."""

    path = volume_file(channel, folder)
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError):
        return low, f"{low} a day until the first end-of-day review"
    target = min(high, max(low, int(saved.get("target", low))))
    when = saved.get("for", "")
    note = saved.get("reason", "")
    if when and when < day.isoformat():
        note = f"last review {saved.get('reviewed', '?')}: {note}"
    return target, f"end-of-day review: {note}" if note else "end-of-day review"


def entry_day(entry: dict) -> str:
    return entry.get("day") or entry.get("date") or ""


def views_of(entry: dict, metrics: dict) -> tuple[int, dict]:
    """Total Buffer views of one post, and views per service."""

    per = {}
    for service, post_id in (entry.get("posts") or {}).items():
        stats = metrics.get(post_id)
        if stats is not None:
            per[service] = int(stats.get("views") or 0)
    return sum(per.values()), per


def decide(history: list[dict], metrics: dict, reviewed: str, current: int,
           low: int, high: int) -> tuple[int, str, dict]:
    """Next target from the reviewed day's views per post vs the days before."""

    days = {}
    for entry in history:
        total, per = views_of(entry, metrics)
        if per:
            days.setdefault(entry_day(entry), []).append(total)
    day_avg = {d: sum(v) / len(v) for d, v in days.items() if v}
    before = sorted(d for d in day_avg if d < reviewed)[-COMPARE_DAYS:]
    info = {"reviewed_avg": day_avg.get(reviewed), "before": before,
            "before_avg": (sum(day_avg[d] for d in before) / len(before)) if before else None}
    if info["reviewed_avg"] is None:
        return current, f"no stats for {reviewed} yet; staying at {current}", info
    if info["before_avg"] is None:
        return current, (f"{reviewed}: {info['reviewed_avg']:,.0f} views a post; nothing "
                         f"earlier to compare, staying at {current}"), info
    ratio = info["reviewed_avg"] / max(info["before_avg"], 1)
    if ratio >= BETTER:
        target = min(high, current + STEP)
    elif ratio <= WORSE:
        target = max(low, current - STEP)
    else:
        target = current
    if target > current:
        move = "up one"
    elif target < current:
        move = "down one"
    elif ratio >= BETTER:
        move = "already at the most"
    elif ratio <= WORSE:
        move = "already at the least"
    else:
        move = "about the same, no change"
    return target, (f"{reviewed}: {info['reviewed_avg']:,.0f} views a post vs "
                    f"{info['before_avg']:,.0f} the {len(before)} day(s) before "
                    f"({ratio:.2f}x) -> {target} a day ({move})"), info


def platform_table(history: list[dict], metrics: dict, day_list: list[str]) -> list[str]:
    lines = ["| Day | Posts | " + " | ".join(("TikTok", "Instagram", "YouTube")) + " |",
             "|---|---|---|---|---|"]
    for day in day_list:
        entries = [e for e in history if entry_day(e) == day]
        if not entries:
            continue
        cells = []
        for service in ("tiktok", "instagram", "youtube"):
            values = [metrics[e["posts"][service]].get("views") or 0 for e in entries
                      if service in (e.get("posts") or {}) and e["posts"][service] in metrics]
            cells.append(f"{sum(values):,} views / {len(values)} posts" if values else "-")
        lines.append(f"| {day} | {len(entries)} | " + " | ".join(cells) + " |")
    return lines


def best_and_worst(history: list[dict], metrics: dict, day_list: list[str]) -> list[str]:
    rows = []
    for entry in history:
        if entry_day(entry) in day_list:
            total, per = views_of(entry, metrics)
            if per:
                rows.append((total, entry))
    if not rows:
        return []
    rows.sort(key=lambda r: -r[0])
    describe = lambda e: (e.get("name") or e.get("streamer") or e.get("angle") or "")  # noqa: E731
    out = ["", "Best:"]
    out += [f"- {t:,} views: {describe(e)} - \"{e.get('hook', '')}\"" for t, e in rows[:3]]
    if len(rows) > 3:
        out += ["", "Worst:"]
        out += [f"- {t:,} views: {describe(e)} - \"{e.get('hook', '')}\"" for t, e in rows[-3:]]
    return out


def review(channel: str, history: list[dict], metrics: dict, today: date_type,
           folder=OPS_DIR) -> dict:
    """Review the channel and save tomorrow's target. `today` is the day that
    just ended (UTC); the day before it is the one judged."""

    low, high = bounds(channel)
    current, _ = target_for(channel, today, low, high, folder)
    reviewed = (today - timedelta(days=1)).isoformat()
    target, reason, info = decide(history, metrics, reviewed, current, low, high)
    tomorrow = (today + timedelta(days=1)).isoformat()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    volume_file(channel, folder).write_text(json.dumps(
        {"for": tomorrow, "target": target, "reason": reason, "reviewed": reviewed,
         "at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}, indent=1) + "\n")

    shown = [(today - timedelta(days=n)).isoformat() for n in range(0, 7)]
    section = [f"## {today.isoformat()} (reviewed {datetime.now(timezone.utc):%H:%M} UTC)", "",
               f"**Tomorrow ({tomorrow}): {target} posts.** {reason}.", "",
               "Views from Buffer (YouTube direct uploads aren't counted; Instagram "
               "often reports 0 views through Buffer, so check the app for it).", "",
               *platform_table(history, metrics, shown),
               *best_and_worst(history, metrics, shown[1:4]), ""]
    path = folder / f"{channel}-review.md"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    sections = [s for s in old.split("\n## ")[1:]]
    sections = [s for s in sections if not s.startswith(today.isoformat())]
    header = [f"# End-of-day review: {channel}", "",
              "Newest first. Each night the channel looks at how its posts did and "
              "sets the next day's volume (soven/studio/review.py).", ""]
    body = "\n".join(section) + "".join("\n## " + s for s in sections[:REVIEWS_KEPT - 1])
    path.write_text("\n".join(header) + body.rstrip() + "\n", encoding="utf-8")
    return {"channel": channel, "target": target, "reason": reason, **info}


def run(channel: str, today: date_type | None = None) -> dict | None:
    from soven.content import buffer_poster, performance
    from soven.studio.core import PROJECT_ROOT

    history_name, *_, key_env = CHANNELS[channel]
    key = os.getenv(key_env)
    if not key:
        print(f"[{channel}] {key_env} not set; skipping the review.")
        return None
    today = today or (datetime.now(timezone.utc) - timedelta(hours=6)).date()
    history = performance.load_history(PROJECT_ROOT / "stats" / history_name)
    metrics = performance.fetch_metrics(buffer_poster.BufferPoster(api_key=key))
    result = review(channel, history, metrics, today)
    print(f"[{channel}] tomorrow: {result['target']} posts. {result['reason']}")
    return result


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    failed = 0
    for channel in (argv or list(CHANNELS)):
        try:
            run(channel)
        except Exception as error:
            failed += 1
            print(f"[{channel}] review failed: {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
