"""
SOVEN Performance Learning

Each Short's results on TikTok and Instagram (from Buffer: views, average
watch time, likes, comments, shares, saves) are matched back to the script
that made it. Before writing the next day's scripts, the writer is shown
which opening lines and topics kept people watching and which lost them,
and asked to try a few different kinds of opening line so SOVEN keeps
learning what works.

History of what was posted lives in stats/videos.jsonl (committed by the
Daily content workflow, so it survives between runs). Nothing here ever
loosens the fact-check: truth and reverence come before attention.
"""

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HISTORY = PROJECT_ROOT / "stats" / "videos.jsonl"

# Kinds of opening line the writer can use; tried in turn and compared.
HOOK_STYLES = {
    "question": "open with a short, honest question the video then answers",
    "surprising fact": "open with a true, little-known fact from the texts",
    "story moment": "open in the middle of a dramatic moment of the story",
    "direct address": "open by speaking straight to the viewer's own life",
    "scripture line": "open with a striking line from the day's readings",
}

MIN_VIDEOS = 6        # below this, there is too little data to learn from
LOOKBACK_DAYS = 30

POSTS = """
query Posts($org: OrganizationId!, $after: String) {
  posts(first: 100, after: $after, input: {
    organizationId: $org,
    filter: { status: [sent] }
  }) {
    edges { node { id channelService sentAt metrics { type value } } }
    pageInfo { hasNextPage endCursor }
  }
}"""


# ---------- history ----------

def record(packages, path=HISTORY) -> int:
    """Append the Shorts that were posted to the history file."""

    from soven.content.video_builder import media_duration

    lines = []
    for package in packages:
        script = package.get("script") or {}
        posts = {service: post_id for service, post_id in
                 (package.get("buffer") or {}).items()
                 if not str(post_id).startswith("error")}
        if package.get("format") != "short" or not (
                posts or package.get("youtube_id") or package.get("tiktok_publish_id")):
            continue
        seconds = 0.0
        if package.get("video_path") and Path(package["video_path"]).exists():
            try:
                seconds = round(media_duration(package["video_path"]), 1)
            except Exception:
                pass
        when = package.get("publish_at") or ""
        lines.append(json.dumps({
            "id": package["id"],
            "date": package["date"],
            "hour": when[11:13],
            "angle": package.get("angle", ""),
            "subject": (package.get("subject") or {}).get("title", ""),
            "hook_style": script.get("hook_style", ""),
            "title": script.get("title", ""),
            "hook": script.get("hook", ""),
            "seconds": seconds,
            "characters": package.get("narration_characters") or 0,
            "voice": package.get("voice") or "eren",
            "youtube_id": package.get("youtube_id", ""),
            "posts": posts,
            **{k: package[k] for k in ("experiments", "writer", "pictures", "art", "music",
                                       "tiktok_publish_id") if package.get(k)},
        }, ensure_ascii=False))

    if lines:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return len(lines)


def load_history(path=HISTORY) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    videos = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            videos.append(json.loads(line))
        except ValueError:
            continue
    return with_repairs(videos, path)


def repairs_file(path=HISTORY) -> Path:
    return Path(path).parent / "lost-sheep" / "repairs.jsonl"


def with_repairs(videos: list[dict], path) -> list[dict]:
    """Lost Sheep's Shorts with the platforms that were filled in later
    (soven/studio/lost_sheep_repair.py). Lines are only ever added to the
    history, so a later ID has its own file."""

    path = Path(path)
    if path.name != HISTORY.name or path.parent.name == "averageklips":
        return videos
    try:
        lines = repairs_file(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return videos
    by_id = {v.get("id"): v for v in videos if isinstance(v, dict)}
    for line in lines:
        try:
            row = json.loads(line)
            video = by_id[row["id"]]
        except (ValueError, KeyError, TypeError):
            continue
        if row.get("youtube_id") and not video.get("youtube_id"):
            video["youtube_id"] = row["youtube_id"]
            if (row.get("publish_at") or "")[:10] > (video.get("date") or ""):
                video["youtube_at"] = row["publish_at"]       # a later day than the others
            if row.get("uploaded"):
                video["youtube_uploaded"] = row["uploaded"]
        if row.get("posts"):
            video["posts"] = {**row["posts"], **(video.get("posts") or {})}
        if row.get("tried"):
            video["youtube_tried"], video["youtube_tried_at"] = row["tried"], row.get("at", "")
        if row.get("file_gone"):
            video["file_gone"] = True
    return videos


# ---------- stats ----------

def fetch_metrics(poster, days=LOOKBACK_DAYS, now=None) -> dict:
    """{buffer post id: {metric: value}} for posts sent in the last `days`.
    Buffer has no sent-date filter (an unknown filter field silently matches
    nothing), so this pages through sent posts, newest first, and stops at
    the first page that is all older than that. A few requests a run."""

    now = now or datetime.now(timezone.utc)
    start = (now - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    found, after = {}, None
    for _ in range(10):
        data = poster.graphql(POSTS, {"org": poster.organization_id,
                                      "after": after})["posts"]
        edges = data.get("edges") or []
        recent = 0
        for edge in edges:
            node = edge["node"]
            sent = node.get("sentAt") or ""
            if sent and sent < start:
                continue
            recent += 1
            # Facebook isn't learned from yet: adding its views would make
            # videos posted there look better than the older ones.
            if node.get("metrics") and node.get("channelService") != "facebook":
                found[node["id"]] = {m["type"]: m["value"] for m in node["metrics"]}
        page = data.get("pageInfo") or {}
        if not page.get("hasNextPage") or (edges and not recent):
            break
        after = page.get("endCursor")
    return found


def score(videos, metrics) -> list[dict]:
    """Combine each video's TikTok + Instagram numbers into one score."""

    scored = []
    for video in videos:
        stats = [metrics[p] for p in video.get("posts", {}).values() if p in metrics]
        if not stats:
            continue
        views = sum(s.get("views", 0) for s in stats)
        engaged = sum(s.get(k, 0) for s in stats
                      for k in ("reactions", "comments", "shares", "saves"))
        watch_parts = [(s.get("averageTimeWatched", 0), s.get("views", 0))
                       for s in stats if s.get("averageTimeWatched")]
        watch = (sum(t * v for t, v in watch_parts) /
                 max(1, sum(v for _, v in watch_parts))) if watch_parts else 0.0
        seconds = video.get("seconds") or 0
        retention = min(1.0, watch / seconds) if seconds and watch else None
        engagement = engaged / views if views else 0.0
        # Reach matters, but how long people stay matters most.
        value = math.log10(views + 1) * (0.5 + (retention if retention is not None else 0.3)) \
            * (1 + min(engagement, 0.2))
        scored.append({**video, "views": int(views), "watch": round(watch, 1),
                       "retention": retention, "engagement": round(engagement, 3),
                       "score": round(value, 3)})
    scored.sort(key=lambda v: v["score"], reverse=True)
    return scored


# ---------- what the writer is told ----------

def _describe(video: dict) -> str:
    kept = (f", watched {video['retention']:.0%} on average"
            if video.get("retention") is not None else "")
    return (f"- \"{video['hook']}\" ({video['angle']}, {video.get('hook_style') or 'unknown'} "
            f"opening; {video['views']} views{kept}, "
            f"{video['engagement']:.1%} liked/commented/shared)")


def _average(videos, key) -> dict:
    groups = {}
    for video in videos:
        if video.get(key):
            groups.setdefault(video[key], []).append(video["score"])
    return {name: sum(s) / len(s) for name, s in groups.items()}


def insights_note(scored) -> str:
    if len(scored) < MIN_VIDEOS:
        return ""

    best, worst = scored[:3], scored[-3:]
    angles = _average(scored, "angle")
    styles = _average(scored, "hook_style")

    def ranking(averages):
        return ", ".join(name for name, _ in
                         sorted(averages.items(), key=lambda item: -item[1]))

    lines = [
        "",
        f"WHAT HAS WORKED SO FAR (last {len(scored)} Shorts on TikTok and Instagram)",
        "Openings that kept people watching:",
        *map(_describe, best),
        "Openings that lost people:",
        *map(_describe, worst),
    ]
    if len(angles) > 1:
        lines.append(f"Topics, best first: {ranking(angles)}.")
    if len(styles) > 1:
        lines.append(f"Kinds of opening, best first: {ranking(styles)}.")
    lines += [
        "Learn from this: write in the spirit of what held people, avoid what",
        "lost them, but never copy an old opening line. Truth, reverence and",
        "the rules above always come before attention.",
        "",
    ]
    return "\n".join(lines)


def suggest_styles(scored, day, count=3) -> list[str]:
    """Opening styles for today's Shorts: mostly the best so far, plus one
    to try out, so SOVEN keeps learning. Rotates by date before there is data."""

    names = list(HOOK_STYLES)
    shift = day.toordinal() % len(names)
    rotated = names[shift:] + names[:shift]

    averages = _average(scored, "hook_style")
    if len(scored) < MIN_VIDEOS or not averages:
        return rotated[:count]

    tried = {name: sum(1 for v in scored if v.get("hook_style") == name)
             for name in names}
    best = sorted(averages, key=lambda name: -averages[name])
    picks = [name for name in best if name in HOOK_STYLES][:count - 1]
    explore = min((n for n in rotated if n not in picks),
                  key=lambda n: tried[n], default=None)
    if explore:
        picks.append(explore)
    for name in rotated:  # fill if there were few styles with data
        if len(picks) >= count:
            break
        if name not in picks:
            picks.append(name)
    return picks[:count]


def learn(poster, day, path=HISTORY) -> tuple[str, list[str]]:
    """Note for the writer and opening styles to use today."""

    videos = load_history(path)
    scored = score(videos, fetch_metrics(poster)) if videos else []
    note = insights_note(scored)
    print(f"Learning from {len(scored)} Shorts with stats"
          + ("" if note else f" (need {MIN_VIDEOS} before it changes the scripts)"))
    return note, suggest_styles(scored, day)
