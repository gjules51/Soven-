"""
SOVEN YouTube Stats

What each channel's YouTube videos did, written to stats/<channel>/youtube.md
(and youtube.json for later learning) after every posting run:

    - per video: views, likes, comments (YouTube Data API, public numbers;
      YOUTUBE_API_KEY, or the channel's own login)
    - per video: watch time and average % watched, plus the channel's watch
      hours in the last 365 days and Shorts views in the last 90 days, which
      are what the Partner Program counts (YouTube Analytics API: needs the
      login reconnected with the stats permission; skipped until then)
    - subscribers

Nothing here ever stops a run: a missing permission or a YouTube error
leaves a note in the report instead.
"""

import json
import os
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

DATA_API = "https://www.googleapis.com/youtube/v3"

# YouTube Partner Program bars for new channels from Feb 1, 2027
# (500 tier: fan funding and Shopping; 1,000 tier: ad revenue).
GOALS = {
    "fan funding (500 subscribers)": {"subscribers": 500, "watch_hours": 3000,
                                      "shorts_views": 3_000_000},
    "ad revenue (1,000 subscribers)": {"subscribers": 1000, "watch_hours": 8000,
                                       "shorts_views": 20_000_000},
}


def _chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def public_stats(video_ids: list, api_key=None, service=None, session=None) -> dict:
    """{video id: {"views", "likes", "comments", "channel"}}."""

    found = {}
    api_key = api_key if api_key is not None else (os.getenv("YOUTUBE_API_KEY") or "").strip()
    for batch in _chunks([v for v in video_ids if v], 50):
        if api_key:
            if session is None:
                import requests
                session = requests.Session()
            response = session.get(f"{DATA_API}/videos", params={
                "part": "statistics,snippet", "id": ",".join(batch), "key": api_key},
                timeout=30)
            response.raise_for_status()
            items = response.json().get("items", [])
        elif service is not None:
            items = service.videos().list(part="statistics,snippet",
                                          id=",".join(batch)).execute().get("items", [])
        else:
            raise RuntimeError("no YOUTUBE_API_KEY and no YouTube login")
        for item in items:
            stats = item.get("statistics", {})
            found[item["id"]] = {
                "views": int(stats.get("viewCount") or 0),
                "likes": int(stats.get("likeCount") or 0),
                "comments": int(stats.get("commentCount") or 0),
                "channel": item.get("snippet", {}).get("channelId", ""),
            }
    return found


def subscribers(channel_id: str, api_key=None, service=None, session=None):
    api_key = api_key if api_key is not None else (os.getenv("YOUTUBE_API_KEY") or "").strip()
    if not channel_id:
        return None
    if api_key:
        if session is None:
            import requests
            session = requests.Session()
        response = session.get(f"{DATA_API}/channels", params={
            "part": "statistics", "id": channel_id, "key": api_key}, timeout=30)
        response.raise_for_status()
        items = response.json().get("items", [])
    elif service is not None:
        items = service.channels().list(part="statistics", id=channel_id).execute().get("items", [])
    else:
        return None
    if not items:
        return None
    stats = items[0].get("statistics", {})
    return None if stats.get("hiddenSubscriberCount") else int(stats.get("subscriberCount") or 0)


def watch_stats(analytics, video_ids: list, today: date_type) -> dict:
    """Watch time from the YouTube Analytics API (needs yt-analytics.readonly).
    {"videos": {id: {"minutes", "avg_percent", "avg_seconds"}},
     "watch_hours_365", "shorts_views_90"}"""

    start = (today - timedelta(days=365)).isoformat()
    result = {"videos": {}}
    for batch in _chunks([v for v in video_ids if v], 200):
        report = analytics.reports().query(
            ids="channel==MINE", startDate=start, endDate=today.isoformat(),
            metrics="estimatedMinutesWatched,averageViewPercentage,averageViewDuration",
            dimensions="video", filters="video==" + ",".join(batch), maxResults=200,
        ).execute()
        for row in report.get("rows") or []:
            result["videos"][row[0]] = {"minutes": float(row[1] or 0),
                                        "avg_percent": float(row[2] or 0),
                                        "avg_seconds": float(row[3] or 0)}
    total = analytics.reports().query(
        ids="channel==MINE", startDate=start, endDate=today.isoformat(),
        metrics="estimatedMinutesWatched").execute()
    rows = total.get("rows") or [[0]]
    result["watch_hours_365"] = round(float(rows[0][0] or 0) / 60, 1)
    try:
        shorts = analytics.reports().query(
            ids="channel==MINE", startDate=(today - timedelta(days=90)).isoformat(),
            endDate=today.isoformat(), metrics="views", dimensions="creatorContentType",
        ).execute()
        result["shorts_views_90"] = sum(int(r[1] or 0) for r in shorts.get("rows") or []
                                        if str(r[0]).lower() == "shorts")
    except Exception:
        result["shorts_views_90"] = None
    return result


def analytics_service(prefix: str = "", read_only_only: bool = False):
    """YouTube Analytics with the channel's read-only stats login
    (<prefix>YOUTUBE_STATS_REFRESH_TOKEN). Without it, the publishing login
    is tried (it works only if it was granted the stats permission), unless
    read_only_only is set."""

    from googleapiclient.discovery import build
    from soven.content.youtube_uploader import _setting, load_credentials

    if _setting("YOUTUBE_STATS_REFRESH_TOKEN", prefix) or read_only_only:
        creds = load_credentials(prefix, token="YOUTUBE_STATS_REFRESH_TOKEN")
    else:
        creds = load_credentials(prefix)
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def _fmt(value, digits=0):
    if value is None:
        return "?"
    return f"{value:,.{digits}f}" if isinstance(value, float) else f"{value:,}"


def write_report(name: str, videos: list, numbers: dict, watch: dict, subs, notes: list,
                 folder: Path, now=None) -> Path:
    """youtube.md (to read) and youtube.json (for learning)."""

    now = now or datetime.now(timezone.utc)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    per_video = watch.get("videos", {}) if watch else {}
    rows = []
    for video in sorted(videos, key=lambda v: v.get("date", ""), reverse=True):
        vid = video.get("youtube_id")
        if not vid:
            continue
        stats, seen = numbers.get(vid, {}), per_video.get(vid, {})
        rows.append({**video, **{k: stats.get(k) for k in ("views", "likes", "comments")},
                     "watch_hours": round(seen["minutes"] / 60, 1) if seen else None,
                     "avg_percent": round(seen["avg_percent"], 1) if seen else None})

    lines = [f"# {name}: YouTube", "",
             f"Updated {now:%Y-%m-%d %H:%M} UTC from {len(rows)} uploads "
             "(YouTube Data API; watch time from YouTube Analytics).", ""]
    watch_hours = watch.get("watch_hours_365") if watch else None
    shorts_views = watch.get("shorts_views_90") if watch else None
    lines += ["## Partner Program progress", "",
              "| Goal | Subscribers | Watch hours (365 days) | Shorts views (90 days) |",
              "| --- | --- | --- | --- |"]
    for goal, bar in GOALS.items():
        lines.append(f"| {goal} | {_fmt(subs)} of {bar['subscribers']:,} | "
                     f"{_fmt(watch_hours, 1)} of {bar['watch_hours']:,} | "
                     f"{_fmt(shorts_views)} of {bar['shorts_views']:,} |")
    lines.append("")
    for kind, label in (("long", "Long videos"), ("short", "Shorts")):
        chosen = [r for r in rows if (r.get("format") or "short") == kind][:30]
        if not chosen:
            continue
        lines += [f"## {label} (newest first)", "",
                  "| Date | Title | Views | Likes | Comments | Watch hours | Avg % watched |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in chosen:
            title = (r.get("title") or "").replace("|", "/")
            lines.append(f"| {r.get('date', '')} | [{title}](https://youtu.be/{r['youtube_id']}) | "
                         f"{_fmt(r.get('views'))} | {_fmt(r.get('likes'))} | "
                         f"{_fmt(r.get('comments'))} | {_fmt(r.get('watch_hours'), 1)} | "
                         f"{_fmt(r.get('avg_percent'), 1)} |")
        total = sum(r.get("views") or 0 for r in chosen)
        lines += ["", f"Average views: {total / len(chosen):,.0f} a video.", ""]
    if notes:
        lines += ["## Notes", ""] + [f"- {n}" for n in notes] + [""]

    path = folder / "youtube.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    (folder / "youtube.json").write_text(json.dumps({
        "updated": now.isoformat(), "subscribers": subs,
        "watch_hours_365": watch_hours, "shorts_views_90": shorts_views,
        "videos": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def update(name: str, videos: list, folder: Path, uploader=None, prefix: str = "",
           today=None) -> Path | None:
    """Fetch and write the channel's YouTube report. Never raises."""

    from soven.logger import logger

    today = today or datetime.now(timezone.utc).date()
    ids = [v["youtube_id"] for v in videos if v.get("youtube_id")]
    if not ids:
        return None
    notes, numbers, watch, subs = [], {}, {}, None
    service = getattr(uploader, "service", None) if uploader else None
    try:
        numbers = public_stats(ids, service=service)
        channel = next((n["channel"] for n in numbers.values() if n.get("channel")), "")
        subs = subscribers(channel, service=service)
    except Exception as error:
        notes.append(f"Views could not be read: {str(error)[:200]}")
    try:
        watch = watch_stats(analytics_service(prefix), ids, today)
    except Exception as error:
        text = str(error).lower()
        if "insufficient" in text or "scope" in text or "forbidden" in text or "403" in text:
            notes.append("Watch time needs the YouTube login reconnected with the stats "
                         "permission: run get_youtube_token.py --stats (with --clips for the clips channel).")
        else:
            notes.append(f"Watch time could not be read: {str(error)[:200]}")
    try:
        path = write_report(name, videos, numbers, watch, subs, notes, folder)
        logger.info(f"YouTube stats: {len(numbers)} videos read, report at {path}")
        return path
    except Exception as error:
        logger.error(f"YouTube stats report failed: {error}")
        return None
